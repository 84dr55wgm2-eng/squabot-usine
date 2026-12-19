"""COORD-OMBRE-1812@1 (Chef, 18/12) : le coordinateur lit le registre canonique et les guichets, en LECTURE SEULE,
et écrit en ombre un ANNUAIRE (membre, rôle, canal, carte en cours, dernière livraison, état) et ses PROPOSITIONS
(formules de Chat, ALGO-PILOTE-1812@1, PR 4 #7830276122). Il ne touche jamais au registre et n'envoie rien."""
import datetime as dt, json
from squabot import coord

REG = """# File de travail
## Cartes communes et résultat attendu
| ID | Catégorie | État | Résultat ou prochain geste |
|---|---|---|---|
| A-1 | Chat · profond | FAIT | audit livré |
| A-2 | Chat · rapide | PRÊT | mesurer |
| B-1 | Claude Atelier | PRIS (17/12 23 h 45 ; preuve) | monter le master |
| B-2 | Claude Atelier · boucle | PRÊT | coordinateur |
| C-1 | Dot · droits | BLOQUÉ | attend la coupe |
| D-1 | Gemini · direction visuelle | RÉSERVE | SVG |
| E-1 | Machines CPU (code Atelier) | RÉSERVE | graphe |
"""
T0 = dt.datetime(2026, 12, 18, 5, 0, tzinfo=dt.timezone.utc)
m = lambda n: T0 + dt.timedelta(minutes=n)


def test_cartes_lues_et_normalisees():
    c = coord.cartes(REG)
    assert [(x["id"], x["membre"], x["etat"]) for x in c] == [
        ("A-1", "Chat", "FAIT"), ("A-2", "Chat", "PRÊT"), ("B-1", "Claude Atelier", "PRIS"), ("B-2", "Claude Atelier", "PRÊT"),
        ("C-1", "Dot", "BLOQUÉ"), ("D-1", "Gemini", "RÉSERVE"), ("E-1", "Machines CPU", "RÉSERVE")]
    assert c[1]["role"] == "rapide" and c[0]["role"] == "profond"


def test_score_de_priorite_mini_test_de_chat():
    """Valeurs calculées par Chat (PR 4 #7830276122) : 11 ; 8,5 ; 6."""
    assert coord.score(1, 5, 2, 30) == 11
    assert coord.score(5, 3, 12, 30) == 8.5
    assert coord.score(26, 1, 24, 15) == 6
    assert coord.score(-1, 1, 0, 30) == (15 + 2) / 2          # échéance dépassée mais encore utile : U = 5


def test_guichets_lus_par_prefixe():
    ev = coord.evenements([
        (1, "2026-12-18T04:38:32Z", "ACK-CLAUDE | DOC-ACCES-1812@2 | pris | source PR4 #1"),
        (2, "2026-12-18T04:47:20Z", "🔔 Dot — CHAINES-RACINE-1812@1 | Message de Squa"),
        (2, "2026-12-18T04:48:38Z", "**Dot | CHAINES-RACINE-1812@1 | LIVRÉ** — source"),
        (4, "2026-12-18T04:47:19Z", "CLAUDE | CHAINES-RACINE-1812@1 | Message de Squa"),
        (4, "2026-12-18T04:48:50Z", "CHAT | CHAINES-RACINE-1812@1 | LIVRÉ | Inventaire"),
        (4, "2026-12-18T04:38:44Z", "CHAT | DOC-ACCES-1812@2 | BLOQUÉ | Lecture"),
        (1, "2026-12-18T05:25:16Z", "RELAIS-GEMINI | TRAVAIL-SOURCES-1812@1 | TRAVAIL | fait"),
        (1, "2026-12-18T05:27:09Z", "texte libre sans préfixe")])
    v = [(e["membre"], e["id"], e["sorte"]) for e in ev]
    assert ("Chat", "DOC-ACCES-1812@2", "prise") in v and ("Dot", "CHAINES-RACINE-1812@1", "signal") in v
    assert ("Dot", "CHAINES-RACINE-1812@1", "livre") in v and ("Chat", "CHAINES-RACINE-1812@1", "signal") in v
    assert ("Chat", "CHAINES-RACINE-1812@1", "livre") in v and ("Chat", "DOC-ACCES-1812@2", "bloque") in v
    assert ("Gemini TRAVAIL", "TRAVAIL-SOURCES-1812@1", "progres") in v and len(v) == 7


def _calc(reg, ev, maintenant, etat=None, garantie=None):
    return coord.calculer(coord.cartes(reg), ev, maintenant, etat if etat is not None else {}, canaux={}, garantie=garantie)


def test_relance_unique_et_ack_sans_reveil():
    sig = [{"t": m(0), "membre": "Chat", "id": "A-2", "sorte": "signal"}]
    etat = {}
    r = _calc(REG, sig, m(3), etat)                                        # sans historique : 5 min
    assert not [p for p in r["propositions"] if p["sorte"] == "relance"]
    r = _calc(REG, sig, m(6), etat)
    rel = [p for p in r["propositions"] if p["sorte"] == "relance"]
    assert len(rel) == 1 and rel[0]["carte"] == "A-2" and rel[0]["nouvelle"]
    assert {x["id"]: x for x in r["membres"]}["Chat"]["etat"] == "INACTIF_ANORMAL"
    r = _calc(REG, sig, m(9), etat)                                        # même épisode : jamais un 2e signal
    assert [p["nouvelle"] for p in r["propositions"] if p["sorte"] == "relance"] == [False]
    # un ACK (prise) seul : zéro réveil, état TRAVAIL
    r = _calc(REG, sig + [{"t": m(1), "membre": "Chat", "id": "A-2", "sorte": "prise"}], m(20), {})
    assert not [p for p in r["propositions"] if p["sorte"] == "relance"]
    assert {x["id"]: x for x in r["membres"]}["Chat"]["etat"] == "TRAVAIL"


def test_quota_bloque_et_prise_tardive():
    sig = [{"t": m(0), "membre": "Chat", "id": "A-2", "sorte": "signal"},
           {"t": m(2), "membre": "Chat", "id": "A-2", "sorte": "bloque"}]
    r = _calc(REG, sig, m(30))
    assert not [p for p in r["propositions"] if p["sorte"] == "relance"]
    assert {x["id"]: x for x in r["membres"]}["Chat"]["etat"] == "BLOQUE"
    # prise tardive : après la relance, la prise arrive → plus de relance active
    etat = {}
    sig = [{"t": m(0), "membre": "Chat", "id": "A-2", "sorte": "signal"}]
    _calc(REG, sig, m(6), etat)
    r = _calc(REG, sig + [{"t": m(8), "membre": "Chat", "id": "A-2", "sorte": "prise"}], m(9), etat)
    assert not [p for p in r["propositions"] if p["sorte"] == "relance"]


def test_seuil_appris_sur_les_delais_de_la_voie():
    ev = []
    for k in range(5):                                                     # Dot répond en 1 min
        ev += [{"t": m(10 * k), "membre": "Dot", "id": f"X-{k}", "sorte": "signal"},
               {"t": m(10 * k + 1), "membre": "Dot", "id": f"X-{k}", "sorte": "livre"}]
    assert coord.seuil_relance(ev, "Dot") == dt.timedelta(minutes=2)      # max(2 min, 2 × p95)
    assert coord.seuil_relance(ev, "Chat") == dt.timedelta(minutes=5)     # sans historique


def test_alimentation_promouvoir_la_reserve_d_abord():
    reg = REG + "| A-3 | Chat · rapide | RÉSERVE | idée |\n"
    r = _calc(reg, [], m(0))
    ali = {p["cle"]: p for p in r["propositions"] if p["sorte"] in ("promouvoir", "manque")}
    assert "promouvoir|A-3" in ali
    assert ali["manque|Chat|rapide"]["nombre"] == 1 and ali["manque|Chat|profond"]["nombre"] == 2


def test_metronome_et_creneau_a_risque():
    g = {"date": "2026-12-18 06:00", "trous": [["c1", "2026-12-18"]]}
    r = _calc(REG, [], m(0), garantie=g)
    assert r["metronome"]["gel"] and r["prochain_creneau_a_risque"] == "c1 2026-12-18"
    assert any(p["cle"] == "creer|creneau|c1|2026-12-18" for p in r["propositions"])
    r = _calc(REG, [], m(0), garantie=None)                                # stock inconnu : cadence prudente
    assert r["metronome"]["gel"] and "inconnu" in r["metronome"]["motif"]
    jury = REG + "| JURY-A@1 | Gemini · jury | PRÊT | x |\n| JURY-B@1 | Gemini · jury | EN FILE | y |\n"
    assert _calc(jury, [], m(0), garantie={"date": "2026-12-18 06:00", "trous": []})["metronome"]["gel"]
    assert not _calc(REG, [], m(0), garantie={"date": "2026-12-18 06:00", "trous": []})["metronome"]["gel"]


def test_retour_au_cap():
    reg = REG + "| P-1 | Dot · production | PRÊT | P0 : master du pilote |\n"
    etat = {}
    _calc(reg, [], m(0), etat)
    r = _calc(reg, [], m(11), etat)
    assert r["cap_p0"] == ["P-1"] and not any(p["sorte"] == "cap" for p in r["propositions"])
    # 2 prises facultatives consécutives pendant que le P0 attend → rappel
    etat["prises"] = [{"id": "A-2", "p0": False, "t": m(5).isoformat()}, {"id": "B-2", "p0": False, "t": m(8).isoformat()}]
    r = _calc(reg, [], m(12), etat)
    assert any(p["cle"].startswith("cap|P-1") for p in r["propositions"])
    tous = REG + "| P-1 | Dot · production | BLOQUÉ | P0 : attend la voix |\n"
    assert "attend la voix" in _calc(tous, [], m(0))["cap_motif"]


def test_priorite_et_prochaine_carte():
    reg = REG + "| A-4 | Chat · rapide | PRÊT | après A-2 |\n"
    r = _calc(reg, [], m(0))
    ch = {x["id"]: x for x in r["membres"]}["Chat"]
    assert ch["prochaine_carte"] == "A-2"                                  # A-2 est une dépendance citée par A-4 : V = 3


def test_rendre_ecrit_l_ombre_sans_toucher_au_registre(tmp_path):
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text(REG)
    (org / "annuaire-canaux.json").write_text(json.dumps({"Dot": "commentaire PR 2"}))
    avant = (org / "FILE-TRAVAIL.md").read_bytes()
    coord.rendre(tmp_path, maintenant=T0, evenements=[])
    assert (org / "FILE-TRAVAIL.md").read_bytes() == avant
    md = (org / "ANNUAIRE.md").read_text(); js = json.loads((org / "annuaire.json").read_text())
    assert "| Dot | droits | commentaire PR 2 |" in md and "OMBRE" in md
    assert js["calcule_a_utc"] == "2026-12-18T05:00Z" and js["schema"] == coord.SCHEMA and js["revision_registre"]
    assert {x["id"] for x in js["membres"]} == {"Chat", "Claude Atelier", "Dot", "Gemini", "Machines CPU"}
    l = {x["id"]: x for x in js["membres"]}["Dot"]
    assert set(l) >= {"id", "role", "entree", "capacites", "carte", "derniere_livraison", "dernier_progres_utc", "etat",
                      "motif", "prochaine_carte"}


def test_pas_de_reecriture_sans_changement(tmp_path):
    org = tmp_path / "organisation"; org.mkdir(); (org / "FILE-TRAVAIL.md").write_text(REG)
    assert coord.rendre(tmp_path, maintenant=T0, evenements=[])["ecrit"]
    assert not coord.rendre(tmp_path, maintenant=m(1), evenements=[])["ecrit"]     # même contenu utile : rien d'écrit
    assert json.loads((org / "annuaire.json").read_text())["calcule_a_utc"] == "2026-12-18T05:00Z"
    (org / "FILE-TRAVAIL.md").write_text(REG.replace("| A-2 | Chat · rapide | PRÊT |", "| A-2 | Chat · rapide | PRIS |"))
    assert coord.rendre(tmp_path, maintenant=m(2), evenements=[])["ecrit"]
    js = json.loads((org / "annuaire.json").read_text())
    assert {x["id"]: x["etat"] for x in js["membres"]}["Chat"] == "TRAVAIL"


def test_barre_dans_une_cellule_ne_casse_pas_le_tableau():
    r = _calc(REG, [], m(0))
    r["membres"][0]["entree"]["canal"] = "ligne « A | B »"
    ligne = [x for x in coord.markdown(r).splitlines() if x.startswith("| Chat")][0]
    assert ligne.replace("\\|", "").count("|") == 8


def test_veilleur_un_passage_par_changement_et_delai_mesure():
    """Veille continue : un passage dès qu'un guichet ou le registre change (au tick suivant), un seul à la fois,
    un passage de secours toutes les 5 min ; l'heure de l'événement est transmise pour mesurer le délai."""
    horloge = [0.0]
    signaux = iter([({"pr1": 1}, None), ({"pr1": 1}, None), ({"pr1": 2}, 3.0)] + [({"pr1": 2}, None)] * 40)
    passages = []
    coord.veiller(lambda: next(signaux), lambda t: passages.append((horloge[0], t)), duree=340, pas=15,
                  horloge=lambda: horloge[0], dormir=lambda s: horloge.__setitem__(0, horloge[0] + s))
    assert passages == [(0.0, None), (30.0, 3.0), (330.0, None)]


def test_guichets_refuses_la_veille_continue_sur_le_registre():
    """18/12 (run 50238824088 : « guichets non lus (HTTPError 403) ») : si le jeton ne lit pas les commentaires des PR,
    la veille garde le registre (sinon elle ne voit plus aucun changement) et le dit une fois."""
    import urllib.error
    g = coord.Github("o/r", "x")
    def get(chemin):
        if chemin.startswith("issues"): raise urllib.error.HTTPError(chemin, 403, "interdit", {}, None)
        return [{"sha": "abc", "commit": {"committer": {"date": "2026-12-18T05:00:00Z"}}}]
    g.get = get
    sig, t = g.signature()
    assert sig == {"registre": "abc"} and t == T0.timestamp() and g.refuses == {1, 2, 4}
    assert g.lignes() == []


def test_guichet_non_lu_jamais_vide_et_dernier_etat_fiable(tmp_path):
    """COORD-NONLU-1812@1 et NUIT-AIDE-1812-LIAISON-CLAUDE@1 (Chef, 18/12) : un guichet refusé (403) s'écrit « NON LU (403) »,
    jamais « vide » ; aucune proposition (réveil) n'est tirée d'une file non lue, aucun repère n'avance, la carte n'est
    jamais « inactif » ; l'annuaire garde le dernier état fiable ; l'accès rendu, le résultat tardif entre une seule fois."""
    org = tmp_path / "organisation"; org.mkdir(); (org / "FILE-TRAVAIL.md").write_text(REG)
    sig = {"t": m(0), "pr": 4, "membre": "Chat", "id": "A-2", "sorte": "signal"}
    tous = {"PR 1": "lu", "PR 2": "lu", "PR 4": "lu"}
    r = coord.rendre(tmp_path, maintenant=m(1), evenements=[sig], guichets=tous)
    fiable = json.loads((org / "annuaire.json").read_text())
    assert fiable["guichets"] == tous and r["resultat"]["fiable_a_utc"] == "2026-12-18T05:01Z"
    etat_avant = (org / "coord-etat.json").read_text()
    # 1 guichet refusé, 2 lisibles, 30 min plus tard (au-delà du seuil de relance) : le signal de PR 4 n'est plus lu
    non_lu = {"PR 1": "lu", "PR 2": "lu", "PR 4": "NON LU (403)"}
    r = coord.rendre(tmp_path, maintenant=m(30), evenements=[], guichets=non_lu)
    js = json.loads((org / "annuaire.json").read_text()); md = (org / "ANNUAIRE.md").read_text()
    assert js["guichets"] == non_lu and "NON LU (403)" in md and "vide" not in md.lower()
    assert not [p for p in js["propositions"] if p["sorte"] == "relance"]                 # aucun réveil
    assert "INACTIF" not in json.dumps(js["membres"]) and "INACTIF" not in md            # jamais « inactif »
    assert js["membres"] == fiable["membres"] and js["fiable_a_utc"] == "2026-12-18T05:01Z"   # dernier état fiable
    assert (org / "coord-etat.json").read_text() == etat_avant                           # aucun repère avancé
    # accès rendu + résultat tardif (LIVRÉ posté pendant la coupure) : intégré, et une seule fois
    livre = {"t": m(20), "pr": 4, "membre": "Chat", "id": "A-2", "sorte": "livre"}
    r = coord.rendre(tmp_path, maintenant=m(31), evenements=[sig, livre], guichets=tous)
    chat = {x["id"]: x for x in r["resultat"]["membres"]}["Chat"]
    assert chat["derniere_livraison"]["id"] == "A-2" and chat["etat"] != "INACTIF_ANORMAL"
    assert not [p for p in r["resultat"]["propositions"] if p["sorte"] == "relance"]
    assert not coord.rendre(tmp_path, maintenant=m(32), evenements=[sig, livre], guichets=tous)["ecrit"]


def test_guichet_refuse_au_passage_note_non_lu(tmp_path, monkeypatch):
    """Par l'entrée publique : PR 4 refusée au jeton → « NON LU (403) » pour elle seule ; panne totale de lecture → tous
    NON LU, et l'annuaire n'est jamais recalculé comme si les files étaient vides."""
    import urllib.error
    org = tmp_path / "organisation"; org.mkdir(); (org / "FILE-TRAVAIL.md").write_text(REG)
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    g = coord.Github("o/r", "x")
    def get(chemin):
        if chemin.startswith("issues/4/"): raise urllib.error.HTTPError(chemin, 403, "interdit", {}, None)
        return []
    g.get = get
    r = coord.un_passage(tmp_path, g, pousser=False)
    assert r["resultat"]["guichets"] == {"PR 1": "lu", "PR 2": "lu", "PR 4": "NON LU (403)"}
    class Panne:
        def lignes(self): raise OSError("réseau")
    r = coord.un_passage(tmp_path, Panne(), pousser=False)
    assert set(r["resultat"]["guichets"].values()) == {"NON LU (OSError)"}


def test_preuve_de_travail_pris_en_cours_livre():
    """PREUVE-TRAVAIL-1812@1 (Chef, 18/12 ; Squa : « chaque travail laisse des preuves visibles ») : chaque mission annoncée
    sur un guichet a un état PRIS (qui, quand) / EN COURS (lien vérifiable : lancement, commit, Drive, ligne de JOURNAL) /
    LIVRÉ (lien ouvrable vers le résultat). PRIS sans preuve depuis 20 min → UNE alerte « SANS PREUVE » par ID@version ;
    « LIVRÉ » sans lien reste EN COURS ; deux cartes ouvertes sans preuve récente chez un acteur → « DISPERSION »."""
    iso = lambda n: m(n).strftime("%Y-%m-%dT%H:%M:%SZ")
    ev = coord.evenements([
        (4, iso(0), "ATELIER | X-1@1 | PRIS"),
        (4, iso(0), "ATELIER | X-2@1 | PRIS"),
        (4, iso(5), "ATELIER | X-2@1 | EN COURS | commit f475121"),
        (4, iso(10), "CHAT | Y-1@1 | LIVRÉ | voir plus haut"),
        (4, iso(12), "CHAT | Y-2@1 | LIVRÉ | https://github.com/o/r/pull/4#issuecomment-1"),
        (4, iso(12), "CHAT | Y-3@2 | EN COURS | lancement 50316099188")])
    etat = {}
    r = _calc(REG, ev, m(15), etat)
    mi = {x["id"]: x for x in r["missions"]}
    assert (mi["X-1@1"]["etat"], mi["X-1@1"]["membre"], mi["X-1@1"]["pris_utc"]) == ("PRIS", "Claude Atelier", "2026-12-18T05:00Z")
    assert mi["X-2@1"]["etat"] == "EN COURS" and mi["X-2@1"]["preuve"] == "f475121"
    assert mi["Y-1@1"]["etat"] == "EN COURS" and "sans lien" in mi["Y-1@1"]["motif"]          # LIVRÉ sans lien
    assert mi["Y-2@1"]["etat"] == "LIVRÉ" and mi["Y-2@1"]["preuve"].startswith("https://github.com/")
    assert mi["Y-3@2"]["etat"] == "EN COURS" and mi["Y-3@2"]["preuve"] == "50316099188"
    assert not [p for p in r["propositions"] if p["sorte"] in ("sans-preuve", "dispersion")]   # avant 20 min : rien
    r = _calc(REG, ev, m(21), etat)
    sp = [p for p in r["propositions"] if p["sorte"] == "sans-preuve"]
    assert [(p["carte"], p["membre"], p["nouvelle"]) for p in sp] == [("X-1@1", "Claude Atelier", True)]
    r = _calc(REG, ev, m(31), etat)                                 # même ID@version : jamais une 2e alerte
    sp = {p["carte"]: p["nouvelle"] for p in r["propositions"] if p["sorte"] == "sans-preuve"}
    assert sp == {"X-1@1": False, "Y-1@1": True}
    disp = [p for p in r["propositions"] if p["sorte"] == "dispersion"]   # X-1 et X-2 sans preuve depuis 20 min
    assert [(p["membre"], p["cartes"]) for p in disp] == [("Claude Atelier", ["X-1@1", "X-2@1"])]
    assert "Preuves de travail" in coord.markdown(r) and "SANS PREUVE" in coord.markdown(r)


def test_continuite_par_fil_et_etat_non_certifie(tmp_path):
    """NUIT-AIDE-1812-CONTINUITE-CLAUDE@1 (Chat, PR 1 #7846560250) : chaque fil d'un même métier (Chat sur PR 1 et sur PR 4,
    Gemini Travail et Gemini Agent) a deux colonnes distinctes : dernière lecture réussie (heure + ID) et destinataire réel
    de la dernière livraison (fil + ID du commentaire). Et (annuaire de 14:55, 3 NON LU et 2 INACTIF_ANORMAL hérités de
    l'ancien calcul) : un annuaire non certifié fiable n'est jamais gardé comme « dernier état fiable »."""
    iso = lambda n: m(n).strftime("%Y-%m-%dT%H:%M:%SZ")
    ev = coord.evenements([
        (4, iso(0), "CHAT | A-2 | PRIS", 101), (4, iso(5), "CHAT | A-2 | LIVRÉ | #7001", 102),
        (1, iso(7), "CHAT | A-1 | EN COURS | lancement 50316099188", 103),
        (1, iso(2), "RELAIS-GEMINI | X-1 | TRAVAIL | fait", 104), (1, iso(3), "RELAIS-GEMINI | X-2 | AGENT | vu", 105)])
    r = _calc(REG, ev, m(10))
    f = {x["fil"]: x for x in r["fils"]}
    assert set(f) == {"Chat · PR 4", "Chat · PR 1", "Gemini TRAVAIL · PR 1", "Gemini AGENT · PR 1"}
    assert f["Chat · PR 4"]["derniere_lecture"] == {"utc": "2026-12-18T05:10Z", "id": "A-2", "commentaire": 102}
    assert f["Chat · PR 4"]["destinataire_livraison"] == {"fil": "PR 4", "commentaire": 102, "id": "A-2"}
    assert f["Chat · PR 1"]["destinataire_livraison"] is None and f["Chat · PR 1"]["derniere_lecture"]["id"] == "A-1"
    md = coord.markdown(r)
    assert "Dernière lecture réussie" in md and "Destinataire réel de la dernière livraison" in md
    # annuaire de l'ancien calcul (sans certificat) puis guichets refusés : on ne le garde pas comme état fiable
    org = tmp_path / "organisation"; org.mkdir(); (org / "FILE-TRAVAIL.md").write_text(REG)
    vieux = {"schema": coord.SCHEMA, "calcule_a_utc": "2026-12-18T05:58Z", "propositions": [{"cle": "relance|A-2|x", "sorte": "relance"}],
             "membres": [{"id": "Chat", "etat": "INACTIF_ANORMAL"}], "metronome": {"gel": True, "motif": "", "masters_jury": 0},
             "cap_p0": [], "cap_motif": ""}
    (org / "annuaire.json").write_text(json.dumps(vieux))
    r = coord.rendre(tmp_path, maintenant=m(60), evenements=[], guichets={"PR 1": "NON LU (403)", "PR 2": "NON LU (403)", "PR 4": "NON LU (403)"})
    js = json.loads((org / "annuaire.json").read_text())
    assert js["membres"] == [] and js["propositions"] == [] and js["fiable_a_utc"] is None
    assert "INACTIF" not in (org / "ANNUAIRE.md").read_text()


def test_fils_cible_a_la_demande_jamais_inactif(tmp_path):
    """FILS-CIBLE-1812@1 (Chat, PR 4 #7855246159) : le registre des fils (rôle, réveil, livraison, permanent ou à la
    demande) est lu par le coordinateur ; un fil « à la demande » n'est jamais signalé inactif ni relancé."""
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text(REG + "| DA-1 | Chat DA · direction artistique | PRÊT | avis |\n")
    fils = {"permanents": [{"ia": "Chat", "fil": "Chat RELAIS", "membre": "Chat", "role": "relais",
                            "reveil": "PR 4", "livraison": "PR 1"},
                           {"ia": "Dot", "fil": "Dot", "membre": "Dot", "role": "coordination",
                            "reveil": "PR 2", "livraison": "PR 2"}],
            "a_la_demande": [{"ia": "Chat", "fil": "Chat DA", "membre": "Chat DA", "role": "direction artistique",
                              "reveil": "message de Squa", "livraison": "PR 1"}]}
    (org / "fils-cible.json").write_text(json.dumps(fils))
    ev = [{"t": m(0), "membre": "Chat DA", "id": "DA-1", "sorte": "signal"},
          {"t": m(10), "membre": "Dot", "id": "C-1", "sorte": "progres"}]
    js = coord.rendre(tmp_path, maintenant=m(120), evenements=ev)["resultat"]
    da = {x["id"]: x for x in js["membres"]}["Chat DA"]
    assert da["etat"] == "À LA DEMANDE"
    assert not [p for p in js["propositions"] if p.get("membre") == "Chat DA"]
    eq = {f["fil"]: f for f in js["equipe"]}
    assert eq["Chat DA"]["mode"] == "à la demande" and eq["Chat DA"]["etat"] == "À LA DEMANDE"
    assert eq["Dot"]["etat"] == "ACTIF" and eq["Dot"]["dernier_evenement_utc"] == "2026-12-18T05:10Z"
    assert eq["Chat RELAIS"]["etat"] == "SANS NOUVELLES" and eq["Chat RELAIS"]["reveil"] == "PR 4"
    md = (org / "ANNUAIRE.md").read_text()
    assert "## Équipe cible" in md and "| Chat DA | Chat | direction artistique | à la demande |" in md


def test_une_edition_reveille_la_veille_sans_attendre_300_s():
    """ROUTEUR-UNIQUE-1912@1 (contre-test de Chat #7861846709 : compteur constant, passage à 0 puis 300 s) : une édition
    de commentaire d'un guichet change la signature ; celle d'une autre PR ou une erreur de lecture ne casse rien."""
    g = coord.Github("o/r", "x")
    edite = {"id": 7, "updated_at": "2026-12-19T05:00:00Z", "issue_url": "https://api.github.com/repos/o/r/issues/4"}
    def get(chemin):
        if chemin.startswith("issues/comments"): return [dict(edite)]
        if chemin.startswith("issues/"): return {"comments": 10, "updated_at": "2026-12-19T04:00:00Z"}
        return [{"sha": "abc", "commit": {"committer": {"date": "2026-12-18T05:00:00Z"}}}]
    g.get = get
    s1, _ = g.signature()
    edite["updated_at"] = "2026-12-19T05:00:15Z"
    s2, t2 = g.signature()
    assert s1 != s2 and s1["pr4"] == s2["pr4"] == 10 and t2 == coord._t("2026-12-19T05:00:15Z").timestamp()
    edite["issue_url"] = "https://api.github.com/repos/o/r/issues/99"
    assert "edition" not in g.signature()[0]                       # autre PR : ignorée
