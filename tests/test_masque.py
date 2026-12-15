import json
from squabot import masque


def _pose(tmp, nom, v):
    d = tmp / "data" / "videos" / nom; d.mkdir(parents=True); (d / "video.json").write_text(json.dumps(v))


def test_masque_ce_qui_est_en_cours_seulement(tmp_path, monkeypatch):
    (tmp_path / "comptes").mkdir()
    (tmp_path / "comptes" / "a.yaml").write_text("nom: CHAINE TEST   # commentaire\n")
    _pose(tmp_path, "2099-01-01-secret-sujet", {"statut": "a_fabriquer", "titre": "Titre privé du jour"})
    _pose(tmp_path, "2000-01-01-vieux", {"statut": "rejete", "titre": "Ancien titre jeté"})
    _pose(tmp_path, "2099-01-02-programmee", {"statut": "envoyee", "date_prevue": "2099-01-02", "youtube_id": "abcDEF12345"})
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "masque.json").write_text(json.dumps(["1defkxIdDocPrive"]))
    e = masque.elements(tmp_path)
    for attendu in ("CHAINE TEST", "Titre privé du jour", "2099-01-01-secret-sujet", "secret-sujet",
                    "abcDEF12345", "1defkxIdDocPrive"):
        assert attendu in e
    assert "Ancien titre jeté" not in e
    # hors atelier GitHub : rien n'est émis ; dans un atelier : une commande par élément, une seule fois
    lignes = []
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False); monkeypatch.delenv("SQUABOT_MASQUE_FAIT", raising=False)
    assert masque.emettre(tmp_path, lignes.append) == 0
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert masque.emettre(tmp_path, lignes.append) == len(e)
    assert all(l.startswith("::add-mask::") for l in lignes)
    assert masque.emettre(tmp_path, lignes.append) == 0


def test_config_declenche_le_masquage():
    import inspect
    from squabot import config
    assert "masque" in inspect.getsource(config)


def test_filet_efface_seulement_le_journal_qui_fuit(tmp_path):
    import io, zipfile
    from squabot import filet
    (tmp_path / "comptes").mkdir(); (tmp_path / "comptes" / "a.yaml").write_text("nom: CHAINE SECRETE\n")
    def zip_de(t):
        b = io.BytesIO(); z = zipfile.ZipFile(b, "w"); z.writestr("1_job.txt", t); z.close(); return b.getvalue()
    journaux = {1: zip_de("rien de privé ici *** masqué"), 2: zip_de("fuite : CHAINE SECRETE en clair")}
    effaces = []
    def appel(url, jeton, methode="GET"):
        if "/runs?" in url:
            return json.dumps({"workflow_runs": [{"id": 1, "name": "Veille"}, {"id": 2, "name": "Rédacteur"},
                                                  {"id": 3, "name": "Filet des journaux publics"}]}).encode()
        rid = int(url.split("/runs/")[1].split("/")[0])
        if methode == "DELETE":
            effaces.append(rid); return b""
        return journaux[rid]
    b = filet.ronde("o/r", "x", tmp_path, appel=appel)
    assert effaces == [2]
    assert b == {"lances": 3, "lus": 2, "fuites": 1, "effaces": 1, "erreurs": 0}
