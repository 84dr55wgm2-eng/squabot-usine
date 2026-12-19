"""GUICHET-ALGO-1912@1 / MEMOIRE-UNIQUE-1912@1 (proposition de Gemini validée par Chef) : la salle commune sans IA."""
from squabot import salle

L = [(4, "2026-12-19T04:00:00Z", "GEMINI | POUR: CLAUDE | GUICHET-ALGO-1912@1 | PROPOSÉ | G:abc\ntexte", 11),
     (1, "2026-12-19T04:05:00Z", "GEMINI | JURY | TEST-MCP-1912@1 | essai\n\n<!-- idem:TEST-MCP-1912@1:0123456789abcdef -->", 12),
     (1, "2026-12-19T04:06:00Z", "GEMINI | JURY | TEST-MCP-1912@1 | essai\n\n<!-- idem:TEST-MCP-1912@1:0123456789abcdef -->", 13),
     (2, "2026-12-19T04:07:00Z", "GEMINI | vu sur la PR 2", 14),
     (4, "2026-12-19T04:08:00Z", "CLAUDE | jeton ghp_" + "A" * 36, 15)]


def test_entete_nouveau_et_ancien_format():
    e = salle.entete(L[0][2])
    assert (e["auteur"], e["pour"], e["id"], e["statut"], e["cle"]) == ("GEMINI", "CLAUDE", "GUICHET-ALGO-1912@1", "PROPOSÉ", "G:abc")
    e = salle.entete(L[1][2])
    assert (e["auteur"], e["role"], e["id"], e["cle"]) == ("GEMINI", "JURY", "TEST-MCP-1912@1", "TEST-MCP-1912@1:0123456789abcdef")
    assert salle.reveiller({"pour": "TOUS"}) == ["CHAT", "CLAUDE", "DOT", "GEMINI"] and salle.reveiller({"pour": "dot"}) == ["DOT"]


def test_ligne_de_version_change_seulement_avec_le_corps():
    t1, v1 = salle.versionner("# ÉTAT\nA\n", "2026-12-19 04:00")
    assert t1.splitlines()[0].startswith("VERSION 1 · hash ") and v1["version"] == 1
    t2, v2 = salle.versionner(t1, "2026-12-19 05:00")
    assert t2 == t1 and v2["version"] == 1                       # corps inchangé : ni version ni heure ne bougent
    t3, v3 = salle.versionner(t1.replace("A\n", "B\n"), "2026-12-19 06:00")
    assert v3["version"] == 2 and v3["hash"] != v1["hash"] and "06:00" in t3.splitlines()[0]


def test_gemini_etat_doublons_secrets_rotation():
    md = salle.gemini_etat(L, "o/d")
    assert "GUICHET-ALGO-1912@1" in md and "TEST-MCP-1912@1" in md and "PR 2" not in md   # PR 1 et 4 seulement
    assert "texte" not in md and "essai" not in md                                       # aucun contenu recopié
    a = salle.alertes(L, {"PR 4": 151})
    assert a["doublons"] == [[12, 13]] and a["secrets"] == [15] and a["rotation"] == ["PR 4 : 151 commentaires (> 150)"]
    assert "ghp_" not in str(a)


def test_coordinateur_ecrit_salle_sans_rien_imprimer(tmp_path, capsys, monkeypatch):
    """Par l'entrée publique (coord.un_passage) : GEMINI-ETAT.md, salle.json et la ligne de version d'ETAT.md sont écrits
    dans le privé ; le journal n'imprime aucun contenu."""
    import json
    from squabot import coord
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text("# F\n| ID | Catégorie | État | Résultat |\n|---|---|---|---|\n")
    (tmp_path / "memoire" / "commun").mkdir(parents=True); (tmp_path / "memoire" / "commun" / "ETAT.md").write_text("# ÉTAT\nA\n")
    class G:
        def lignes(self): return L
        def get(self, chemin): return {"comments": 151 if chemin == "issues/4" else 3}
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    coord.un_passage(tmp_path, G(), pousser=False)
    assert "TEST-MCP-1912@1" in (org / "memoires" / "GEMINI-ETAT.md").read_text()
    s = json.loads((org / "salle.json").read_text())
    assert s["alertes"]["doublons"] == [[12, 13]] and s["alertes"]["secrets"] == [15] and s["version"]["version"] == 1
    assert (tmp_path / "memoire" / "commun" / "ETAT.md").read_text().startswith("VERSION 1 · hash ")
    sortie = capsys.readouterr().out
    for interdit in ("ghp_", "GUICHET-ALGO", "TEST-MCP", "texte"): assert interdit not in sortie, interdit
