"""Mesures sur le fond SANS texte (fond.mp4), avant l'habillage (créateur, 04/12) :

- netteté seconde par seconde : les 2 premières secondes (les plus importantes) ne doivent jamais être floues ;
- où poser le texte : pour chaque plan, la bande (haut / milieu / bas) qui cache le moins ce qui compte
  (visages, zone saillante). Saillance « spectral residual » (Hou & Zhang, CVPR 2007) refaite en numpy,
  visages par YuNet (opencv_zoo, MIT, modeles/yunet.onnx). Pas de YOLO (AGPL).
"""
from pathlib import Path
import os
import cv2, numpy as np

H = 1920
# centres possibles du sous-titre (px). Le milieu (jonction des clips) reste le choix par défaut du créateur (03/12).
BANDES = {"milieu": 960, "bas": 1440, "haut": 560, "mi-bas": 1200, "mi-haut": 760}
NET_SUR = 250     # 04/12 (Slingshot) : au-dessus, jamais flou (scène peu détaillée ≠ flou ; vrai flou ≈ 25-60)
NET_NET = 75      # 10/12 : une image d'ouverture à 75 ou plus est nette à l'œil, même si la suite est bien plus détaillée
DEMI = 95          # demi-hauteur occupée par 1-2 lignes de sous-titre (62 px + contour)
_VISAGES = None
_OCR = None


def _image(cap, t):
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
    return fr if ok else None


def nettete(gris):
    """Netteté de l'image réduite à 540 px de large : variance du laplacien par tuiles de 60 px, 90e centile.
    04/12 (fausse alerte Slingshot) : la variance sur toute l'image prenait un grand ciel uni pour du flou ; par tuiles,
    seules les zones texturées comptent — une image vraiment floue reste basse même là (≈ 25-55 contre 400-5000)."""
    g = cv2.resize(gris, (540, int(540 * gris.shape[0] / gris.shape[1])))
    lap = cv2.Laplacian(g, cv2.CV_64F)
    h, w = lap.shape
    t = [lap[y:y + 60, x:x + 60].var() for y in range(0, h - 59, 60) for x in range(0, w - 59, 60)]
    return float(np.percentile(t, 90)) if t else float(lap.var())


def saillance(gris):
    """Carte 0-1 de ce qui attire l'œil (spectral residual), à la taille de l'image."""
    p = cv2.resize(gris, (64, 64)).astype(np.float32)
    f = np.fft.fft2(p)
    la = np.log(np.abs(f) + 1e-6)
    res = la - cv2.blur(la, (3, 3))
    s = np.abs(np.fft.ifft2(np.exp(res + 1j * np.angle(f)))) ** 2
    s = cv2.GaussianBlur(s.astype(np.float32), (9, 9), 2.5)
    s = cv2.resize(s, (gris.shape[1], gris.shape[0]))
    return s / (s.max() + 1e-9)


MODELE = Path(__file__).resolve().parent.parent / "modeles" / "yunet.onnx"   # YuNet (opencv_zoo, MIT), 230 Ko figé


def visages(fr, *, strict=False):
    """Rectangles (x, y, w, h) des visages ; liste vide si le détecteur manque (jamais d'exception)."""
    global _VISAGES
    try:
        if _VISAGES is None: _VISAGES = cv2.FaceDetectorYN.create(str(MODELE), "", (320, 320), 0.7)
        h, w = fr.shape[:2]; k = 480 / w
        petit = cv2.resize(fr, (480, int(h * k)))
        _VISAGES.setInputSize((petit.shape[1], petit.shape[0]))
        _, f = _VISAGES.detect(petit)
        return [] if f is None else [tuple(int(v / k) for v in x[:4]) for x in f]
    except Exception as exc:
        _VISAGES = False if _VISAGES is None else _VISAGES
        if strict:
            raise RuntimeError("analyse visage indisponible") from exc
        return []


def tetes(fr):
    """14/12 : têtes des personnes vues comme le contrôle les voit (haut 24 % d'une silhouette d'au moins 30 % de la
    hauteur), en px (x, y, w, h). Le détecteur de visages de face rate les profils et les têtes tournées. [] si absent."""
    try:
        from . import suivi
        h, l = fr.shape[:2]
        return [(int(x1 * l), int(y1 * h), int((x2 - x1) * l), int(0.24 * (y2 - y1) * h))
                for x1, y1, x2, y2, _, c in suivi.detecter(fr, 0.35) if suivi.CLASSES.get(c) == "personne" and y2 - y1 >= 0.3]
    except Exception:
        return []


def visages_et_tetes(fr):
    """Visages de face + têtes des silhouettes : tout ce que notre texte ne doit jamais couvrir."""
    return (visages(fr) if _VISAGES is not False else []) + tetes(fr)


def textes(fr):
    """Rectangles (x, y, w, h) du texte DÉJÀ écrit dans le clip (sous-titres d'origine, score, filigrane) : détection seule
    de RapidOCR (Apache-2.0, ~0,4 s/image). Liste vide si indisponible."""
    global _OCR
    try:
        if _OCR is None:
            from rapidocr import RapidOCR
            _OCR = RapidOCR()
        r = _OCR(fr, use_det=True, use_cls=False, use_rec=False)
        if getattr(r, "boxes", None) is None: return []
        return [(int(b[:, 0].min()), int(b[:, 1].min()), int(np.ptp(b[:, 0])), int(np.ptp(b[:, 1]))) for b in r.boxes]
    except Exception:
        _OCR = False if _OCR is None else _OCR
        return []


TITRE = (150, 400)      # bande du titre posé en haut (px sur 1920) : du sur-titre au bas de deux lignes
TITRE_HAUT = 200        # hauteur occupée par le titre une fois déplacé
TITRE_MAX = 640         # plus bas, il gênerait les sous-titres du milieu : on le laisse à sa place


def place_du_titre(boites_par_image, hauteur, largeur, visages_par_image=()):
    """10/12 (Frigo Drama, seau KFC, planche regardée : notre titre « EAU BOUILLANTE ? » posé SUR l'étiquette « agua
    hirviendo » du clip) : si un texte déjà incrusté dans le clip occupe la bande du titre, le titre descend juste dessous
    (et encore dessous si la place est prise). → haut du titre en px (sur 1920), ou None s'il peut rester à sa place."""
    k = hauteur / H
    gros = [(y / k, (y + h) / k) for boites in boites_par_image for (x, y, w, h) in boites if h > 12 * k and w > 0.12 * largeur]
    # 11/12 (constat revenu sur chaque vidéo : « notre texte couvre le visage de la personne ») : un visage assez grand
    # (≥ 5 % de la hauteur) dans la bande du titre est un obstacle comme un texte du clip : le titre passe sous le menton
    gros += [(y / k, (y + h * 1.15) / k) for vis in visages_par_image for (x, y, w, h) in vis if h > 0.05 * hauteur]
    if not any(a < TITRE[1] and b > TITRE[0] for a, b in gros): return None
    haut = TITRE[0]
    for _ in range(4):
        dessous = [b for a, b in gros if a < haut + TITRE_HAUT and b > haut]
        if not dessous: break
        haut = max(dessous) + 40
    return int(haut) if haut <= TITRE_MAX else None


Y_EFFACE = (300, 1600)     # hors de cette zone (titre en haut, boutons de YouTube en bas) on garde nos bandes
LIGNE = 84                 # hauteur en px d'une ligne de notre sous-titre à l'échelle 1


def sujets(fr):
    """12/12 — carte de l'image : boîtes (x1, y1, x2, y2 en fractions) de ce qu'on est venu voir (personnes, animaux,
    ballon), d'après le détecteur du suivi. [] si le détecteur manque (jamais d'exception)."""
    try:
        from . import suivi
        return [b[:4] for b in suivi.detecter(fr, 0.35)
                if (suivi.CLASSES.get(b[5]) in suivi.ANIMES or suivi.CLASSES.get(b[5]) == "ballon") and (b[2] - b[0]) * (b[3] - b[1]) > 0.015]
    except Exception:
        return []


def couverture(boites, a, b, x0=.08, x1=.92):
    """Part (0 à 1) de la bande [a, b] (fractions de la hauteur), entre x0 et x1, couverte par les boîtes."""
    if not boites or b <= a: return 0.0
    n = 48; pris = np.zeros((n, n), bool)
    for (bx1, by1, bx2, by2) in boites:
        ya, yb = max(a, by1), min(b, by2); xa, xb = max(x0, bx1), min(x1, bx2)
        if yb <= ya or xb <= xa: continue
        pris[int((ya - a) / (b - a) * n):max(int((ya - a) / (b - a) * n) + 1, int((yb - a) / (b - a) * n)),
             int((xa - x0) / (x1 - x0) * n):max(int((xa - x0) / (x1 - x0) * n) + 1, int((xb - x0) / (x1 - x0) * n))] = True
    return float(pris.mean())


POIDS_SUJET = 0.9      # un sous-titre qui couvre tout le sujet coûte presque autant qu'un visage caché


def cout_bandes(fr, avec_texte=True, boites=None):
    """Coût de chaque bande pour le texte : saillance moyenne + forte pénalité si un visage ou un texte déjà incrusté
    (04/12, créateur : « l'IA doit savoir positionner le texte selon ce qui est affiché ») est dessous.
    → {bande: coût} ; une bande dont le coût dépasse 1 recouvre un visage ou un texte."""
    g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
    k = g.shape[0] / H
    s = saillance(g)
    gene = [(b, 1.0) for b in (visages(fr) if _VISAGES is not False else [])]       # jamais de texte sur un visage
    if avec_texte and _OCR is not False: gene += [(b, 1.0) for b in (textes(fr) if boites is None else boites) if b[3] > 12 * k]   # ni sur un texte
    suj = sujets(fr) if os.environ.get("SQUABOT_ESSAI_STYLE") else []       # 12/12 : en essai (carte de l'image)
    out = {}
    for nom, y in BANDES.items():
        a, b = int((y - DEMI) * k), int((y + DEMI) * k)
        c = float(s[a:b, int(g.shape[1] * .08):int(g.shape[1] * .92)].mean())
        for (x, yv, w, h), poids in gene:
            if yv < b and yv + h > a: c += poids
        if suj: c += POIDS_SUJET * couverture(suj, a / g.shape[0], b / g.shape[0])     # le texte ne couvre pas le sujet
        out[nom] = c
    return out


def mesurer(fond, plans, duree):
    """→ {"net": [netteté par 0,5 s], "y": {indice du plan: centre px}} et pose p["_y"] sur chaque plan."""
    cap = cv2.VideoCapture(str(fond))
    net, t = [], 0.25
    while t < duree:
        fr = _image(cap, t)
        if fr is None: break
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        # image noire (coupe, fondu) : ni nette ni floue, on la note -1 et on l'ignore (fausse alerte Iron Man, 04/12)
        net.append(-1.0 if g.mean() < 25 else round(nettete(g), 1)); t += 0.5
    ys, prec = {}, None
    for i, p in enumerate(plans):
        a, b = p.get("_debut", 0), p.get("_fin", 0)
        p.pop("_y_titre", None)
        p["_visages"] = []
        if b <= a: continue
        cout = {n: 0.0 for n in BANDES}; lus, taille, tetes = [], None, []
        for u in (0.2, 0.5, 0.8):
            fr = _image(cap, a + u * (b - a))
            if fr is None: continue
            bo = textes(fr) if _OCR is not False else []; lus.append(bo); taille = fr.shape[:2]
            if _VISAGES is not False: tetes.append(visages(fr))
            for n, c in cout_bandes(fr, boites=bo).items(): cout[n] += c / 3
        if (p.get("texte") or p.get("grand")) and not p.get("_y3d"):
            # 14/12 (leçon titre-voit-la-tete) : le mot-clé n'est plus qu'un flash (1,2 s ; 1,8 s pour l'accroche) ;
            # on cherche les têtes pendant ce flash, comme le contrôle (silhouettes), pas seulement les visages de face
            for u in (0.25, 0.9):
                tf = a + min(u * (1.8 if a < 0.1 else 1.2), max(0.0, b - a - 0.05))
                fr = _image(cap, tf)
                if fr is None: continue
                tetes.append(visages_et_tetes(fr)); taille = taille or fr.shape[:2]
        if taille:
            h, w = taille
            p["_visages"] = sorted({(int(x*1080/w), int(y*H/h), int((x+l)*1080/w), int((y+r)*H/h))
                                    for image in tetes for x, y, l, r in image})
        if (p.get("texte") or p.get("grand")) and taille and not p.get("_y3d"):      # notre titre ne se pose jamais sur un texte du clip
            yt = place_du_titre(lus, *taille, visages_par_image=tetes)
            if p["_visages"]:
                from .qualite import hauteur_libre
                obstacles = [(y - 20, bas + 20) for _, y, _, bas in p["_visages"]]
                yt = hauteur_libre(yt or 210, 340, obstacles, minimum=150)
            if yt:
                p["_y_titre"] = yt
                for nom, centre in BANDES.items():
                    if centre + DEMI > yt and centre - DEMI < yt + 340: cout[nom] += 2.0
        # le milieu reste préféré : on n'en sort que s'il cache nettement plus que l'autre choix
        meilleur = min(cout, key=cout.get)
        if meilleur != "milieu" and cout["milieu"] < cout[meilleur] * 1.35 + 0.04: meilleur = "milieu"
        # 12/12 (Chat, demande 11) : à coût proche, le sous-titre reste où il était au plan d'avant (il ne saute pas
        # d'une bande à l'autre à chaque coupe) ; il ne bouge que s'il cache nettement plus à l'ancienne place
        if prec in cout and prec != meilleur and cout[prec] < 1.0 and cout[prec] <= cout[meilleur] * 1.15 + 0.03: meilleur = prec
        prec = meilleur
        p["_y"] = ys[i] = BANDES[meilleur]
        if p.get("_y_efface") and Y_EFFACE[0] <= p["_y_efface"] <= Y_EFFACE[1]:
            # 11/12 (créateur : « que le sous-titre prenne la même place et la même taille que la bande ») : la source
            # avait un sous-titre ici, on l'a effacé : le nôtre le remplace au même endroit, à sa taille
            p["_y"] = ys[i] = int(p["_y_efface"])
            p["_echelle"] = round(min(1.1, max(0.7, p.get("_h_efface", LIGNE) / LIGNE)), 2)
        fr = _image(cap, a + 0.5 * (b - a))          # 04/12 : couleur du fond derrière le texte (le mot fort ne s'y confond pas)
        if fr is not None:
            yy = int(BANDES[meilleur] * fr.shape[0] / 1920); hh = max(1, int(110 * fr.shape[0] / 1920))
            zone = fr[max(0, yy - hh):yy + hh, int(fr.shape[1] * .1):int(fr.shape[1] * .9)]
            if zone.size: p["_fond_rgb"] = [int(x) for x in zone.reshape(-1, 3).mean(0)[::-1]]
        # aucune bande libre (visage ou texte partout) : sous-titre plus petit pour cacher moins
        if cout[meilleur] >= 0.5: p["_echelle"] = 0.8
    cap.release()
    return {"net": net, "y": ys}


def ouverture_floue(net):
    """Les 2 premières secondes sont-elles floues par rapport au reste ? Il faut au moins 2 images floues sur les 4
    premières (une seule image de transition ne compte pas) ; les images noires (-1) sont ignorées. → texte ou None."""
    if len(net) < 8: return None
    reste = sorted(x for x in net[4:] if x >= 0)
    if not reste: return None
    ref = reste[len(reste) // 2]
    debut = [x for x in net[:4] if x >= 0]
    # 05/12 : le seuil absolu (60) ne vaut que si le reste est nettement plus net ; une scène peu contrastée d'un bout à
    # l'autre (crue boueuse du 4x4 WTF : 32 contre 41) n'est pas un début flou.
    # 10/12 (1er motif de rejet, ×16 en 2 jours) : la comparaison au reste jetait des débuts NETS à l'œil (plongeur 128
    # contre 332, pizza 121 contre 362, Mbappé 80 contre 232 : vus sur les planches) dès que la suite était très
    # détaillée. Au-dessus de NET_NET dans l'absolu, un début n'est jamais flou.
    flous = [x for x in debut if (x < 60 and x < 0.6 * ref) or (x < 0.4 * ref and x < NET_NET)]
    if ref > 0 and len(flous) >= 2:
        return f"début flou : netteté {min(flous):.0f} dans les 2 premières secondes contre {ref:.0f} pour le reste"
    return None
