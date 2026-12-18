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


def test_masque_identifiant_et_anciens_noms_des_comptes(tmp_path):
    """17/12 : le journal de Publier montrait « créneaux de story2fou » (identifiant interne non masqué)."""
    (tmp_path / "comptes").mkdir()
    (tmp_path / "comptes" / "chaineinterne.yaml").write_text(
        "nom: NOUVEAU NOM   # 14/12 : ancien nom « Vieux Nom » ; l'identifiant interne reste chaineinterne\n")
    e = masque.elements(tmp_path)
    for attendu in ("NOUVEAU NOM", "chaineinterne", "Chaineinterne", "Vieux Nom"):
        assert attendu in e


def test_redacteur_ne_transmet_que_des_references_opaques(tmp_path):
    """17/12 : masquer les identifiants de compte ferait sauter la sortie `comptes` du rédacteur (GitHub supprime une sortie
    qui contient une valeur masquée) => la liste passe en références HMAC, résolues dans le job qui écrit."""
    import pytest
    from squabot import matrice_fabrication as mf
    (tmp_path / "comptes").mkdir()
    for n in ("chaineun", "chainedeux"):
        (tmp_path / "comptes" / f"{n}.yaml").write_text("nom: X\n")
    refs = mf.publier_comptes(["chainedeux", "chaineun"], "cle")
    assert all("chaine" not in r for r in refs) and len(set(refs)) == 2
    assert [mf.resoudre_compte(tmp_path / "comptes", r, "cle") for r in refs] == ["chainedeux", "chaineun"]
    with pytest.raises(ValueError):
        mf.resoudre_compte(tmp_path / "comptes", refs[0], "autre-cle")
    # une référence de compte ne résout jamais une vidéo (domaines séparés)
    assert mf.handle("chaineun", "cle") not in refs
    flux = (__import__("pathlib").Path(__file__).parents[1] / ".github/workflows/redacteur.yml").read_text()
    assert "publier_comptes" in flux and "resoudre_compte" in flux
    assert 'COMPTE: "${{ matrix.compte }}"' not in flux and "(${{ matrix.compte }})" not in flux   # jamais l'identifiant en clair


def test_tendances_restent_privees():
    """17/12 : la liste des sujets repérés partait en artefact public et dans le résumé public du passage."""
    from pathlib import Path
    flux = (Path(__file__).parents[1] / ".github/workflows/tendances.yml").read_text()
    assert "upload-artifact" not in flux and "archive-chiffree" not in flux and "cat sortie.txt" not in flux
