"""Assembleur de perception (10/12, créateur : « chacun voit un bout, personne n'assemble »).

Avant, une IA regardait une planche de vignettes et RACONTAIT le clip : plausible, mais inventé par endroits (but de Mbappé :
« le ballon secoue les filets » alors que la cage est vide à l'image, 3 s de pelouse vide non signalées). Ici, tous les
outils du bot regardent le même clip et leurs réponses sont recoupées :
  1. mesurer()   : sans IA, toutes les demi-secondes — personnes, ballon, taille du sujet, netteté, joueur au sol ;
                   → plans, temps morts, où est l'action, où le ballon est visible. Ce sont des FAITS.
  2. les faits sont donnés à l'IA qui découpe le clip (comprendre.py) : elle n'a plus le droit de les contredire.
  3. corriger()  : la position de l'action et les temps morts du découpage viennent de la mesure, pas de l'IA.
  4. verifier()  : chaque moment fort est relu par DEUX IA de familles différentes, question fermée sur 3 images du moment ;
                   pas d'accord = le moment est rétrogradé et marqué « non vu ».
  5. le gros œil sur carte graphique (calcul/modal_job.py, kaggle/oeil) relit le tout quand la carte est disponible.
"""
import base64, datetime as dt, io, json, re, statistics
from . import suivi

PAS = 0.5
MINI_SUJET = 0.03          # part de la hauteur de l'image en dessous de laquelle une « personne » est un spectateur, pas un sujet
MAX_INSTANTS = 240
PASTILLES = {"sombre": (20, 20, 20), "blanc": (255, 255, 255), "gris": (140, 140, 140), "rouge": (230, 30, 30), "orange": (255, 140, 0),
             "jaune": (255, 225, 0), "vert": (0, 170, 60), "bleu": (40, 90, 255), "violet": (140, 60, 200), "rose": (255, 110, 180)}


def _tuiles(h, l):
    """Clip vertical ou très large : tuiles qui se recouvrent, pour que les petits joueurs d'un plan large restent détectables."""
    if h >= 1.3 * l:
        th = int(h * 0.42); return [(0, y, l, th) for y in (0, (h - th) // 2, h - th)]
    if l >= 1.3 * h:
        tl = int(l * 0.6); return [(0, 0, tl, h), (l - tl, 0, tl, h)]
    return []


def detecter_fin(im):
    """Image entière + tuiles → [(classe, cx, cy, l, h, score)] en fractions de l'image, doublons retirés."""
    H, L = im.shape[:2]
    dets = list(suivi.detecter(im, 0.2))
    for (x, y, l, h) in _tuiles(H, L):
        for d in suivi.detecter(im[y:y + h, x:x + l], 0.25):
            # une boîte collée au bord intérieur d'une tuile est un sujet coupé en deux : l'image entière s'en charge
            if (x > 0 and d[0] < 0.02) or (x + l < L and d[2] > 0.98) or (y > 0 and d[1] < 0.02) or (y + h < H and d[3] > 0.98): continue
            dets.append(((x + d[0] * l) / L, (y + d[1] * h) / H, (x + d[2] * l) / L, (y + d[3] * h) / H, d[4], d[5]))
    garde = []
    for d in sorted(dets, key=lambda z: -z[4]):
        if all(d[5] != g[5] or suivi._iou(d, g) < 0.45 for g in garde): garde.append(d)
    return [(suivi.CLASSES[d[5]], round((d[0] + d[2]) / 2, 3), round((d[1] + d[3]) / 2, 3), round(d[2] - d[0], 3), round(d[3] - d[1], 3),
             round(d[4], 2)) for d in garde]


terrain, sur_terrain = suivi.terrain, suivi.sur_terrain       # pelouse et pieds sur l'herbe : partagés avec le cadrage


def _foyer(pers, ballon):
    """Où est l'action à cet instant : le ballon mène, sinon le groupe le plus dense, sinon le plus grand sujet."""
    if not pers: return ballon[0] if ballon else None
    dens = [(sum(q[3] * q[4] for q in pers if abs(q[1] - d[1]) < 0.18), d) for d in pers]
    m = max(dens, key=lambda z: z[0])[1]; proches = [q for q in pers if abs(q[1] - m[1]) < 0.18]
    g = sum(q[1] * q[3] * q[4] for q in proches) / max(1e-6, sum(q[3] * q[4] for q in proches))
    return round(0.7 * ballon[0] + 0.3 * g, 3) if ballon else round(g, 3)


def _torse(im, d):
    """Couleur du torse d'un sujet, en Lab, pixels de pelouse retirés. → (L, a, b) ou None si la boîte est trop petite."""
    import cv2, numpy as np
    H, L = im.shape[:2]; cx, cy, l, h = d[1], d[2], d[3], d[4]
    z = im[max(0, int((cy - h * 0.32) * H)):int((cy - h * 0.02) * H) + 1, max(0, int((cx - l * 0.22) * L)):int((cx + l * 0.22) * L) + 1]
    if z.size < 36: return None
    hsv = cv2.cvtColor(z, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    px = z.reshape(-1, 3)[~((hsv[:, 0] >= 30) & (hsv[:, 0] <= 90) & (hsv[:, 1] >= 60) & (hsv[:, 2] >= 90))]
    if len(px) < 6: return None
    lab = cv2.cvtColor(np.ascontiguousarray(px).reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3)
    return tuple(round(float(v), 1) for v in np.median(lab, axis=0))


def nom_couleur(lab):
    """Couleur Lab (échelle OpenCV 0-255) → mot simple : sombre, blanc, gris, rouge, orange, jaune, vert, bleu, violet, rose."""
    import cv2, numpy as np
    px = np.uint8([[[min(255, max(0, round(v))) for v in lab]]])
    h, s, v = (int(x) for x in cv2.cvtColor(cv2.cvtColor(px, cv2.COLOR_LAB2BGR), cv2.COLOR_BGR2HSV)[0, 0])
    if v < 95 or (v < 125 and s < 90): return "sombre"
    if s < 45: return "blanc" if v > 165 else "gris"
    for borne, nom in ((9, "rouge"), (22, "orange"), (34, "jaune"), (85, "vert"), (130, "bleu"), (150, "violet"), (169, "rose")):
        if h <= borne: return nom
    return "rouge"


def equipes(couleurs):
    """Deux camps d'après la couleur des torses (2-moyennes en Lab, sans IA). → {"centres", "noms"} ou None quand il n'y a pas
    deux groupes nets (un seul camp à l'image, trop peu de sujets, couleurs trop proches)."""
    import numpy as np
    if len(couleurs) < 12: return None
    X = np.array(couleurs, dtype=float)
    # départ robuste aux intrus (arbitre, gardien) : on coupe en deux le long de l'axe où les couleurs varient le plus
    axe = np.linalg.svd(X - X.mean(0), full_matrices=False)[2][0]; pr = (X - X.mean(0)) @ axe
    c0, c1 = np.median(X[pr <= np.median(pr)], 0), np.median(X[pr > np.median(pr)], 0)
    for _ in range(12):
        e = ((X - c0) ** 2).sum(1) > ((X - c1) ** 2).sum(1)
        if e.all() or not e.any(): return None
        c0, c1 = np.median(X[~e], 0), np.median(X[e], 0)
    if min(e.mean(), 1 - e.mean()) < 0.2 or float(np.sqrt(((c0 - c1) ** 2).sum())) < 28: return None
    noms = [nom_couleur(c0), nom_couleur(c1)]
    if noms[0] == noms[1]: return None
    return {"centres": [[round(float(v), 1) for v in c] for c in (c0, c1)], "noms": noms}


def _camp(lab, eq, loin=48):
    """À quel camp appartient cette couleur de torse ? → nom, ou None (arbitre, gardien, couleur trop loin des deux camps)."""
    if not eq or lab is None: return None
    d = [sum((a - b) ** 2 for a, b in zip(lab, c)) ** 0.5 for c in eq["centres"]]
    k = 0 if d[0] <= d[1] else 1
    return eq["noms"][k] if d[k] < loin and d[k] < 0.75 * d[1 - k] else None


def _porteur(pers, ballon, larg):
    """Indice du sujet dont les pieds sont le plus près du ballon (à moins d'une hauteur de corps), ou None. larg = largeur/hauteur."""
    if not ballon or not pers: return None
    best, bd = None, 1e9
    for k, q in enumerate(pers):
        d = (((ballon[0] - q[1]) * larg) ** 2 + (ballon[1] - (q[2] + q[4] / 2)) ** 2) ** 0.5
        if d < 0.9 * q[4] and d < bd: best, bd = k, d
    return best


def _fixes(inst, bornes, case=0.03):
    """Positions où un « ballon » est détecté sans bouger pendant une bonne partie du clip : c'est un logo incrusté (écusson de
    club, pastille de chaîne), pas un ballon. Fixe = présent dans 25 % des instants ET de part et d'autre d'une coupe, ou 50 %."""
    vus = {}
    for i in inst:
        pl = sum(1 for b in bornes if b <= i["t"])
        for c in {(round(d[1] / case), round(d[2] / case)) for d in i.get("det", []) if d[0] == "ballon"}:
            vus.setdefault(c, []).append(pl)
    n = len(inst)
    return {c for c, pls in vus.items() if len(pls) >= max(4, 0.25 * n) and (len(set(pls)) >= 2 or len(pls) >= 0.5 * n)}


def _placer(i, fixes, case=0.03):
    """Le ballon de cet instant (le plus sûr, près d'un sujet à l'échelle de ce sujet, jamais un logo fixe), puis où est
    l'action et la boîte qui contient les sujets et le ballon (elle sert à zoomer pour le gros œil)."""
    pers = i["_pers"]
    cands = [d for d in i.get("det", []) if d[0] == "ballon" and d[3] < 0.12 and d[5] >= 0.2
             and (round(d[1] / case), round(d[2] / case)) not in fixes
             and any(abs(q[1] - d[1]) < max(0.3, 0.9 * q[3]) and abs(q[2] - d[2]) < max(0.3, 0.9 * q[4]) for q in pers)]
    b = max(cands, key=lambda d: d[5]) if cands else None
    ballon = (b[1], b[2]) if b else None
    i["ballon"] = ballon; i["x"] = _foyer(pers, ballon)
    i["boite"] = ([round(min([q[1] - q[3] / 2 for q in pers] + ([ballon[0]] if ballon else [])), 3),
                   round(min([q[2] - q[4] / 2 for q in pers] + ([ballon[1]] if ballon else [])), 3),
                   round(max([q[1] + q[3] / 2 for q in pers] + ([ballon[0]] if ballon else [])), 3),
                   round(max([q[2] + q[4] / 2 for q in pers] + ([ballon[1]] if ballon else [])), 3)] if pers else None)


def mesurer(mp4, coupes=None, pas=PAS, preuve=None):
    """Tout ce que le bot mesure du clip sans IA. → dict (voir l'en-tête) ou {} si le clip ne s'ouvre pas."""
    import cv2
    cap = cv2.VideoCapture(str(mp4))
    if not cap.isOpened() or suivi._session() is None: return {}
    fps = cap.get(cv2.CAP_PROP_FPS) or 30; duree = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    if duree <= 0: return {}
    pas = max(pas, duree / MAX_INSTANTS)
    inst, t = [], 0.0
    while t < duree:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, im = cap.read()
        if not ok: break
        gris = cv2.cvtColor(cv2.resize(im, (320, int(320 * im.shape[0] / im.shape[1]))), cv2.COLOR_BGR2GRAY)
        det = detecter_fin(im)
        # sujets = personnes, animaux, véhicules (tout sauf le ballon) : un clip de chat ou de course a aussi ses temps morts
        # (but de Mbappé : les spectateurs des tribunes étaient comptés comme des joueurs → jamais de temps mort ; un sujet
        #  fait au moins 3 % de la hauteur de l'image, un spectateur en fait 1 à 2)
        herbe = terrain(im)
        pers = [d for d in det if d[0] != "ballon" and d[5] >= 0.3 and d[4] >= MINI_SUJET and sur_terrain(herbe, d)]
        ballon = None                                           # choisi après la boucle (_placer) : il faut tout le clip pour écarter un logo
        inst.append({"t": round(t, 2), "n": len(pers), "grand": round(max((q[4] for q in pers), default=0), 3),
                     "x": _foyer(pers, ballon), "ballon": ballon,
                     "centre": any(0.12 < q[1] < 0.88 for q in pers),
                     # couché = bien plus large que haut, petit dans l'image, pas coupé par un bord (une webcam n'est pas un tacle)
                     "det": [d for d in det if d[0] == "ballon" or d in pers], "herbe": herbe is not None,
                     "_pers": pers, "_coul": [_torse(im, q) for q in pers], "_larg": im.shape[1] / im.shape[0],
                     "sol": any(q[0] == "personne" and q[5] >= 0.4 and q[3] > 1.5 * q[4] and MINI_SUJET < q[4] < 0.3 and q[2] + q[4] / 2 < 0.96
                                and 0.03 < q[1] - q[3] / 2 and q[1] + q[3] / 2 < 0.97 for q in pers),
                     "net": round(float(cv2.Laplacian(gris, cv2.CV_64F).var()), 1)})
        t += pas
    cap.release()
    if not inst: return {}
    bornes = sorted({0.0} | {round(float(c), 2) for c in (coupes or []) if 0 < float(c) < duree}) + [round(duree, 2)]
    fixes = _fixes(inst, bornes)
    for i in inst: _placer(i, fixes)
    med = statistics.median(i["net"] for i in inst) or 1
    # un clip sans sujet détectable (plat cuisiné, jeu vidéo, paysage) n'a pas de « temps mort » mesurable de cette façon :
    # on ne parle de vide que si un sujet est au centre de l'image au moins la moitié du temps
    habite = sum(i["centre"] for i in inst) >= 0.5 * len(inst)
    for i in inst:
        i["flou"] = i["net"] < 0.4 * med
        i["vide"] = habite and (i["n"] == 0 or not i["centre"] or (i["flou"] and i["n"] <= 1 and not i["ballon"]))

    def suites(cle, mini):
        out, a = [], None
        for i in inst + [{"t": inst[-1]["t"] + pas, cle: False}]:
            if i[cle] and a is None: a = i["t"]
            elif not i[cle] and a is not None:
                if i["t"] - a >= mini: out.append([round(a, 1), round(i["t"], 1)])
                a = None
        return out
    for i in inst: i["a_ballon"] = bool(i["ballon"])
    # les deux camps, à la couleur du maillot, puis qui a le ballon à chaque instant (créateur, but de Mbappé : le gros œil
    # inversait le porteur du ballon et inventait un « maillot blanc »)
    # deux camps n'ont de sens que là où plusieurs sujets se partagent l'image (match) : jamais sur un clip à un personnage
    eq = equipes([c for i in inst if i["grand"] < 0.45 and i["n"] >= 3 for c in i["_coul"] if c])
    for i in inst:
        i["_eqs"] = [_camp(c, eq) for c in i["_coul"]]
        k = _porteur(i["_pers"], i["ballon"], i["_larg"]); i["_port"] = k
        i["balle"] = i["_eqs"][k] if k is not None else None
    plans = []
    for de, a in zip(bornes, bornes[1:]):
        lot = [i for i in inst if de <= i["t"] < a]
        if not lot: continue
        g = statistics.median(i["grand"] for i in lot); xs = [i["x"] for i in lot if i["x"] is not None]
        plans.append({"de": de, "a": a, "cadre": "serre" if g >= 0.45 else "moyen" if g >= 0.2 else "large",
                      "personnes": round(statistics.median(i["n"] for i in lot)), "x": round(statistics.median(xs), 2) if xs else None,
                      "ballon_part": round(sum(i["a_ballon"] for i in lot) / len(lot), 2),
                      "vide_part": round(sum(i["vide"] for i in lot) / len(lot), 2)})
    for pl in plans:                     # « au sol » n'a de sens que sur un plan large ou moyen (terrain, rue), pas sur un gros plan ou une webcam
        if pl["cadre"] == "serre":
            for i in inst:
                if pl["de"] <= i["t"] < pl["a"]: i["sol"] = False
    fin = [i for i in inst if i["t"] >= duree - 2.0]
    p = {"duree": round(duree, 1), "pas": round(pas, 2), "habite": habite, "instants": inst, "plans": plans,
         "temps_morts": suites("vide", 1.0), "au_sol": [i["t"] for i in inst if i["sol"]],
         "ballon": {"vu": suites("a_ballon", pas), "part": round(sum(i["a_ballon"] for i in inst) / len(inst), 2),
                    "fin": any(i["a_ballon"] for i in fin)}}
    if eq:
        p["equipes"] = eq["noms"]; p["possession"] = {}
        for nom in eq["noms"]:
            for i in inst: i["_b"] = i["balle"] == nom
            p["possession"][nom] = suites("_b", pas)
        for i in inst: i.pop("_b", None)
    p["faits"] = faits(p)
    if preuve:
        try: planche_preuve(mp4, p, preuve)
        except Exception as e: print("  perception : planche de preuve impossible", str(e)[:100], flush=True)
    for i in inst:
        for cle in ("det", "_pers", "_coul", "_larg", "_eqs", "_port"): i.pop(cle, None)
    p["terrain"] = sum(i.pop("herbe", False) for i in inst) >= 0.5 * len(inst)
    return p


def planche_preuve(mp4, p, sortie, cote=300):
    """Ce que le détecteur a vu, dessiné sur les images (1 par seconde) : sujets en vert, ballon en jaune, « au sol » en rouge,
    bandeau rouge sur les instants vides. C'est la preuve qu'on montre au créateur : le bot voit-il ce qu'un humain voit ?"""
    import cv2
    from PIL import Image, ImageDraw
    cap = cv2.VideoCapture(str(mp4)); vign = []
    pas_im = max(1, round(1.0 / p["pas"])) * max(1, len(p["instants"]) // (40 * max(1, round(1.0 / p["pas"]))) + 0)
    for i in p["instants"][::pas_im][:40]:
        cap.set(cv2.CAP_PROP_POS_MSEC, i["t"] * 1000); ok, fr = cap.read()
        if not ok: continue
        im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)); im.thumbnail((cote, cote)); L, H = im.size; dr = ImageDraw.Draw(im)
        for (cl, cx, cy, l, h, sc) in i.get("det", []):
            if cl == "ballon":
                retenu = i["ballon"] and abs(i["ballon"][0] - cx) < 1e-6 and abs(i["ballon"][1] - cy) < 1e-6
                dr.rectangle([(cx - l / 2) * L, (cy - h / 2) * H, (cx + l / 2) * L, (cy + h / 2) * H], outline=(255, 230, 0) if retenu else (120, 120, 120), width=2)
        for k, (cl, cx, cy, l, h, sc) in enumerate(i.get("_pers", [])):
            coul = (255, 40, 40) if (cl == "personne" and l > 1.5 * h and h < 0.3) else (0, 255, 90)
            x0, y0, x1, y1 = (cx - l / 2) * L, (cy - h / 2) * H, (cx + l / 2) * L, (cy + h / 2) * H
            dr.rectangle([x0, y0, x1, y1], outline=coul, width=2)
            camp = (i.get("_eqs") or [None] * (k + 1))[k]
            if camp:                                           # pastille de la couleur du camp, au-dessus de la boîte
                dr.rectangle([x0, y0 - 9, x0 + 8, y0 - 1], fill=PASTILLES.get(camp, (128, 128, 128)), outline=(255, 255, 255))
            if i.get("_port") == k: dr.rectangle([x0 - 3, y0 - 3, x1 + 3, y1 + 3], outline=(255, 255, 255), width=1)
        if i["x"] is not None: dr.line([i["x"] * L, 0, i["x"] * L, H], fill=(0, 200, 255), width=1)
        c = Image.new("RGB", (cote, cote + 26), (150, 20, 20) if i["vide"] else (0, 0, 0)); c.paste(im, ((cote - L) // 2, 26))
        ImageDraw.Draw(c).text((6, 6), f"{i['t']:g} s  {i['n']} sujet(s)" + ("  VIDE" if i["vide"] else "") + ("  ballon" if i["ballon"] else "") + (f" → {i['balle']}" if i.get("balle") else ""), fill=(255, 255, 255))
        vign.append(c)
    cap.release()
    if not vign: return
    P = Image.new("RGB", (cote * 8, (cote + 26) * (-(-len(vign) // 8))))
    for k, v in enumerate(vign): P.paste(v, ((k % 8) * cote, (k // 8) * (cote + 26)))
    P.save(str(sortie), "JPEG", quality=80)


def faits(p):
    """Les mesures en phrases minutées : ce que l'IA qui découpe n'a pas le droit de contredire."""
    L = []
    if not p.get("habite"): L.append("aucun sujet (personne, animal, véhicule) détecté de façon suivie : temps morts non mesurés sur ce clip")
    for pl in p.get("plans", []):
        if not p.get("habite"): break
        s = f"{pl['de']:g}–{pl['a']:g} s : plan {pl['cadre']}, {pl['personnes']} sujet(s) à l'image"
        if pl["x"] is not None: s += f", action vers x={pl['x']}"
        L.append(s)
    for de, a in p.get("temps_morts", []):
        L.append(f"{de:g}–{a:g} s : TEMPS MORT mesuré (personne d'important à l'image ou image floue : mouvement de caméra) — à couper")
    if p.get("equipes"):
        L.append("deux camps mesurés à la couleur du maillot : " + " et ".join(p["equipes"])
                 + " — désigne les joueurs par ces deux couleurs seulement, n'en invente aucune autre")
        for nom, v in (p.get("possession") or {}).items():
            if v: L.append(f"ballon aux pieds du camp {nom} à : " + ", ".join(f"{de:g}–{a:g} s" for de, a in v[:10]))
    if p.get("au_sol"): L.append("personne au sol ou couchée à : " + ", ".join(f"{t:g} s" for t in p["au_sol"][:12]))
    b = p.get("ballon") or {}
    if b.get("vu"):
        L.append("ballon détecté à : " + ", ".join(f"{de:g}–{a:g} s" for de, a in b["vu"][:12]))
        if not b.get("fin"): L.append("ballon NON détecté dans les 2 dernières secondes : ne dis pas où il finit si tu ne le vois pas")
    return L


def corriger(c, p):
    """La mesure passe avant l'IA : position de l'action, temps morts, ballon visible, joueur au sol, moment par moment."""
    if not p or not isinstance(c, dict): return c
    inst = p.get("instants") or []
    for m in c.get("moments") or []:
        try: de, a = float(m.get("de")), float(m.get("a"))
        except (TypeError, ValueError): continue
        lot = [i for i in inst if de - 0.01 <= i["t"] < max(a, de + p["pas"])]
        if not lot: continue
        xs = [i["x"] for i in lot if i["x"] is not None]
        if xs: m["ou_x"] = round(statistics.median(xs), 2); m["ou_x_mesure"] = True
        m["ballon_vu"] = round(sum(bool(i["ballon"]) for i in lot) / len(lot), 2)
        if any(i["sol"] for i in lot): m["au_sol"] = True
        camps = [i["balle"] for i in lot if i.get("balle")]
        if camps:
            m["balle"] = max(set(camps), key=camps.count)
            autre = next((e for e in (p.get("equipes") or []) if e != m["balle"]), None)
            if autre and camps.count(m["balle"]) >= 2 and re.search(rf"en {autre}\w* (?:dribble|conduit|contrôle|garde|porte|avance avec)", str(m.get("quoi", "")), re.I):
                m["porteur_conteste"] = True
                c.setdefault("pieges", []).append(f"{de:g}–{a:g} s : la mesure voit le ballon aux pieds du camp {m['balle']}, "
                                                  f"le récit le donne au camp {autre} — se fier à la mesure")
        if statistics.median(i.get("grand") or 0 for i in lot) < 0.2:      # plan large : un numéro de maillot n'est pas lisible
            for cle in ("quoi", "qui"):
                if isinstance(m.get(cle), str): m[cle] = sans_numeros(m[cle])
        if sum(i["vide"] for i in lot) / len(lot) >= 0.6:
            m["temps_mort"] = True; m["importance"] = 1; m["ne_pas_couper"] = False; m["vo"] = False
    if p.get("temps_morts"):
        c["temps_morts"] = p["temps_morts"]
        c.setdefault("pieges", [])
        c["pieges"] += [f"{de:g}–{a:g} s : temps mort mesuré, rien à montrer — couper" for de, a in p["temps_morts"]]
    # mémoire visuelle horodatée, compacte : [t, sujets, taille du plus grand, x de l'action, ballon, au sol, flou, vide]
    c["mesures"] = {"faits": p.get("faits", []), "plans": p.get("plans", []), "ballon": p.get("ballon", {}),
                    "equipes": p.get("equipes"), "possession": p.get("possession"),
                    "instants": [[i["t"], i.get("n"), i.get("grand"), i.get("x"), int(bool(i.get("ballon"))), int(i.get("sol", 0)), int(i.get("flou", 0)), int(i.get("vide", 0))] for i in inst]}
    return c


def bande(mp4, de, a, hauteur=520):
    """3 images du moment (début, milieu, fin), côte à côte, minutées → JPEG base64."""
    import cv2
    from PIL import Image, ImageDraw
    cap = cv2.VideoCapture(str(mp4)); ims = []
    for k in (0.12, 0.5, 0.88):
        t = de + (a - de) * k
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: continue
        im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)); im = im.resize((max(1, int(im.width * hauteur / im.height)), hauteur))
        ImageDraw.Draw(im).text((8, 8), f"{t:.1f} s", fill=(255, 230, 0)); ims.append(im)
    cap.release()
    if not ims: return ""
    P = Image.new("RGB", (sum(i.width for i in ims) + 8 * (len(ims) - 1), hauteur)); x = 0
    for i in ims: P.paste(i, (x, 0)); x += i.width + 8
    b = io.BytesIO(); P.save(b, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def _oeil(image, question, sans=None):
    """Une IA distante qui voit répond en JSON. → (dict ou None, qui)."""
    from .llm import demander, extraire_json
    try:
        rep, qui = demander([{"role": "user", "content": [{"type": "text", "text": question},
                                                           {"type": "image_url", "image_url": {"url": image}}]}],
                            json_attendu=True, vision=True, temperature=0.1, max_tokens=500, leger=True, sans=sans)
        if qui.startswith("local"): return None, qui
        d = extraire_json(rep)
        return (d if isinstance(d, dict) and d.get("vu") else None), qui
    except Exception as e:
        print("  perception : œil indisponible", str(e)[:90], flush=True); return None, ""


def verdict(r1, r2):
    """Deux yeux → 'confirme' (deux oui), 'conteste' (un non), 'partiel', 'un_seul_oeil', ou 'inconnu' (personne n'a répondu)."""
    v = [str(r.get("vu", "")).lower()[:3] for r in (r1, r2) if r]
    if not v: return "inconnu"
    if "non" in v: return "conteste"
    if len(v) == 1: return "un_seul_oeil" if v[0] == "oui" else "partiel"
    return "confirme" if v == ["oui", "oui"] else "partiel"


def verifier(mp4, c, maxi=5):
    """Les moments forts du découpage sont relus par deux IA de familles différentes, question fermée sur 3 images."""
    from . import recette
    forts = [m for m in (c.get("moments") or []) if isinstance(m, dict) and not m.get("temps_mort")
             and (m.get("importance") or 0) >= 4 and m.get("quoi")]
    forts = sorted(forts, key=lambda m: -(m.get("importance") or 0))[:maxi]
    q0 = recette.texte("perception.QUESTION")
    def _relire(m):
        try: img = bande(mp4, float(m["de"]), float(m["a"]))
        except Exception: img = ""
        if not img: return None
        mesure = "ballon détecté par la mesure" if m.get("ballon_vu") else "ballon NON détecté par la mesure sur ce passage"
        q = q0.format(quoi=str(m["quoi"])[:400], mesure=mesure)
        r1, qui1 = _oeil(img, q)
        r2, qui2 = _oeil(img, q, sans=[qui1.split("/")[0]]) if qui1 else (None, "")
        return r1, qui1, r2, qui2
    # 11/12 (mesuré : 17 min d'un passage de 82 min à relire les moments un par un) : les moments sont relus en même
    # temps (3 à la fois, ce sont des appels réseau) ; les résultats sont appliqués dans l'ordre, comme avant.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as ex: relus = list(ex.map(_relire, forts))
    for m, rel in zip(forts, relus):
        if rel is None: continue
        r1, qui1, r2, qui2 = rel
        v = verdict(r1, r2); m["verifie"] = v; m["yeux"] = [x for x in (qui1, qui2) if x]
        pas_vu = next((str(r.get("pas_vu") or "") for r in (r1, r2) if r and str(r.get("pas_vu") or "").strip(" -.")), "")
        vois = next((str(r.get("vois") or "") for r in (r1, r2) if r and r.get("vois")), "")
        if v == "conteste":
            m["quoi_ia"] = m["quoi"]; m["quoi"] = (vois or m["quoi"])[:300]
            m["importance"] = min(int(m.get("importance") or 2), 2); m["ne_pas_couper"] = False
        if m.get("au_sol") and re.search(r"sol|terre|couch|tomb|allong", pas_vu, re.I): pas_vu = ""     # la mesure l'a vu : elle prime
        if v in ("conteste", "partiel") and pas_vu: m["non_vu"] = pas_vu[:200]
        if v in ("conteste", "partiel") and pas_vu: retenir(m.get("quoi_ia") or m["quoi"], pas_vu, v)
        print(f"  perception : {m['de']}-{m['a']} s → {v} ({', '.join(m['yeux'])})", flush=True)
    c["verification"] = {v: sum(1 for m in forts if m.get("verifie") == v) for v in ("confirme", "partiel", "conteste", "un_seul_oeil", "inconnu")}
    return c


def minutage_faux(mp4, c):
    """10/12 (biryani de 166 s : une IA de secours avait découpé le clip de 0 à 589 s, par tranches égales de 34,6 s — elle
    comptait les vignettes, pas les secondes — et le rédacteur recevait ce découpage comme « vu en entier avec le son »).
    Un découpage dont les moments dépassent la durée du clip est faux : on le dit, on ne le garde pas. → raison ou None."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(mp4))
        duree = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 25); cap.release()
        fins = [float(m.get("a") or m.get("de") or 0) for m in c.get("moments") or [] if isinstance(m, dict)]
    except Exception:
        return None
    if duree <= 0 or not fins: return None
    if max(fins) > duree * 1.15 + 1: return f"découpage jusqu'à {max(fins):g} s pour un clip de {duree:.0f} s"
    return None


def assembler(mp4, c, p):
    """Découpage de l'IA + mesures + double vérification = ce que le bot a vraiment vu."""
    if not isinstance(c, dict) or c.get("erreur"): return c
    faux = minutage_faux(mp4, c)
    if faux:
        print(f"  perception : {faux} ({c.get('modele', '?')}) : découpage refusé", flush=True)
        return {"erreur": f"minutage faux : {faux}", "modele": c.get("modele")}
    try: c = corriger(c, p)
    except Exception as e: print("  perception : correction impossible", str(e)[:100], flush=True)
    try: c = verifier(mp4, c)
    except Exception as e: print("  perception : vérification impossible", str(e)[:100], flush=True)
    return c


def eviter_temps_morts(debut, duree, temps_morts, duree_clip=None, tolere=0.6):
    """Le passage [debut, debut+duree] d'un clip ne doit pas montrer un temps mort mesuré (créateur, but de Mbappé : « 2 s creuses
    pendant le mouvement de caméra »). → nouveau début : après le temps mort s'il tombe au début du passage, sinon le passage
    est reculé pour finir quand le temps mort commence ; inchangé s'il n'y a pas de place ou pas de recouvrement."""
    try: debut, duree = float(debut), float(duree)
    except (TypeError, ValueError): return debut
    for de, a in sorted(temps_morts or []):
        commun = min(debut + duree, a) - max(debut, de)
        if commun <= tolere: continue
        if de - debut < 1.2:                                   # le temps mort est au début du passage : on démarre juste après
            if duree_clip is None or a + min(duree, 1.5) <= duree_clip: return round(a, 2)
        elif de - duree >= 0: return round(de - duree, 2)      # il est à la fin : le passage s'arrête quand il commence
        elif duree_clip is None or a + min(duree, 1.5) <= duree_clip: return round(a, 2)
    return debut


# ── Apprentissage continu (10/12, créateur : « faut que le bot apprenne en continu pour un jour faire sans ») ──────────────
# Chaque fois que deux yeux contredisent le récit d'une IA, l'erreur est gardée. Les erreurs les plus fréquentes sont redonnées
# à l'IA au clip suivant (« ne refais pas ça »), et serviront d'exemples pour entraîner nos propres petits modèles.
def _exemples():
    from . import config
    return config.RACINE / "data" / "analyse" / "perception_exemples.jsonl"


def retenir(affirme, pas_vu, verdict_):
    try:
        f = _exemples(); f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as o:
            o.write(json.dumps({"quand": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "affirme": str(affirme)[:300],
                                "pas_vu": str(pas_vu)[:200], "verdict": verdict_}, ensure_ascii=False) + "\n")
    except Exception as e: print("  perception : erreur non retenue", str(e)[:80], flush=True)


def erreurs_passees(n=6):
    """Les dernières choses qu'une IA a affirmées sans qu'elles se voient à l'image (une par formulation)."""
    try: L = [json.loads(l) for l in _exemples().read_text().splitlines() if l.strip()]
    except Exception: return []
    out, vus = [], set()
    for e in reversed(L):
        cle = re.sub(r"[^a-zàâçéèêëîïôûù ]", "", str(e.get("pas_vu", "")).lower())[:40]
        if not cle or cle in vus: continue
        vus.add(cle); out.append(f"affirmé « {str(e.get('affirme', ''))[:110]} » alors que ne se voyait pas : {str(e.get('pas_vu', ''))[:110]}")
        if len(out) >= n: break
    return out


def segments(p, maxi=14, long_max=3.0):
    """Le clip découpé en passages courts à faire regarder un par un : bornes = plans, temps morts, chutes ; 3 s au plus chacun."""
    if not p or not p.get("plans"): return []
    bornes = {0.0, float(p["duree"])}
    for pl in p["plans"]: bornes |= {float(pl["de"]), float(pl["a"])}
    for de, a in p.get("temps_morts", []): bornes |= {float(de), float(a)}
    bornes = sorted(b for b in bornes if 0 <= b <= p["duree"])
    morts = [tuple(x) for x in p.get("temps_morts", [])]
    out = []
    for de, a in zip(bornes, bornes[1:]):
        if a - de < 0.4 or any(de >= m0 - 0.01 and a <= m1 + 0.01 for m0, m1 in morts): continue
        n = max(1, round((a - de) / long_max + 0.35))
        for k in range(n): out.append([round(de + (a - de) * k / n, 2), round(de + (a - de) * (k + 1) / n, 2)])
    while len(out) > maxi:                                    # clip long : on fusionne les deux passages voisins les plus courts
        k = min(range(len(out) - 1), key=lambda i: out[i + 1][1] - out[i][0])
        out[k:k + 2] = [[out[k][0], out[k + 1][1]]]
    return out


def faits_du_passage(p, de, a):
    """Ce que la mesure sait de ce passage, en une ligne, pour la question posée au gros œil."""
    lot = [i for i in p.get("instants", []) if de - 0.01 <= i["t"] < a]
    if not lot: return "aucune mesure"
    L = [f"{round(statistics.median(i['n'] for i in lot))} sujet(s) détecté(s)"]
    L.append("ballon détecté" if any(i["ballon"] for i in lot) else "ballon non détecté")
    if any(i["sol"] for i in lot): L.append("une personne au sol")
    pl = next((x for x in p.get("plans", []) if x["de"] <= de < x["a"]), None)
    if pl: L.append(f"plan {pl['cadre']}")
    if p.get("equipes"):
        L.append("deux camps : " + " et ".join(p["equipes"]))
        camps = [i["balle"] for i in lot if i.get("balle")]
        if camps: L.append("ballon aux pieds du camp " + max(set(camps), key=camps.count))
    return ", ".join(L)


OUI_NON = ("ballon", "tir", "ballon_dans_le_but", "gardien", "celebration")


def recouper(fiche, brut, p, de, a):
    """La réponse du gros œil sur un passage (JSON à champs fermés) recoupée champ par champ avec les mesures. → fiche sûre :
    {"de", "a", "description", "porteur", "porteur_source" (mesuré | vu, non mesuré | inconnu), "action", "chute", "numeros", …}.
    La mesure prime toujours : porteur du ballon, joueur au sol ; un numéro ne survit que sur un plan serré."""
    f = fiche if isinstance(fiche, dict) else {}
    lot = [i for i in p.get("instants", []) if de - 0.01 <= i["t"] < a]
    pl = next((x for x in p.get("plans", []) if x["de"] <= de < x["a"]), None)
    serre = bool(pl and pl["cadre"] == "serre")
    desc = str(f.get("description") or brut or "").strip()[:400]
    out = {"de": de, "a": a, "description": desc if serre else sans_numeros(desc)}
    camps = [i["balle"] for i in lot if i.get("balle")]
    vu = str(f.get("porteur") or "").strip().lower()
    eq = [e for e in (p.get("equipes") or [])]
    vu_camp = next((e for e in eq if e in vu), None)
    if camps:
        out["porteur"] = max(set(camps), key=camps.count); out["porteur_source"] = "mesuré"
        if vu_camp and vu_camp != out["porteur"]: out["porteur_vu"] = vu_camp        # l'œil s'est trompé : gardé pour apprendre
    elif vu_camp: out["porteur"] = vu_camp; out["porteur_source"] = "vu, non mesuré"
    else: out["porteur"] = "aucun" if "aucun" in vu else "incertain"; out["porteur_source"] = "inconnu"
    out["action"] = str(f.get("action") or "autre").strip().lower()[:30]
    if out["action"] == "dribble" and out.get("porteur_vu"): out["action"] = "duel"   # il a décrit le dribble du mauvais camp
    chute = str(f.get("chute") or "non").strip().lower()[:30]
    sol = any(i.get("sol") for i in lot)
    out["chute"] = (chute if chute not in ("non", "", "aucun", "aucune") else "oui") + " (mesurée)" if sol else chute
    num = str(f.get("numeros") or "aucun").strip()[:80]
    out["numeros"] = num if serre and re.search(r"\d", num) else "aucun"
    for cle in OUI_NON:
        v = str(f.get(cle) or "incertain").strip().lower()
        out[cle] = "oui" if v.startswith("oui") else "non" if v.startswith("non") else "incertain"
    if any(i.get("ballon") for i in lot): out["ballon"] = "oui"                      # le détecteur l'a vu
    return out


def enchainer(fiches, p):
    """Recoupe les fiches entre elles : un « tir » juste avant un TEMPS MORT (la caméra balaie le terrain pour suivre le ballon)
    alors que le clip continue n'est pas un tir, c'est une longue passe ou un dégagement (but de Mbappé, 4,5 s : la relance
    du défenseur était décrite comme un tir vers la cage)."""
    morts = [tuple(x) for x in (p.get("temps_morts") or [])]
    # 12/12 (essai réel de Qwen4 : le même joueur lu « numéro 15 » puis « numéro 13 » d'un passage à l'autre) : un numéro de
    # maillot lu dans UN SEUL passage n'est pas repris ; il faut qu'au moins deux passages le lisent pareil.
    lus = [set(re.findall(r"\d{1,2}", str(f.get("numeros") or ""))) | {m for m in re.findall(r"(?:#|n°|nº|num[ée]ro)\s*(\d{1,2})", str(f.get("description") or ""), re.I)}
           for f in fiches]
    surs = {n for n in set().union(*lus) if sum(n in l for l in lus) >= 2} if lus else set()
    for f, l in zip(fiches, lus):
        if l - surs:
            garde = [n for n in re.findall(r"\d{1,2}", str(f.get("numeros") or "")) if n in surs]
            f["numeros"] = ", ".join(garde) if garde else "aucun"
            f["description"] = re.sub(r"\s{2,}", " ", NUMERO_UN.sub(lambda m: m.group(0) if m.group(1) in surs else " ", str(f.get("description") or ""))).replace(" ,", ",").strip()
    for k, f in enumerate(fiches):
        if f.get("action") == "tir" and f.get("ballon_dans_le_but") != "oui" and k < len(fiches) - 1 \
           and any(abs(m0 - f["a"]) <= 0.6 for m0, _ in morts):
            f["action"] = "longue passe ou dégagement (la caméra suit le ballon, le jeu continue)"; f["tir"] = "non"
            f["description"] = re.sub(r"\btire?\b[^.,;]*", "envoie le ballon loin devant", f["description"], count=1, flags=re.I)
    return fiches


def ligne_passage(f):
    """Une fiche recoupée → la ligne donnée à l'IA qui écrit le découpage."""
    vis = ", ".join(f"{c.replace('_', ' ')} {f[c]}" for c in OUI_NON)
    return (f"{f['de']:g}–{f['a']:g} s : {f['description']} | porteur du ballon : {f['porteur']} ({f['porteur_source']}) | "
            f"action : {f['action']} | chute : {f['chute']} | numéros : {f['numeros']} | visible : {vis}")


def zone_du_passage(p, de, a, marge=0.07, mini=(0.45, 0.3)):
    """Où le gros œil doit regarder pendant ce passage : la boîte qui contient les sujets et le ballon, élargie, en fractions
    de l'image [x0, y0, x1, y1]. None si rien n'est mesuré ou si la zone couvre déjà presque toute l'image (zoom inutile)."""
    b = [i["boite"] for i in p.get("instants", []) if de - 0.01 <= i["t"] < a and i.get("boite")]
    if not b: return None
    x0, y0, x1, y1 = min(z[0] for z in b) - marge, min(z[1] for z in b) - marge, max(z[2] for z in b) + marge, max(z[3] for z in b) + marge
    for k, (lo, hi, m) in enumerate(((x0, x1, mini[0]), (y0, y1, mini[1]))):          # jamais plus serré que le minimum
        if hi - lo < m:
            c = (lo + hi) / 2; lo, hi = c - m / 2, c + m / 2
        if lo < 0: lo, hi = 0.0, min(1.0, hi - lo)
        if hi > 1: lo, hi = max(0.0, lo - (hi - 1)), 1.0
        if k == 0: x0, x1 = lo, hi
        else: y0, y1 = lo, hi
    if (x1 - x0) * (y1 - y0) > 0.72: return None
    return [round(v, 3) for v in (x0, y0, x1, y1)]


NUMERO = re.compile(r"\s*[\(\[]?\s*(?:#|n°|nº|numéro|numero|num\.?)\s*\d{1,2}(?:\s+(?:visible|lisible))?\s*[\)\]]?", re.I)


NUMERO_UN = re.compile(r"\s*[\(\[]?\s*(?:portant\s+le\s+|avec\s+le\s+|au\s+)?(?:#|n°|nº|numéro|numero|num\.?)\s*(\d{1,2})\s*[\)\]]?", re.I)


def sans_numeros(texte):
    """Retire les numéros de maillot d'un texte : sur un plan large, un joueur fait 20 pixels de haut, son numéro est une invention."""
    return re.sub(r"\s{2,}", " ", NUMERO.sub(" ", str(texte))).replace(" ,", ",").replace(" .", ".").strip()
