"""Portraits des personnes citées (11/12, créateur : « quand il dit Henry et Richards, chercher une photo, l'incruster,
avec un petit son »). Seulement pour une personne CITÉE QU'ON NE VOIT PAS dans le clip (le dossier de contexte le dit :
`visible: false`) : une photo dont le NOM est vérifié, où l'on ne voit qu'UN visage, en pastille carrée en relief à la
couleur de la chaîne (décor gardé, pas de détourage), qui surgit à l'instant où la voix dit son nom. Rien de sûr → pas de
portrait (jamais le visage d'un autre)."""
import re, unicodedata
from pathlib import Path

DUREE = 2.4          # secondes à l'écran
ECART = 2.5          # entre deux portraits
MAXI = 3
COTE = 420           # px de la pastille (affichée à 300)
SON = ("pop-medium-in", 0.5)
SANS = ("titre", "fiche", "compteur", "score")       # plans qui portent déjà un grand texte au même endroit


def _n(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in t if unicodedata.category(c) != "Mn"))


def instant(mots, nom, apres=0.0):
    """Seconde où la voix dit le nom (nom de famille d'abord, prénom sinon), ou None."""
    parts = [_n(x) for x in str(nom).split() if len(_n(x)) >= 3]
    for cle in ([parts[-1]] + parts[:-1]) if parts else []:
        for m in mots:
            if (m.get("s") or 0) >= apres and m.get("s") is not None and _n(m.get("w") or m.get("mot") or m.get("texte") or "").startswith(cle): return float(m["s"])
    return None


def photos(nom, cache, kg=None, chercher=None, commons=None, maxi=3):
    """Génère des (fichier, crédit) de photos dont le nom est vérifié : Knowledge Graph, puis Wikimedia Commons avec
    prénom et nom dans le nom du fichier (les photos de groupe « X and Y » sont écartées)."""
    from . import images
    try: f, c = (kg or images.photo_kg)(nom, cache)
    except Exception: f, c = None, None
    if f: yield f, c
    cles = [_n(x) for x in str(nom).split() if len(_n(x)) >= 3]
    if len(cles) < 2: return                                  # un seul mot : trop d'homonymes
    try: noms = (chercher or images.chercher_photos)(nom, 10)
    except Exception: noms = []
    bons = [x for x in noms if all(k in _n(x) for k in cles) and not re.search(r"\b(and|et|with|vs)\b|,", x, re.I)]
    bons.sort(key=lambda x: ("cropped" not in x.lower(), len(x)))   # le portrait recadré d'abord
    for x in bons[:maxi]:
        try:
            r = (commons or images.photo_commons)(x, cache)
            f, c = r if isinstance(r, tuple) else (r, f"{x} (Wikimedia Commons)")
        except Exception: f = None
        if f: yield str(f), c


def photo(nom, cache, **k):
    """La première photo sûre, ou (None, None)."""
    return next(photos(nom, cache, **k), (None, None))


def un_seul_visage(img):
    """Le visage (x, y, l, h en px) si la photo en montre exactement un assez grand, sinon None."""
    from . import placement
    try: vs = placement.visages(img[:, :, ::-1].copy())
    except Exception: return None
    h, l = img.shape[:2]
    gros = [v for v in vs if v[2] * v[3] >= 0.004 * h * l]
    return tuple(int(x) for x in gros[0][:4]) if len(gros) == 1 else None


def pastille(fichier, sortie, couleur=(255, 229, 0), cote=COTE):
    """Photo → PNG transparent : pastille carrée aux coins ronds, en relief (tranche à la couleur de la chaîne, liseré
    blanc, reflet), cadrée sur le visage, DÉCOR DE LA PHOTO GARDÉ (créateur, 11/12 : « ici ça sert à rien de détourer »).
    False si la photo ne convient pas (aucun visage, ou plusieurs)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.open(fichier).convert("RGB")
    if max(im.size) > 1400: im.thumbnail((1400, 1400))
    a = np.asarray(im); h, l = a.shape[:2]
    v = un_seul_visage(a)
    if v is None: return False
    vx, vy, vl, vh = v
    c = int(min(l, h, max(vl, vh) * 2.1))                     # carré : le visage en occupe à peu près la moitié
    x1 = int(min(max(0, vx + vl / 2 - c / 2), l - c)); y1 = int(min(max(0, vy + vh * 0.45 - c * 0.46), h - c))
    S = 3; C = cote * S; marge = int(C * 0.07); epais = int(C * 0.055)       # épaisseur de la tranche (le relief)
    T = C - 2 * marge - epais; r = int(T * 0.2)
    photo_ = im.crop((x1, y1, x1 + c, y1 + c)).resize((T, T), Image.LANCZOS)
    fond = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    ombre = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    ImageDraw.Draw(ombre).rounded_rectangle((marge + 6 * S, marge + epais + 8 * S, marge + T + 6 * S, marge + T + epais + 8 * S), r, fill=(0, 0, 0, 120))
    fond = Image.alpha_composite(fond, ombre.filter(ImageFilter.GaussianBlur(7 * S)))
    d = ImageDraw.Draw(fond)
    sombre = tuple(int(x * 0.55) for x in couleur)
    for k in range(epais, 0, -1):                             # la tranche : du sombre (bas) à la couleur (haut)
        t = k / epais; col = tuple(int(sombre[i] + (couleur[i] - sombre[i]) * (1 - t)) for i in range(3))
        d.rounded_rectangle((marge, marge + k, marge + T, marge + T + k), r, fill=col + (255,))
    d.rounded_rectangle((marge, marge, marge + T, marge + T), r, fill=(255, 255, 255, 255))          # liseré blanc
    b_ = int(T * 0.035); masque_ = Image.new("L", (T - 2 * b_, T - 2 * b_), 0)
    ImageDraw.Draw(masque_).rounded_rectangle((0, 0, T - 2 * b_, T - 2 * b_), max(2, r - b_), fill=255)
    fond.paste(photo_.resize((T - 2 * b_, T - 2 * b_), Image.LANCZOS), (marge + b_, marge + b_), masque_)
    reflet = Image.new("RGBA", (C, C), (0, 0, 0, 0)); dr = ImageDraw.Draw(reflet)                     # reflet doux en haut
    dr.rounded_rectangle((marge + b_, marge + b_, marge + T - b_, marge + int(T * 0.42)), max(2, r - b_), fill=(255, 255, 255, 46))
    deg = Image.linear_gradient("L").resize((C, C)); alpha = np.asarray(reflet)[:, :, 3].astype("float32") * (1 - np.asarray(deg) / 255.0 * 2.2).clip(0, 1)
    ra = np.asarray(reflet).copy(); ra[:, :, 3] = alpha.astype("uint8")
    fond = Image.alpha_composite(fond, Image.fromarray(ra))
    fond.resize((cote, cote), Image.LANCZOS).save(sortie)
    return "pastille"


def preparer(v, mots, plans, cache, couleur=(255, 229, 0), photo_=None):
    """Attache à chaque plan concerné ses portraits (`_portraits`) et leur son (`_bruits`). → liste de ce qui a été posé."""
    cache = Path(cache); cache.mkdir(parents=True, exist_ok=True)
    poses, dernier = [], -9.0
    cand = []
    for p in (v.get("personnes") or [])[:6]:
        if not isinstance(p, dict) or not p.get("nom"): continue
        if p.get("visible") is not False: continue             # 11/12 (créateur) : seulement ceux qu'on NE VOIT PAS dans le clip
        t = instant(mots, p["nom"], 1.5)                     # jamais sur l'accroche
        if t is not None: cand.append((t, p))
    for t, p in sorted(cand, key=lambda x: x[0]):
        if len(poses) >= MAXI or t - dernier < ECART: continue
        plan = next((q for q in plans if q["_debut"] <= t < q["_fin"]), None)
        if plan is None or plan.get("type") in SANS or plan.get("_y3d"): continue
        png = cache / f"portrait-{_n(p['nom'])}.png"; sorte, credit = False, None
        for f, c in (photo_ or photos)(p["nom"], cache):       # la première photo qui montre un visage seul
            try: sorte = pastille(f, png, couleur)
            except Exception as e: sorte = False; print("  portrait :", str(e)[:90], flush=True)
            if sorte: credit = c; break
        if not sorte: print(f"  portrait : pas de photo sûre de {p['nom']} (introuvable, ou pas un visage seul)", flush=True); continue
        fin = min(t + DUREE, plan["_fin"] + 0.6)
        if fin - t < 1.2: continue
        cote = "gauche" if len(poses) % 2 == 0 else "droite"
        plan.setdefault("_portraits", []).append({"t": round(t, 2), "fin": round(fin, 2), "nom": p["nom"], "role": p.get("role") or "",
                                                  "png": str(png), "cote": cote, "sorte": sorte})
        plan.setdefault("_bruits", []).append((t, SON[0], SON[1]))
        if credit: v.setdefault("_credits_portraits", []).append(credit)
        poses.append((p["nom"], round(t, 2), sorte)); dernier = t
        print(f"  portrait : {p['nom']} à {t:.1f} s ({sorte}, {cote})", flush=True)
    return poses


CSS = (".pt{position:absolute;top:430px;width:340px;opacity:0;text-align:center;font-family:Mont,sans-serif}"
       ".pt.g{left:44px}.pt.d{right:44px}.pt img{display:block;width:340px;height:340px;filter:drop-shadow(0 14px 22px rgba(0,0,0,.55))}"
       ".pt b{display:inline-block;margin-top:-18px;font:900 34px/1.05 Mont,sans-serif;color:#000;background:#fff;padding:8px 16px;"
       "border-radius:12px;text-transform:uppercase;max-width:340px;box-sizing:border-box}"
       ".pt small{display:block;margin:6px auto 0;font:800 23px/1.1 Mont,sans-serif;color:#fff;background:rgba(0,0,0,.72);"
       "padding:6px 12px;border-radius:10px;max-width:340px;box-sizing:border-box}")


def html(i, k, pt, echapper):
    """(balise, [lignes gsap]) d'un portrait : il surgit avec un rebond, son nom glisse dessous, puis il repart."""
    import base64
    src = "data:image/png;base64," + base64.b64encode(Path(pt["png"]).read_bytes()).decode()
    ident = f"pt{i}_{k}"; g = pt["cote"] == "gauche"; t, fin = pt["t"], pt["fin"]
    nom = str(pt["nom"]).split()[-1] if len(str(pt["nom"])) > 16 else pt["nom"]
    role = str(pt.get("role") or "")[:44]
    balise = (f'<div class="pt {"g" if g else "d"}" id="{ident}"><img src="{src}"><b>{echapper(nom)}</b>'
              + (f"<small>{echapper(role)}</small>" if role else "") + "</div>")
    dx = -340 if g else 340
    js = [f'tl.fromTo("#{ident}",{{opacity:0,x:{dx},scale:.6,rotation:{-8 if g else 8}}},{{opacity:1,x:0,scale:1,rotation:0,duration:.38,ease:"back.out(1.9)"}},{t:.2f});',
          f'tl.fromTo("#{ident} b",{{y:26,opacity:0}},{{y:0,opacity:1,duration:.22,ease:"power3.out"}},{t + .18:.2f});',
          f'tl.to("#{ident} img",{{y:-8,duration:.9,ease:"sine.inOut",yoyo:true,repeat:1}},{t + .4:.2f});',
          f'tl.to("#{ident}",{{opacity:0,x:{dx},scale:.8,duration:.24,ease:"power3.in"}},{max(t + .9, fin - .24):.2f});']
    return balise, js
