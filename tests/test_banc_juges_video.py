import sys
from pathlib import Path
import subprocess

import pytest

OUTILS = Path(__file__).resolve().parents[1] / "outils"
sys.path.insert(0, str(OUTILS))
import banc_juges_video as b
from banc_juges import evaluer


@pytest.fixture
def corpus(tmp_path):
    racine = tmp_path / "medias"
    racine.mkdir()
    inv, clips = [], []
    for i in range(1, 21):
        media = racine / f"titre-prive-{i}.mp4"
        media.write_bytes(f"fichier-{i}".encode())
        inv.append({"n": i, "fichier": media.name, "sha256": b.empreinte(media)})
        clips.append({"n": i, "verdict": "publier" if i % 2 else "jeter", "grav": "oui"})
    return {"graine": b.GRAINE, "pilote_ids": list(range(1, 21)), "clips": clips}, inv, racine


def test_banc_complet_masque(corpus, tmp_path):
    sortie = tmp_path / "sortie"
    b.preparer(*corpus, sortie)
    assert len(list((sortie / "clips").iterdir())) == 20
    assert all(x.name.startswith("clip-") for x in (sortie / "clips").iterdir())
    assert "titre-prive" not in (sortie / "index-prive.json").read_text()
    ref = b.lire(sortie / "reference-privee.json")
    exp = b.export("qwen4", {r["id"]: False for r in ref["clips"]})
    assert len(evaluer(ref, [exp])["juges"]["qwen4"]["faux_laissez_passer_critiques"]) == 10


def test_banc_empreinte(corpus, tmp_path):
    corpus[1][0]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="Empreinte"):
        b.preparer(*corpus, tmp_path / "sortie")
    assert not (tmp_path / "sortie").exists()


def test_banc_traversee(corpus, tmp_path):
    hors = tmp_path / "hors.mp4"
    hors.write_bytes(b"hors")
    corpus[1][0].update(fichier="../hors.mp4", sha256=b.empreinte(hors))
    with pytest.raises(ValueError, match="non admissible"):
        b.preparer(*corpus, tmp_path / "sortie")


def test_banc_duplication(corpus, tmp_path):
    corpus[1][1].update({k: v for k, v in corpus[1][0].items() if k != "n"})
    with pytest.raises(ValueError, match="même fichier"):
        b.preparer(*corpus, tmp_path / "sortie")


@pytest.mark.parametrize("valeur", ['{"rejete": 0}', '{"rejete": null}', '{"rejete": true,"rejete":false}',
                                   '{"rejete": false} texte', 'je ne sais pas'])
def test_verdict_strict(valeur):
    with pytest.raises(ValueError):
        b.verdict(valeur)


def test_verdict_ok_et_lot_partiel():
    assert b.verdict('{"rejete": true}') is True
    with pytest.raises(ValueError, match="incomplet"):
        b.export("qwen4", {"clip-01": True})


def test_non_teste_sans_trace(tmp_path):
    def indisponible():
        raise RuntimeError("un détail confidentiel quelconque")
    assert b.point(tmp_path, "qwen4", indisponible) == {"etat": "non testé", "raison": "RuntimeError"}
    assert not list(tmp_path.iterdir())


def test_echantillons_couvrent_la_fin(tmp_path):
    p = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=128x96:r=24",
                    "-t", "12", "-c:v", "mpeg4", str(p)], check=True, timeout=15)
    ims = b.images(p)
    assert len(ims) == 12 and ims[0][0] < 1 and ims[-1][0] > 11

def test_release_refuse_changement_de_depot_et_digest_absent():
    from banc_juges_releases import adresse, choisir, REPO
    url = f"https://github.com/{REPO}/releases/download/banc-test/clip.mp4"
    assert adresse(url) == ("banc-test", "clip.mp4")
    with pytest.raises(ValueError, match="hors dépôt"):
        adresse(url.replace("github.com", "github.com.example.org"))
    with pytest.raises(ValueError, match="non admissible"):
        adresse(url.replace("clip.mp4", "%2Fclip.mp4"))
    a = {"name": "clip.mp4", "browser_download_url": url, "size": 200, "id": 1000, "state": "uploaded"}
    with pytest.raises(ValueError, match="empreinte"):
        choisir({"assets": [a]}, "clip.mp4", url)
    a["digest"] = "sha256:" + "a" * 64
    assert choisir({"assets": [a]}, "clip.mp4", url) == a
