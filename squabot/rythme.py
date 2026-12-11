"""Rythme et mouvement (11/12, créateur : « il vérifie des images fixes, pas le rythme »). Le bot mesure, seconde par
seconde, ce qui CHANGE à l'écran (coupes, énergie du mouvement, plages calmes), puis compare ces mesures à la courbe de
décrochage YouTube de nos propres vidéos : il apprend, chaîne par chaîne, quel rythme garde les gens — sur des chiffres,
pas sur un goût. Tout tourne sur processeur (OpenCV), sans IA."""
import json, statistics
from pathlib import Path
from . import config

IPS, COUPE, CALME, PLAGE = 4, 22.0, 1.6, 2.5      # images lues par seconde ; écart = coupe ; écart = « rien ne bouge » ; plage calme (s)
ETALON = lambda: config.RACINE / "data" / "analyse" / "rythme.json"


def mesurer(mp4):
    """→ {"duree", "energie": [par seconde], "coupes": [s], "coupes_min", "plan_max_s", "plan_max_a", "calmes": [[début, fin]],
    "premier_changement_s", "energie_3s"} ou None si la vidéo est illisible."""
    try:
        import cv2, numpy as np
    except Exception:
        return None
    c = cv2.VideoCapture(str(mp4)); fps = c.get(5) or 30; n = int(c.get(7) or 0)
    if n < fps: return None
    pas, prec, ecarts, k = max(1, round(fps / IPS)), None, [], 0
    while True:
        ok = c.grab()
        if not ok: break
        if k % pas == 0:
            ok, f = c.retrieve()
            if not ok: break
            g = cv2.cvtColor(cv2.resize(f, (144, 256)), cv2.COLOR_BGR2GRAY).astype("int16")[:176]      # sans la zone des sous-titres
            if prec is not None: ecarts.append((k / fps, float(np.abs(g - prec).mean())))
            prec = g
        k += 1
    if len(ecarts) < IPS: return None
    duree = n / fps
    coupes = []
    for t, e in ecarts:
        if e >= COUPE and (not coupes or t - coupes[-1] > 0.4): coupes.append(round(t, 2))
    energie = []
    for s in range(int(duree) + 1):
        v = [e for t, e in ecarts if s <= t < s + 1 and e < COUPE]
        energie.append(round(statistics.mean(v), 2) if v else 0.0)
    bornes = [0.0] + coupes + [duree]
    plans = [(b - a, a) for a, b in zip(bornes, bornes[1:])]
    pmax, pa = max(plans)
    calmes, debut = [], None
    for t, e in ecarts + [(duree, 99.0)]:
        if e < CALME:
            debut = t if debut is None else debut
        else:
            if debut is not None and t - debut >= PLAGE: calmes.append([round(debut, 1), round(t, 1)])
            debut = None
    premier = next((t for t, e in ecarts if e >= CALME * 2), duree)
    return {"duree": round(duree, 1), "energie": energie, "coupes": coupes, "coupes_min": round(60 * len(coupes) / duree, 1),
            "plan_max_s": round(pmax, 1), "plan_max_a": round(pa, 1), "calmes": calmes,
            "premier_changement_s": round(premier, 2), "energie_3s": round(statistics.mean(energie[:3]), 2)}


def pertes(courbe, duree):
    """Courbe YouTube [[part de la vidéo, part du public encore là, …]] → {seconde: part du public perdue pendant cette seconde}."""
    p = {}
    for (a, ra, *_), (b, rb, *_) in zip(courbe, courbe[1:]):
        s = int(a * duree)
        p[s] = p.get(s, 0.0) + max(0.0, ra - rb)
    return p


def apprendre(vids=None, suivi=None):
    """Croise rythme mesuré et décrochage réel → étalon par chaîne (data/analyse/rythme.json).
    perte_calme / perte_vive : part du public perdue par seconde dans une plage calme / ailleurs (hors 2 premières secondes,
    où tout le monde perd du public). meilleures : rythme médian de la moitié des vidéos la plus regardée."""
    if vids is None:
        vids = [json.loads(f.read_text()) for f in (config.RACINE / "data" / "videos").glob("*/video.json")]
    if suivi is None:
        f = config.RACINE / "data" / "analyse" / "suivi.json"
        suivi = json.loads(f.read_text()) if f.exists() else {}
    par = {}
    for v in vids:
        r = ((v.get("controle") or {}).get("mesures") or {}).get("rythme")
        s = suivi.get(v.get("youtube_id") or "") or {}
        if not r or not s.get("courbe"): continue
        p = pertes(s["courbe"], r["duree"])
        calme = {x for a, b in r["calmes"] for x in range(int(a), int(b) + 1)}
        pc = [p.get(x, 0) for x in range(2, int(r["duree"])) if x in calme]
        pv = [p.get(x, 0) for x in range(2, int(r["duree"])) if x not in calme]
        par.setdefault(v.get("compte"), []).append({"regarde": s.get("pourcentage_regarde") or 0, "pc": pc, "pv": pv, "r": r})
    etalon = {}
    for cid, L in par.items():
        pc = [x for d in L for x in d["pc"]]; pv = [x for d in L for x in d["pv"]]
        L.sort(key=lambda d: -d["regarde"]); haut = L[:max(1, len(L) // 2)]
        med = lambda cle, src: round(statistics.median(d["r"][cle] for d in src), 1)
        etalon[cid] = {"n": len(L), "secondes_calmes": len(pc),
                       "perte_calme": round(statistics.mean(pc), 4) if pc else None,
                       "perte_vive": round(statistics.mean(pv), 4) if pv else None,
                       "meilleures": {k: med(k, haut) for k in ("coupes_min", "plan_max_s", "energie_3s")},
                       "toutes": {k: med(k, L) for k in ("coupes_min", "plan_max_s", "energie_3s")}}
    if etalon and "PYTEST_CURRENT_TEST" not in __import__("os").environ:
        ETALON().write_text(json.dumps(etalon, ensure_ascii=False, indent=1, sort_keys=True))
    return etalon


def constats(r, compte=None, etalon=None, viraux=None):
    """Ce qui mérite une action, avec la seconde exacte. Toujours « conseil » : une mesure de rythme ne jette jamais une vidéo."""
    if not r: return []
    if etalon is None:
        etalon = json.loads(ETALON().read_text()) if ETALON().exists() else {}
    e = etalon.get(compte) or {}
    pb = []
    prouve = e.get("n", 0) >= 8 and (e.get("perte_calme") or 0) > 1.3 * (e.get("perte_vive") or 1)
    for a, b in r["calmes"]:
        if a < 1 and b - a < 4: continue
        suite = (f" ; sur cette chaîne, une seconde calme fait partir {e['perte_calme'] / e['perte_vive']:.1f} fois plus de monde"
                 if prouve else "")
        pb.append({"gravite": "conseil", "ou": f"{a:.1f}–{b:.1f} s",
                   "quoi": f"rien ne change à l'écran pendant {b - a:.1f} s{suite}",
                   "action": f"couper ou ajouter un zoom/incrustation vers {a + min(2.0, (b - a) / 2):.1f} s"})
    cible = (e.get("meilleures") or {}).get("plan_max_s") if e.get("n", 0) >= 8 else None
    if cible and r["plan_max_s"] > max(4.0, 1.6 * cible):
        pb.append({"gravite": "conseil", "ou": f"{r['plan_max_a']:.1f} s",
                   "quoi": f"plan de {r['plan_max_s']:.1f} s sans coupe (nos vidéos les plus regardées : {cible:.1f} s au plus long)",
                   "action": f"recouper vers {r['plan_max_a'] + cible:.1f} s"})
    if viraux is None:
        try:
            from . import montage_viral
            viraux = montage_viral.rythme_viral()
        except Exception: viraux = {}
    vi = viraux.get(compte) or {}
    if vi.get("n", 0) >= 8 and r["duree"] >= 8 and r["coupes_min"] < 0.6 * vi["coupes_min"]:
        pb.append({"gravite": "conseil", "ou": "toute la vidéo",
                   "quoi": f"{r['coupes_min']:.0f} coupes par minute ; les {vi['n']} Shorts viraux étudiés pour cette chaîne en font {vi['coupes_min']:.0f}",
                   "action": f"un plan toutes les {60 / vi['coupes_min']:.1f} s en moyenne : recouper les plans de plus de {2 * 60 / vi['coupes_min']:.1f} s"})
    if r["premier_changement_s"] > 1.2:
        pb.append({"gravite": "conseil", "ou": "0 s", "quoi": f"l'image ne bouge pas avant {r['premier_changement_s']:.1f} s",
                   "action": "ouvrir sur un mouvement dès la première demi-seconde"})
    return pb
