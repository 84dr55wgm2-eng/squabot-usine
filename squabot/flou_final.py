"""Grand masque flou sur rendu final : capteur de laboratoire, pas un arbitre.

Les valeurs ci-dessous initialisent le banc ; elles ne sont pas calibrées sur le stock.
Le signal ne distingue pas à lui seul un masque d'une intention de réalisation.
"""
import math

PAS = .125
DUREE_MIN = .5
COLS, ROWS = 18, 32


def zones(im):
    """Plaques rectangulaires à détails localement atténués par rapport à leur couronne."""
    import cv2
    import numpy as np

    g = cv2.resize(im, (COLS * 10, ROWS * 10), interpolation=cv2.INTER_AREA)
    if g.ndim == 3:
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
    g = g.astype(np.float32)
    detail = np.abs(g - cv2.GaussianBlur(g, (0, 0), 1.2))
    def tuiles(a):
        return a.reshape(ROWS, 10, COLS, 10).transpose(0, 2, 1, 3).reshape(ROWS, COLS, 100)

    # Le quantile amortit quelques sous-titres ou détails isolés ; aucun seuil ne suffit seul.
    hf = np.quantile(tuiles(detail), .8, axis=2)
    grossier = np.quantile(tuiles(g), .9, axis=2) - np.quantile(tuiles(g), .1, axis=2)
    if np.quantile(hf, .9) < 5:
        return []
    bas = ((hf < 3.2) & (hf / np.maximum(grossier, 6) < .26)).astype("uint8")
    bas = cv2.morphologyEx(bas, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(bas, connectivity=4)
    out = []
    for x, y, w, h, n in stats[1:]:
        part = w*h/(COLS*ROWS)
        if w < 6 or h < 4 or not .16 <= part <= .86 or n/(w*h) < .80:
            continue
        coeur = hf[y:y+h, x:x+w]
        voisin = np.ones(hf.shape, bool)
        voisin[y:y+h, x:x+w] = False
        anneau = np.zeros(hf.shape, bool)
        anneau[max(y-2, 0):y+h+2, max(x-2, 0):x+w+2] = True
        rive = hf[voisin & anneau]
        if not len(rive) or np.quantile(rive, .6) < max(5, 3*np.median(coeur)):
            continue
        if np.quantile(grossier[y:y+h, x:x+w], .75) < 6:
            continue  # aplats : le capteur ne les identifie pas comme du flou
        out.append({"zone": (x/COLS, y/ROWS, (x+w)/COLS, (y+h)/ROWS),
                    "part": round(part, 4), "ratio": round(float(np.median(coeur)/np.quantile(rive,.6)), 4)})
    return sorted(out, key=lambda a: (-a["part"], a["ratio"]))


def _iou(a, b):
    x,y,X,Y = a
    u,v,U,V = b
    s = max(0, min(X,U)-max(x,u))*max(0, min(Y,V)-max(y,v))
    return s/((X-x)*(Y-y)+(U-u)*(V-v)-s)


def grouper(echantillons, exclus=()):
    """Suit des rectangles proches. Aucun raccord sur un saut de temps ou un changement de plan.

    Fenêtres d'exclusion explicites (fond voulu) en secondes, [début, fin).
    Les temps indiquent les images effectivement observées ; pas d'extrapolation finale.
    """
    actives, finies = [], []
    for t, plan, candidats in echantillons:
        if any(a <= t < b for a, b in exclus):
            candidats = ()
        suivants = []
        for z in candidats:
            matches = [(i, a) for i,a in enumerate(actives)
                       if a["plan"] == plan and 0 < t-a["fin"] <= PAS*1.6
                       and _iou(a["zone"], z["zone"]) >= .70
                       and _iou(a["depart"], z["zone"]) >= .60]
            if matches:
                i,a = max(matches,key=lambda it:_iou(it[1]["zone"], z["zone"]))
                actives.pop(i)
                suivants.append(dict(a, fin=t, images=a["images"]+1, **z))
            else:
                suivants.append(dict(z, debut=t, fin=t, plan=plan, images=1, depart=z["zone"]))
        finies.extend(actives)
        actives = suivants
    finies.extend(actives)
    return [{k:v for k,v in a.items() if k != "depart"} for a in finies
            if a["fin"]-a["debut"] >= DUREE_MIN-1e-6 and a["images"] >= 5]


def analyser(mp4, plans=(), exclus=()):
    """Décode séquentiellement. Retourne aussi les limites, jamais un 'sain' sur fichier illisible."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(str(mp4))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        attendues = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            return {"etat":"non_evaluable", "alertes":[], "images":0}
        n, vus, dernier, prochain, coupe = 0, 0, -1., 0., 0
        precedent = None

        def echantillons():
            nonlocal n, vus, dernier, prochain, precedent, coupe
            while cap.grab():
                n += 1
                t = cap.get(cv2.CAP_PROP_POS_MSEC)/1000
                if not math.isfinite(t) or t <= dernier:
                    raise ValueError("horodatage de décodage absent ou non croissant")
                dernier = t
                if t + .0001 < prochain:
                    continue
                while prochain <= t + .0001:
                    prochain += PAS
                ok, im = cap.retrieve()
                if not ok:
                    raise ValueError("image de contrôle illisible")
                mini = cv2.resize(im, (18,32), interpolation=cv2.INTER_AREA).astype(np.float32)
                if precedent is not None and np.mean(np.abs(mini-precedent)) >= 37:
                    coupe += 1  # protection grossière en l'absence de journal de coupe final
                precedent = mini
                plan = next((i for i, a, b in plans if a <= t < b), None)
                vus += 1
                yield t, (plan, coupe), zones(im)

        try:
            alertes = grouper(echantillons(), exclus)
        except (ValueError, cv2.error):
            return {"etat":"non_evaluable", "alertes":[], "images":vus}
        etat = "observe" if vus >= 5 and (not attendues or n >= attendues-1) else "non_evaluable"
        return {"etat":etat, "alertes":alertes, "images":vus}
    finally:
        cap.release()
