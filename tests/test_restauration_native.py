import json
import subprocess
from pathlib import Path

import pytest

from squabot import fabrique as f, restauration_gpu as gpu


@pytest.fixture
def montage(tmp_path, monkeypatch):
    from squabot import passages, x
    monkeypatch.setattr(passages, "zones_effacees", lambda *a, **kw: [])
    monkeypatch.setattr(passages, "flou_bande", lambda *a, **kw: "")
    monkeypatch.setattr(passages, "bande_en_sortie", lambda *a, **kw: None)
    monkeypatch.setattr(f.config, "comptes", lambda: {})
    monkeypatch.setattr(f.config, "RACINE", tmp_path)
    monkeypatch.setattr(f, "bords_noirs", lambda *a: None)
    monkeypatch.setattr(gpu, "disponible", lambda: True)
    monkeypatch.setenv("SQUABOT_NATIF", "1")
    source = tmp_path / "source.mp4"
    run = subprocess.run
    run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=2", str(source)], check=True)
    monkeypatch.setattr(f.images, "stock_video", lambda *a: (source, ("1", "libre")))
    def telecharger(_, dossier):
        dossier.mkdir(exist_ok=True)
        return [source]

    monkeypatch.setattr(x, "telecharger", telecharger)
    appels = []

    def simuler(cmd, **kw):
        if cmd[1:3] != ["-m", "modal"]: return run(cmd, **kw)
        ent = Path(cmd[cmd.index("--entrees") + 1])
        res = Path(cmd[cmd.index("--sortie") + 1])
        clips = sorted(ent.glob("*.mp4"))
        appels.append((len(clips), (ent / "modeles.txt").read_text()))
        if panne[0]: raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        res.mkdir(exist_ok=True)
        run(["ffmpeg", "-loglevel", "error", "-i", str(clips[0]), "-vf", "scale=1440:-2",
             "-preset", "ultrafast", str(res / (clips[0].stem + "__compact.mp4"))], check=True)
        (res / "mesures.json").write_text(json.dumps({"essais": [{"images": 45}]}))
        return subprocess.CompletedProcess(cmd, 0)

    panne = [False]
    monkeypatch.setattr(subprocess, "run", simuler)

    def produire(zooms=(1.2, 1.05, 1)):
        v = {"_plans": [{"_id": i, "_debut": i, "_fin": i + .4, "visuels": [
            {"stock": "sport", "debut": 0, "centre": [.5, .5], "zoom": z, "rythme": False}]} for i, z in enumerate(zooms)]}
        if len(zooms) > 1:
            vis = v["_plans"][1]["visuels"][0]
            del vis["stock"]
            vis["x"] = "extrait"
        clips = f.preparer_images(v, {"style_visuel": {}}, tmp_path)[3]
        return v, [Path(c) for c, _ in clips.values()]

    return produire, appels, panne


def test_lot_unique_et_repli_individuel(montage):
    produire, appels, _ = montage
    v, clips = produire()
    assert appels == [(2, "compact")]
    assert sorted(f.AGRANDI.values()) == [2, 2.1, 2.4]
    assert len(clips) == 3 and all(c.stat().st_size for c in clips)
    assert "compact" in clips[0].name and all("compact" not in c.name for c in clips[1:])
    bilan = v["agrandissement"]["natif"]
    assert bilan["passages"] == 1 and bilan["replis"] == {"absent": 1}
    _, reprise = produire((1.2,))
    assert reprise == clips[:1] and len(appels) == 1


def test_sans_carte(montage, monkeypatch, tmp_path):
    produire, appels, _ = montage
    monkeypatch.setattr(gpu, "disponible", lambda: False)
    _, clips = produire((1.2,))
    f.DEJA_VU.clear()
    attendu = f.vertical(tmp_path / "source.mp4", tmp_path, {"debut": 0, "centre": [.5, .5],
                         "zoom": 1.2, "rythme": False, "remplir": True}, .4)
    assert not appels and clips[0].read_bytes() == Path(attendu).read_bytes()


def test_delai(montage):
    produire, appels, panne = montage
    panne[0] = True
    v, clips = produire((1.2,))
    assert len(appels) == 1 and clips[0].exists() and "compact" not in clips[0].name
    bilan = v["agrandissement"]["natif"]
    assert bilan["replis"] == {"délai": 1}
    assert json.loads(gpu.oeil_gpu._journal().read_text())[0]["secondes"] == bilan["secondes_carte"]


def test_seuil(montage):
    produire, appels, _ = montage
    _, clips = produire((1,))
    assert not appels and clips[0].exists()


@pytest.mark.parametrize("mesure,raison", [
    (((1440, 2560), 29, 1), "images"),
    (((1440, 2560), 30, 1.1), "durée"),
    (((1440, 2558), 30, 1), "dimensions"),
])
def test_validation(tmp_path, monkeypatch, mesure, raison):
    from squabot import restauration_native as n
    rendu = tmp_path / "grand.mp4"
    rendu.touch()
    monkeypatch.setattr(n, "mesurer", lambda f: mesure if f == rendu else ((720, 1280), 30, 1))
    assert n.verifier("source", rendu, True) == raison


def test_plafond(montage, monkeypatch):
    produire, appels, _ = montage
    monkeypatch.setattr(gpu, "consomme_jour", lambda: gpu.PLAFOND_JOUR_S)
    v, clips = produire((1.2,))
    assert not appels and clips[0].exists()
    assert v["agrandissement"]["natif"]["replis"] == {"plafond": 1}


def test_sans_interrupteur_la_carte_n_est_jamais_demandee(monkeypatch):
    """Mise en service pas à pas : carte disponible mais ni la vidéo, ni le compte, ni l'atelier ne l'ont demandée → lot fermé."""
    from squabot import restauration_gpu as gpu, restauration_native as n
    monkeypatch.setattr(gpu, "disponible", lambda: True)
    assert n.Lot(True).permis and not n.Lot(False).permis
