"""Contrôle de la dernière passe des Shorts."""

import json
import subprocess

from squabot import fabrique


def test_envoi_nettete(tmp_path, monkeypatch):
    video = tmp_path / "video.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
        "testsrc2=size=1080x1920:rate=30:duration=0.1",
        "-f", "lavfi", "-i", "sine=duration=0.1",
        "-c:v", "libx264", "-c:a", "aac", str(video),
    ], check=True)

    commande = []
    executer = subprocess.run

    def observer(args, **kwargs):
        commande.extend(args)
        return executer(args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(fabrique.subprocess, "run", observer)
        fabrique.agrandir(video)

    assert commande[commande.index("-vf") + 1] == "scale=-2:2560:flags=lanczos,unsharp=3:3:0.25:3:3:0"
    assert commande[commande.index("-crf") + 1] == "14"
    assert commande[commande.index("-preset") + 1] == "medium"
    assert "-maxrate" not in commande and "-tune" not in commande
    assert commande[commande.index("-c:a") + 1] == "copy"

    flux = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(video),
    ]))["streams"]
    image, son = flux
    assert (image["width"], image["height"]) == (1440, 2560)
    assert (image["codec_name"], image["profile"], image["pix_fmt"]) == ("h264", "High", "yuv420p")
    assert image["nb_frames"] == "3"
    assert son["codec_name"] == "aac"
