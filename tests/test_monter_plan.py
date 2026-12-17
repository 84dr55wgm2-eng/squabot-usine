"""17/12 : exécuteur de plan de montage (étage 0) — les IA dictent un plan exact, la machine l'exécute à l'image près."""
import json, subprocess
from pathlib import Path
import pytest

OUTIL = Path(__file__).resolve().parents[1] / "outils" / "monter_plan.py"


def _ff(*a):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True)


def _sonde(f, *champs):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", ":".join(champs), "-of", "json", str(f)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


@pytest.fixture
def rush(tmp_path):
    # 16:9, moitié gauche rouge, moitié droite bleue, son 440 Hz
    f = tmp_path / "rush.mp4"
    _ff("-f", "lavfi", "-i", "color=red:s=960x1080:d=12:r=25", "-f", "lavfi", "-i", "color=blue:s=960x1080:d=12:r=25",
        "-f", "lavfi", "-i", "sine=f=440:d=12", "-filter_complex", "[0][1]hstack[v]", "-map", "[v]", "-map", "2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(f))
    v = tmp_path / "vo.wav"
    _ff("-f", "lavfi", "-i", "sine=f=220:d=2", str(v))
    return f, v


def test_plan_execute_a_l_image_pres(tmp_path, rush):
    f, v = rush
    plan = {
        "da": {"fond": "#0B0B10", "police": "Sora ExtraBold", "st": {"couleur": "#FFFFFF", "y": 0.74, "taille": 90},
               "accents": {"menthe": "#3FE0C0", "violet": "#9146FF"}},
        "plans": [
            {"source": str(f), "de": 1.0, "a": 4.0, "mise": "plein", "crop": [0.0, 0.0, 0.5, 1.0], "son": "voix",
             "voix": [{"fichier": str(v), "de": 0.2}],
             "titres": [{"texte": "RÉCAP 2026", "accent": "menthe", "de": 0.2, "a": 2.0, "y": 0.18}]},
            {"source": str(f), "de": 5.0, "a": 8.0, "mise": "split", "part_haut": 0.62,
             "haut": [0.5, 0.0, 1.0, 1.0], "bas": [0.0, 0.0, 0.5, 1.0], "son": "original"},
        ],
        "sous_titres": [{"de": 3.2, "a": 4.8, "texte": "bien jinx le truc", "accent": {"bien jinx": "violet"}}],
        "fin_seche": 0.4,
    }
    p = tmp_path / "plan.json"; p.write_text(json.dumps(plan))
    out = tmp_path / "pilote.mp4"
    subprocess.run(["python3", str(OUTIL), str(p), str(out)], check=True, timeout=300)
    s = _sonde(out, "stream=codec_type,width,height,r_frame_rate", "format=duration")
    vid = next(x for x in s["streams"] if x["codec_type"] == "video")
    assert (vid["width"], vid["height"], vid["r_frame_rate"]) == (1080, 1920, "30/1")
    assert any(x["codec_type"] == "audio" for x in s["streams"])
    assert abs(float(s["format"]["duration"]) - 6.4) < 0.15          # 3 s + 3 s + coupe sèche 0,4 s
    # écran partagé : en haut la moitié bleue, en bas la moitié rouge (image à 5 s)
    img = tmp_path / "i.rgb"
    _ff("-ss", "5", "-i", str(out), "-frames:v", "1", "-vf", "scale=1:2:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", str(img))
    b = img.read_bytes(); haut, bas = b[:3], b[3:6]
    assert haut[2] > 150 and haut[0] < 90 and bas[0] > 150 and bas[2] < 90
    # volume final normalisé vers -14 LUFS
    r = subprocess.run(["ffmpeg", "-nostdin", "-i", str(out), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    lufs = float(r.stderr.rsplit("I:", 1)[1].split("LUFS")[0])
    assert -16.5 < lufs < -11.5


def test_plan_refuse_un_crop_hors_cadre(tmp_path, rush):
    f, _ = rush
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"plans": [{"source": str(f), "de": 0, "a": 2, "mise": "plein", "crop": [0.6, 0, 0.4, 1]}]}))
    r = subprocess.run(["python3", str(OUTIL), str(p), str(tmp_path / "x.mp4")], capture_output=True, text=True)
    assert r.returncode != 0 and "crop" in r.stderr
