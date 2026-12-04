"""Texte DERRIÈRE le sujet sur l'accroche (plan qualité, lot 2 ; recette de brainzcode/text-behind, MIT) :
fond → texte → sujet détouré remis par-dessus. Le sujet est séparé du décor par la profondeur (Depth Anything V2 Small,
Apache-2.0, déjà utilisé pour les images), image par image, seulement dans la bande du titre et pendant l'accroche.

Le moteur rend d'abord le fond SANS texte (fond.mp4), puis l'habillage HTML pose les textes : on reprend ici les
pixels du sujet dans fond.mp4 et on les recolle sur la vidéo finale, ce qui fait passer le titre derrière lui."""
import subprocess
from pathlib import Path
import numpy as np

from .rendu import W, H, FPS

BANDE = (110, 640)
CACHE_MAX = 0.33          # au-delà, le mot devient illisible (créateur : le texte doit rester lisible)          # bande verticale du grand titre (style viral : top 190 px, 1-3 lignes)


def _profondeur(rgb):
    """Carte de proximité 0..1 (1 = tout près) d'une image RGB, à sa taille."""
    import cv2
    from . import images, modeles
    if not images._sess:
        import onnxruntime as ort
        images._sess.append(ort.InferenceSession(modeles.chemin("depth.onnx"), providers=["CPUExecutionProvider"]))
    ses = images._sess[0]
    h, w = rgb.shape[:2]; k = 392 / min(w, h)
    tw, th = int(round(w * k / 14)) * 14, int(round(h * k / 14)) * 14
    x = cv2.resize(rgb, (tw, th)).astype(np.float32) / 255
    x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    d = ses.run(None, {ses.get_inputs()[0].name: x})[0][0]
    d = (d - d.min()) / (d.max() - d.min() + 1e-6)
    return cv2.resize(d.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)


def masque(rgb, y0=BANDE[0], y1=BANDE[1]):
    """Masque 0..1 du sujet (premier plan) dans la bande du titre, bords adoucis."""
    import cv2
    d = _profondeur(rgb)
    # le sujet : ce qui se détache nettement du décor (seuil d'Otsu sur la profondeur, jamais sous 0,45)
    otsu, _ = cv2.threshold((d * 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m = (d > max(0.45, otsu / 255)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)      # on garde les grosses taches (pas les poussières)
    garde = np.zeros_like(m)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] > 0.01 * m.size: garde[lab == i] = 1
    m = cv2.morphologyEx(garde, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 3)
    return m[y0:y1]


def _lire(mp4, debut, duree, h=H):
    p = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{debut:.3f}", "-i", str(mp4), "-t", f"{duree:.3f}",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{h}", "-r", str(FPS), "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(-1, h, W, 3)


def appliquer(final, fond, plans, duree_max=3.0):
    """Recolle le sujet par-dessus le grand titre de l'accroche. Renvoie la fenêtre traitée (a, b) ou None."""
    p = next((q for q in plans[:2] if q.get("texte") and q.get("_debut", 9) < 1.0), None)
    if p is None or not Path(fond).exists(): return None
    a, b = p["_debut"], min(p["_fin"], p["_debut"] + duree_max)
    if b - a < 0.8: return None
    images_fond = _lire(fond, a, b - a)
    if not len(images_fond): return None
    y0, y1 = BANDE
    ms, prec = [], None
    for k, im in enumerate(images_fond):
        if k % 3 == 0 or prec is None: prec_brut = masque(im)              # une carte toutes les 3 images, lissée
        prec = prec_brut if prec is None else 0.6 * prec_brut + 0.4 * prec
        ms.append(prec)
    part = float(np.mean([m.mean() for m in ms]))
    if not 0.06 < part < 0.6:                    # pas de sujet net dans la bande (ou tout est « proche ») : on ne touche à rien
        print(f"  texte derrière le sujet : non ({100 * part:.0f} % de sujet dans la bande du titre)", flush=True); return None
    # lisibilité : le texte = ce qui diffère entre la vidéo finale et le fond ; le sujet doit en cacher un peu, pas trop
    images_fin = _lire(final, a, b - a)
    caches = []
    for k in range(0, min(len(images_fin), len(ms)), 6):
        txt = np.abs(images_fin[k][y0:y1].astype(np.int16) - images_fond[k][y0:y1]).max(2) > 60
        if txt.sum() > 2000: caches.append(float((ms[k] > 0.5)[txt].mean()))
    cache = float(np.median(caches)) if caches else 0.0
    if not 0.04 < cache < CACHE_MAX:
        print(f"  texte derrière le sujet : non (le sujet cacherait {100 * cache:.0f} % du titre)", flush=True); return None
    # calque RGBA de la bande : le sujet (pixels du fond) avec son masque comme transparence
    calque = Path(final).with_name("sujet.mov")
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                            "-s", f"{W}x{y1 - y0}", "-r", str(FPS), "-i", "-", "-c:v", "qtrle", str(calque)], stdin=subprocess.PIPE)
    for im, m in zip(images_fond, ms):
        enc.stdin.write(np.dstack([im[y0:y1], (np.clip(m, 0, 1) * 255).astype(np.uint8)]).tobytes())
    enc.stdin.close(); enc.wait()
    sortie = Path(final).with_name(Path(final).stem + "-derriere.mp4")
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(final), "-i", str(calque), "-filter_complex",
                        f"[1:v]setpts=PTS+{a:.3f}/TB[s];[0:v][s]overlay=x=0:y={y0}:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[v]",
                        "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True)
    calque.unlink(missing_ok=True)
    if r.returncode != 0 or not sortie.exists():
        print("  texte derrière le sujet non posé :", r.stderr[-300:], flush=True); return None
    sortie.replace(final)
    print(f"  texte derrière le sujet : {a:.1f}-{b:.1f} s ({100 * part:.0f} % de sujet dans la bande)", flush=True)
    return a, b
