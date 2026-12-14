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
