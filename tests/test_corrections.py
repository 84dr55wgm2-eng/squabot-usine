"""14/12 — corrections de montage exécutables : vraies corrections de Gemini (11-12/12), traduction simulée."""
import json

from squabot import corrections as c


def _video():
    return {"plans": [{"a": "Un chat", "type": "illustration", "visuels": [{"x": "u", "debut": 3.0, "son": 0.7}], "texte": "LE CHAT"},
                      {"a": "photo", "type": "photo", "visuels": [{"recherche": "chat"}]},
                      {"a": "fin", "type": "illustration", "visuels": [{"x": "u", "debut": 13.0}], "fleche": {"x": 0.5}}]}


def test_operations_valides_appliquees_aux_plans():
    v = _video()
    j = c.executer(v, [{"action": "zoom", "plan": 0, "zoom": "1,6", "centre": [0.5, 0.5], "source": "zoom 1,6 centré sur le chat"},
                       {"action": "zoom", "plan": 2, "zoom": 1.12, "centre": [0.5, 1.0]},
                       {"action": "decaler", "plan": 2, "secondes": -1.5}, {"action": "son_clip", "plan": 0, "niveau": 0},
                       {"action": "retirer", "plan": 2, "quoi": "fleche"}, {"action": "musique", "niveau": 0.7},
                       {"action": "effacer_textes"}])
    assert all(x["applique"] for x in j) and len(j) == 7
    w0, w2 = v["plans"][0]["visuels"][0], v["plans"][2]["visuels"][0]
    assert (w0["zoom"], w0["centre"], w0["son"]) == (1.6, [0.5, 0.5], 0.0)
    assert (w2["zoom"], w2["centre"], w2["debut"]) == (1.12, [0.5, 1.0], 11.5)
    assert "fleche" not in v["plans"][2] and v["mix"]["musique"] == 0.7 and v["effacement_renforce"] == 1


def test_rien_n_est_devine_hors_bornes():
    v = _video(); avant = json.dumps(v["plans"], sort_keys=True)
    j = c.executer(v, [{"action": "zoom", "plan": 0, "zoom": 4}, {"action": "zoom", "plan": 9, "zoom": 1.2},
                       {"action": "zoom", "plan": 0, "zoom": 1.2, "centre": [2, 0]}, {"action": "decaler", "plan": 0, "secondes": 30},
                       {"action": "supprimer_plan", "plan": 0}, {"action": "retirer", "plan": 0, "quoi": "visuels"},
                       {"action": "retirer", "plan": 0, "quoi": "tampon"}, {"action": "decaler", "plan": 1, "secondes": 1}, "zoom"])
    assert not any(x["applique"] for x in j) and len(j) == 9 and all(x["raison"] for x in j)
    assert json.dumps(v["plans"], sort_keys=True) == avant


def test_chaine_complete_avec_reponse_d_ia_bavarde():
    v = _video()
    rep = 'Je réfléchis {…}\n```json\n{"operations": [{"action": "zoom", "plan": 0, "zoom": 1.6, "centre": [0.5, 0.5]}], "sans_operation": ["remonter le sous-titre au-dessus de la carte"]}\n```'
    vus = []
    ok, refus, sans = c.corriger(v, ["[GEMINI] plans des secondes 3-5 : le chat occupe moins de 8 % de la hauteur. Action : zoom 1,6 centré sur le chat."],
                                 demander=lambda t: (vus.append(t), rep)[1])
    assert len(ok) == 1 and not refus and sans == ["remonter le sous-titre au-dessus de la carte"]
    assert "zoom 1,6 centré sur le chat" in vus[0] and "plan 0 — « Un chat »" in vus[0]
    assert v["corrections"][0]["applique"] and v["corrections_sans_operation"] == sans


def test_ia_muette_ne_casse_pas_le_remontage():
    v = _video()
    def panne(t): raise RuntimeError("toutes les IA ont échoué")
    assert c.corriger(v, ["zoom 1,2"], demander=panne) == ([], [], [])


def test_remontage_garde_la_fin_de_la_correction(tmp_path, monkeypatch):
    from squabot import passerelle, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(c, "typer", lambda v, textes, demander=None: ([{"action": "musique", "niveau": 0.7}], []))
    longue = "[GEMINI] " + "constat " * 80 + "Action : zoom 1,6 centré sur le chat."
    f = tmp_path / "video.json"; v = {**_video(), "id": "x", "compte": "c", "titre": "t"}
    passerelle._remonter(f, v, longue, [longue])
    lu = json.loads(f.read_text())
    assert lu["retouches_monteur"][0]["quoi"].endswith("zoom 1,6 centré sur le chat.")
    assert lu["statut"] == "a_fabriquer" and lu["mix"]["musique"] == 0.7 and lu["corrections"][0]["applique"]
