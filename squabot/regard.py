"""10/12 (créateur : « compiler plusieurs outils pour qu'il voie enfin ; ne te limite pas »).
LES YEUX COMPILÉS DU BOT. Aucun outil ne voit tout : on en empile plusieurs, chacun fiable sur UNE chose, gratuits, sur processeur.
Chaque capteur est indépendant : s'il manque (modèle absent, bibliothèque non installée), sa colonne est vide et rien ne bloque.
Le tout donne une FICHE DE VISION : des faits minutés (ce qui est à l'image, où, comment ça bouge, ce qui est écrit), puis des
CONSTATS précis (plan, seconde, zone, valeur). L'IA (Gemini, regard local) ne juge plus à l'aveugle : elle reçoit la fiche.

Capteurs en service :
  mouvement  énergie, saccades, images figées, coupes                        (suivi.mouvement, sans modèle)
  image      netteté, lumière, contraste, couleurs, par seconde             (OpenCV, sans modèle)
  sujets     personnes, ballons, véhicules, animaux suivis d'image en image  (suivi.suivre, YOLOX Apache 2.0)
  textes     tout ce qui est écrit à l'écran, avec sa place                  (RapidOCR = PaddleOCR en ONNX, Apache 2.0)
Capteurs prévus (colonnes déjà réservées) : visages et expressions, saillance (où va l'œil), note esthétique, sons (rires, cris,
applaudissements), profondeur, ressemblance aux références (étalon)."""
import json, re, subprocess
from pathlib import Path

ZONE_INTERFACE = {"bas": 0.86, "droite": 0.86}     # sous 86 % de la hauteur et à droite de 86 % : boutons et légende de YouTube Shorts
_OCR = [None]


def _ocr():
    """Lecteur de texte : rapidocr (celui de la fabrique), sinon son ancien paquet rapidocr_onnxruntime. Faux s'il n'y en a aucun."""
    if _OCR[0] is None:
        _OCR[0] = False
        for module in ("rapidocr", "rapidocr_onnxruntime"):
            try:
                _OCR[0] = getattr(__import__(module), "RapidOCR")(); break
            except Exception: continue
        if not _OCR[0]: print("  regard : lecture de texte indisponible", flush=True)
    return _OCR[0] or None


def _lire(o, im):
    """→ [(boîte de 4 points, texte, confiance)] quel que soit le paquet."""
    r = o(im)
    if hasattr(r, "txts"): return list(zip(r.boxes if r.boxes is not None else [], r.txts or [], r.scores or []))
    return [(b, t, c) for b, t, c in (r[0] or [])]


def _images(mp4, pas=1.0, hauteur=640, *, fournisseur=None):
    """Une image toutes les `pas` secondes → [(t, image BGR)] (hauteur réduite : assez pour lire un texte et voir une personne)."""
    import cv2
    cap = None; out = []
    if fournisseur is None:
        cap = cv2.VideoCapture(str(mp4))
        if not cap.isOpened():
            cap.release()
            return out
        duree = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(1.0, cap.get(cv2.CAP_PROP_FPS))
    else:
        duree = fournisseur.format.duree
    t = pas / 2
    while t < duree:
        if fournisseur is None:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, im = cap.read()
        else:
            im = fournisseur.image(t); ok = im is not None
        if not ok: break
        h, l = im.shape[:2]; out.append((round(t, 2), cv2.resize(im, (max(2, int(l * hauteur / h)), hauteur)) if h > hauteur else im)); t += pas
    if cap is not None: cap.release()
    return out


def image(im):
    """Qualité mesurée d'une image, sans modèle : netteté (variance du laplacien), lumière, contraste, couleur, parts brûlée et bouchée."""
    import cv2, numpy as np
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY); b, v, r = [c.astype(np.float32) for c in cv2.split(im)]
    rg, yb = r - v, (r + v) / 2 - b
    return {"nettete": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1), "lumiere": round(float(g.mean()) / 255, 3), "contraste": round(float(g.std()) / 255, 3),
            "couleur": round(float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)) / 100, 3),
            "brule": round(float((g > 250).mean()), 3), "bouche": round(float((g < 6).mean()), 3)}


def textes(im):
    """Ce qui est écrit sur l'image → [{"texte", "x1", "y1", "x2", "y2" (fractions), "sur"}]."""
    o = _ocr()
    if o is None: return []
    try: res = _lire(o, im)
    except Exception: return []
    h, l = im.shape[:2]; out = []
    for boite, txt, conf in res:
        try: conf = float(conf)
        except Exception: conf = 0.0
        if conf < 0.6 or len(str(txt).strip()) < 2: continue
        xs, ys = [p[0] for p in boite], [p[1] for p in boite]
        out.append({"texte": str(txt).strip(), "x1": round(min(xs) / l, 3), "y1": round(min(ys) / h, 3), "x2": round(max(xs) / l, 3), "y2": round(max(ys) / h, 3), "sur": round(conf, 2)})
    return out


def fiche(mp4, plans=None, pas=1.0):
    """La fiche de vision d'une vidéo. `plans` = [(n, début, fin)] facultatif (sinon un seul plan = toute la vidéo).
    → {"duree", "mouvement", "secondes": [{t, image, textes, sujets}], "plans": [{n, debut, fin, mouvement, sujet}], "capteurs"}."""
    from . import suivi
    capteurs = {"mouvement": True, "image": True, "sujets": suivi._session() is not None, "textes": _ocr() is not None,
                "visages": False, "saillance": False, "esthetique": False, "sons": False, "profondeur": False, "etalon": False}
    import os
    fournisseur = None
    if os.getenv("SQUABOT_TRAMES_PARTAGEES") == "1":
        from . import trames
        plans = list(plans) if plans is not None else None
        fournisseur = trames.pour_fiche(mp4, plans, pas, capteurs["sujets"])
    ims = _images(mp4, pas, fournisseur=fournisseur) if fournisseur else _images(mp4, pas)
    if not ims: return {}
    duree = ims[-1][0] + pas / 2
    secondes = []
    for t, im in ims:
        s = {"t": t, "image": image(im), "textes": textes(im) if capteurs["textes"] else []}
        if capteurs["sujets"]:
            s["sujets"] = [{"classe": suivi.CLASSES[d[5]], "x1": round(d[0], 3), "y1": round(d[1], 3), "x2": round(d[2], 3), "y2": round(d[3], 3), "sur": round(d[4], 2)}
                           for d in suivi.detecter(im, 0.3)]
        secondes.append(s)
    out_plans = []
    for n, d, f in (plans or [(1, 0.0, duree)]):
        p = {"n": n, "debut": round(d, 2), "fin": round(f, 2), "mouvement": suivi.mouvement(mp4, d, max(0.5, f - d))}
        if capteurs["sujets"] and f - d >= 0.8:
            options = {"fournisseur": fournisseur} if fournisseur else {}
            s = suivi.suivre(mp4, d, min(8.0, f - d), par_seconde=4, **options); sj = suivi.sujet(s)
            if sj:
                pts = sj["points"]
                p["sujet"] = {"classe": sj["classe"], "presence": round(len(pts) / max(1, len(s["instants"])), 2),
                              "part_ecran": round(sum(x[3] * x[4] for x in pts) / len(pts), 3), "centre_x": round(sum(x[1] for x in pts) / len(pts), 3),
                              "course_x": round(max(x[1] for x in pts) - min(x[1] for x in pts), 3),
                              "touche_bord": round(sum(1 for x in pts if x[1] - x[3] / 2 < 0.01 or x[1] + x[3] / 2 > 0.99) / len(pts), 2)}
        out_plans.append(p)
    return {"duree": round(duree, 2), "mouvement": suivi.mouvement(mp4), "secondes": secondes, "plans": out_plans, "capteurs": capteurs}


PETIT_TEXTE = 0.025          # hauteur (fraction de l'image) sous laquelle un texte du clip est une écriture du décor


def _norm(t): return re.sub(r"[^a-z0-9àâäçéèêëîïôöùûüÿœ]+", " ", str(t).lower()).strip()


def _compact(t):
    import unicodedata
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode())


def _trigrammes(c): return {c[i:i + 3] for i in range(len(c) - 2)}


def sous_titres_lisibles(f, script="", incrustes=(), effacements=(), textes_source=(), appel=None):
    """12/12 (créateur, Frigo Drama « ballon en chocolat » : « AVELLANAS TOSTADAS » lisible sous notre sous-titre ; le
    contrôle l'avait vu mais rien ne le corrigeait). Relit la vidéo FINIE. Une ligne de texte qui n'est pas la nôtre est
    un sous-titre de la source resté lisible si
      1) elle tombe dans une bande que la fabrique a effacée pendant ce plan (`effacements` = [[de, à, y_centre, h]]
         en fractions de la hauteur) : l'effacement a raté ; ou
      2) elle reprend un sous-titre relu sur le clip avant le montage (`textes_source`, mêmes trigrammes à 60 %).
    Rien d'autre : nos cartes d'abonnement (`appel` = [de, à]), nos titres et les écritures du décor ne sont jamais
    signalés (essai sur 49 vidéos du stock : une règle « deux lignes à la même hauteur » donnait 29 fausses alertes).
    Gravité moyenne (jamais jetée) : la fabrique remonte la vidéo une fois, bande entière effacée (leçon
    sous-titres-source-effaces). → constats"""
    from .passages import lignes
    if not f or not f.get("secondes"): return []
    notre = _compact(script + " " + " ".join(incrustes)); tri = _trigrammes(notre)
    def a_nous(txt):
        c = _compact(txt); tr = _trigrammes(c)
        return len(c) < 4 or c in notre or (bool(tr) and len(tr & tri) / len(tr) >= 0.7)
    sources = [(c, _trigrammes(c)) for c in {_compact(t) for t in textes_source or ()} if len(c) >= 4]
    courts = {s_ for s_, _ in sources if len(s_) == 4}
    def de_la_source(txt):
        c = _compact(txt); tr = _trigrammes(c)
        # 12/12 (leçon blocs-de-legende-effaces) : « COOK » (4 lettres) n'était jamais comparé ; le mot exact suffit
        if len(c) == 4: return c in courts
        return len(c) >= 5 and any(c in s_ or s_ in c or (bool(tr) and len(tr & ts) / len(tr) >= 0.6)
                                   for s_, ts in sources if len(s_) >= 5)
    if isinstance(appel, dict): appel = [appel.get("debut", 0), appel.get("fin", 0)]
    out = []
    for s in f["secondes"]:
        t = float(s["t"])
        if appel and float(appel[0]) - 0.3 <= t <= float(appel[1]) + 0.3: continue
        bruts = [{"t": t, "texte": x["texte"], "boite": [x["x1"], x["y1"], x["x2"], x["y2"]]} for x in s.get("textes") or []]
        for x in lignes(bruts):
            x0, y0, x1, y1 = x["boite"]
            if y1 - y0 < 0.015 or a_nous(x["texte"]): continue
            dans = any(float(a) - 0.05 <= t <= float(b) + 0.05 and abs((y0 + y1) / 2 - float(yc)) <= max(float(h), y1 - y0)
                       and 0.15 <= (x0 + x1) / 2 <= 0.85 for a, b, yc, h in effacements or ())
            if dans: out.append(x | {"cas": "effacement raté"})
            elif de_la_source(x["texte"]): out.append(x | {"cas": "sous-titre de la source"})
    if not out: return []
    x = out[0]; n = len({round(y["t"]) for y in out})
    return [{"gravite": "moyen", "nature": "sous-titres-source",
             "quoi": f"sous-titre du clip encore lisible ({x['cas']}) : « {x['texte'][:40]} » ({n} s à l'écran)",
             "ou": f"{x['t']:g} s, zone x {x['boite'][0]:.0%}-{x['boite'][2]:.0%}, y {x['boite'][1]:.0%}-{x['boite'][3]:.0%}",
             "action": "remonter la vidéo en effaçant toute la bande des sous-titres du clip"}]


def carte_sur_sous_titres(appel, marge=10):
    """13/12 (#113, Lloris, Antonelli, Bakole) : la carte d'action posée (haut, bas en px) touche-t-elle un sous-titre
    affiché pendant qu'elle est là ? Lit la position enregistrée par appel.ajouter, sans rouvrir la vidéo."""
    if not isinstance(appel, dict) or "haut" not in appel: return []
    for s, e, y, d in appel.get("sous") or []:
        ecart = max((y - d) - appel["bas"], appel["haut"] - (y + d))
        if ecart < marge:
            return [{"gravite": "conseil", "quoi": f"carte d'action posée sur un sous-titre ({-ecart:.0f} px de chevauchement)",
                     "ou": f"{max(s, appel['debut']):g}-{min(e, appel['fin']):g} s, carte y {appel['haut']}-{appel['bas']}, sous-titre y {y - d}-{y + d}",
                     "action": "monter ou descendre la carte hors de la boîte du sous-titre (appel.hauteur_carte)"}]
    return []


def constats(f, script="", incrustes=(), effacements=(), textes_source=(), appel=None):
    """Les faits de la fiche qui méritent une action, chacun avec plan/seconde, zone et valeur chiffrée.
    `script` et `incrustes` (nos propres titres, source, pseudo…) servent à distinguer NOTRE texte de celui du clip.
    Gravité « conseil » : ces constats renseignent le monteur et l'IA ; ils ne jettent rien tant qu'ils n'ont pas été vérifiés sur le stock."""
    if not f: return []
    out, notre = [], _norm(script + " " + " ".join(incrustes))
    def plan_de(t): return next((p["n"] for p in f["plans"] if p["debut"] <= t < p["fin"]), None)
    coupes, etrangers = {}, {}
    for s in f["secondes"]:
        t = s["t"]
        for x in s["textes"]:
            mots = [m for m in _norm(x["texte"]).split() if len(m) >= 3]
            a_nous = bool(mots) and sum(1 for m in mots if m in notre) / len(mots) >= 0.6
            # un texte du clip tranché par le bord gauche ou droit (filigrane coupé, légende étrangère qui dépasse)
            # 11/12 (viande à la bière notée 0/10 : vingt « textes coupés » qui étaient la petite notice imprimée sur la plaque
            # de cuisson, lue de travers à chaque seconde) : une écriture du décor (moins de 2,5 % de la hauteur) n'est pas
            # une légende ; et un même bord d'un même plan ne compte qu'une fois
            if (x["x1"] <= 0.004 or x["x2"] >= 0.996) and not a_nous and len(x["texte"]) >= 4 and x["y2"] - x["y1"] >= PETIT_TEXTE:
                coupes.setdefault(x["texte"][:40], []).append((t, x))
            if not a_nous and mots: etrangers.setdefault(" ".join(mots)[:40], []).append((t, x))
            # notre texte dans la zone des boutons de YouTube Shorts
            if a_nous and (x["y2"] > ZONE_INTERFACE["bas"] + 0.06 or (x["x2"] > ZONE_INTERFACE["droite"] + 0.1 and x["y1"] > 0.55)):
                out.append({"gravite": "conseil", "quoi": f"notre texte « {x['texte'][:30]} » passe sous les boutons de YouTube",
                            "ou": f"plan {plan_de(t)}, {t:g} s, bas de l'écran (y jusqu'à {x['y2']:.0%})", "action": "remonter le texte au-dessus de 86 % de la hauteur"})
            # un texte posé sur la tête d'une personne
            for p in s.get("sujets") or []:
                if p["classe"] != "personne" or p["y2"] - p["y1"] < 0.3: continue
                tete = (p["x1"], p["y1"], p["x2"], p["y1"] + 0.24 * (p["y2"] - p["y1"]))
                ix, iy = min(x["x2"], tete[2]) - max(x["x1"], tete[0]), min(x["y2"], tete[3]) - max(x["y1"], tete[1])
                if a_nous and ix > 0 and iy > 0 and ix * iy > 0.5 * (x["x2"] - x["x1"]) * (x["y2"] - x["y1"]):
                    out.append({"gravite": "conseil", "quoi": f"notre texte « {x['texte'][:30]} » couvre le visage de la personne",
                                "ou": f"plan {plan_de(t)}, {t:g} s, zone x {x['x1']:.0%}-{x['x2']:.0%}, y {x['y1']:.0%}-{x['y2']:.0%}",
                                "action": f"déplacer le texte sous y = {p['y1'] + 0.3 * (p['y2'] - p['y1']):.0%}"})
        im = s["image"]
        if im["bouche"] > 0.92: out.append({"gravite": "conseil", "quoi": "image presque entièrement noire", "ou": f"plan {plan_de(t)}, {t:g} s", "action": "remplacer le passage"})
    deja = set()
    for txt, vus in coupes.items():
        t, x = vus[0]
        cle = (plan_de(t), x["x1"] <= 0.004)
        if cle in deja: continue
        deja.add(cle)
        out.append({"gravite": "conseil", "quoi": f"texte du clip coupé par le bord : « {txt} » ({len(vus)} s à l'écran)",
                    "ou": f"plan {plan_de(t)}, dès {t:g} s, bord {'gauche' if x['x1'] <= 0.004 else 'droit'}, y {x['y1']:.0%}-{x['y2']:.0%}",
                    "action": "recadrer pour l'exclure ou le montrer en entier (cadre large)"})
    n = max(1, len(f["secondes"]))
    for txt, vus in etrangers.items():                                 # un texte du clip présent presque tout le temps au même endroit : filigrane ou bandeau
        if len(vus) / n >= 0.6 and max(v[1]["y1"] for v in vus) - min(v[1]["y1"] for v in vus) < 0.05:
            x = vus[0][1]
            out.append({"gravite": "conseil", "quoi": f"texte fixe du clip pendant {len(vus)} s sur {n} : « {txt} » (filigrane ou bandeau)",
                        "ou": f"zone x {x['x1']:.0%}-{x['x2']:.0%}, y {x['y1']:.0%}-{x['y2']:.0%}", "action": "vérifier que ce n'est pas le logo d'un diffuseur ; sinon le laisser, source citée"})
    for p in f["plans"]:
        m, sj = p.get("mouvement") or {}, p.get("sujet")
        if m.get("saccades", 0) >= 0.15:
            out.append({"gravite": "conseil", "quoi": f"mouvement saccadé (une image sur {max(1, round(1 / m['saccades']))} répétée)", "ou": f"plan {p['n']}, {p['debut']:g}-{p['fin']:g} s",
                        "action": "ne pas ralentir ce clip, ou interpoler les images"})
        # 10/12 : une personne large et centrée touche forcément un côté en 9:16 ; seul un sujet DÉCENTRÉ est « coupé »
        if sj and sj["touche_bord"] >= 0.7 and sj["part_ecran"] < 0.5 and sj["classe"] == "personne" \
                and not 0.3 <= sj["centre_x"] <= 0.7:
            out.append({"gravite": "conseil", "quoi": f"le sujet (personne) est coupé par le bord pendant {sj['touche_bord']:.0%} du plan",
                        "ou": f"plan {p['n']}, {p['debut']:g}-{p['fin']:g} s, centre du sujet à x = {sj['centre_x']:.0%}", "action": f"recentrer le cadre sur x = {sj['centre_x']:.0%} ou passer en cadre large"})
    out += sous_titres_lisibles(f, script, incrustes, effacements, textes_source, appel)
    out += carte_sur_sous_titres(appel)
    vus_, uniques = set(), []
    for c in out:                                                      # un même constat n'est dit qu'une fois
        cle = (c["quoi"][:50], str(c["ou"])[:14])
        if cle not in vus_: vus_.add(cle); uniques.append(c)
    return uniques


def resume(f, maxi=1400):
    """La fiche en quelques lignes lisibles, à donner à une IA avant qu'elle juge la vidéo (elle part des faits, pas de zéro)."""
    if not f: return ""
    m = f.get("mouvement") or {}
    l = [f"Durée {f['duree']:g} s. Mouvement : énergie {m.get('energie')}, saccades {m.get('saccades')}, figé {m.get('fige')}, {m.get('coupes')} coupe(s)/s."]
    for p in f["plans"]:
        sj = p.get("sujet")
        if sj: l.append(f"Plan {p['n']} ({p['debut']:g}-{p['fin']:g} s) : sujet = {sj['classe']}, {sj['part_ecran']:.0%} de l'écran, centre x {sj['centre_x']:.0%}, se déplace de {sj['course_x']:.0%}.")
    lus = {}
    for s in f["secondes"]:
        for x in s["textes"]: lus.setdefault(x["texte"][:40], []).append(s["t"])
    if lus: l.append("Textes lus à l'écran : " + " ; ".join(f"« {t} » ({v[0]:g}-{v[-1]:g} s)" for t, v in list(lus.items())[:14]))
    flous = [s["t"] for s in f["secondes"] if s["image"]["nettete"] < 25]
    if flous: l.append("Images peu nettes à : " + ", ".join(f"{t:g} s" for t in flous[:10]))
    return "\n".join(l)[:maxi]


def regarder(v, mp4):
    """Pour le contrôle : calcule la fiche, la range à côté de la vidéo (vision.json) et rend les constats."""
    try:
        from .vision import phrases_des_plans
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)], capture_output=True, text=True).stdout or 0)
        plans = [(n, d, f) for n, d, f, _ in phrases_des_plans(v, dur)] or None
        f = fiche(mp4, plans)
        if not f: return []
        incr = [str(v.get(k) or "") for k in ("titre", "accroche", "source", "credit")] + [str(p.get("texte") or "") for p in v.get("plans") or []]
        # 12/12 : tous NOS textes (tampons, fiches, compteurs, flèches, nom de la chaîne) — jamais pris pour ceux du clip
        incr += [json.dumps(p[k], ensure_ascii=False) for p in v.get("plans") or [] for k in ("tampon", "fiche", "compteur", "score", "fleche", "carton", "titre") if p.get(k)]
        try:
            from . import config
            c_ = config.comptes().get(v.get("compte")) or {}
            incr += [str(v.get("compte") or ""), str(c_.get("nom") or "")]
        except Exception: pass
        c = constats(f, v.get("script") or "", incr, v.get("effacements") or (), v.get("textes_source") or (), v.get("appel_pose"))
        f["constats"] = c
        (Path(mp4).parent / "vision.json").write_text(json.dumps(f, ensure_ascii=False, default=float))   # nombres numpy
        return c
    except Exception as e:
        print("  yeux compilés impossibles :", str(e)[:120], flush=True); return []


def instants_candidats(mp4, pistes=(), coupes=(), hz=8, suivi=None):
    """Survol M1-22 à appeler explicitement. Ne modifie ni le contrôle ni la décision."""
    from . import regard_instants
    indices = [*pistes, *regard_instants.indices_pistes(suivi)]
    return regard_instants.survol(mp4, pistes=indices, coupes=[*coupes, *((suivi or {}).get("coupes", ()))], hz=hz)
