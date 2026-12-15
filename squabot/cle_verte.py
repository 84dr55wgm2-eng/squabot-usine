"""15/12 — Habillage v2 : les éléments graphiques de chaque chaîne (bouton s'abonner, cadres de carte, bandeaux, textures)
sont dessinés par Gemini SANS TEXTE sur un fond vert uni #00FF00. Ce module les détoure en PNG transparent : clé verte
douce (bords anti-crénelés), retrait du reflet vert sur les bords, recadrage sur l'objet."""
from pathlib import Path

import numpy as np
from PIL import Image


def detourer(src, dst, marge=6):
    im = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    domine = g - np.maximum(r, b)                          # combien le vert domine
    coins = np.concatenate([domine[:8, :8].ravel(), domine[:8, -8:].ravel(), domine[-8:, :8].ravel(), domine[-8:, -8:].ravel()])
    if np.median(coins) < 90:
        raise ValueError(f"{Path(src).name} : pas de fond vert uni (#00FF00) dans les coins")
    alpha = np.clip(1 - (domine - 30) / 90, 0, 1)          # ≤ 30 : opaque ; ≥ 120 : transparent ; entre : bord doux
    vert_max = np.maximum(r, b)
    g2 = np.where(domine > 0, np.minimum(g, vert_max), g)   # retrait du reflet vert (despill)
    rgba = np.dstack([r, g2, b, alpha * 255]).clip(0, 255).astype(np.uint8)
    out = Image.fromarray(rgba, "RGBA")
    boite = out.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if not boite:
        raise ValueError(f"{Path(src).name} : rien à détourer (image entièrement verte)")
    x0, y0, x1, y1 = boite
    out = out.crop((max(0, x0 - marge), max(0, y0 - marge), min(out.width, x1 + marge), min(out.height, y1 + marge)))
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    out.save(dst)
    return Path(dst)


if __name__ == "__main__":
    import sys
    for f in sys.argv[1:]:
        p = Path(f); print(detourer(p, p.with_name(p.stem + "-net.png")))
