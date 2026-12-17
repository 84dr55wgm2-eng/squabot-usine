"""17/12 : la branche publique « etat » montrait en clair 30 vidéos non publiées, 149 miniatures, les planches et les photos
de profil des chaînes (nommées par leur identifiant). Désormais chaque média est chiffré (même clé que l'état) sous un nom
opaque, et la table nom ↔ média voyage DANS l'état chiffré."""
import base64, json
from pathlib import Path
from PIL import Image
from squabot import config, public


def _dechiffre_octets(brut, mot):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(public.cle(mot)).decrypt(brut[:12], brut[12:], None)


def test_medias_chiffres_noms_opaques_table_dans_l_etat(tmp_path, monkeypatch):
    r = tmp_path / "prive"; (r / "data" / "videos" / "2099-01-01-sujet-secret").mkdir(parents=True)
    (r / "data" / "avatars").mkdir(parents=True)
    Image.new("RGB", (64, 64), "red").save(r / "data" / "videos" / "2099-01-01-sujet-secret" / "miniature.jpg")
    Image.new("RGB", (64, 64), "blue").save(r / "data" / "avatars" / "chaineinterne.jpg")
    (r / "cerveau.yaml").write_text("appli: {code: code-essai}\n")
    (r / "data" / "etat.json").write_text(json.dumps({"a_venir": [{"id": "2099-01-01-sujet-secret", "image": "m/2099-01-01-sujet-secret.jpg"}],
                                                      "chaines": [{"id": "chaineinterne"}]}))
    monkeypatch.setattr(config, "RACINE", r)
    sortie = tmp_path / "pub"; sortie.mkdir()
    assert public.publier(sortie / "etat.chiffre")
    # même rangement qu'avant (sous-dossier « medias », remonté par l'atelier Publier à côté de l'état)
    fichiers = [p.relative_to(sortie).as_posix().removeprefix("medias/") for p in sortie.rglob("*") if p.is_file()]
    # rien de lisible : seulement l'état et des .bin aux noms opaques
    assert all(f == "etat.chiffre" or (f.startswith("x/") and f.endswith(".bin")) for f in fichiers), fichiers
    assert not any("secret" in f or "chaineinterne" in f for f in fichiers)
    etat = json.loads(_dechiffre_octets(base64.b64decode((sortie / "etat.chiffre").read_text()), "code-essai"))
    table = etat["medias"]
    assert set(table) == {"m/2099-01-01-sujet-secret.jpg", "a/chaineinterne.jpg"}
    img = _dechiffre_octets((sortie / "medias" / table["a/chaineinterne.jpg"]).read_bytes(), "code-essai")
    assert img[:2] == b"\xff\xd8"   # un vrai JPEG une fois déchiffré
    # nom stable d'un passage à l'autre (réutilisation des aperçus), différent avec un autre code
    assert public.nom_opaque("a/chaineinterne.jpg", "code-essai") == table["a/chaineinterne.jpg"]
    assert public.nom_opaque("a/chaineinterne.jpg", "autre") != table["a/chaineinterne.jpg"]


def test_sans_code_rien_n_est_publie(tmp_path, monkeypatch):
    r = tmp_path / "prive"; (r / "data").mkdir(parents=True)
    (r / "cerveau.yaml").write_text("appli: {}\n"); (r / "data" / "etat.json").write_text("{}")
    monkeypatch.setattr(config, "RACINE", r)
    assert not public.publier(tmp_path / "etat.chiffre")
    assert not (tmp_path / "x").exists()


def test_publier_branche_sur_la_commande():
    src = (Path(__file__).parents[1] / "squabot/__main__.py").read_text()
    assert "publier(sortie)" in src and "medias(Path(sortie)" not in src
