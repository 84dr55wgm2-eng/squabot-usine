"""Laboratoire M1-10c : bandes réservées sur un plan portrait, sans activation."""
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

import cv2
import numpy as np

from . import atelier_effets, habillage_html, placement


def contraste(a, b):
    def luminance(c):
        rgb = [int(c[i:i+2], 16) / 255 for i in (1, 3, 5)]
        return sum(w * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055)**2.4)
                   for w, x in zip((.2126, .7152, .0722), rgb))
    x, y = sorted((luminance(a), luminance(b)))
    return (y + .05) / (x + .05)


def texte_sur(c, palette):
    return max((palette["clair"], palette["encre"], "#000000", "#ffffff"),
               key=lambda t: contraste(c, t))


def bande(video, duree, hauteur, sous_titres, *, visible_jusqua=None):
    """Retourne le haut d'une bande de 1080 px : jamais de carte au milieu.
    Sous-titres en coordonnées 1920, liste explicite (vide = aucun).
    Différence locale entre images, après compensation des petites translations fiables.
    """
    if sous_titres is None or not isinstance(sous_titres, (list, tuple)):
        return None
    if any(not isinstance(b, (list, tuple)) or len(b) != 2
           or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in b)
           or not 0 <= b[0] < b[1] <= 1920 for b in sous_titres):
        return None
    candidats = [80, 1700 - hauteur]
    candidats = [y for y in candidats if all(y + hauteur + 24 <= a or y - 24 >= b
                                             for a, b in sous_titres)]
    if not candidats:
        return None
    cap = cv2.VideoCapture(str(video))
    scores = dict.fromkeys(candidats, 0.)
    precedent = None
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not 24 <= fps <= 60:
            return None
        n = math.ceil(duree * fps - 1e-5)
        actif = n if visible_jusqua is None else min(n, math.ceil(visible_jusqua * fps))
        pas = max(1, round(fps / 6))
        for i in range(n):
            ok, fr = cap.read()
            if not ok or abs(fr.shape[1] / fr.shape[0] - 9 / 16) > .003:
                return None
            if i >= actif:
                continue
            gris = cv2.cvtColor(cv2.resize(fr, (108, 192)), cv2.COLOR_BGR2GRAY)
            mouv = np.zeros(gris.shape, bool)
            if precedent is not None:
                (dx, dy), force = cv2.phaseCorrelate(precedent.astype("float32"), gris.astype("float32"))
                ancien = precedent
                if force > .55 and math.hypot(dx, dy) <= 4:
                    ancien = cv2.warpAffine(precedent, np.float32([[1, 0, dx], [0, 1, dy]]),
                                            (108, 192), borderMode=cv2.BORDER_REPLICATE)
                mouv = cv2.absdiff(gris, ancien) > 17
            precedent = gris
            vis = []
            if i % pas == 0 or i == actif - 1:
                toile = cv2.resize(fr, (540, 960))
                vis = [(2*y - 28, 2*(y + h*1.15) + 28)
                       for _, y, _, h in placement.visages(toile, strict=True)]
                vis += [(1920*y1 - 20, 1920*y2 + 20)
                        for _, y1, _, y2 in placement.sujets(toile)]
            for y in list(scores):
                a, b = y // 10, math.ceil((y + hauteur) / 10)
                zone = mouv[a:b]
                # Densité locale : un petit geste ne se dilue pas dans la largeur.
                bouge = cv2.blur(zone.astype(np.float32), (18, 12)).max()
                if any(y < fin and y + hauteur > deb for deb, fin in vis) or bouge > .31:
                    del scores[y]
                else:
                    if i % pas == 0 or i == actif - 1:
                        scores[y] = max(scores[y], float(placement.saillance(gris)[a:b].mean()) + float(bouge))
            if not scores:
                return None
    except (RuntimeError, cv2.error):
        return None
    finally:
        cap.release()
    return min(scores, key=scores.get)


def rendre(g, params, duree, sortie, outils, *, video, compte, sous_titres, rapport):
    if not (video and Path(video).is_file() and compte and isinstance(duree, (int, float))
            and math.isfinite(duree) and g["cadre_strict"]["duree_min"] <= duree <= 8):
        return None
    if atelier_effets.manque_calque(g["nom"], params):
        return None
    cle = habillage_html.style_chaine(compte, "net")
    p = habillage_html.STYLES[cle].get("calque_2027")
    if not p:
        return None
    hauteur = g["cadre_strict"]["hauteur"]
    # L'alerte est entièrement partie à .78 ; vérifier tout de même le plan complet au FFmpeg.
    y = bande(video, duree, hauteur, sous_titres,
              visible_jusqua=.8 if g["nom"] == "alerte-geante" else None)
    if y is None:
        return None
    if rapport is not None:
        rapport.update(haut=y, bas=y + hauteur, charte=cle, accent=p["accent"], font=p["police_titre"])
    cible = Path(sortie).resolve()
    cible.parent.mkdir(parents=True, exist_ok=True)
    nm = outils / "node_modules"
    with tempfile.TemporaryDirectory(prefix="effet2027-", dir=cible.parent) as dossier:
        projet = Path(dossier)
        shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
        polices = habillage_html.ICI / "polices"
        shutil.copy(polices / p["police_titre"], projet / "police.otf")
        shutil.copy(polices / p["police_texte"], projet / "texte.otf")
        vals = {**params, "dy": y, "fond": p["encre"], "clair": p["clair"],
                "bandeau": p["bandeau"], "suraccent": texte_sur(p["accent"], p),
                "surfond": texte_sur(p["encre"], p), "surC": texte_sur(p["clair"], p), "surbandeau": texte_sur(p["bandeau"], p)}
        (projet / "index.html").write_text(atelier_effets.remplir(g["html"], vals, duree, p["accent"], g["reglages"]))
        mov, mp4 = projet / "calque.mov", projet / "compose.mp4"
        r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(mov),
                            "-f", "30", "--format", "mov", "--quiet"], capture_output=True, text=True,
                           cwd=outils, timeout=600)
        if r.returncode or not mov.exists():
            print("  M1-10c HyperFrames :", (r.stderr or r.stdout)[-400:], flush=True)
            return None
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(mov),
                            "-filter_complex_threads", "2",
                            "-filter_complex", "[0:v]scale=1080:1920,setsar=1,fps=30[v];[v][1:v]overlay",
                            "-map", "0:a?", "-c:a", "copy", "-t", str(duree), "-pix_fmt", "yuv420p",
                            "-c:v", "libx264", "-threads", "2", "-crf", "16", str(mp4)],
                           capture_output=True, text=True, timeout=600)
        if r.returncode:
            print("  M1-10c composition :", r.stderr[-400:], flush=True)
            return None
        mp4.replace(cible)
    return cible
