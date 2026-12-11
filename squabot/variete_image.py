"""Même image d'un bout à l'autre, vue AVANT de fabriquer (11/12, vidéo « Rothen » : neuf plans sur le même plateau
radio, le contrôle a compté « même image revue 15 fois » une fois la vidéo faite — quinze minutes de fabrication
perdues). La planche du clip (data/x/vus/<id>/planche_<n>.jpg, une vignette par instant) suffit à le savoir à
l'écriture : on compare l'image de chaque passage choisi."""
import json
from pathlib import Path
import cv2, numpy as np
from . import config

COL, LARG, HAUT, BANDE = 8, 240, 266, 26      # géométrie de la planche (x.regarder)
PROCHE = 10                                   # bits d'écart sous lesquels deux images sont « la même » (comme controle.revues)
MAXI = 4                                      # passages qui se ressemblent tolérés dans une vidéo


def _vu(ident):
    f = config.RACINE / "data" / "x" / "vus" / ident / "vu.json"
    try: return json.loads(f.read_text()), f.parent
    except Exception: return None, None


def empreinte(vignette):
    """Empreinte 64 bits d'une vignette (différences de voisins, bandes noires retirées)."""
    g = cv2.cvtColor(vignette, cv2.COLOR_BGR2GRAY)
    ys, xs = np.where(g > 12)
    if len(ys) < 50: return None
    g = cv2.resize(g[ys.min():ys.max() + 1, xs.min():xs.max() + 1], (9, 8), interpolation=cv2.INTER_AREA)
    return int("".join("1" if a else "0" for a in (g[:, 1:] > g[:, :-1]).flatten()), 2)


def image_du_passage(ident, debut, cache={}):
    """L'empreinte de la vignette la plus proche de `debut` dans le clip `ident`, ou None."""
    if ident not in cache:
        vu, d = _vu(ident); cache[ident] = None
        for m in (vu or {}).get("medias") or []:
            if m.get("type") == "photo" or not m.get("instants") or not m.get("planche"): continue
            pl = cv2.imread(str(d / m["planche"]))
            if pl is not None: cache[ident] = (m["instants"], pl)
            break
    if not cache[ident]: return None
    inst, pl = cache[ident]
    i = min(range(len(inst)), key=lambda k: abs(inst[k] - debut))
    x, y = (i % COL) * LARG, (i // COL) * HAUT
    v = pl[y + BANDE:y + HAUT, x:x + LARG]
    return empreinte(v) if v.size else None


def passages(v):
    out = []
    for i, p in enumerate(v.get("plans") or []):
        for w in p.get("visuels") or []:
            if isinstance(w, dict) and w.get("x") and isinstance(w.get("debut"), (int, float)):
                e = image_du_passage(str(w["x"]).rstrip("/").split("/")[-1], float(w["debut"]))
                if e is not None: out.append((i, e))
    return out


def meme_image(v):
    """→ (taille du plus grand groupe de passages qui montrent la même image, nombre de passages de clip mesurés)."""
    ps = passages(v); gros = 0
    for _, a in ps:
        gros = max(gros, sum(1 for _, b in ps if bin(a ^ b).count("1") <= PROCHE))
    return gros, len(ps)


def reproche(v):
    """Le reproche bloquant à l'écriture, ou None."""
    gros, n = meme_image(v)
    if gros > MAXI:
        return (f"même image d'un bout à l'autre : {gros} passages sur {n} montrent le même plan du clip (plateau, interview). "
                f"Garde {MAXI - 1} passages au plus de cette image et illustre le reste : citation à l'écran, fiche, photo des personnes citées, autre clip")
    return None


def a_l_ecriture(v):
    """[reproche] pour un script tout juste écrit (jamais rejoué sur une vidéo déjà fabriquée : là, c'est un défaut
    non grave, corrigé une fois par le montage)."""
    try:
        r = reproche(v)
        return [r] if r else []
    except Exception as e:
        print("  même image :", str(e)[:80], flush=True); return []
