"""Rendus comparatifs de labo (LOT-TG-1612) : seules les couches et le son dictés diffèrent entre les versions."""
import importlib.util, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "outils"))
spec = importlib.util.spec_from_file_location("lr", Path(__file__).resolve().parent.parent / "outils" / "lot_rendus.py")
lr = importlib.util.module_from_spec(spec); spec.loader.exec_module(lr)


def _fabrique(d):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:size=1080x1920:rate=25", "-f", "lavfi",
                    "-i", "sine=f=220:d=3", "-filter:a", "volume=-20dB", "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(d / "T.mp4")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=200x200", "-frames:v", "1", str(d / "r.png")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=1000:d=0.2", str(d / "s.wav")], check=True)


def _volume(mp4, de, a):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(de), "-t", str(a - de), "-i", str(mp4), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(r.split("mean_volume:")[1].split()[0])


def test_quatre_versions_du_meme_temoin(tmp_path):
    _fabrique(tmp_path)
    plan = {"temoin": "T.mp4", "couches": [{"type": "asset", "fichier": "r.png", "de": 1.0, "a": 2.0, "x": 0.5, "y": 0.5, "largeur": 0.2}],
            "son": {"fichier": "s.wav", "attaque_s": 2.0, "gain_db": 0}}
    b = lr.rendre(plan, tmp_path, tmp_path / "sortie")
    v = b["versions"]
    assert list(v) == ["A0", "A1", "A2", "A3"]
    assert {x["images"] for x in v.values()} == {75} == {b["temoin"]["images"]}          # mêmes images que le témoin (3 s à 25 i/s)
    assert len({x["sha256"] for x in v.values()}) == 4                                  # quatre fichiers réellement différents
    assert [(x["repere"], x["son_ajoute"]) for x in v.values()] == [(False, False), (True, False), (False, True), (True, True)]
    s = tmp_path / "sortie"
    assert abs(_volume(s / "A2.mp4", 0.2, 1.8) - _volume(s / "A0.mp4", 0.2, 1.8)) < 0.5   # hors du son ajouté : même niveau, rien n'est normalisé
    assert _volume(s / "A2.mp4", 2.0, 2.2) > _volume(s / "A0.mp4", 2.0, 2.2) + 6          # le son ajouté est bien à sa seconde
    assert abs(_volume(s / "A1.mp4", 2.0, 2.2) - _volume(s / "A0.mp4", 2.0, 2.2)) < 0.5   # le repère seul ne change pas le son
    assert not (s / "_pose.mp4").exists()


def test_ne_rien_ajouter_et_temoin_verifie(tmp_path):
    _fabrique(tmp_path)
    b = lr.rendre({"temoin": "T.mp4"}, tmp_path, tmp_path / "rien")                       # contrôle négatif : aucune couche, aucun son
    assert list(b["versions"]) == ["A0"]
    try:
        lr.rendre({"temoin": "T.mp4", "sha256": "0" * 64}, tmp_path, tmp_path / "faux")
        assert False, "un témoin différent du manifeste doit être refusé"
    except SystemExit as e:
        assert "manifeste" in str(e)


def test_temoins_verifies_contre_le_manifeste(tmp_path):
    """Un original dont l'empreinte ne correspond pas arrête tout ; un extrait différent garde son empreinte réelle, sans substitution."""
    spec2 = importlib.util.spec_from_file_location("lt", Path(__file__).resolve().parent.parent / "outils" / "lot_temoins.py")
    lt = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(lt)
    _fabrique(tmp_path)
    src = tmp_path / "T.mp4"
    un = {"original": "inutile", "sha256_original": lr.sha(src), "fichier_extrait": "X-temoin.mp4", "duree_commande_s": "2.000",
          "images": 50, "sha256_extrait_mesure": "0" * 64}
    b = lt.preparer({"id": "ESSAI@1", "A": un, "B": dict(un, duree_commande_s="1.000", images=25)}, tmp_path / "s", {"A": src, "B": src})
    a = b["temoins"]["A"]
    assert a["images"] == 50 == a["images_attendues"] and b["temoins"]["B"]["images"] == 25
    assert a["identique_au_manifeste"] is False and len(a["sha256_extrait"]) == 64          # empreinte réelle gardée, écart signalé
    assert a["version_nue"]["images"] == 50 and not a["version_nue"]["son_ajoute"]
    try:
        lt.preparer({"A": dict(un, sha256_original="1" * 64), "B": un}, tmp_path / "s2", {"A": src, "B": src})
        assert False, "un original différent du manifeste doit arrêter le labo"
    except SystemExit as e:
        assert "original A" in str(e)
