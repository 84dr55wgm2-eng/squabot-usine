"""07/12 (créateur : « le bot ne sait pas ce qu'il voit » ; NickEh30 : la voix dit « par les toits », l'image montre un
fourgon) : le bot REGARDE chaque plan de la vidéo finie avec un modèle de vision local et gratuit (Qwen3-VL-2B, Apache 2.0,
sur processeur, ~25 s par image), qui DÉCRIT ce qu'il voit sans connaître la phrase. Un modèle de texte gratuit compare ensuite
la description à la phrase dite (essai du 07/12 : le petit modèle décrit bien mais juge mal quand on lui donne la phrase).
GTA est reconnu à part par CLIP (controle.gta_a_l_image)."""
import json, os, re, tempfile
from pathlib import Path

MODELE = os.environ.get("SQUABOT_VISION", "Qwen/Qwen3-VL-2B-Instruct")
_M = {}
QUESTION = ("Décris en une phrase ce qu'on voit sur cette image : qui, quelle action, quel lieu, quel objet. Précise si c'est "
            "une vraie vidéo filmée, un jeu vidéo (dis lequel si tu le reconnais) ou un dessin animé. Ignore les sous-titres.")


def _charger():
    if not _M:
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        torch.set_num_threads(os.cpu_count() or 4)
        _M["m"] = Qwen3VLForConditionalGeneration.from_pretrained(MODELE, dtype=torch.float32)
        _M["p"] = AutoProcessor.from_pretrained(MODELE)
    return _M["m"], _M["p"]


def decrire(image, question=None):
    m, p = _charger()
    msgs = [{"role": "user", "content": [{"type": "image", "image": str(image)}, {"type": "text", "text": question or QUESTION}]}]
    x = p.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
    o = m.generate(**x, max_new_tokens=110 if question else 70, do_sample=False)
    return p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0].strip()


def plan_dessine(p):
    """Plan fait d'une animation dessinée par le bot (motion design), sans clip ni photo à regarder."""
    vis = [w for w in p.get("visuels") or [] if isinstance(w, dict)]
    if vis: return all(isinstance(w.get("motion"), dict) for w in vis)
    return isinstance(p.get("motion"), dict) or p.get("type") == "motion"


def plan_chiffre(p):
    """Plan dont l'information est portée par un carton posé sur l'image (compteur, fiche, score) : la voix donne un
    chiffre ou un record, l'image montre le sujet et le carton le dit. Rien à « montrer » de plus."""
    return p.get("type") in ("compteur", "fiche", "score")


def lisible(desc):
    """La description rendue par un œil, nettoyée ; '' si ce n'est pas une description (réflexion brute du modèle :
    « <thought>* Task: … », « Lieu (Location):** … » — prise pour ce que l'image montrait, elle a fait jeter une vidéo)."""
    t = re.sub(r"<thought>.*?</thought>|<think>.*?</think>", " ", str(desc or ""), flags=re.S).strip()
    if re.search(r"<thought>|<think>|\*\s*Task\s*:|\(Location\)\s*:|^\s*\*\*?\s*\w+\s*\(", t): return ""
    return t if len(t) >= 4 else ""


def phrases_des_plans(v, duree):
    """[(n, début, fin, phrase)] à partir du minutage (ancre du plan) et du script."""
    mt = v.get("minutage") or []
    phr = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", v.get("script") or "") if x.strip()]
    # 10/12 : un plan de motion design (titre, score en volume) n'a pas à « montrer » le geste dit par la voix ; le comparer
    # à la phrase donnait « la voix dit l'écrasage… mais l'image montre un fast-food » (le décor 3D) → vidéo jetée à tort.
    # 10/12 (Mbappé–Konsa, planche regardée) : « c'est son 78e but en C1 » sur les images du match avec le compteur
    # « 78 BUTS » était signalé « l'image ne montre pas » → 3 fausses alertes graves. Un plan à carton chiffré n'est pas jugé.
    dessines = {str(p.get("a") or "").strip()[:25] for p in v.get("plans") or [] if isinstance(p, dict) and (plan_dessine(p) or plan_chiffre(p))}
    out = []
    for i, x in enumerate(mt):
        t0, ancre = float(x[0]), str(x[2] or "")
        t1 = float(mt[i + 1][0]) if i + 1 < len(mt) else duree
        if ancre.strip()[:25] in dessines: continue
        ph = next((p for p in phr if ancre and p.startswith(ancre[:25])), "")
        if ph and t1 - t0 >= 0.8: out.append((i + 1, t0, t1, ph))
    return out


QUESTION_BANDE = ("Cette bande montre trois instants successifs du même plan vidéo, de gauche à droite (début, milieu, fin). "
                  "Décris en une ou deux phrases ce qui se passe : qui, quelle action, quel mouvement entre les trois images, quel lieu. "
                  "Dis si l'action se termine dans le plan (le ballon entre, le geste aboutit) ou si elle est coupée avant la fin, "
                  "et si le sujet principal sort du cadre ou est coupé par le bord. "
                  "Précise si c'est une vraie vidéo filmée, un jeu vidéo ou une animation. Ignore les sous-titres.")


def oeil_distant(image, question, jetons=400):
    """Une IA distante qui a réussi l'épreuve de vision (yeux.py) regarde l'image. → sa réponse, ou '' si aucune ne répond."""
    import base64
    try:
        from .llm import demander
        b = base64.b64encode(Path(image).read_bytes()).decode()
        t, qui = demander([{"role": "user", "content": [{"type": "text", "text": question},
                                                         {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}}]}],
                          vision=True, temperature=0.1, max_tokens=jetons, leger=True)
        if qui.startswith("local"): return ""              # l'œil local a sa propre voie (decrire)
        t = lisible(t)
        return t if len(t) > 15 else ""
    except Exception as e:
        print("  vision : pas d'œil distant", str(e)[:80], flush=True); return ""


def decrire_bande(image):
    """Décrit une bande de trois instants (le mouvement du plan). 10/12 (créateur : « je ne veux plus qu'il soit
    aveugle ») : le meilleur œil d'abord (grande IA distante vérifiée), le petit regard local seulement en secours."""
    return oeil_distant(image, QUESTION_BANDE) or decrire(image, QUESTION_BANDE)


def second_avis(image):
    """Un autre œil que le regard local : une IA distante qui a réussi l'épreuve de vision (yeux.py) ; sinon le regard
    local sur une image différente (l'instant du milieu, seule et plus grande)."""
    import base64
    try:
        from .llm import demander
        b = base64.b64encode(Path(image).read_bytes()).decode()
        t, _ = demander([{"role": "user", "content": [{"type": "text", "text": QUESTION},
                                                       {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}}]}],
                        vision=True, temperature=0.1, max_tokens=300, leger=True)
        if t and len(t.strip()) > 15: return t.strip()
    except Exception as e: print("  vision : pas d'œil distant pour le second avis", str(e)[:80], flush=True)
    return decrire(image)


def verifier(bande, phrase):
    """11/12 (Ronaldo v5 : trois alertes « vu deux fois » dont un vrai match pris pour un jeu vidéo et des mains jointes
    décrites « il applaudit ») : le second avis ne décrit plus à l'aveugle une image seule, un œil distant regarde les TROIS
    instants du plan avec la phrase et dit si c'est compatible. → True (compatible : alerte levée), False (confirmé),
    None (pas d'œil distant ou réponse illisible : on retombe sur l'ancien second avis)."""
    import base64
    try:
        from . import recette
        from .llm import demander, extraire_json
        b = base64.b64encode(Path(bande).read_bytes()).decode()
        t, _ = demander([{"role": "user", "content": [{"type": "text", "text": recette.texte("vision.VERIF").format(phrase=phrase[:200])},
                                                       {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}}]}],
                        vision=True, json_attendu=True, temperature=0.1, max_tokens=200, leger=True)
        r = str((extraire_json(t) or {}).get("compatible", "")).strip().lower()
        return True if r == "oui" else False if r == "non" else None
    except Exception as e:
        print("  vision : vérification directe indisponible", str(e)[:80], flush=True); return None


def _juger(v, vus, juger=None):
    """Le juge compare phrase et description. → (réponse, [plans jugés « non »])"""
    from . import recette
    texte = recette.texte("vision.JUGE").format(titre=v.get("titre", ""), plans="\n".join(
        f"{x['n']}. Voix : « {x['phrase']} » — Image : {x['image']}" for x in vus))
    if juger is None:
        from .llm import demander, extraire_json
        juger = lambda t: extraire_json(demander([{"role": "user", "content": t}], json_attendu=True, temperature=0.1, leger=True)[0])
    try: rep = juger(texte) or {}
    except Exception as e:
        print("  vision : juge indisponible", str(e)[:100], flush=True); return {}, []
    par = {x["n"]: x for x in vus}
    return rep, [par[r["n"]] for r in rep.get("plans") or [] if r.get("montre") == "non" and r.get("n") in par]


def regarder(v, mp4, juger=None, decrire_f=None, verifier_f=None):
    """→ liste de défauts (format du contrôle). Rien si le modèle ou le juge manquent (le contrôle continue sans)."""
    import cv2
    cap = cv2.VideoCapture(str(mp4)); fps = cap.get(5) or 30; duree = (cap.get(7) or 0) / fps
    plans = phrases_des_plans(v, duree)
    if not plans: return []
    essai = decrire_f is not None                         # (tests : un faux regard remplace aussi le second avis)
    decrire_f = decrire_f or decrire_bande
    vus, non, rep = [], [], {}
    with tempfile.TemporaryDirectory() as d:
        for n, t0, t1, ph in plans:
            # 10/12 (créateur : « comment améliorer l'intelligence visuelle du bot ? ») : il regardait UNE image fixe par plan,
            # donc jamais le mouvement. Désormais trois instants du plan côte à côte (début, milieu, fin).
            vues = []
            for k in (0.2, 0.5, 0.8):
                cap.set(1, int((t0 + k * (t1 - t0)) * fps)); ok, im = cap.read()
                if ok:
                    h, w = im.shape[:2]; s = 448 / max(h, w); vues.append(cv2.resize(im, (int(w * s), int(h * s))))
            if not vues: continue
            f = Path(d) / f"{n}.jpg"; cv2.imwrite(str(f), cv2.hconcat(vues))
            cv2.imwrite(str(Path(d) / f"{n}_seule.jpg"), vues[len(vues) // 2])
            vu = lisible(decrire_f(f))
            if vu: vus.append({"n": n, "de": round(t0, 1), "a": round(t1, 1), "phrase": ph, "image": vu})
        if vus:
            rep, non = _juger(v, vus, juger)
            # deuxième avis avant de signaler (une petite IA se trompe une fois sur cinq → fausses alertes, vidéos jetées
            # pour rien) : un AUTRE œil regarde les plans douteux ; le défaut ne reste que s'il est vu deux fois.
            if non:
                confirmes = []
                if not essai or verifier_f is not None:
                    avis = {x["n"]: (verifier_f or verifier)(Path(d) / f"{x['n']}.jpg", x["phrase"]) for x in non}
                    leves = [x for x in non if avis[x["n"]] is True]
                    if leves: print(f"  vision : {len(leves)} alerte(s) levée(s) par la vérification directe", flush=True)
                    non = [x for x in non if avis[x["n"]] is not True]
                    confirmes, non = [x for x in non if avis[x["n"]] is False], [x for x in non if avis[x["n"]] is None]
                for x in non:
                    x["image_1"] = x["image"]; f2 = Path(d) / f"{x['n']}_seule.jpg"
                    try: x["image"] = lisible(decrire_f(f2) if essai else second_avis(f2))
                    except Exception as e: print("  vision : second avis indisponible", str(e)[:80], flush=True)
                avant = len(non); non = [x for x in non if x["image"]]          # second avis illisible : pas « vu deux fois »
                if non: _, non = _juger(v, non, juger)
                if avant != len(non): print(f"  vision : {avant - len(non)} alerte(s) levée(s) par le second avis", flush=True)
                non = confirmes + non
    if not vus: return []
    v["vision"] = vus                                        # gardé dans le contrôle : ce que le bot a VU, plan par plan
    par = {r.get("n"): r for r in rep.get("plans") or []}
    non = [(x, par.get(x["n"], {})) for x in non]
    pb = []
    # 10/12 (chien perdu, planche regardée : 1 vrai décalage, 1 fausse alerte « le passant est absent » sur une vidéo filmée
    # par le passant → vidéo JETÉE) : règle 2 ajustée le 09/12, seul le HORS SUJET est grave. Deux plans qui ne collent pas
    # à la voix se corrigent (fabrique.caler_les_plans) ; grave seulement si au moins 2 plans ET la moitié des plans jugés ne
    # montrent pas ce qui est dit (la vidéo ne montre pas son histoire : NickEh30, 2 plans sur 3).
    hors_sujet = len(non) >= 2 and len(non) * 2 >= len(vus)
    for x, r in non:
        pb.append({"gravite": "grave" if hors_sujet else "moyen",
                   "quoi": f"(vision, vu deux fois) la voix dit « {x['phrase'][:90]} » mais l'image montre : {x['image'][:140]} ({r.get('pourquoi', '')[:60]})",
                   "ou": f"{x['de']}→{x['a']} s"})
    return pb


def localiser(image, cible):
    """07/12 (créateur, Højbjerg : « une flèche sur le joueur, la vidéo en pause un instant, pour ceux qui ne le connaissent
    pas ») : où est `cible` (« le joueur en blanc qui frappe ») sur l'image ? → (x, y, l, h) en fractions (centre et taille),
    ou None. Qwen3-VL sait désigner un objet (cadre en millièmes de l'image)."""
    m, p = _charger()
    q = (f"Locate {cible} in this image. Answer only JSON: "
         '[{"bbox_2d": [x1, y1, x2, y2], "label": "..."}]')
    msgs = [{"role": "user", "content": [{"type": "image", "image": str(image)}, {"type": "text", "text": q}]}]
    x = p.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
    o = m.generate(**x, max_new_tokens=60, do_sample=False)
    rep = p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0]
    return lire_cadre(rep)


def _petite(image, cote=448):
    """Copie de l'image ramenée à `cote` px de grand côté (l'œil local n'a pas besoin de plus pour situer un sujet)."""
    from PIL import Image
    try:
        im = Image.open(image)
        if max(im.size) <= cote: return image
        k = cote / max(im.size); f = Path(tempfile.gettempdir()) / f"oeil_{os.getpid()}_{Path(str(image)).stem}.jpg"
        im.convert("RGB").resize((round(im.width * k), round(im.height * k)), Image.LANCZOS).save(f, quality=92)
        return f
    except Exception: return image


def lire_cadres(rep):
    """Tous les cadres « [x1, y1, x2, y2] » (millièmes) d'une réponse → [(x, y, l, h)] en fractions, sans les cadres absurdes."""
    out = []
    for n in re.finditer(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", rep or ""):
        x1, y1, x2, y2 = (float(v) / 1000 for v in n.groups())
        if 0 <= x1 < x2 <= 1.001 and 0 <= y1 < y2 <= 1.001 and (x2 - x1) * (y2 - y1) <= 0.6:
            out.append((round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3), round(x2 - x1, 3), round(y2 - y1, 3)))
    return out


_P = {}
PETITS = {"sur": "IDEA-Research/grounding-dino-tiny", "vif": "florence-community/Florence-2-base"}


def _petit(nom):
    if nom not in _P:
        import torch
        from transformers import AutoProcessor
        torch.set_num_threads(os.cpu_count() or 4)
        if nom == "sur": from transformers import GroundingDinoForObjectDetection as C
        else: from transformers import Florence2ForConditionalGeneration as C
        _P[nom] = (C.from_pretrained(PETITS[nom], dtype=torch.float32).eval(), AutoProcessor.from_pretrained(PETITS[nom]))
    return _P[nom]


def _cadres_px(boites, w, h):
    out = []
    for x1, y1, x2, y2 in boites:
        x1, y1, x2, y2 = max(0.0, x1 / w), max(0.0, y1 / h), min(1.0, x2 / w), min(1.0, y2 / h)
        if x1 < x2 and y1 < y2 and (x2 - x1) * (y2 - y1) <= 0.6:
            out.append((round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3), round(x2 - x1, 3), round(y2 - y1, 3)))
    return out


def nom_court(cible):
    """« the penguins on the snow » → « penguins » : les petits yeux veulent le nom du sujet, pas une phrase (mesuré :
    avec « the raccoon », l'article suffisait au sûr pour désigner des pingouins)."""
    t = re.sub(r"^(the|a|an|some|two|three|all)\s+", "", str(cible).strip().lower())
    t = re.split(r"\s+(?:on|in|at|with|near|behind|under|over|from|who|that|which|next)\s+", t)[0]
    return t.strip(" .") or str(cible)


def petit_oeil(image, cible, sur=False):
    """11/12 (créateur : « 2 à 10 s par image, c'est encore trop lent ») : deux petits yeux spécialisés dans « où est X »,
    mesurés sur les mêmes images que l'œil local. Le VIF (Florence-2, 0,2 milliard de paramètres) répond en 1,8 s mais
    désigne toujours quelque chose, même un raton absent ; le SÛR (Grounding DINO) met 5,5 s et ne rend rien quand le
    sujet n'est pas là. Le sûr confirme une fois par plan, le vif situe les autres instants."""
    import torch
    from PIL import Image
    im = Image.open(image).convert("RGB"); m, p = _petit("sur" if sur else "vif"); cible = nom_court(cible)
    if sur:
        x = p(images=im, text=str(cible).lower().rstrip(". ") + ".", return_tensors="pt")
        with torch.no_grad(): o = m(**x)
        r = p.post_process_grounded_object_detection(o, x.input_ids, threshold=0.35, text_threshold=0.25, target_sizes=[im.size[::-1]])[0]
        return _cadres_px([[float(v) for v in b] for b in r["boxes"]], *im.size)
    tache = "<OPEN_VOCABULARY_DETECTION>"; x = p(text=tache + str(cible), images=im, return_tensors="pt")
    with torch.no_grad(): o = m.generate(**x, max_new_tokens=120, num_beams=1, do_sample=False)
    r = p.post_process_generation(p.batch_decode(o, skip_special_tokens=False)[0], task=tache, image_size=im.size)
    return _cadres_px((r.get(tache) or {}).get("bboxes") or [], *im.size)


def localiser_tous(image, cible, sur=False):
    """11/12 (banc : pingouins, ratons — le détecteur ne connaît que 80 choses, le bot ne suivait alors personne) : l'œil
    local situe TOUT ce qui correspond à `cible` (« the penguins », « thick slices of meat ») → [(x, y, l, h)], vide si
    rien (vérifié : il ne trouve pas de raton sur une image de pingouins)."""
    if os.environ.get("SQUABOT_PETIT_OEIL", "1") != "0":
        try: return petit_oeil(image, cible, sur=sur)
        except Exception as e: print(f"    petit œil indisponible ({str(e)[:70]}) : œil local", flush=True)
    m, p = _charger()
    # 11/12 (créateur : « 20 à 30 s par image, c'est abusé ») : mesuré, l'œil LIT l'image en 2 s et ÉCRIT à 5 mots/s ; le
    # temps partait dans sa réponse (JSON + étiquettes, 83 jetons) et dans l'image pleine taille (176 s la première).
    # Image réduite à 448 px et réponse réduite aux seuls cadres (41 jetons) : 10 s, mêmes cadres.
    q = (f"Locate every instance of: {cible}. Answer only the boxes, nothing else, like: "
         "[x1, y1, x2, y2]; [x1, y1, x2, y2]")
    msgs = [{"role": "user", "content": [{"type": "image", "image": str(_petite(image))}, {"type": "text", "text": q}]}]
    x = p.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt")
    o = m.generate(**x, max_new_tokens=110, do_sample=False)
    return lire_cadres(p.batch_decode(o[:, x["input_ids"].shape[1]:], skip_special_tokens=True)[0])


def lire_cadre(rep):
    n = re.search(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", rep or "")
    if not n: return None
    x1, y1, x2, y2 = (float(v) / 1000 for v in n.groups())
    if not (0 <= x1 < x2 <= 1.001 and 0 <= y1 < y2 <= 1.001) or (x2 - x1) * (y2 - y1) > 0.6: return None
    return round((x1 + x2) / 2, 3), round((y1 + y2) / 2, 3), round(x2 - x1, 3), round(y2 - y1, 3)
