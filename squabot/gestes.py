"""Gestes de caméra DANS le plan (11/12, créateur : « le montage est bloqué en 2016 »).

Mesuré sur 71 Shorts viraux relevés : presque toutes les coupes sont sèches, et la vie vient de l'intérieur du plan —
environ 4 gestes par minute (zoom coup de poing, zoom lent, dézoom, secousse), calés sur un mot fort ou un impact.
Ici, aucune IA : le bot décide seul d'après le script minuté (mots forts, ponctuation), les bruitages posés et ce que
son détecteur voit (où est le sujet), puis il applique le geste image par image sur le clip."""
import json, re, statistics

from . import config, niche

PUNCH, LENT, DEZOOM = 1.15, 1.08, 1.14          # facteurs mesurés : un coup de poing reste lisible sous x1,2
ECART = 1.8                                      # secondes minimum entre deux gestes marqués
IMPACTS = re.compile(r"impact|boom|punch|hit|crash|explos|coup|choc|thud|slam|bass", re.I)


def par_minute(compte=None, defaut=4.0):
    """Gestes par minute des Shorts viraux étudiés pour cette chaîne (médiane), bornés entre 2 et 7."""
    v = []
    for f in (config.RACINE / "data" / "analyse" / "montage_viral").glob("*.json"):
        try: d = json.loads(f.read_text())
        except ValueError: continue
        du = d.get("duree") or 0
        if d.get("douteux") or not isinstance(du, (int, float)) or du < 8: continue
        if compte and (d.get("compte") != compte or not niche.valide(compte, d.get("le"), d.get("theme"))): continue   # 12/12 : niche actuelle
        v.append(60 * len(d.get("zooms") or []) / du)
    return min(7.0, max(2.0, statistics.median(v))) if len(v) >= 5 else defaut


def _vrai(sp, clips):
    """Ce sous-plan est-il une vraie vidéo filmée ? (les images fixes ont leur caméra, le motion design son animation)"""
    c = sp.get("cle")
    return c in clips and "motion" not in str(c)


def _clip(p, t, clips):
    for sp in p.get("_sous") or []:
        if sp["debut"] <= t < sp["fin"]: return _vrai(sp, clips)
    return False


def decider(plans, mots, cles, duree, clips, par_min=4.0):
    """Liste triée de gestes {"t", "fin", "type", "force"} :
    - secousse : sur chaque bruitage d'impact ;
    - punch (zoom coup de poing) : à l'instant où un mot fort est prononcé ;
    - dezoom : à l'ouverture d'un plan qui répond à une question ou à un suspens (« ? », « : », « … ») ;
    - lent : sur un plan de clip d'au moins 3 s resté sans geste, pour qu'aucun plan ne soit immobile.
    Le nombre de gestes marqués suit le rythme mesuré sur les Shorts viraux de la chaîne."""
    cles = {str(c).lower() for c in cles or []}
    net = lambda w: w.strip(".,!?;:«»\"'…").lower()
    budget = max(2, round(par_min * duree / 60))          # nombre de zooms coup de poing permis
    g = []

    def libre(t): return all(abs(t - x["t"]) >= ECART for x in g)

    for p in plans:
        for b in p.get("_bruits") or []:
            if len(b) >= 2 and IMPACTS.search(str(b[1])) and _clip(p, b[0], clips) and libre(b[0]):
                g.append({"t": round(float(b[0]), 2), "fin": round(float(b[0]) + 0.35, 2), "type": "secousse", "force": 1.0})
    for i, p in enumerate(plans[1:], 1):
        avant = [m for m in mots if m["e"] <= p["_debut"] + 0.05]
        if avant and avant[-1]["w"].rstrip("»\" ")[-1:] in "?:…" and _clip(p, p["_debut"] + 0.05, clips) and libre(p["_debut"]):
            g.append({"t": round(p["_debut"], 2), "fin": round(p["_debut"] + 0.45, 2), "type": "dezoom", "force": DEZOOM})
    for m in mots:
        if sum(x["type"] == "punch" for x in g) >= budget: break
        if net(m["w"]) not in cles or not libre(m["s"]): continue
        p = next((q for q in plans if q["_debut"] <= m["s"] < q["_fin"]), None)
        if p is None or not _clip(p, m["s"], clips) or p["_fin"] - m["s"] < 0.5: continue
        g.append({"t": round(m["s"], 2), "fin": round(min(p["_fin"], m["s"] + 1.1), 2), "type": "punch", "force": PUNCH})
    for p in plans:
        for sp in p.get("_sous") or []:
            if not _vrai(sp, clips) or sp["fin"] - sp["debut"] < 3.0: continue
            if any(sp["debut"] - 0.1 <= x["t"] < sp["fin"] for x in g): continue
            g.append({"t": round(sp["debut"], 2), "fin": round(sp["fin"], 2), "type": "lent", "force": LENT})
    return sorted(g, key=lambda x: x["t"])


def etat(gestes, t):
    """(échelle, décalage x, décalage y en pixels) à l'instant t. (1, 0, 0) quand rien ne se passe."""
    for x in gestes:
        if not (x["t"] <= t < x["fin"]): continue
        k, d = t - x["t"], x["fin"] - x["t"]
        if x["type"] == "punch":            # entre en 0,10 s, tient, relâche sur les 0,25 dernières secondes
            a = min(1.0, k / 0.10); r = min(1.0, max(0.0, (x["fin"] - t) / 0.25))
            return 1 + (x["force"] - 1) * a * (r * r * (3 - 2 * r)), 0.0, 0.0
        if x["type"] == "dezoom":           # part serré, s'ouvre vite puis se pose
            q = 1 - k / d
            return 1 + (x["force"] - 1) * q * q * q, 0.0, 0.0
        if x["type"] == "lent":
            return 1 + (x["force"] - 1) * (k / d), 0.0, 0.0
        if x["type"] == "secousse":         # tremblement qui s'éteint ; léger zoom pour ne jamais montrer le bord
            import math
            am = 16 * (1 - k / d) ** 2
            return 1.04, am * math.sin(k * 71), am * math.cos(k * 53)
    return 1.0, 0.0, 0.0


def _bande_nette(bgr):
    """(y0, y1) en pixels de la partie NETTE de l'image : un clip horizontal posé sur un fond flou n'occupe qu'une bande ;
    c'est elle qu'on montre au détecteur, sinon les sujets y sont trop petits pour être vus (essai du 11/12, le chat)."""
    import cv2, numpy as np
    g = cv2.cvtColor(cv2.resize(bgr, (270, 480)), cv2.COLOR_BGR2GRAY)
    r = np.abs(cv2.Laplacian(g, cv2.CV_64F)).mean(1); r = np.convolve(r, np.ones(9) / 9, "same")
    ok = np.where(r > 0.35 * r.max())[0]
    if not len(ok): return 0, bgr.shape[0]
    y0, y1 = int(ok[0] * bgr.shape[0] / 480), int((ok[-1] + 1) * bgr.shape[0] / 480)
    return (y0, y1) if y1 - y0 >= bgr.shape[0] * 0.2 else (0, bgr.shape[0])


def foyer(image):
    """Où zoomer dans une image verticale (RGB) : le visage quand il n'y a qu'une personne ; sinon le MILIEU de tous
    les sujets vus (essai du 11/12 sur les ratons : viser le plus gros poussait le chat hors du cadre) ; sinon un peu
    au-dessus du centre. → (x, y, zoom maximal) : x et y en fractions, gardés loin des bords."""
    try:
        from . import suivi
        bgr = image[:, :, ::-1]; h = bgr.shape[0]
        y0, y1 = _bande_nette(bgr); zone = bgr[y0:y1]; k = (y1 - y0) / h
        d = [b for b in suivi.detecter(zone, 0.3) if int(b[5]) in suivi.VIVANTS and (b[2] - b[0]) * (b[3] - b[1]) < 0.7]
        v = suivi.visages(zone) if len(d) <= 1 else []
        if v: x, y = v[0][0], v[0][1]
        elif d:
            x = (min(b[0] for b in d) + max(b[2] for b in d)) / 2
            y = (min(b[1] for b in d) + max(b[3] for b in d)) / 2
        else: return 0.5, 0.45, 9.0
        y = (y0 + y * (y1 - y0)) / h
        # zoom maximal qui garde TOUS les sujets à l'image (au moins x1,04 pour que le geste se voie)
        large = (max(b[2] for b in d) - min(b[0] for b in d)) if d and not v else 0.3
        return min(0.75, max(0.25, float(x))), min(0.7, max(0.25, float(y))), max(1.04, 0.94 / max(0.3, large))
    except Exception:
        return 0.5, 0.45, 9.0


def appliquer(image, echelle, dx, dy, centre):
    """L'image (tableau RGB) zoomée autour du foyer et décalée ; même taille en sortie."""
    if abs(echelle - 1) < 0.002 and not dx and not dy: return image
    import cv2, numpy as np
    if len(centre) > 2: echelle = min(echelle, centre[2])
    h, w = image.shape[:2]; cx, cy = centre[0] * w, centre[1] * h
    m = np.float32([[echelle, 0, (1 - echelle) * cx + dx], [0, echelle, (1 - echelle) * cy + dy]])
    return cv2.warpAffine(image, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
