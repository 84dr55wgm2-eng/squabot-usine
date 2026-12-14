import subprocess

from squabot import restauration_gpu as r


def test_passages_sans_doublon_et_bornes():
    v = {"plans": [{"visuels": [{"x": "u1", "debut": 12.8}]}, {"visuels": [{"recherche": "photo"}]},
                   {"visuels": [{"x": "u1", "debut": 12.8}, {"x": "u1", "debut": 0}]}, {"visuels": [{"x": "u2"}]}, {"visuels": [{"x": "u3", "debut": 4}]}]}
    assert r.passages(v) == [("u1", 12.8), ("u1", 0.0), ("u2", 0.0)]


def test_planche_meme_cadre_pour_chaque_colonne(tmp_path):
    src, big = tmp_path / "s.mp4", tmp_path / "b.mp4"
    for f, taille in ((src, "360x640"), (big, "1440x2560")):
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={taille}:r=10:d=1", "-pix_fmt", "yuv420p", str(f)], check=True)
    p = r.planche(src, [("compact", big), ("rrdb", big)], tmp_path / "p.jpg")
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip()
    assert out == "2160,900"


def test_plafond_a_part_du_gros_oeil(tmp_path, monkeypatch):
    import json
    from squabot import config
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setenv("MODAL_TOKEN_ID", "x"); monkeypatch.setenv("MODAL_TOKEN_SECRET", "y")
    import datetime as dt
    jour = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    f = tmp_path / "data" / "analyse" / "gpu.json"
    f.write_text(json.dumps([{"quand": jour, "secondes": 3700, "modele": "Qwen4-35B-A3B"}]))
    assert r.disponible()                                   # le gros œil a pris ses 45 min : l'essai d'image reste permis
    f.write_text(json.dumps([{"quand": jour, "secondes": r.PLAFOND_JOUR_S + 100, "modele": "restauration"}]))
    assert not r.disponible()                               # son propre plafond du jour
    f.write_text(json.dumps([{"quand": jour[:8] + "01 00:00", "secondes": 21 * 3600, "modele": "Qwen4-35B-A3B"}]))
    assert not r.disponible()                               # 20 h dans le mois, tout compris


def test_detail_reel_voit_un_faux_agrandissement(tmp_path):
    net, faux = tmp_path / "n.mp4", tmp_path / "f.mp4"
    base = ["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "nullsrc=s=1080x1920:r=5:d=1,geq=random(1)*255:128:128"]
    subprocess.run(base + ["-crf", "4", "-pix_fmt", "yuv444p", str(net)], check=True)
    subprocess.run(base + ["-vf", "scale=360:640,scale=1080:1920:flags=bicubic", "-crf", "4", "-pix_fmt", "yuv444p", str(faux)], check=True)
    assert r.detail(faux)[0] == 360 and r.detail(net)[0] >= 900


def test_fabrique_note_l_agrandissement_du_plan(tmp_path, monkeypatch):
    """Un clip paysage 1920×1080 zoomé ×1,5 : la zone gardée fait 405 px de large, agrandie ×3,56 jusqu'à 1440."""
    from squabot import fabrique
    monkeypatch.setenv("SQUABOT_SUIVI", "0")
    f = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=3", "-pix_fmt", "yuv420p", str(f)], check=True)
    fabrique.AGRANDI.clear()
    fabrique.vertical(f, tmp_path, {"debut": 0.5, "zoom": 1.5, "centre": [0.5, 0.5], "rythme": False}, 1.2)
    assert list(fabrique.AGRANDI.values()) == [3.56]
