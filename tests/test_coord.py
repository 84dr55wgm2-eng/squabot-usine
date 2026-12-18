"""COORD-OMBRE-1812@1 (Chef, 18/12) : le coordinateur lit le registre canonique et les guichets, en LECTURE SEULE,
et écrit en ombre un ANNUAIRE (membre, rôle, canal, carte en cours, dernière livraison, état). Il ne touche jamais au registre."""
import json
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


def test_cartes_lues_et_normalisees():
    c = coord.cartes(REG)
    assert [(x["id"], x["membre"], x["etat"]) for x in c] == [
        ("A-1", "Chat", "FAIT"), ("A-2", "Chat", "PRÊT"), ("B-1", "Claude Atelier", "PRIS"), ("B-2", "Claude Atelier", "PRÊT"),
        ("C-1", "Dot", "BLOQUÉ"), ("D-1", "Gemini", "RÉSERVE"), ("E-1", "Machines CPU", "RÉSERVE")]
    assert c[1]["role"] == "rapide" and c[0]["role"] == "profond"


def test_annuaire_etats():
    a = {m["membre"]: m for m in coord.annuaire(coord.cartes(REG), canaux={"Chat": "A-FAIRE + PR 1"})}
    assert a["Claude Atelier"]["etat"] == "travail" and a["Claude Atelier"]["en_cours"] == ["B-1"]
    assert a["Chat"]["etat"] == "inactif" and a["Chat"]["pretes"] == ["A-2"] and a["Chat"]["derniere_livraison"] == "A-1"
    assert a["Chat"]["canal"] == "A-FAIRE + PR 1" and a["Dot"]["canal"] == "?"
    assert a["Dot"]["etat"] == "bloqué" and a["Gemini"]["etat"] == "repos"


def test_rendre_ecrit_l_ombre_sans_toucher_au_registre(tmp_path):
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text(REG)
    (org / "annuaire-canaux.json").write_text(json.dumps({"Dot": "commentaire PR 2"}))
    avant = (org / "FILE-TRAVAIL.md").read_bytes()
    coord.rendre(tmp_path, maintenant="2026-12-18T05:00Z")
    assert (org / "FILE-TRAVAIL.md").read_bytes() == avant
    md = (org / "ANNUAIRE.md").read_text(); js = json.loads((org / "annuaire.json").read_text())
    assert "| Dot | droits | commentaire PR 2 |" in md and "OMBRE" in md and js["genere"] == "2026-12-18T05:00Z"
    assert {m["membre"] for m in js["membres"]} == {"Chat", "Claude Atelier", "Dot", "Gemini", "Machines CPU"}


def test_pas_de_reecriture_sans_changement(tmp_path):
    org = tmp_path / "organisation"; org.mkdir(); (org / "FILE-TRAVAIL.md").write_text(REG)
    coord.rendre(tmp_path, maintenant="T1"); coord.rendre(tmp_path, maintenant="T2")
    assert json.loads((org / "annuaire.json").read_text())["genere"] == "T1"          # même contenu : fichier inchangé
    (org / "FILE-TRAVAIL.md").write_text(REG.replace("| A-2 | Chat · rapide | PRÊT |", "| A-2 | Chat · rapide | PRIS |"))
    coord.rendre(tmp_path, maintenant="T3")
    js = json.loads((org / "annuaire.json").read_text())
    assert js["genere"] == "T3" and {m["membre"]: m["etat"] for m in js["membres"]}["Chat"] == "travail"


def test_barre_dans_une_cellule_ne_casse_pas_le_tableau():
    from squabot import coord
    m = [{"membre": "G", "role": "r", "canal": "ligne « A | B »", "etat": "repos", "en_cours": [], "pretes": [],
          "derniere_livraison": None}]
    ligne = [x for x in coord.markdown(m, "t").splitlines() if x.startswith("| G")][0]
    assert ligne.replace("\\|", "").count("|") == 8
