import json
import subprocess
import wave

from PIL import Image

from outils.pilote_hull import assembler


def test_pilote_hull(tmp_path):
    medias = tmp_path / "medias"
    sortie = tmp_path / "sortie"
    (medias / "voix").mkdir(parents=True)
    (medias / "clips").mkdir()
    voix = [{"id": "v01", "texte": "Premier essai"}, {"id": "v02", "texte": "Encore 42 %"}]
    (medias / "bilan.json").write_text(json.dumps({"voix": voix}))
    for ligne in voix:
        with wave.open(str(medias / "voix" / (ligne["id"] + ".wav")), "wb") as fichier:
            fichier.setparams((1, 2, 24000, 0, "NONE", ""))
            fichier.writeframes(bytes(48000))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=s=640x360:r=30:d=2", medias / "clips" / "a.mp4"], check=True)
    assembler(medias, sortie)
    assert [f.name for f in (medias / "clips").iterdir()] == ["a.mp4"]
    bilan = json.loads((sortie / "bilan.json").read_text())
    assert bilan["clips"] == ["a.mp4"]
    assert bilan["cartons"] == ["v02"]
    assert bilan["plans"][1]["chiffre"] == "42 %"
    assert abs(bilan["duree_video"] - 2) < 0.05
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
                                     "-of", "json", sortie / "video.mp4"])
    video, audio = json.loads(probe)["streams"]
    assert (video["width"], video["height"]) == (1080, 1920)
    assert audio["codec_type"] == "audio" and abs(float(audio["duration"]) - 2) < 0.05
    with Image.open(sortie / "planche.jpg") as planche:
        assert planche.size == (864, 1152)
        for i in range(12):
            r, g, b = planche.getpixel((216*(i % 4)+20, 384*(i // 4)+20))
            assert max(r, g, b) > 100 if i < 6 else b > r
        # Les deux mots du premier plan apparaissent dans la bande des sous-titres.
        for x in (0, 648):
            bande = planche.crop((x+40, 270, x+176, 306)).convert("L")
            assert bande.getextrema()[1] > 220
