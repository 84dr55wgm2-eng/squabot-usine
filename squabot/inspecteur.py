"""Inspecteur de détourage (11/12, créateur, captures à l'appui : « la 2e c'est un buisson qui est suivi, la 3e il y a des
déchets au niveau de la tête, la 4e les contours rentrent en conflit »).

Le détoureur se jugeait lui-même pendant qu'il travaillait. Ici, un contrôleur INDÉPENDANT relit le résultat : il ne connaît
ni le modèle ni ses notes, seulement les masques et les images. Idée reprise des évaluateurs de qualité de masque (lue dans
la description de MatAnyone 2, dont la licence interdit de copier le code : tout est réécrit ici, sans modèle, en mesures).

Six défauts, chacun mesuré :
  trous     — des vides à l'intérieur de la forme ;
  debris    — des morceaux détachés du sujet (les « déchets ») ;
  saut      — la surface change d'un coup alors que rien ne bouge autant ;
  derive    — le masque ne suit plus le mouvement réel de l'image (il glisse sur le décor : le « buisson ») ;
  decolle   — le contour ne passe plus sur un vrai bord de l'image (il coupe dans le sujet ou déborde sur le fond) ;
  taille    — la forme a gonflé ou fondu de près de moitié par rapport à ce qu'elle était juste avant (elle a changé de
              sujet pendant que le contour était éteint, ou elle a avalé un voisin : vu sur le banc, éléphants).
`inspecter` note une suite de masques ; `verdict` dit si le contour peut être montré, et sinon pourquoi."""

SEUILS = {"trous": 0.04, "debris": 0.05, "saut": 0.25, "derive": 0.55, "decolle": 1.15, "taille": 1.8}
OUVERTURE = 1.5        # un vide dont le bord épouse un bord net de l'image (rapport ≥ 1,5) est une ouverture réelle
PART_MAX = 0.2         # part d'images en défaut au-delà de laquelle le détourage de l'extrait n'est pas montrable


def trous(m, gris=None):
    """Part de la forme qui est un vide intérieur (0 = pleine). Avec l'image (`gris`), un vide dont le bord passe sur un vrai
    bord de l'image est une OUVERTURE réelle (l'espace entre la trompe et la patte, un bras sur la hanche) : il ne compte pas.
    Vu sur le banc : l'éléphant était noté « troué » sur 22 images à cause de l'espace sous sa trompe."""
    import cv2, numpy as np
    m8 = m.astype(np.uint8); s = int(m8.sum())
    if not s: return 0.0
    plein = np.zeros_like(m8)
    cs, _ = cv2.findContours(m8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(plein, cs, -1, 1, -1)
    vide = (plein - m8).astype(np.uint8); total = float(plein.sum())
    if gris is None or not vide.any(): return round(float(vide.sum()) / total, 4)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(vide, 4); faux = 0
    for i in range(1, n):
        aire = int(stats[i, cv2.CC_STAT_AREA])
        if aire < 12 or colle(lab == i, gris) < OUVERTURE: faux += aire        # minuscule ou posé nulle part : un vrai trou du masque
    return round(faux / total, 4)


def debris(m):
    """Part de la forme qui n'appartient pas au plus grand morceau (0 = un seul bloc)."""
    import cv2, numpy as np
    n, _, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8), 8)
    if n <= 2: return 0.0
    aires = sorted((int(a) for a in stats[1:, cv2.CC_STAT_AREA]), reverse=True)
    return round(1 - aires[0] / max(1, sum(aires)), 4)


def _flot(g0, g1):
    import cv2
    return cv2.calcOpticalFlowFarneback(g1, g0, None, 0.5, 3, 21, 3, 5, 1.1, 0)       # pour chaque pixel de g1 : d'où il vient dans g0


def _transporte(m0, recul):
    import cv2, numpy as np
    h, l = m0.shape; ys, xs = np.mgrid[0:h, 0:l].astype(np.float32)
    return cv2.remap(m0.astype(np.float32), xs + recul[..., 0], ys + recul[..., 1], cv2.INTER_LINEAR) > 0.5


def suit(m0, m1, g0, g1):
    """Recouvrement (0-1) entre le masque et le masque précédent transporté par le mouvement réel de l'image. Bas = le masque
    a glissé ailleurs que le sujet. → (recouvrement, pas médian du mouvement dans la forme, en pixels)."""
    import numpy as np
    recul = _flot(g0, g1); prevu = _transporte(m0, recul)
    inter = float((prevu & m1).sum()); union = float((prevu | m1).sum())
    pas = np.hypot(recul[..., 0], recul[..., 1])
    return (round(inter / union, 4) if union else 1.0), float(np.median(pas[m1])) if m1.any() else 0.0


def colle(m, gris):
    """Le contour passe-t-il sur un vrai bord de l'image ? Rapport entre la force des bords SOUS le contour et celle d'une bande
    autour (1 = le contour est posé n'importe où ; 2 et plus = il épouse un bord net)."""
    import cv2, numpy as np
    m8 = m.astype(np.uint8)
    if not m8.any(): return 0.0
    gx = cv2.Sobel(gris, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(gris, cv2.CV_32F, 0, 1, ksize=3); force = cv2.magnitude(gx, gy)
    k = np.ones((3, 3), np.uint8)
    trait = cv2.dilate(m8, k, iterations=2) - cv2.erode(m8, k, iterations=2)                 # le contour, 4 pixels de large
    large = cv2.dilate(m8, k, iterations=12) - cv2.erode(m8, k, iterations=12)
    bande = (large > 0) & (trait == 0)
    if not trait.any() or not bande.any(): return 0.0
    # sous le contour on prend le plus fort de chaque voisinage : un contour décalé de 2 pixels reste « sur » le bord
    fort = cv2.dilate(force, k, iterations=2)
    return round(float(fort[trait > 0].mean()) / max(1e-6, float(fort[bande].mean())), 3)


RECUL, FENETRE = 5, 20     # la taille se compare à la médiane des 20 images montrées avant les 5 dernières


def hors_taille(part, passe):
    """La surface s'est-elle écartée de plus de ×1,8 ou ÷1,8 de ce qu'elle était juste avant (médiane des 20 images montrées
    qui précèdent les 5 dernières) ? La référence glisse : une forme qui se corrige (le voisin retiré) redevient la norme,
    alors qu'un changement de sujet ou un gonflement brusque est vu. Le gonflement lent, lui, est vu par « decolle »."""
    ref = passe[-(RECUL + FENETRE):-RECUL] if len(passe) > RECUL else []
    if len(ref) < 5: return False
    r = sorted(ref)[len(ref) // 2]
    return r > 0 and not (1 / SEUILS["taille"] <= part / r <= SEUILS["taille"])


def inspecter(masques, images, largeur=384):
    """masques : liste de tableaux booléens (ou None quand le contour est éteint) ; images : les images BGR correspondantes.
    → {"images", "montrees", "defauts": {nom: nombre}, "par_image": [...], "note" (0-1), "pire": [indices]}.
    Tout est mesuré en petit (384 px de large) : 4 ms par image, rien à voir avec le coût du détourage."""
    import cv2, numpy as np
    par, prec, ref = [], None, []
    for i, (m, im) in enumerate(zip(masques, images)):
        h = int(largeur * im.shape[0] / im.shape[1]); g = cv2.cvtColor(cv2.resize(im, (largeur, h)), cv2.COLOR_BGR2GRAY)
        if m is None or not m.any(): par.append(None); prec = None; continue
        p = cv2.resize(m.astype(np.uint8), (largeur, h), interpolation=cv2.INTER_NEAREST) > 0
        d = {"trous": trous(p, g), "debris": debris(p), "colle": colle(p, g), "part": round(float(p.mean()), 4)}
        if prec is not None:
            d["suit"], pas = suit(prec[0], p, prec[1], g)
            r = float(p.sum()) / max(1.0, float(prec[0].sum())); d["saut"] = round(abs(r - 1), 3)
            d["pas"] = round(pas, 2)
        d["defauts"] = [k for k, ok in (("trous", d["trous"] <= SEUILS["trous"]), ("debris", d["debris"] <= SEUILS["debris"]),
                                         ("saut", d.get("saut", 0) <= SEUILS["saut"] + 0.02 * d.get("pas", 0)),
                                         ("derive", d.get("suit", 1) >= SEUILS["derive"]),
                                         ("decolle", d["colle"] >= SEUILS["decolle"]),
                                         ("taille", not hors_taille(d["part"], ref))) if not ok]
        ref.append(d["part"])
        par.append(d); prec = (p, g)
    vus = [d for d in par if d]
    compte = {k: sum(1 for d in vus if k in d["defauts"]) for k in SEUILS}
    mauvais = [i for i, d in enumerate(par) if d and d["defauts"]]
    note = round(1 - len(mauvais) / max(1, len(vus)), 3) if vus else 0.0
    pire = sorted(mauvais, key=lambda i: -len(par[i]["defauts"]))[:6]
    return {"images": len(par), "montrees": len(vus), "defauts": compte, "par_image": par, "note": note, "pire": sorted(pire)}


def verdict(rapport):
    """(montrable, raison). Montrable si le contour est là sur au moins la moitié des images et que moins de 20 % sont en défaut."""
    if not rapport["images"] or rapport["montrees"] < 0.5 * rapport["images"]: return False, "contour absent plus de la moitié du temps"
    if 1 - rapport["note"] > PART_MAX:
        nom = max(rapport["defauts"], key=rapport["defauts"].get)
        return False, f"{100 * (1 - rapport['note']):.0f} % d'images en défaut (surtout : {nom})"
    return True, ""


def plages(rapport, mini=3):
    """Suites d'images en défaut (début, fin inclus) d'au moins `mini` images : là où le contour doit s'éteindre ou être réparé."""
    out, deb = [], None
    for i, d in enumerate(rapport["par_image"] + [None]):
        faute = bool(d and d["defauts"])
        if faute and deb is None: deb = i
        if not faute and deb is not None:
            if i - deb >= mini: out.append((deb, i - 1))
            deb = None
    return out


class Veilleur:
    """L'inspecteur pendant le rendu, image après image : il rend la FORCE à donner au contour (0 = éteint, 1 = plein).
    Une image en défaut baisse la force d'un tiers, une image saine la remonte d'un cinquième : le contour s'éteint en trois
    images sur un défaut qui dure, ne clignote pas sur un défaut d'une image, et ne se rallume qu'une fois le masque redevenu
    sain. `journal` garde ce qui a été vu (pour la feuille de décisions)."""

    def __init__(self, largeur=384):
        self.largeur, self.prec, self.force, self.journal = largeur, None, 1.0, {k: 0 for k in SEUILS}
        self.images = self.eteintes = 0; self.ref = []

    def juger(self, m, image_rgb):
        """→ (force 0-1, défauts de cette image)."""
        import cv2, numpy as np
        self.images += 1
        if m is None or not m.any(): self.prec = None; self.force = max(0.0, self.force - 0.34); return 0.0, ["absent"]
        l = self.largeur; h = int(l * image_rgb.shape[0] / image_rgb.shape[1])
        g = cv2.cvtColor(cv2.resize(image_rgb, (l, h)), cv2.COLOR_RGB2GRAY)
        p = cv2.resize(m.astype(np.uint8), (l, h), interpolation=cv2.INTER_NEAREST) > 0
        d = []
        if trous(p, g) > SEUILS["trous"]: d.append("trous")
        if debris(p) > SEUILS["debris"]: d.append("debris")
        if colle(p, g) < SEUILS["decolle"]: d.append("decolle")
        if self.prec is not None:
            rec, pas = suit(self.prec[0], p, self.prec[1], g)
            if rec < SEUILS["derive"]: d.append("derive")
            if abs(float(p.sum()) / max(1.0, float(self.prec[0].sum())) - 1) > SEUILS["saut"] + 0.02 * pas: d.append("saut")
        part = float(p.mean())
        if hors_taille(part, self.ref): d.append("taille")
        self.ref = (self.ref + [part])[-(RECUL + FENETRE):]
        self.prec = (p, g)
        for k in d: self.journal[k] += 1
        self.force = max(0.0, self.force - 0.34) if d else min(1.0, self.force + 0.2)
        if self.force <= 0.01: self.eteintes += 1
        return self.force, d
