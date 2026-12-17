"""17/12 : un pilote Stream Actu sur un clip 𝕏 officiel (règle du créateur : ≤ 15 s, crédité) revenait vide,
l'outil de médias refusant toute adresse x.com. Le module 𝕏 sait pourtant la télécharger."""
import importlib.util, subprocess
from pathlib import Path

ICI = Path(__file__).resolve().parents[1]


def test_adresse_x_acceptee(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("pilote_medias", ICI / "outils" / "pilote_medias.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.SORTIE = tmp_path / "sortie"
    from squabot import x

    def faux(url, d):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:d=3", "-f", "lavfi",
                        "-i", "sine=d=3", "-shortest", str(Path(d) / "c.mp4")], check=True)
    monkeypatch.setattr(x, "telecharger", faux)
    bilan = []
    m.telecharger("https://x.com/Compte/status/123", bilan)
    assert bilan and bilan[0].get("fichier") == "clips/123.mp4", bilan
