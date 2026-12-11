"""Mémoire d'objet (11/12, créateur : « il n'est pas assez intelligent pour comprendre que l'action se passe derrière le
joueur, que le ballon est derrière le joueur »).

Le suivi voyait ou ne voyait pas. Ici, un objet qu'on ne voit plus N'A PAS DISPARU : il garde une identité, une vitesse et
un état, jusqu'à preuve du contraire.
  visible     — le détecteur le voit ;
  cache       — il est passé derrière un autre sujet (on sait lequel) : il se déplace AVEC lui tant qu'il reste caché ;
  hors        — il est sorti du cadre (il allait vers le bord) ;
  incertain   — on ne le voit plus et rien ne l'explique : position prévue par sa vitesse, zone probable qui grandit ;
  perdu       — trop longtemps sans nouvelle : on arrête de le supposer quelque part.
Idées reprises (jamais le code) : la prévision à vitesse amortie et la zone qui grandit pendant l'absence viennent du filtre
de Kalman des suiveurs SORT ; le recalage sur la dernière observation réelle plutôt que sur la prévision vient d'OC-SORT ;
le rattachement à celui qui cache est à nous. Aucun modèle : des mesures sur les pistes déjà calculées (0 ms de plus)."""
import math


def ressemble(a, b):
    """0-1 : part commune de deux signatures de couleur (suivi.allure). None si l'une manque."""
    if not a or not b: return None
    return sum(min(x, y) for x, y in zip(a, b))

PATIENCE = {"ballon": 2.5}        # secondes sans le voir avant « perdu » ; un ballon est souvent caché plus longtemps
PATIENCE_DEFAUT = 1.5
FREIN = 0.3                       # secondes : la vitesse prévue s'éteint (un objet caché ne file pas tout droit pour toujours)
SEUIL_CHEMIN = 0.06               # en dessous de 6 % de l'image parcourus, le sujet est considéré immobile
NET = 10                          # le déplacement doit valoir 10 fois le tremblement des boîtes pour qu'on croie à une vitesse
PETIT = 0.0                       # mesuré le 11/12 : déplacer un petit objet avec son porteur faisait PIRE que le laisser à sa dernière place (0,041 contre 0,030) → éteint ; on garde seulement « caché derrière qui »
PRES = 0.75                       # recollage : la piste neuve naît à moins de 0,75 fois la taille de l'objet de sa place supposée
DIFFERENT = 0.5                   # en dessous, les couleurs disent que ce n'est pas le même sujet (mesuré : 0,53 entre deux joueurs, 0,72 pour le même)
MEME = 0.62                       # au-dessus, les couleurs peuvent confirmer un recollage plus lointain
BORD = 0.04                       # à moins de 4 % d'un bord et en route vers lui : il sort du cadre
VISIBLE, CACHE, HORS, INCERTAIN, PERDU = "visible", "cache", "hors", "incertain", "perdu"


def vitesse(points):
    """Vitesse (vx, vy) en fractions d'image par seconde, sur les dernières observations (0,6 s au plus). Moindres carrés :
    une détection qui tremble ne fait pas partir la prévision de travers."""
    pts = [p for p in points if points[-1][0] - p[0] <= 0.6][-5:]
    if len(pts) < 2: return 0.0, 0.0
    tm = sum(p[0] for p in pts) / len(pts); d = sum((p[0] - tm) ** 2 for p in pts)
    if d < 1e-9: return 0.0, 0.0
    xm = sum(p[1] for p in pts) / len(pts); ym = sum(p[2] for p in pts) / len(pts)
    vx, vy = sum((p[0] - tm) * (p[1] - xm) for p in pts) / d, sum((p[0] - tm) * (p[2] - ym) for p in pts) / d
    # mesuré sur le banc : une boîte qui tremble sur un sujet immobile donnait une fausse vitesse, et la prévision partait
    # de travers. On ne croit une vitesse que si le déplacement dépasse nettement le tremblement autour de la droite.
    bruit = math.sqrt(sum((p[1] - xm - vx * (p[0] - tm)) ** 2 + (p[2] - ym - vy * (p[0] - tm)) ** 2 for p in pts) / len(pts))
    chemin = math.hypot(vx, vy) * (pts[-1][0] - pts[0][0])
    if len(pts) < 3 or chemin < max(SEUIL_CHEMIN, NET * bruit): return 0.0, 0.0
    return vx, vy


def prevoir(dernier, v, dt):
    """Où est l'objet `dt` secondes après sa dernière observation : il continue sur sa lancée, de moins en moins vite.
    → (x, y, rayon de la zone probable). Le rayon part de la taille de l'objet et grandit avec le temps et la vitesse."""
    k = FREIN * (1 - math.exp(-dt / FREIN))                      # chemin parcouru à vitesse qui s'éteint
    x, y = dernier[1] + v[0] * k, dernier[2] + v[1] * k
    rayon = max(dernier[3], dernier[4]) / 2 + (0.04 + 0.5 * math.hypot(*v)) * dt
    return x, y, rayon


def _contient(q, x, y, marge=0.02):
    return abs(x - q[1]) <= q[3] / 2 + marge and abs(y - q[2]) <= q[4] / 2 + marge


def _devant(q, p):
    """q peut-il cacher p ? Il est nettement plus gros, ou ses pieds sont plus bas dans l'image (plus près de la caméra)."""
    return q[3] * q[4] > 1.5 * p[3] * p[4] or q[2] + q[4] / 2 > p[2] + p[4] / 2 + 0.01


def coupes(s):
    """Instants où le plan change : presque tous les objets suivis disparaissent d'un coup et d'autres naissent. La mémoire
    ne traverse JAMAIS un changement de plan (vu sur le banc : un joueur « retrouvé » sous les traits de l'arbitre du plan
    suivant). → ensemble des instants qui OUVRENT un nouveau plan."""
    vus = {}
    for p in s.get("pistes", []):
        for q in p["points"]: vus.setdefault(round(q[0], 3), set()).add(p["id"])
    ts = [round(t, 3) for t in s.get("instants", [])]; out = set()
    for a, b in zip(ts, ts[1:]):
        avant, apres = vus.get(a, set()), vus.get(b, set())
        if len(avant) >= 3 and len(apres) >= 1 and len(avant & apres) <= 0.2 * len(avant): out.add(b)
    return out


def lire(s):
    """L'état de chaque piste à chaque instant où on la suppose encore quelque part.
    → {id: [{"t", "etat", "x", "y", "l", "h", "rayon", "derriere"}]} (de sa première observation à sa perte)."""
    if not s or not s.get("pistes"): return {}
    par_t = {}
    for p in s["pistes"]:
        for q in p["points"]: par_t.setdefault(round(q[0], 3), {})[p["id"]] = q
    sortie, plans = {}, coupes(s)
    for p in s["pistes"]:
        pts = {round(q[0], 3): q for q in p["points"]}; t0, t1 = p["points"][0][0], p["points"][-1][0]
        patience = PATIENCE.get(p["classe"], PATIENCE_DEFAUT); vus, etats, cacheur, ecart, coupe = [], [], None, None, False
        for t in s["instants"]:
            t = round(t, 3)
            if t < round(t0, 3): continue
            if t in plans and vus and t not in pts: coupe = True                  # le plan a changé sans lui : il n'est plus nulle part
            if t in pts: coupe = False
            if coupe:
                etats.append({"t": t, "etat": PERDU, "x": etats[-1]["x"], "y": etats[-1]["y"], "l": vus[-1][3], "h": vus[-1][4], "rayon": 1.0, "derriere": None})
                if t > t1: break
                continue
            if t in pts:
                q = pts[t]; vus.append(q); cacheur = None
                etats.append({"t": t, "etat": VISIBLE, "x": q[1], "y": q[2], "l": q[3], "h": q[4], "rayon": max(q[3], q[4]) / 2, "derriere": None}); continue
            der = vus[-1]; dt = t - der[0]
            if dt > patience:
                etats.append({"t": t, "etat": PERDU, "x": etats[-1]["x"], "y": etats[-1]["y"], "l": der[3], "h": der[4], "rayon": 1.0, "derriere": None})
                if t > t1: break
                continue
            v = vitesse(vus); x, y, rayon = prevoir(der, v, dt)
            autres = par_t.get(t, {})
            if cacheur is not None and cacheur in autres:                         # toujours caché derrière le même
                q = autres[cacheur]; etat = CACHE
                if ecart is not None: x, y = q[1] + ecart[0], q[2] + ecart[1]; rayon = max(rayon * 0.5, max(q[3], q[4]) / 2)     # petit objet : il le suit
            else:
                cacheur = None
                cands = [(i, q) for i, q in autres.items() if i != p["id"] and _devant(q, der) and (_contient(q, x, y) or _contient(q, der[1], der[2]))]
                if cands:
                    cacheur, q = min(cands, key=lambda z: math.hypot(z[1][1] - x, z[1][2] - y))
                    # sa place par rapport à celui qui le cache, au moment où il disparaît (ramenée dans sa boîte)
                    # deux sujets de taille comparable qui se croisent gardent chacun leur route ; un petit objet (ballon) part avec son porteur
                    etat = CACHE; ecart = None
                    if der[3] * der[4] <= PETIT * q[3] * q[4]:
                        ecart = (max(-q[3] / 2, min(q[3] / 2, der[1] - q[1])), max(-q[4] / 2, min(q[4] / 2, der[2] - q[2])))
                        x, y = q[1] + ecart[0], q[2] + ecart[1]; rayon = max(rayon * 0.5, max(q[3], q[4]) / 2)
                elif not (0 <= x <= 1 and 0 <= y <= 1) or (der[1] < BORD and v[0] < -0.02) or (der[1] > 1 - BORD and v[0] > 0.02) \
                        or (der[2] < BORD and v[1] < -0.02) or (der[2] > 1 - BORD and v[1] > 0.02): etat = HORS
                else: etat = INCERTAIN
            etats.append({"t": t, "etat": etat, "x": min(1.0, max(0.0, x)), "y": min(1.0, max(0.0, y)), "l": der[3], "h": der[4],
                          "rayon": round(rayon, 4), "derriere": cacheur})
        sortie[p["id"]] = etats
    return sortie


def recoller(s, etats=None):
    """Réidentification par la mémoire : une piste NEUVE de même genre qui naît dans la zone probable d'un objet caché ou
    incertain (pas encore perdu) EST cet objet — s'il est le SEUL prétendant, de taille voisine, et sans changement de plan entre les deux. Le recollage du suivi n'attendait que 0,8 s et ne savait pas que l'objet
    avait bougé avec celui qui le cachait. → nombre de pistes recollées (s est modifié)."""
    etats = etats or lire(s); n = 0; fait = True
    while fait:
        fait = False
        for a in s["pistes"]:
            fin = a["points"][-1][0]; cands = []
            sig = (a.get("allure") or (None, None))[1]
            for b in s["pistes"]:
                if b is a or b["classe"] != a["classe"]: continue
                deb = b["points"][0]
                if deb[0] <= fin: continue
                e = next((e for e in etats.get(a["id"], []) if abs(e["t"] - round(deb[0], 3)) < 1e-6), None)
                if e is None or e["etat"] in (VISIBLE, PERDU): continue
                r = (deb[3] * deb[4]) / max(1e-6, e["l"] * e["h"]); d = math.hypot(deb[1] - e["x"], deb[2] - e["y"])
                if not 0.6 <= r <= 1.7 or d > e["rayon"]: continue
                sim = ressemble(sig, (b.get("allure") or (None, None))[0])
                if sim is not None and sim < DIFFERENT: continue                  # pas les mêmes couleurs : ce n'est pas lui
                # S'il y a d'autres sujets du même genre à ce moment, il faut que ses couleurs le DISTINGUENT d'eux (un maillot,
                # pas un pingouin parmi les pingouins : contrôlé sur les images du banc, au-delà d'une seconde c'était une devinette).
                # Seul de son genre : la place suffit.
                rivaux = [ressemble(sig, (q.get("allure") or (None, None))[0]) for q in s["pistes"]
                          if q is not a and q is not b and q["classe"] == a["classe"] and q["points"][0][0] <= deb[0] <= q["points"][-1][0]]
                if rivaux and (sim is None or sim < MEME or any(x is not None and x >= sim - 0.1 for x in rivaux)): continue
                if not rivaux and d > PRES * max(e["l"], e["h"]) and (sim is None or sim < MEME): continue
                cands.append(b)
            if len(cands) != 1: continue                 # personne, ou plusieurs prétendants : on ne devine pas
            b = cands[0]
            a["points"] = a["points"] + b["points"]; s["pistes"] = [p for p in s["pistes"] if p is not b]
            if a.get("allure") and b.get("allure"): a["allure"] = (a["allure"][0], b["allure"][1])
            n += 1; fait = True; etats = lire(s); break
    return n


def positions(s, piste, etats=None):
    """x supposé de la piste à chaque instant du passage (None avant sa naissance ou après sa perte) : ce que la caméra
    doit viser quand elle ne voit plus le sujet, à la place de sa dernière position figée."""
    e = {x["t"]: x for x in (etats or lire(s)).get(piste["id"], [])}
    return [None if round(t, 3) not in e or e[round(t, 3)]["etat"] == PERDU else e[round(t, 3)]["x"] for t in s["instants"]]


def resume(s, etats=None):
    """Ce que la mémoire a compris du passage, pour la feuille de décisions et le journal : par genre d'objet, combien
    d'instants cachés (et derrière qui), sortis, incertains, perdus."""
    etats = etats or lire(s); classe = {p["id"]: p["classe"] for p in s.get("pistes", [])}; out = {}
    for i, es in etats.items():
        d = out.setdefault(classe.get(i, "?"), {VISIBLE: 0, CACHE: 0, HORS: 0, INCERTAIN: 0, PERDU: 0})
        for e in es: d[e["etat"]] += 1
    return out
