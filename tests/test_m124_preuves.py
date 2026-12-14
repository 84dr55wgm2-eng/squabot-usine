from datetime import date, datetime, timedelta, timezone
import json

from outils.banc_m124 import donnees, ancien, banc
from squabot import creneaux, experiences, palmares, preuves_performance as p


def cohortes(facteur=1):
    candidats = [(str(i), "c", "basket", "H24", "19:00") for i in range(24)]
    var = list(experiences.VARIABLES["accroche"])
    plan = p.creer_plan("essai", var, candidats, graine=124)
    rows = []
    for j, paire in enumerate(plan["paires"]):
        for k, bras in enumerate(("A", "B")):
            rows.append({"id": paire[bras], "compte": "c", "experience":
                         {"variable": "accroche", "essai": "essai", "valeur": var[k]},
                         "vues_age": {"48": {"vues": (j + 1) * 100 * (facteur if k else 1), "age_h": 48}}})
    return plan, rows


def test_m124_maturite_et_zero():
    debut = datetime(2026, 12, 1, tzinfo=timezone.utc)
    points = [[(debut + timedelta(hours=h)).isoformat(), v]
              for h, v in [(490, 100000), (168, 900), (48.5, 30), (24.2, 0), (47.99, 4), (43, 2)]]
    a = p.vues_age(points[::-1], debut, debut + timedelta(days=8))
    assert a == {"24": {"vues": 0, "age_h": 24.2}, "48": {"vues": 30, "age_h": 48.5}, "168": {"vues": 900, "age_h": 168}}
    assert p.vues_age(points[:1], debut, debut + timedelta(days=30)) == {}
    assert p.vues_age(points, debut, debut + timedelta(hours=48)) == {"24": {"vues": 0, "age_h": 24.2}}


def test_m124_permutation_exacte_symetrique():
    assert p.permutation([0] * 12) == 1
    assert p.permutation([1] * 12) == p.permutation([-1] * 12) == 2 / 4096
    plan, rows = cohortes(2)
    assert p.mesurer(plan, rows)["gagnant"] == "choc"
    assert p.mesurer(plan, rows)["horizons"]["24"]["rapport_B_sur_A"] is None


def test_m124_permutation_abstentions():
    plan, rows = cohortes(1)
    assert p.mesurer(plan, rows)["etat"] == "gain_non_etabli"
    assert p.mesurer(plan, rows[:-1])["etat"] == "cohorte_incomplete"
    assert p.mesurer(plan, rows + [rows[0]])["etat"] == "unite_dupliquee"
    rows[0]["vues_age"]["48"]["age_h"] = 51
    assert p.mesurer(plan, rows)["etat"] == "horizon_incomplet"
    rows[1]["experience"]["valeur"] = rows[0]["experience"]["valeur"]
    assert p.mesurer(plan, rows)["etat"] == "affectation_invalide"


def test_m124_ne_suffit_pas_de_vues_dix_fois_superieures():
    import random
    plan, lignes, legacy = donnees(random.Random(6), "sujets_10x")
    for x in lignes:
        x["vues_age"]["48"]["vues"] = 1000 if int(x["id"]) >= 12 else 100
    assert ancien(legacy) == "B" and p.mesurer(plan, lignes)["gagnant"] is None
    for paire in plan["paires"]:
        assert int(paire["A"]) // 12 == int(paire["B"]) // 12


def test_m124_pas_de_promotion_retroactive_et_validation_separee(tmp_path, monkeypatch):
    f = tmp_path / "experiences.json"
    monkeypatch.setattr(experiences, "F", lambda: f)
    plan, rows = cohortes(2)
    e = {"c": {"en_cours": {"id": "essai", "variable": "accroche", "depuis": "2026-12-01"}}}
    f.write_text(json.dumps(e))
    assert experiences.evaluer({"c": rows}) == []
    e["c"]["en_cours"]["preuve_plan"] = plan
    f.write_text(json.dumps(e))
    assert "candidat" in experiences.evaluer({"c": rows})[0]
    assert not experiences._lire()["c"].get("regles")
    assert experiences.evaluer({"c": rows}) == []
    e = experiences._lire()
    e["c"]["en_cours"]["preuve_validee"] = "empreinte périmée"
    f.write_text(json.dumps(e))
    assert experiences.evaluer({"c": rows}) == []
    e["c"]["en_cours"]["preuve_validee"] = e["c"]["en_cours"]["preuve_empreinte"]
    f.write_text(json.dumps(e))
    experiences.evaluer({"c": rows})
    assert experiences._lire()["c"]["regles"]["accroche"]["valeur"] == "choc"


def test_m124_consigne_plan_et_videos_exterieures(tmp_path, monkeypatch):
    f = tmp_path / "experiences.json"
    monkeypatch.setattr(experiences, "F", lambda: f)
    plan, rows = cohortes()
    f.write_text(json.dumps({"c": {"en_cours": {"id": "essai", "variable": "accroche", "preuve_plan": plan}}}))
    assert experiences.consigne("c", [], "inconnue") == ("", None)
    assert experiences.consigne("c", [], plan["paires"][0]["B"])[1] == {
        "variable": "accroche", "valeur": "choc", "essai": "essai", "unite": plan["paires"][0]["B"]}


def test_m124_prior_weekend_cadence_et_creneau_impose():
    lun, sam = date(2026, 12, 14), date(2026, 12, 19)
    assert creneaux.a_priori(lun)["20:30"] > creneaux.a_priori(lun)["12:30"]
    assert creneaux.a_priori(sam)["10:00"] > creneaux.a_priori(lun)["10:00"]
    for jour in (lun, sam):
        h, essai, details = creneaux.recommander([], 4, jour, fixe="09:00")
        assert len(set(h)) == 4 and "09:00" in h and "20:30" in h and essai in h
        assert all(x["correction"] == 1 for x in details.values())
        assert creneaux._effectif({"sport_seul": "hors-foot"}) == 4


def test_m124_creneaux_ne_comparent_ni_age_ni_theme_incompatibles():
    def ligne(h, theme, vues, age=48.2):
        return dict(heure_paris=h, jour_paris=0, age_h=96, theme=theme, fraicheur_avant="24h",
                    vues_age={"48": {"vues": vues, "age_h": age}})
    jol = date(2026, 12, 14)
    x = [ligne("19:00", "foot", 1000)] * 4 + [ligne("12:30", "tennis", 100)] * 4
    assert creneaux.comparer(x, jol)["19:00"] == (0, 1)
    x += [ligne("12:30", "foot", 35, age=55)] * 4
    assert creneaux.comparer(x, jol)["19:00"] == (0, 1)
    x += [ligne("12:30", "foot", 100)] * 4
    assert creneaux.comparer(x, jol)["19:00"][0] == 4 and creneaux.comparer(x, jol)["19:00"][1] > 1


def test_m124_simulation_reproductible():
    r = banc(30, 124)["resultats"]
    assert r["sujets_10x"]["ancien_promu"] == 30
    assert r["sujets_10x"]["nouveau_candidat"] <= 2
    assert r["desequilibre"]["abstention"] == r["48h_manquantes"]["abstention"] == 30


def test_m124_palmares_non_mesure_pas_flop_ni_carton(tmp_path, monkeypatch):
    monkeypatch.setattr(palmares.config, "RACINE", tmp_path)
    f = tmp_path / "data/analyse/suivi.json"
    f.parent.mkdir(parents=True)
    pub = datetime.now(timezone.utc) - timedelta(days=10)
    f.write_text(json.dumps({"y": {"visibilite": "public", "compte": "demo", "vues": 100000,
                                  "publiee_le": pub.isoformat(), "historique": [[(pub+timedelta(days=8)).isoformat(), 90000]]}}))
    x = palmares.palmares()["demo"][0]
    assert x["indice"] is None and x["vues_ref"] is None and x["verdict"] == "48 h non mesurées"


def test_m124_snapshot_age_survit_a_la_purge_pas_au_changement_date():
    pub = datetime(2026, 12, 1, tzinfo=timezone.utc)
    s = {"publiee_le": pub.isoformat(),
         "historique": [[(pub + timedelta(hours=h)).isoformat(), h] for h in (24, 48)]}
    s["mesures_age"] = p.conserver(s, pub + timedelta(days=3))
    s["mesures_age_publication"] = s["publiee_le"]
    s["historique"] = [[(pub + timedelta(hours=168)).isoformat(), 168]]
    r = p.conserver(s, pub + timedelta(days=8))
    assert set(r) == {"24", "48", "168"} and r["48"]["vues"] == 48
    s["publiee_le"] = (pub + timedelta(hours=10)).isoformat()
    assert p.conserver(s, pub + timedelta(days=8)) == {}


def test_m124_le_contexte_redaction_ne_repasse_pas_aux_vues_courantes():
    lignes = {"autre": [{"titre": "Record ancien", "vues": 999999},
                       {"titre": "Fenêtre comparable", "compte": "autre", "vues": 85000, "indice": 4,
                        "vues_age": {"48": {"vues": 500, "age_h": 48.5}}, "verdict": "carton", "likes": 2,
                        "commentaires": 1, "format": "actu", "duree_s": 35, "clips": 2, "plans": 4,
                        "heure_ottawa": "lun 08 h"}]}
    texte = palmares.succes_croises("demo", lignes)
    assert "Record ancien" not in texte and "85000" not in texte and "500 vues à 48.5 h" in texte
