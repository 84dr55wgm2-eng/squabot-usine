"""Images générées localement, pas de rushes, de modèles ou d'appels réseau."""
import json
from pathlib import Path
import shutil
import subprocess
from time import monotonic

import cv2
import numpy as np
import pytest

from squabot import rythme_preuve as rp, rythme_source as rs

FPS = 30
W, H = 512, 288
SCENES = {"but": (30, 61), "arret": (47, 74), "temps_mort": None, "pan": None, "flash": None, "coupe": None}


def _ancrer(tmp_path, f, ancien_sha=False):
    sha = "0"*64 if ancien_sha else rp.empreinte(f)
    a = {"id": "objet-visuel-1", "origine": "relecture-image", "hors_habillage": True,
         "zone": [.28, .28, .82, .68]}
    (tmp_path / "rythme-ancrages.json").write_text(json.dumps({"version": 1, "sources": {sha: [a]}}))


def _clip(p, cas):
    rng = np.random.default_rng(198)
    bg = np.full((H, W), 58, np.uint8)
    for _ in range(350):
        x, y = rng.integers((0, 0), (W, H))
        cv2.circle(bg, (int(x), int(y)), 3, int(rng.integers(18, 122)), -1)
    # Fond synthétique texturé; marquage et cage à droite de l'action.
    cv2.line(bg, (373, 91), (373, 191), 138, 2)
    cv2.rectangle(bg, (373, 95), (430, 173), 138, 1)
    debut, fin = SCENES.get(cas) or (30, 61)
    w = []
    for f in range(150):
        im = bg.copy()
        k = max(0, min(f - debut + 1, fin - debut))
        if cas == "but":
            cv2.circle(im, (192 + 6*k, 113+k), 12, 233, -1)
        elif cas == "arret":
            cv2.rectangle(im, (349-6*k, 124+int(k*.8)), (373-6*k, 146+int(k*.8)), 219, -1)
        elif cas == "cartouche":
            x = 116 + 4 * max(0, min(f - 56 + 1, 26))
            cv2.rectangle(im, (x,121), (x+48,149), 203, -1)
            cv2.putText(im, "LIVE", (x+3,141), cv2.FONT_HERSHEY_SIMPLEX, .55, 25, 1)
        elif cas == "pan":
            im = np.roll(im, k*3, axis=1)
        elif cas == "flash" and debut <= f < debut+4:
            im = cv2.add(im, np.full_like(im, 100))
        elif cas == "coupe" and f >= debut:
            im = np.roll(im, 70, axis=0)
        w.append(im.tobytes())
    x = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-threads", "2",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                        "-i", "-", "-an", "-c:v", "libx264", "-threads", "2", "-crf", "14",
                        "-pix_fmt", "yuv420p", str(p)], input=b"".join(w), capture_output=True, timeout=15)
    assert x.returncode == 0, x.stderr.decode()


@pytest.fixture
def fabriquer_clip(tmp_path):
    assert shutil.which("ffmpeg") and shutil.which("ffprobe")
    def faire(cas):
        f = tmp_path / (cas + ".mp4")
        _clip(f, cas)
        return f
    return faire


@pytest.mark.parametrize("cas", SCENES)
def test_m135_trois_clips_et_controles(cas, tmp_path, fabriquer_clip):
    f = fabriquer_clip(cas)
    start = monotonic()
    if SCENES[cas]:
        _ancrer(tmp_path, f)   # géométrie seulement ; aucune seconde utile fournie au détecteur
    r = rs.Registre(tmp_path)
    total, dim, sar = rp.video(f)
    ident = rp.empreinte(f)
    r.obtenir(f, total, dim, sar, {"sha256": ident, "interet": [2.1], "instants": [2.3]})
    assert monotonic() - start < 16
    prod = json.loads((tmp_path / "rythme-preuve.json").read_text())
    assert prod["observations"][ident]["indications"] == {"instants": 1, "interet": 1}
    ev = rp.evenements(rp.lire(tmp_path), ident, total)
    if SCENES[cas] is None:
        assert ev == []
    else:
        assert len(ev) == 1
        a, b = SCENES[cas]
        e = ev[0]
        assert e["type"] == "geste" and abs(e["debut"] * FPS - a) <= 3 and abs(e["fin"] * FPS - b) <= 3
        assert e["observations_contigues"] >= 5
        rp.controle_intervalle((a-4)/FPS, (b+4)/FPS, total, FPS, ev)
        with pytest.raises(rp.MontageInvalide, match="milieu"):
            rp.controle_intervalle((a+b)/(2*FPS), (b+4)/FPS, total, FPS, ev)
        with pytest.raises(rp.MontageInvalide, match="milieu"):
            rp.controle_intervalle((a-4)/FPS, (a+b)/(2*FPS), total, FPS, ev)
    assert rp.planifier(total, ev, 0, (0,0,1,1)) == []
    assert rp.filtre([], FPS, W, H) == ""


def test_m135_proof_humaine_conservee_et_mauvais_sha(tmp_path, fabriquer_clip):
    f = fabriquer_clip("temps_mort")
    ident = rp.empreinte(f)
    chemin = tmp_path / "rythme-preuve.json"
    humain = {"id": "lecture-1", "type": "detail", "debut": 2, "fin": 2.9, "tous_sujets": True,
              "enveloppe_source": [.4,.42,.6,.58], "preuve": True, "origine": "relecture-image"}
    chemin.write_text(json.dumps({"version": 1, "sources": {ident: [humain]}, "notes": "gardées"}))
    r = rs.Registre(tmp_path)
    ev = r.obtenir(f, *rp.video(f), {"sha256": "b"*64, "instants": [2]})
    doc = json.loads(chemin.read_text())
    assert ev[ident] == [humain] and doc["notes"] == "gardées"
    assert doc["observations"][ident]["indications"] == {}
    assert rp.planifier(5, ev[ident], 0, (0,0,1,1))[0]["id"] == humain["id"]


def test_m135_variant_vfr_et_gere_les_echecs_sans_signer(tmp_path, fabriquer_clip, monkeypatch):
    src = fabriquer_clip("but")
    dest = Path(tmp_path) / "vfr.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(src),
                    "-vf", "select='not(eq(mod(n,7),2))'", "-fps_mode", "passthrough",
                    "-c:v", "libx264", "-threads", "2", str(dest)], check=True, timeout=15)
    total = rp.video(dest)[0]
    ts, _ = rs.images(dest, total)
    assert any(ts[i+1]-t > .05 for i,t in enumerate(ts[:-1]))  # aucun rééchantillonnage
    r = rs.Registre(tmp_path)
    monkeypatch.setattr(rs, "images", lambda *x: (_ for _ in ()).throw(rs.NonEvaluable("pts_non_apparies")))
    assert r.obtenir(dest, *rp.video(dest))[rp.empreinte(dest)] == []
    assert r.observations[rp.empreinte(dest)]["motif"] == "pts_non_apparies"


def test_m135_alimentation_dans_vertical_avant_le_rendu(tmp_path, fabriquer_clip, monkeypatch):
    from squabot import fabrique, passages
    src = fabriquer_clip("but")
    monkeypatch.setattr(passages, "corriger", lambda f, t, *a, **k: (t, None))
    monkeypatch.setattr(passages, "zones_effacees", lambda *a, **k: [])
    monkeypatch.setattr(fabrique, "coupes", lambda *a: [])
    monkeypatch.setattr(fabrique, "debut_net", lambda f,t,d: t)
    monkeypatch.setattr(fabrique, "dans_le_clip", lambda f,t,d,v,r,*a: (t,r))
    vrais = subprocess.run
    def pas_de_rendu(cmd, **kw):
        assert cmd[0] != "ffmpeg" or "rawvideo" in cmd
        return vrais(cmd, **kw)
    monkeypatch.setattr(subprocess, "run", pas_de_rendu)
    _ancrer(tmp_path, src)
    prod = rs.Registre(tmp_path)
    fabrique.DEJA_VU.clear()
    with pytest.raises(fabrique.PassageInvalide, match="geste"):
        fabrique.vertical(src, tmp_path, {"debut": 1.25, "cale": True, "_registre_rythme": {},
                                         "_producteur_rythme": prod}, 2)
    assert rp.lire(tmp_path)[rp.empreinte(src)][0]["type"] == "geste"


def test_m135_long_seek_mesure_les_pts_absolus(tmp_path, fabriquer_clip):
    src = fabriquer_clip("but")
    dest = tmp_path / "long.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(src),
                    "-vf", "tpad=start_duration=23:start_mode=clone", "-c:v", "libx264", "-threads", "2",
                    str(dest)], check=True, timeout=20)
    total = rp.video(dest)[0]
    assert total > rs.MAX_SECONDES
    _ancrer(tmp_path, dest)
    prod = rs.Registre(tmp_path)
    ev = prod.obtenir(dest, *rp.video(dest), passage=(23.9, 26))[rp.empreinte(dest)]
    assert len(ev) == 1, prod.observations
    assert abs(ev[0]["debut"] - 24) <= 3/FPS
    assert abs(ev[0]["fin"] - (23 + SCENES["but"][1]/FPS)) <= 3/FPS


def test_m135_si_non_active_pas_de_producteur():
    import inspect
    from squabot import fabrique
    src = inspect.getsource(fabrique.preparer_images)
    assert 'if compte_regie.get("rythme_preuve") is True:' in src
    assert 'producteur_rythme = None' in src
    assert src.index("producteur_rythme = Registre(dossier)") > src.index('if compte_regie.get("rythme_preuve") is True:')


@pytest.mark.parametrize("cas", ["but", "arret", "temps_mort"])
def test_m135_trois_rendus_reels_sans_zoom_ni_coupe(tmp_path, fabriquer_clip, monkeypatch, cas):
    from squabot import fabrique, passages
    src = fabriquer_clip(cas)
    monkeypatch.setenv("SQUABOT_SUIVI", "0")
    monkeypatch.setattr(fabrique, "W", 144)
    monkeypatch.setattr(fabrique, "H", 256)
    monkeypatch.setattr(fabrique, "CADRE_AUTO", [False])
    monkeypatch.setattr(passages, "corriger", lambda f, t, *a, **k: (t, None))
    monkeypatch.setattr(passages, "zones_effacees", lambda *a, **k: [])
    monkeypatch.setattr(fabrique, "coupes", lambda *a: [])
    monkeypatch.setattr(fabrique, "debut_net", lambda f,t,d: t)
    monkeypatch.setattr(fabrique, "dans_le_clip", lambda f,t,d,v,r,*a: (t,r))
    fabrique.DEJA_VU.clear()
    fabrique.PLANS_REGIE.clear()
    if SCENES[cas]:
        _ancrer(tmp_path, src)
    prod = rs.Registre(tmp_path)
    f = fabrique.vertical(src, tmp_path, {"debut": .4, "cale": True, "rythme": True,
                                          "_registre_rythme": {}, "_producteur_rythme": prod}, 3.4)
    r = rp.verifier_montage([{"_id": 1, "_sous": [{"cle": "1.0", "debut": 0., "fin": 3.4}]}],
                           {"1.0": (f, "synthèse")}, fabrique.PLANS_REGIE, FPS)
    assert len(r) == 1 and r[0]["zooms"] == []
    assert r[0]["sous_source"] == pytest.approx([.4, 3.8])
    assert rp.video(f)[1] == (144, 256)

def test_m135_cartouche_reste_candidat_pixels(tmp_path, fabriquer_clip):
    f = fabriquer_clip("cartouche")
    _ancrer(tmp_path, f, ancien_sha=True)
    r = rs.Registre(tmp_path)
    ident = rp.empreinte(f)
    r.obtenir(f, *rp.video(f), indices={"sha256": ident, "suivi": [2], "instants": [2]})
    assert r.observations[ident]["etat"] == "candidat_non_certifie"
    assert len(r.observations[ident]["candidats"]) == 1
    assert rp.evenements(rp.lire(tmp_path), ident, rp.video(f)[0]) == []


def test_m135_un_geste_avant_et_apres_revocation_ancrage(tmp_path, fabriquer_clip):
    f = fabriquer_clip("but")
    ident = rp.empreinte(f)
    _ancrer(tmp_path, f)
    r = rs.Registre(tmp_path)
    r.obtenir(f, *rp.video(f))
    assert rp.lire(tmp_path)[ident][0]["ancrage_relecture"] == "objet-visuel-1"
    (tmp_path / "rythme-ancrages.json").unlink()
    relecture = rs.Registre(tmp_path)
    relecture.obtenir(f, *rp.video(f))
    assert rp.lire(tmp_path)[ident] == []
    assert relecture.observations[ident]["etat"] == "candidat_non_certifie"
