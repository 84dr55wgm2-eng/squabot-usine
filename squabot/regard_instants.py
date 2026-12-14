"""M1-22 : choisir où regarder, sans confondre mouvement et événement prouvé."""
from bisect import bisect_left
import math
import subprocess

import cv2
import numpy as np

from . import interet


def proche(ts, t):
    i = min(bisect_left(ts, t), len(ts) - 1)
    return i - 1 if i and abs(ts[i - 1] - t) <= abs(ts[i] - t) else i


def signal_visuel(a, b):
    """Flot clairsemé et affine robuste du fond. Les coupes ne sont pas des pics."""
    pts = cv2.goodFeaturesToTrack(a, maxCorners=96, qualityLevel=.015, minDistance=5)
    if pts is None or len(pts) < 8:
        return 0., False
    suite, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, pts, None, winSize=(19, 19), maxLevel=2)
    if suite is None or ok is None:
        return 0., False
    visibles = ok.ravel().astype(bool)
    p = pts.reshape(-1, 2)[visibles]
    q = suite.reshape(-1, 2)[visibles]
    photo = float(cv2.absdiff(a, b).mean())
    if len(p) < 8:
        return 0., photo >= 24
    m, compatibles = cv2.estimateAffinePartial2D(p, q, method=cv2.RANSAC,
                                                 ransacReprojThreshold=2.0, maxIters=120)
    if m is None or compatibles is None or float(compatibles.mean()) < .38:
        return 0., photo >= 24
    residu = np.linalg.norm(q - cv2.transform(p[None], m)[0], axis=1)
    # L'attention est locale : le mouvement du fond ne doit pas remplir tout le budget.
    retour, bons, _ = cv2.calcOpticalFlowPyrLK(b, a, q.reshape(-1, 1, 2), None,
                                               winSize=(19, 19), maxLevel=2)
    if retour is None or bons is None:
        return 0., False
    stables = bons.ravel().astype(bool) & (np.linalg.norm(retour.reshape(-1, 2)-p, axis=1) < 1.8)
    if stables.sum() < 8:
        return 0., photo >= 24
    return float(np.percentile(np.minimum(residu[stables], 24.), 88)), False


def choisir(ts, notes, coupes=(), pistes=(), sons=()):
    """A : 1 Hz ; B : grille + résidu ; C : B + indications trajectoire/son.
    Les pistes fournies sont de simples (temps, intensité) déjà mesurés, jamais extrapolés.
    Toutes les sélections ont exactement le budget de A et renvoient des temps observés.
    """
    ts = list(ts)
    notes = np.asarray(notes, dtype=float)
    if (not ts or len(ts) != len(notes) or not np.isfinite(notes).all()
            or not np.isfinite(ts).all() or any(b <= a for a, b in zip(ts, ts[1:]))):
        raise ValueError("Grille ou mesure invalide")
    debut, fin = ts[0], ts[-1]
    A = sorted({proche(ts, debut + i) for i in range(math.floor(fin-debut + 1e-9)+1)})
    B = interet._norm(notes)
    C = B.copy()
    for indices, coefficient in ((pistes, .5), (sons, .28)):
        for t, v in indices:
            if debut <= t <= fin and np.isfinite(v):
                k = proche(ts, t)
                # L'audio seul est incapable d'inventer un pic visuel dominant.
                C[k] += coefficient * min(1., max(0., v)) * B[k]
    coupes = [float(c) for c in coupes if debut <= c <= fin]
    def reallouer(s):
        if len(A) < 2 or not np.any(s > .05):
            return A.copy()
        # 1 ancre sur 2, y compris le départ : garder du contexte et des contre-exemples.
        ix = A[::2].copy()
        for k in sorted(range(len(ts)), key=lambda k: (-s[k], k)):
            if len(ix) >= len(A): break
            if s[k] <= .05: break
            if any(abs(ts[k] - ts[j]) < .45 for j in ix): continue
            if any(abs(ts[k] - c) < .18 for c in coupes): continue
            ix.append(k)
        for k in A:
            if len(ix) >= len(A): break
            if k not in ix: ix.append(k)
        return sorted(ix)
    return {nom: [float(ts[k]) for k in ix] for nom, ix in
            (("A", A), ("B", reallouer(B)), ("C", reallouer(C)))}


def survol(mp4, pistes=(), coupes=(), hz=8):
    """Un décodage CPU à résolution réduite; retourne la grille réellement décodée.
    Benchmark CFR à horodatage 0. Pour VFR on rééchantillonne : pas de PTS source attesté.
    """
    if not 2 <= hz <= 12:
        raise ValueError("Fréquence hors limite")
    from pathlib import Path
    if not Path(mp4).is_file():
        raise ValueError("Un fichier local est requis")
    base = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-filter_threads", "1", "-i", str(mp4)]
    p = subprocess.run(base + ["-t", "60", "-map", "0:v:0", "-an", "-vf",
                                f"fps={hz},scale=192:108:force_original_aspect_ratio=decrease,"
                                "pad=192:108:(ow-iw)/2:(oh-ih)/2,format=gray",
                                "-threads", "1", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=45, check=True)
    if not p.stdout or len(p.stdout) % (192*108):
        raise ValueError("Grille décodée vide ou incomplète")
    gr = np.frombuffer(p.stdout,np.uint8).reshape(-1,108,192)
    ts = np.arange(len(gr)).astype(float)/hz
    notes = [0.]
    coupes = list(coupes)
    for k, (a,b) in enumerate(zip(gr,gr[1:]),1):
        score, coupe = signal_visuel(a,b)
        notes.append(score)
        if coupe: coupes.append(float(ts[k]))
    audio = subprocess.run(base + ["-t", "60", "-map", "0:a:0?", "-vn", "-ac", "1", "-ar", "16000",
                                    "-f", "f32le", "-"], capture_output=True, timeout=30)
    pcm = np.frombuffer(audio.stdout, np.float32) if audio.returncode == 0 else np.zeros(0, dtype=np.float32)
    sons = interet.transitoires_fins(pcm)
    return {"instants": choisir(ts, notes, coupes, pistes, sons), "coupes_candidates": sorted(set(coupes)),
            "transitoires": len(sons), "audio_lu": bool(pcm.size), "pistes_entrees": len(pistes),
            "grille_hz": hz, "grille_images": len(gr), "pts_source_atteste": False}


def indices_pistes(suivi):
    """Convertit les observations ByteTrack déjà disponibles, sans relancer le détecteur."""
    if not suivi:
        return []
    coupes = sorted(suivi.get("coupes", ()))
    out = {}
    for piste in suivi.get("pistes", ()):
        if piste.get("classe") not in {"personne", "ballon", "skate", "raquette", "vélo", "surf"}:
            continue
        pts = piste.get("points", ())
        for a, b in zip(pts, pts[1:]):
            if len(a) != 6 or len(b) != 6 or not np.isfinite([*a,*b]).all():
                continue
            t, u = a[0], b[0]
            if not .025 <= u-t <= .35 or min(a[5], b[5]) < .35 or any(t < c <= u for c in coupes):
                continue
            px = math.hypot(b[1]-a[1], b[2]-a[2]) / (u-t)
            out[u] = max(out.get(u, 0.), min(1., px / .65))
    return sorted(out.items())
