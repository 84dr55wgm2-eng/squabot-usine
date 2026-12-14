"""Recadrage d'accroche expérimental : une piste vidéo, une chronologie."""
import math
import subprocess
from pathlib import Path
from statistics import median


def choix(duree, fps, lecture):
    """Piste mesurée dans le cadre réellement affiché, sans deviner à travers une occultation."""
    from . import suivi

    a, b = math.ceil(1.8 * fps), math.ceil((3.6 if duree > 4 else duree) * fps)
    if duree <= 2.2 or b - a < .4 * fps or not lecture:
        return None
    if any(a / fps - .18 <= t <= b / fps + .18 for t in lecture.get("coupes", ())):
        return None
    piste = suivi.sujet(lecture)
    if not piste:
        return None
    pts = [p for p in piste["points"] if a / fps - .11 <= p[0] <= b / fps + .11 and p[5] >= .35]
    if not pts or pts[0][0] > a / fps + .06 or pts[-1][0] < b / fps - .12:
        return None
    if any(y[0] - x[0] > .151 for x, y in zip(pts, pts[1:])):
        return None
    # Deux sujets de poids comparable ne doivent pas devenir un faux gros plan sur un seul.
    aire = median(p[3] * p[4] for p in pts)
    for autre in lecture["pistes"]:
        if autre is piste or autre["classe"] not in suivi.ANIMES or suivi.figurant(autre):
            continue
        voisins = [p for p in autre["points"] if a / fps <= p[0] <= b / fps and p[5] >= .35]
        if len(voisins) >= .6 * len(pts) and median(p[3]*p[4] for p in voisins) >= .55 * aire:
            return None
    x0 = min(x - w / 2 for _, x, y, w, h, s in pts) - .025
    x1 = max(x + w / 2 for _, x, y, w, h, s in pts) + .025
    y0 = min(y - h / 2 for _, x, y, w, h, s in pts) - .025
    y1 = max(y + h / 2 for _, x, y, w, h, s in pts) + .025
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        return None
    q = math.floor(min(1.35, 1 / (x1-x0), 1 / (y1-y0)) * 100) / 100
    if q < 1.25:
        return None
    return a, b, q, (x0 + x1) / 2, (y0 + y1) / 2


def rendre(base, duree, fps, w, h, zoom_base):
    from . import rythme_preuve as rp, suivi

    # Ne pas empiler le punch-in sur un plan déjà serré (budget total ×1,40).
    if zoom_base > 1.4 / 1.25:
        return base
    try:
        lecture = suivi.suivre(base, 0, min(duree + .12, 3.73) if duree > 4 else duree + .12,
                                par_seconde=10, adaptatif=False)
        opt = choix(duree, fps, lecture)
        if not opt:
            return base
        a, b, q, x, y = opt
        q = min(q, math.floor(140 / zoom_base) / 100)
        if q < 1.25:
            return base
        p = Path(base)
        signature = rp.cache_id(["accroche-v1", rp.empreinte(p), a, b, q, x, y])
        out = p.with_name("accroche_" + signature + ".mp4")
        if out.exists():
            return out
        part = out.with_suffix(".part.mp4")
        z = f"if(between(on,{a},{b-1}),{q:.2f},1)"
        filt = (f"zoompan=z='{z}':x='clip(iw*{x:.6f}-iw/zoom/2,0,iw-iw/zoom)'"
                f":y='clip(ih*{y:.6f}-ih/zoom/2,0,ih-ih/zoom)':d=1:s={w}x{h}:fps={fps},setsar=1")
        try:
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(base),
                            "-vf", filt, "-an", "-c:v", "libx264", "-crf", "10", "-preset", "fast",
                            "-pix_fmt", "yuv420p", str(part)], check=True, timeout=180)
            t0, _, _ = rp.video(base)
            t1, dim, sar = rp.video(part)
            if dim != (w, h) or sar != "1:1" or abs(t0-t1) >= .5/fps:
                return base
            part.replace(out)
        finally:
            part.unlink(missing_ok=True)
        print(f"  accroche : ×{q:.2f} à {a/fps:.2f} s, retour à {b/fps:.2f} s", flush=True)
        return str(out)
    except (ValueError, OSError, subprocess.SubprocessError, rp.MontageInvalide) as e:
        print(f"  accroche : cadrage initial conservé ({type(e).__name__})", flush=True)
        return base
