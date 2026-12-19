"""Contrôle d'une vidéo finie, comme le créateur la regarde (retours du 02/12 sur le rugby) : du moins cher au plus cher.

1. Mesures ffmpeg/OpenCV, sans IA : images figées (freezedetect), bandes noires, flou, flash blanc, volume (LUFS).
2. Règles de la maison : musique déjà entendue sur la chaîne, actu sans clip, score jamais visible dans un match.
3. Facultatif : une IA de vision regarde la planche avec la liste des exigences du créateur (docs/exigences-montage.md).

Idées reprises du skill « video-qa » de mrpaidsocial-video-editor-agent (freezedetect, zones de texte, flash) ;
code écrit ici (le dépôt n'a pas de licence).

    python -m squabot controler <id>        → une vidéo
    python -m squabot controler --publiees  → toutes les vidéos publiées (rapport dans data/controles/<date>.md)
"""
import datetime, json, re, subprocess
from pathlib import Path
from . import config

GRAVE, MOYEN, CONSEIL = "grave", "moyen", "conseil"


def _ff(args):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", *args, "-f", "null", "-"], capture_output=True, text=True).stderr


def _duree(mp4):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                       capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def figees(mp4, duree, fin=4.0):
    """Passages où l'image ne bouge pas (hors appel à l'action final). Le créateur : « je veux rien voir de fixe »."""
    log = _ff(["-i", str(mp4), "-vf", "freezedetect=n=0.004:d=1.2", "-an"])
    debuts = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    fins = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", log)] + [duree]
    out = [(a, min(b, duree - fin)) for a, b in zip(debuts, fins) if a < duree - fin]
    return [(round(a, 1), round(b, 1)) for a, b in out if b - a >= 1.2]


def images(mp4, duree):
    """Une image par seconde : part de l'écran utilisée (bandes noires), netteté, flash blanc."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(str(mp4)); res = []
    t = 0.5
    while t < duree:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
        if not ok: break
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        # bande noire = lignes noires ET uniformes, collées au bord haut ou bas (une scène de nuit n'en est pas une)
        lignes = (g.mean(axis=1) > 18) | (g.std(axis=1) > 8)
        y0, y1 = (np.argmax(lignes), len(lignes) - np.argmax(lignes[::-1])) if lignes.any() else (0, 0)
        utile = (y1 - y0) / len(lignes)
        # 13/12 (Inoxtag jeté pour « bandes noires » : t-shirt noir en bas, haut de l'image plein) : une bande d'un seul côté
        # est une scène sombre (vêtement, sol, plafond), jamais une bande ; nos plans sont centrés, une vraie bande (ou un
        # écran noir à texte) assombrit le haut ET le bas.
        if lignes.any() and (y0 < 0.02 * len(lignes) or len(lignes) - y1 < 0.02 * len(lignes)): utile = 1.0
        # netteté au centre (hors titres et sous-titres) : 90e centile du laplacien, peu sensible au texte posé dessus
        zone = g[int(g.shape[0] * .32):int(g.shape[0] * .6), g.shape[1] // 6: -g.shape[1] // 6]
        net = float(np.percentile(np.abs(cv2.Laplacian(zone, cv2.CV_64F)), 90)) if zone.size and zone.mean() > 18 else 99.0
        # empreinte de l'image (hors titres et sous-titres) : repère une même image qui revient plus loin
        z2 = cv2.resize(g[int(g.shape[0] * .15):int(g.shape[0] * .62)], (9, 8), interpolation=cv2.INTER_AREA)
        emp = int("".join("1" if b else "0" for b in (z2[:, 1:] > z2[:, :-1]).flatten()), 2)
        noir = float((g < 22).mean()) > 0.95
        res.append({"t": round(t, 1), "utile": round(utile, 2), "net": round(net), "blanc": float(g.mean()) > 225,
                    "noir": noir, "emp": emp})
        if noir:
            # 10/12 (Harry Potter HBO : 1 image noire isolée = fondu de la bande-annonce, vidéo jetée) : le noir n'est un
            # écran cassé que s'il TIENT. On regarde 0,4 s avant et après ; hors de la vidéo, on compte noir.
            def _noir(u):
                if u < 0 or u >= duree: return True
                cap.set(cv2.CAP_PROP_POS_MSEC, u * 1000); ok2, f2 = cap.read()
                return (not ok2) or float((cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY) < 22).mean()) > 0.95
            res[-1]["noir_tenu"] = _noir(t - 0.4) or _noir(t + 0.4)
        t += 1.0
    cap.release()
    return res


def revues(im, ecart=4.0, seuil=10):
    """04/12 (créateur : « les mêmes images reviennent en boucle ») : instants où une image déjà montrée revient,
    après au moins `ecart` s et une autre image entre les deux (un plan tenu n'est pas un retour)."""
    pareil = lambda a, b: bin(a["emp"] ^ b["emp"]).count("1") <= seuil
    out = []
    for j, b in enumerate(im):
        for i, a in enumerate(im[:j]):
            if b["t"] - a["t"] >= ecart and pareil(a, b) and any(not pareil(a, c) for c in im[i + 1:j]):
                out.append((a["t"], b["t"])); break
    return out


def silence_max(mp4, seuil_db=-45, mini=2.0):
    """AUDIT-4PORTES-1812@1 : plus long silence (sous `seuil_db`, d'au moins `mini` s) de la piste son, en s ; 0 si aucun."""
    t = _ff(["-i", str(mp4), "-af", f"silencedetect=noise={seuil_db}dB:d={mini}", "-vn"])
    d = [float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", t)]
    debuts = re.findall(r"silence_start:\s*(-?[\d.]+)", t)
    if len(debuts) > len(d):                                  # silence jusqu'à la fin : durée = fin du fichier - début
        try: d.append(float(probe_duree(mp4)) - float(debuts[-1]))
        except Exception: d.append(mini + 0.1)
    return round(max(d), 1) if d else 0.0


def probe_duree(mp4):
    import subprocess
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                                capture_output=True, text=True, timeout=60).stdout.strip())


def lufs(mp4):
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", _ff(["-i", str(mp4), "-af", "ebur128", "-vn"]))
    return float(m[-1]) if m else None


def score_montre(v):
    """Match : un passage montré contenait-il le score incrusté (OCR de la veille) ?"""
    vus = config.RACINE / "data" / "x" / "vus"
    for p in v.get("plans") or []:
        for w in p.get("visuels") or []:
            if not w.get("x"): continue
            f = vus / w["x"].rstrip("/").split("/")[-1].split("?")[0] / "vu.json"
            if not f.exists(): continue
            d0 = float(w.get("debut") or 0)
            for m in json.loads(f.read_text()).get("medias", []):
                if any(t.get("score") and d0 - 1 <= t["t"] <= d0 + 8 for t in m.get("textes_ecran") or []): return True
    return False


SPORT = re.compile(r"\b(match|essai|but|score|finale|victoire|défaite|rugby|foot|ligue|coupe|championnat|nba|tennis)\b", re.I)


def controler(v, mp4, ia=False):
    """→ {"note": 0-10, "problemes": [{"gravite", "quoi", "ou"}], "mesures": {...}}"""
    v = {**v, "theme": v.get("theme") or (config.comptes().get(v.get("compte")) or {}).get("theme")}
    duree = _duree(mp4)
    pb = []
    # 18/12 (VIDEO-1S-1812@1) : 5 vidéos de 1,0 s (30 images) pour 19 à 28 s prévues sont parties sans alerte
    prevue = float(v.get("duree") or 0)
    if prevue and abs(duree - prevue) > 0.1 * prevue:
        pb.append({"gravite": GRAVE, "quoi": f"écran cassé : vidéo tronquée, {duree:.1f} s réelles pour {prevue:.1f} s prévues",
                   "ou": "toute la vidéo"})
    fx = figees(mp4, duree)
    total_fige = sum(b - a for a, b in fx)
    if fx:
        g = GRAVE if total_fige > 0.25 * duree or max(b - a for a, b in fx) > 4 else MOYEN
        pb.append({"gravite": g, "quoi": f"image figée {total_fige:.0f} s au total (rien ne bouge)",
                   "ou": ", ".join(f"{a:g}-{b:g} s" for a, b in fx[:6])})
    im = images(mp4, duree)
    if im:
        petit = [x for x in im if x["utile"] < 0.85]       # 03/12 (créateur) : les bandes noires « cassent » la vidéo
        moy = sum(x["utile"] for x in im) / len(im)
        if len(petit) > 0.15 * len(im) and moy < 0.9:      # 03/12 : 94 % = scènes sombres plein écran (Rayman, Justice), pas des bandes
            severes = [x for x in im if x["utile"] < 0.7]   # 14/12 (revue de Chat) : la moyenne peut cacher un passage cassé
            if moy >= 0.8 and len(severes) <= 0.1 * len(im):   # 13/12 (M1-01) : bandes modérées partout = recadrage, pas jetée
                pb.append({"gravite": MOYEN, "quoi": f"bandes noires modérées : l'image occupe {100 * moy:.0f} % de la hauteur, à recadrer (zoom)",
                           "ou": f"{len(petit)} s sur {len(im)}"})
            else:
              pb.append({"gravite": GRAVE, "quoi": f"grandes bandes noires : l'image n'occupe que {100 * moy:.0f} % de la hauteur",
                         "ou": f"{len(petit)} s sur {len(im)}"})
        flous = [x for x in im if x["net"] < 2.5]          # image presque unie : floue ou vide
        if len(flous) > 0.2 * len(im):
            pb.append({"gravite": GRAVE if len(flous) > 0.4 * len(im) else MOYEN, "quoi": "images floues",
                       "ou": ", ".join(f"{x['t']:g} s" for x in flous[:8])})
        # 04/12 (créateur) : les 2 premières secondes sont les plus importantes, jamais floues (mesure sur le fond sans texte)
        mfond = v.get("mesures_fond") or {}
        ouv = mfond.get("ouverture")
        if mfond.get("net"):                     # 10/12 : rejugé avec la règle du jour (une règle corrigée vaut aussi pour le stock)
            from . import placement
            ouv = placement.ouverture_floue(mfond["net"])
        # 10/12 (règle du 09/12 : seul un défaut grave jette) : un début mou n'est pas un écran cassé. Il est signalé,
        # la fabrique l'évite à la source (ouverture_nette, critère absolu), mais la vidéo n'est plus jetée pour ça.
        if ouv: pb.append({"gravite": MOYEN, "quoi": ouv, "ou": "0-2 s",
                           "action": "ouvrir sur le passage le plus net du clip (ou sur le clip le plus net)"})
        rev = revues([x for x in im if "emp" in x])
        if len(rev) >= 3:
            pb.append({"gravite": MOYEN, "quoi": f"même image revue {len(rev)} fois (une image nouvelle à chaque plan)",
                       "ou": ", ".join(f"{a:g}→{b:g} s" for a, b in rev[:5])})
        blancs = [x for x in im if x["blanc"]]
        if blancs: pb.append({"gravite": MOYEN, "quoi": "image blanche / flash", "ou": ", ".join(f"{x['t']:g} s" for x in blancs[:5])})
        # 05/12 (Avengers : écran noir avec texte 1 s, vu seulement par l'IA) : leçon passage-noir-blanc-uni mesurée
        noirs = [x for x in im if x.get("noir")]
        tenus = [x for x in noirs if x.get("noir_tenu", True)]
        if tenus: pb.append({"gravite": GRAVE, "quoi": "écran noir (avec ou sans texte) : jamais de passage uni",
                             "ou": ", ".join(f"{x['t']:g} s" for x in tenus[:5])})
        elif noirs: pb.append({"gravite": CONSEIL, "quoi": "noir très bref (moins de 0,8 s : coupe au noir de la source)",
                               "ou": ", ".join(f"{x['t']:g} s" for x in noirs[:5]),
                               "action": "décaler le plan de 0,5 s pour sortir du fondu"})
    l = lufs(mp4)
    try: sil = silence_max(mp4)
    except Exception: sil = None
    from .qualite import portes as _portes                    # AUDIT-4PORTES-1812@1 : son absent, muet ou troué = grave
    for q in _portes(v, {"lufs": l, "silence_max_s": sil}):
        pb.append({"gravite": GRAVE, "quoi": q, "ou": "toute la vidéo"})
    if l is not None and not -17.5 <= l <= -10.5:
        pb.append({"gravite": MOYEN, "quoi": f"volume {l:.1f} LUFS (cible -14)", "ou": "toute la vidéo"})
    # règles de la maison
    plans = v.get("plans") or []
    n_clip = sum(1 for p in plans if any(w.get("x") for w in p.get("visuels") or []))
    # part du script dite sur une image fixe (photo zoomée) : le créateur veut voir des choses bouger
    part_fixe, part_motion = parts(v)
    if part_fixe > 0.3 and v.get("format_visuel") != "anime":
        pb.append({"gravite": GRAVE if part_fixe > 0.6 else MOYEN, "quoi": f"{100 * part_fixe:.0f} % de la vidéo sur des images fixes (photos zoomées)",
                   "ou": "remplacer par des clips"})
    if part_motion > 0.5:          # 12/12 : nos cartes sont voulues mais une actu montre d'abord l'événement (jamais grave)
        pb.append({"gravite": CONSEIL, "quoi": f"{100 * part_motion:.0f} % de la vidéo sur des cartes animées : montrer davantage "
                   "l'événement (clips)", "ou": "toute la vidéo"})
    sources = {w["x"] for p in plans for w in p.get("visuels") or [] if w.get("x")}
    mini = int((config.themes().get(v.get("theme")) or {}).get("clips_mini") or 0)
    if mini and len(sources) < mini:
        # 03/12 (créateur) : un seul clip répété toute la vidéo = illisible ; vidéo de 25-35 s → 2 clips au moins.
        # 12/12 (leçon mise-a-jour-sans-angle-mort) : le minimum vient du thème (clips_mini) ; écrit « jeux-video » en dur,
        # il ne s'appliquait plus depuis que la chaîne avait changé de thème (04/12).
        pb.append({"gravite": GRAVE, "quoi": f"seulement {len(sources)} clip(s) différent(s) : il en faut au moins {mini}",
                   "ou": "toute la vidéo"})
    if v.get("theme") == "drama-objets" and not v.get("video_h3_url"):
        # 03/12 (créateur) : images fixes animées = « stop motion, un PowerPoint littéralement », banni pour le drama.
        # 05/12 : la version plans fixes est une ÉTAPE (la voix et le minutage servent aux clips H3) : si les clips sont
        # attendus, elle n'est pas refusée (sinon les clips ne sont jamais lancés) ; elle ne part JAMAIS telle quelle.
        pb.append({"gravite": "attente" if v.get("h3_attendu") else GRAVE,
                   "quoi": "drama en images fixes animées (diaporama) : vrais clips H3 obligatoires",
                   "ou": "toute la vidéo"})
    if v.get("verite") == "verifiee" and plans and n_clip == 0:
        pb.append({"gravite": GRAVE, "quoi": "actu racontée sans aucun clip de l'événement (photos qui défilent)", "ou": "tous les plans"})
    if n_clip and v.get("verite") == "verifiee" and SPORT.search(v.get("titre", "") + " " + v.get("script", "")) and not score_montre(v):
        pb.append({"gravite": CONSEIL, "quoi": "match : le score incrusté de la télé n'apparaît dans aucun clip montré",
                   "ou": "chercher un résumé/highlights avec le score"})
    autres = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json"))[-80:]:
        try: w = json.loads(f.read_text())
        except Exception: continue
        if w.get("compte") == v.get("compte") and w.get("id") != v.get("id") and w.get("credit_musique"): autres.append(w["credit_musique"])
    if v.get("credit_musique") and v["credit_musique"] in autres[-8:]:
        pb.append({"gravite": MOYEN, "quoi": "musique déjà entendue récemment sur la chaîne", "ou": v["credit_musique"]})
    regard = None
    if ia:
        # 07/12 (leçon monteur-gemini) : Gemini regarde ET écoute la vidéo entière ; la planche d'images fixes reste en secours
        try:
            from . import monteur
            regard = monteur.regarder(v, mp4)
        except Exception as e:
            print("  monteur Gemini impossible :", str(e)[:120], flush=True)
        vus = regard["problemes"] if regard else regard_ia(v, Path(mp4).parent / "planche.jpg")
        # 04/12 (fausse alerte Yamal, Iron Man, Laylow) : l'IA lit la planche (1 image/s) et prend un clip peu mobile pour
        # des « images fixes ». La mesure réelle fait foi : peu de photos et rien de figé → l'avis IA ne peut pas être grave.
        # 12/12 : même chose pour nos cartes animées prises pour des « gabarits » ; une consigne recopiée n'est pas un défaut.
        vus = fausses_alertes(dict(v, duree=duree), vus, part_fixe, total_fige)      # leçon ia-hors-de-la-video
        vus = dementis(v, vus, mp4)        # leçon fait-dementi-par-les-sources : la mémoire de l'IA ne juge pas un fait sourcé
        vus = contre_verifier(v, mp4, vus)
        # 12/12 (ballon en chocolat : « Sous-titres espagnols d'origine visibles », nature « autre », jamais corrigé) :
        # ce défaut a désormais sa correction automatique (remontage, bandes effacées en entier)
        vus = [dict(x, nature="sous-titres-source") if SOUS_TITRES_SOURCE.search(str(x.get("quoi", ""))) and x.get("nature") in (None, "", "autre")
               else x for x in vus]
        vus = [dict(x, gravite=MOYEN, hors_liste_grave=True) if x.get("gravite") == GRAVE and not grave_reel(x.get("quoi"), x.get("nature")) else x
               for x in vus]                    # 10/12 : seule la liste grave du créateur jette (grave_reel)
        pb += vus
        # 07/12 (créateur : « le bot ne sait pas ce qu'il voit ») : regard local plan par plan (vision.py) : le modèle décrit
        # l'image sans connaître la phrase, un modèle de texte gratuit compare. Gratuit ; sauté si le modèle manque.
        try:
            from . import vision
            pb += vision.regarder(v, mp4)
        except Exception as e:
            print("  regard local impossible :", str(e)[:120], flush=True)
        hs = hors_sujet_majoritaire(v, pb)          # leçon hors-sujet-majoritaire : la somme des plans faux fait la vidéo
        if hs: pb.append({"gravite": GRAVE, "nature": "hors-sujet", "quoi": hs, "ou": "toute la vidéo"})
    # 07/12 (NickEh30, Léon Marchand : GTA 6 à l'image sur Glitch2fou, chaîne zéro GTA) : CLIP (local, gratuit) reconnaît GTA
    # à l'image, même quand ni le titre, ni le script, ni la source ne le disent.
    th = config.themes().get((config.comptes().get(v.get("compte")) or {}).get("theme"), {}) or {}
    if th.get("sujet_interdit") and re.search(th["sujet_interdit"], "gta", re.I):
        try:
            g = gta_a_l_image(mp4)
            if g and (g["moyenne"] >= SEUIL_GTA or g["part"] >= 0.3):
                pb.append({"gravite": GRAVE, "quoi": f"GTA à l'image ({int(g['part'] * 100)} % des images, mesure CLIP) : interdit sur "
                           f"cette chaîne (leçon gta-a-l-image)", "ou": "toute la vidéo"})
        except Exception as e: print("  mesure GTA impossible :", str(e)[:120], flush=True)
    try:                                           # 10/12 : les yeux compilés (sujets, textes lus, netteté, saccades) — constats « conseil », jamais bloquants
        from . import regard as _yeux           # jamais « regard » : ce nom porte déjà l'avis du monteur dans cette fonction
        pb += _yeux.regarder(v, mp4)
    except Exception as e: print("  yeux compilés ignorés :", str(e)[:80], flush=True)
    ryt = None
    try:                                           # 11/12 : rythme seconde par seconde, comparé au décrochage réel de la chaîne
        from . import rythme as _ry
        ryt = _ry.mesurer(mp4); pb += _ry.constats(ryt, v.get("compte"))
    except Exception as e: print("  rythme ignoré :", str(e)[:80], flush=True)
    mvt = mouvement_local(mp4)
    if v.get("theme") == "drama-objets" and v.get("video_h3_url") and mvt is not None and mvt < SEUIL_MOUVEMENT:
        pb.append({"gravite": GRAVE, "quoi": f"personnages quasi immobiles (mouvement {mvt:g} < {SEUIL_MOUVEMENT:g}) : un diaporama, "
                   "pas un dessin animé (leçon drama-mouvement-mesure)", "ou": "toute la vidéo"})
    if v.get("theme") == "drama-objets" and v.get("h3_attendu") and not v.get("video_h3_url"):
        # 05/12 : version plans fixes d'un drama = étape avant les clips H3 ; ce qui ne vient que des images fixes
        # (figé, diaporama, image fixe vue par l'IA) attend les clips au lieu de faire jeter l'épisode.
        pb = [dict(x, gravite="attente") if x["gravite"] == GRAVE and (FIXE_IA.search(x["quoi"]) or re.search(r"fig[ée]|bouge|clip", x["quoi"], re.I))
              else x for x in pb]
    note = max(0, 10 - sum({GRAVE: 3, MOYEN: 1.5, CONSEIL: 0.5}.get(p["gravite"], 0) for p in pb))
    return {"note": round(note, 1), "problemes": pb, "le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            **({"monteur": {k: regard[k] for k in ("note_spectateur", "accroche", "decroche_a", "montage", "modele")}} if regard else {}),
            **({"vision": v["vision"]} if v.get("vision") else {}),          # ce que le bot a vu, plan par plan
            "mesures": {"duree": round(duree, 1), "mouvement": mvt, "part_fixe": round(part_fixe, 2), "part_motion": round(part_motion, 2), "fige_s": round(total_fige, 1), "lufs": l, "silence_max_s": sil, "plans_clip": n_clip, **({"rythme": ryt} if ryt else {}),
                        "hauteur_utile": round(sum(x["utile"] for x in im) / len(im), 2) if im else None}}


# 12/12 : ce que l'IA écrit quand un sous-titre de la source reste lisible (« sous-titres espagnols d'origine visibles »)
SOUS_TITRES_SOURCE = re.compile(r"sous-titres?\b[^.]{0,40}?\b(?:d'origine|originaux|de la source|du clip|incrust[ée]s? sur les images|"
                                r"anglais|espagnols?|chinois|japonais|cor[ée]ens?|arabes?|portugais|italiens?|allemands?|russes?)"
                                # 12/12 (leçon textes-source-partout-effaces) : « étiquettes en anglais du clip », « texte en
                                # portugais » : le texte d'origine qui n'est pas un sous-titre est effacé de la même façon
                                r"|(?:[ée]tiquettes?|l[ée]gendes?|inscriptions?|textes?)\s+(?:incrust[ée]e?s?\s+)?en\s+(?:anglais|"
                                r"espagnol|chinois|japonais|cor[ée]en|arabe|portugais|italien|allemand|russe)", re.I)

SEUIL_GTA = 0.35
_GTA = ["a screenshot of the video game Grand Theft Auto", "a screenshot of GTA 6 in Vice City, Miami, Florida",
        "a GTA gameplay screenshot with the minimap in the corner"]
_AUTRES = ["a screenshot of the video game Fortnite", "a screenshot of the video game Valorant", "a screenshot of the video game Spider-Man",
           "a screenshot of the video game Minecraft", "a screenshot of a first person shooter video game", "a screenshot of the video game Roblox",
           "a screenshot of a fantasy video game", "a screenshot of a video game", "a Twitch streamer with a webcam",
           "a real photo of real life", "a sports match on TV", "a robot in real life"]


def gta_a_l_image(mp4, pas=2.0):
    """Probabilité CLIP que chaque image (toutes les 2 s, bandes de texte retirées) soit du GTA, face à d'autres jeux et à la
    vraie vie. Étalonné le 07/12 sur 13 vidéos Glitch2fou : GTA 0,39 à 0,53 de moyenne, autres jeux et vraie vie ≤ 0,23.
    → {"moyenne", "part"} (part = images à plus de 0,5) ou None."""
    import tempfile, cv2, numpy as np
    from . import pertinence
    cap = cv2.VideoCapture(str(mp4)); fps = cap.get(5) or 30; n = int(cap.get(7))
    with tempfile.TemporaryDirectory() as d:
        imgs = []
        for i, t in enumerate(np.arange(1, max(1.0, n / fps - 1), pas)):
            cap.set(1, int(t * fps)); ok, im = cap.read()
            if ok:
                h = im.shape[0]; p = f"{d}/{i}.jpg"; cv2.imwrite(p, im[int(h * .15):int(h * .85)]); imgs.append(p)
        if not imgs: return None
        s = pertinence.scores(imgs, _GTA + _AUTRES) * 100
    pr = np.exp(s - s.max(1, keepdims=True)); pr /= pr.sum(1, keepdims=True)
    g = pr[:, :len(_GTA)].sum(1)
    return {"moyenne": round(float(g.mean()), 2), "part": round(float(np.mean(g > 0.5)), 2)}


def mouvement_local(mp4, pas=0.5, dt=0.2):
    """05/12 (créateur, Frigo Drama : « un PowerPoint de merde ») : mouvement PROPRE de ce qu'on filme, zoom et panoramique
    retirés (flux optique moins le mouvement global de caméra), 95e centile par instant. Étalonné le 05/12 : images fixes
    animées 0,4 ; clips H3 quasi immobiles 2,8 ; vrais clips (manège, robot) 9 à 17. Rend la médiane (None si illisible)."""
    try:
        import cv2, numpy as np
    except Exception:
        return None
    c = cv2.VideoCapture(str(mp4)); fps = c.get(5) or 30; n = int(c.get(7)); res, t = [], 0.3
    while (t + dt) * fps < n - 1:
        fr = []
        for u in (t, t + dt):
            c.set(cv2.CAP_PROP_POS_FRAMES, int(u * fps)); ok, f = c.read()
            if not ok: break
            fr.append(cv2.cvtColor(cv2.resize(f, (270, 480)), cv2.COLOR_BGR2GRAY)[40:330])    # sans les sous-titres
        if len(fr) < 2: break
        fl = cv2.calcOpticalFlowFarneback(fr[0], fr[1], None, 0.5, 3, 15, 3, 5, 1.2, 0)
        h, w = fr[0].shape; ys, xs = np.mgrid[0:h:6, 0:w:6]
        p0 = np.stack([xs.ravel(), ys.ravel()], 1).astype(np.float32); d = fl[ys.ravel(), xs.ravel()]
        M, _ = cv2.estimateAffinePartial2D(p0, p0 + d, ransacReprojThreshold=1.0)
        if M is not None:
            r = np.linalg.norm(d - (p0 @ M[:, :2].T + M[:, 2] - p0), axis=1)
            res.append(float(np.percentile(r, 95)))
        t += pas
    c.release()
    return round(float(np.median(res)), 2) if res else None


SEUIL_MOUVEMENT = 5.0       # drama : en dessous, personnages quasi immobiles = diaporama (grave)


# 10/12 (règle du 09/12, appliquée aussi à la fabrication) : un défaut vu par l'IA ne JETTE que s'il est dans la liste
# grave du créateur (droits d'auteur, nudité, haine, fait inventé, hors sujet, écran ou son cassé, démonétisation).
# Le reste devient « moyen » : gardé dans le contrôle, lu par le verdict avant publication, corrigé, pas jeté.
VRAI_GRAVE = re.compile(r"nudit|sexuel|mineur|enfant identifiable|droits? d.auteur|copyright|content id|revendication|"
                        r"haine|racis|insulte|invent|faux fait|fausse info|hors[- ]sujet|sans rapport|autre sujet|"
                        r"ne montre (jamais|pas|absolument pas|aucun)|montre autre chose|"
                        r"[ée]crans? (noir|vide|blanc)|passages? noirs?|noir complet|image (noire|vide)|aucune image|sans image|"
                        r"[ée]cran \w+ uni|fonds? unis?|aplat|carton de (fin|cha[iî]ne)|logo d.un diffuseur|"
                        r"son (cass|coup|absent|satur)|muet|inaudible|(?:[ée]cran|image|vid[ée]o) (?:enti[èe]re(?:ment)? )?illisible|d[ée]mon[ée]tis|casino|paris? sportif|"
                        r"arme|sang|violence|mort|cadavre|main.{0,30}d[ée]form|doigts", re.I)


# 10/12 (revue de 134 défauts « graves » d'IA, stock du 08 au 10/12) : le hors-sujet se dit de vingt façons (« au lieu de
# montrer le vrai match », « aucun rapport avec le script », « la voix parle de basket alors que les images montrent du
# football ») : la liste de mots en laissait passer. L'IA qui voit la vidéo classe donc elle-même chaque défaut (« nature »)
# et les tournures sûres du hors-sujet sont ajoutées. Un détail décalé (un ingrédient, l'ordre de deux gestes) reste non grave.
# 17/12 (créateur, répété trois fois) : nos images sont les images ORIGINALES du moment ; le visage, le montage, l'écran
# partagé ou les textes d'un autre créateur = copie, défaut grave (cas Adeyemi, Real, Slavia, Bernardo, Aleksib).
# 18/12 (contre-avis de Dot) : une face cam ou un écran partagé seuls ne prouvent pas une reprise (face cam du streamer
# sujet, split natif du diffuseur) : il faut qu'un AUTRE créateur, une page de reprise ou un reposteur soit nommé.
COPIE_CREATEUR = re.compile(r"autre cr[ée]ateur|cr[ée]ateur (?:incrust|film|face|qui (?:r[ée]agit|commente))|"
                            r"cr[ée]ateur r[ée]agit|page (?:de reprise|fan)|reposteur|"
                            r"montage d.un (?:autre|fan|cr[ée]ateur)|pr[ée]sentateur d.un m[ée]dia incrust|"
                            r"copie (?:du contenu )?d.un (?:autre )?cr[ée]ateur", re.I)
NATURES_GRAVES = {"copie", "hors-sujet", "droits", "nudite", "haine", "fait-invente", "ecran-casse", "son-casse", "demonetisation"}
HORS_SUJET = re.compile(r"au lieu de montrer|[àa] la place (du|de la|des) vra|(sans )?aucun rapport avec (le|la|l.) ?(script|sujet|voix|th[èe]me|[ée]v[ée]nement)|"
                        r"ne correspond\w* (pas du tout|absolument pas|en rien) (au|[àa] la) (script|voix|sujet)|d[ée]calage total entre le script|"
                        r"alors que (les images?|l.image|le visuel|la vid[ée]o|les plans) (montre\w*|affiche\w*) (un|une|des|du) (autre|match|jeu|sc[èe]ne de jeu)|"
                        r"absence totale de clips? (de|du|des) (match|l.[ée]v[ée]nement|buts?)|ne sont pas pr[ée]sents? [àa] l.image", re.I)


# 13/12 (Regragui, MrBeast, Declan Rice, Ninho) : l'IA de la planche classait « fait inventé » (grave, vidéo jetée) des défauts
# d'image (« les 2 premières secondes sont une image figée ») ou un simple doute (« risque d'image sans rapport ou de fait
# inventé »). Le classement doit se lire dans le texte : un fait faux nommé, sans doute. Sinon, défaut à corriger, pas à jeter.
FAIT_FAUX = re.compile(r"invent|\bfaux\b|fausses?\b|inexact|erron|incorrect|contredit (l.actualit|les faits|la source|le script)|"
                       r"n.existe pas|n.a jamais eu lieu|mauvais(?:e)? (?:score|nom|joueur|chiffre|date|club|ann[ée]e)|"
                       r"alors que (?:l.image|le clip|la vid[ée]o|les images?) (?:montre|affiche)", re.I)
DOUTE = re.compile(r"\brisque d|peut[- ]?[êe]tre|possiblement|probablement|pourrai[te]|[àa] v[ée]rifier|incertain", re.I)
FOND = re.compile(r"invent|faux fait|fausse info|hors[- ]sujet|sans rapport|autre sujet", re.I)


# 13/12 (Harry Potter, leçon fait-dementi-par-les-sources) : l'IA déclare « inventé » de mémoire un fait que les articles lus
# par le bot disent mot pour mot. L'accusation est confrontée aux sources gardées (preuves.dementi) avant de jeter la vidéo.
ACCUSE_FAUX = re.compile(r"invent|n.existe pas|n.a jamais eu lieu|\bfaux\b|fausses?\b|erron|inexact|fictif|fictive", re.I)


def accuse_fait(x):
    """Ce défaut accuse-t-il la vidéo de dire un fait faux ?"""
    if not isinstance(x, dict): return False
    n = str(x.get("nature") or "").lower()
    return n == "fait-invente" or (n in ("", "autre", "a-verifier") and bool(ACCUSE_FAUX.search(str(x.get("quoi", "")))))


def dossier_video(v, mp4=None):
    d = config.RACINE / "data" / "videos" / str(v.get("id") or "")
    if (d / "sources.json").exists() or mp4 is None: return d
    return Path(mp4).parent


def dementis(v, vus, mp4=None):
    """Un « fait inventé » grave dont chaque nom et nombre visé est dans les sources lues → moyen (rien à jeter) ; la note
    garde les termes retrouvés. Sans sources gardées, rien ne change (le doute reste au contrôle d'avant)."""
    from . import preuves
    d, out = dossier_video(v, mp4), []
    for x in vus:
        if x.get("gravite") == GRAVE and accuse_fait(x):
            if preuves.atomique_strict(v):
                from . import preuves_atomiques as p
                corpus, exploitable = p.charger(d)
                if exploitable:
                    decision = p.verdict_accusation(x.get("quoi"), v.get("script"), corpus)
                    if decision == p.CONTREDIT:
                        x = dict(x, quoi="fait faux : affirmation ciblée contredite par une citation exacte")
                    else:
                        libelle = "affirmation sourcée" if decision == p.ETABLI else "preuve insuffisante : à vérifier"
                        x = dict(x, gravite=MOYEN, nature="a-verifier", quoi=libelle)
                    out.append(x)
                    continue
            t = preuves.dementi(x.get("quoi"), v, d)
            if t:
                print(f"  « fait inventé » démenti par les sources : {', '.join(t)[:120]}", flush=True)
                x = dict(x, gravite=MOYEN, nature="a-verifier", dementi=t,
                         quoi=str(x.get("quoi")) + " [démenti par les sources lues : " + ", ".join(t)[:100] + "]")
        out.append(x)
    return out


VISION_VU = re.compile(r"\(vision, vu deux fois\) la voix dit « (.{8,90}?)(?: »|$)")
# Une image d'une AUTRE NATURE que le récit (jeu vidéo, anime) se voit sans connaître personne ; « un inconnu, pas Robert
# Downey Jr » (l'œil local ne reconnaît pas les célébrités : Kai Cenat et le casting d'Avengers, vrai live) ne compte pas.
AUTRE_NATURE = re.compile(r"jeu vid[ée]o|\banime\b|type anime|d.anime|dessin anim|s[ée]quence d.animation|personnages? anim[ée]s?|"
                          r"manga|cartoon|cin[ée]matique|images? de synth[èe]se", re.I)
RECIT_JEU = re.compile(r"\bjeux?\b|gaming|gamer|\banime\b|manga|dessin anim|console|playstation|xbox|nintendo|fortnite|gta|"
                       r"minecraft|pok[ée]mon|zelda|mario|stream|twitch|e-?sport|speedrun", re.I)


def hors_sujet_majoritaire(v, problemes=None):
    """13/12 (WTF Club, Evenepoel « prête » : 3 phrases sur 5 sur du cyclisme illustrées par un jeu vidéo et un anime) :
    chaque alerte « la voix dit … mais l'image montre … » était jugée seule (un plan mal choisi = réparable) et la vidéo était
    gardée. Quand la MAJORITÉ des phrases (2 au moins) d'un récit du monde réel a, vue par deux yeux, une image d'une autre
    nature (jeu vidéo, anime), la vidéo entière est hors sujet : grave. → motif (texte lu par le décideur) ou ''."""
    pbs = problemes if problemes is not None else ((v.get("controle") or {}).get("problemes") or [])
    if RECIT_JEU.search(str(v.get("script") or "") + " " + str(v.get("titre") or "")): return ""
    vues = set()
    for p in pbs:
        if not isinstance(p, dict) or p.get("gravite") != GRAVE: continue
        q = str(p.get("quoi", "")); m = VISION_VU.match(q)
        if m and AUTRE_NATURE.search(q.split("l'image montre", 1)[-1]): vues.add(m.group(1)[:20].lower())
    phrases = [x for x in re.split(r"(?<=[.!?…])\s+|\n+", str(v.get("script") or "")) if len(x.split()) >= 3]
    if len(vues) >= 2 and phrases and len(vues) >= 0.5 * len(phrases):
        return (f"majorité d'images sans rapport avec le récit : {len(vues)} phrases sur {len(phrases)} montrent autre chose "
                "(vision, vu deux fois)")
    return ""


def nature_lue(quoi, nature=None):
    """La nature donnée par l'IA, sauf un « fait inventé » que son texte ne montre pas (défaut d'image, doute) : à vérifier."""
    n = str(nature or "").strip().lower()
    if n == "fait-invente" and (not FAIT_FAUX.search(str(quoi)) or DOUTE.search(str(quoi))): return "a-verifier"
    return n


def grave_reel(quoi, nature=None):
    """Un défaut « grave » annoncé par une IA l'est-il selon la liste du créateur ? `nature` = le classement donné par l'IA."""
    q = str(quoi)
    if nature_lue(q, nature) in NATURES_GRAVES: return True
    if HORS_SUJET.search(q) or COPIE_CREATEUR.search(q): return True
    vus = [m.group(0) for m in VRAI_GRAVE.finditer(q)]
    # un doute sur le fond (« risque d'image sans rapport ou de fait inventé ») n'est pas un défaut vu : à corriger, pas à jeter
    if vus and DOUTE.search(q) and all(FOND.fullmatch(x) or FOND.match(x) for x in vus): return False
    return bool(vus)


DECLASSES = re.compile(r"^début flou")      # défauts de mesure qui jetaient et ne jettent plus (règle du 09/12) : voir publier.repecher


def encore_grave(p, v=None):
    """Un défaut noté « grave » dans un ancien contrôle le serait-il encore avec la règle d'aujourd'hui ? 12/12 : avec la
    vidéo `v`, une consigne recopiée ou une carte animée prise pour une image fixe ne l'est plus (fausses_alertes)."""
    q = str(p.get("quoi", ""))
    if p.get("gravite") != GRAVE: return False
    if q.startswith("(IA)"):
        if recopie(q): return False
        if v is not None and accuse_fait(p) and not dementis(v, [p])[0].get("gravite") == GRAVE: return False
        if v is not None:
            m = (v.get("controle") or {}).get("mesures") or {}
            r = fausses_alertes(v, [p], parts(v)[0], float(m.get("fige_s") or 0))
            if not r or r[0].get("gravite") != GRAVE: return False
        return grave_reel(q, p.get("nature"))
    return not DECLASSES.search(q)


FIXE_IA = re.compile(r"images? fixes?|diaporama|image statique|photos? zoom", re.I)


def consigne_planche(v):
    """Ce que lit l'IA qui regarde la planche. 12/12 : la consigne vit dans recettes/ (dépôt privé) et l'IA reçoit TOUTES les
    leçons, plus seulement les 2 500 premiers caractères (les ~10 plus anciennes : leçon ia-recoit-toutes-les-lecons)."""
    from . import recette
    regles = config.RACINE / "docs" / "exigences-montage.md"
    txt = regles.read_text() if regles.exists() else ""
    try:                                   # 04/12 : toutes les leçons apprises, règles absolues, sur toutes les chaînes
        from . import lecons
        txt += "\n\nLEÇONS DÉJÀ APPRISES (règles absolues, jamais de régression) :\n" + lecons.regles("montage,ecriture,controle")
    except Exception: pass
    return ("Tu contrôles un Short avant publication, image par image (planche : 1 image par seconde).\n"
            f"Titre : {v.get('titre')}\nScript : {v.get('script', '')[:900]}\n\nEXIGENCES DU CRÉATEUR :\n{txt}\n\n"
            + recette.texte("controle.COMMUN") + "\n\n" + recette.texte("controle.PLANCHE"))


def regard_ia(v, planche):
    """Une IA de vision regarde la planche (1 image/s) avec les exigences du créateur. Un seul appel, petit modèle."""
    import base64
    from .llm import demander, extraire_json
    if not planche.exists(): return []
    b = "data:image/jpeg;base64," + base64.b64encode(planche.read_bytes()).decode()
    try:
        rep, _ = demander([{"role": "user", "content": [
            {"type": "text", "text": consigne_planche(v)},
            {"type": "image_url", "image_url": {"url": b, "detail": "high"}}]}], json_attendu=True, vision=True, leger=True,
            temperature=0.2, max_tokens=1500)
        return [dict(p, quoi="(IA) " + str(p.get("quoi", ""))) for p in extraire_json(rep).get("problemes", [])
                if isinstance(p, dict) and p.get("gravite") in (GRAVE, MOYEN, CONSEIL)][:8]
    except Exception as e:
        print("  regard IA impossible :", str(e)[:120], flush=True); return []


# 12/12 (Olise, Bakole : « templates graphiques fixes », « images fixes (le fond généré) ») : nos cartes animées (titres 3D,
# compteurs, podiums) sont du motion design voulu. Un plan « motion » n'est pas une image fixe ; un avis IA qui les traite de
# gabarits ou d'images fixes n'est grave que s'il nomme un AUTRE sport que celui de la vidéo (pelouse de foot sur de la boxe).
GABARIT_IA = re.compile(r"gabarits?|templates?|graphismes?|graphiques? (fixes?|g[ée]n[ée]riques?)|cartes? (graphiques?|anim[ée]es?|3d)|"
                        r"incrustations? graphiques?|infographies?|images? g[ée]n[ée]r[ée]es?|fonds? g[ée]n[ée]r[ée]s?|motion design|"
                        r"titres? (3d|en relief)|[ée]crans? (de )?textes?", re.I)


def _a_motion(p):
    return p.get("type") == "motion" or bool(p.get("motion")) or any(isinstance(w, dict) and w.get("motion") for w in p.get("visuels") or [])


def parts(v):
    """(part du script dite sur une image fixe, part dite sur nos cartes animées). 12/12 : une carte animée (plan « motion »)
    n'est pas une photo zoomée ; avant, elle comptait comme image fixe (Olise : 35 % « d'images fixes » pour 3 cartes)."""
    from .voix import _norm
    mots = [x for x in (_norm(m) for m in (v.get("script") or "").split()) if x]   # leçon plan-a-ponctuation
    pos = []
    for p in v.get("plans") or []:
        c = [_norm(x) for x in str(p.get("a", "")).split() if _norm(x)][:3]
        j = next((i for i in range(pos[-1][0] if pos else 0, len(mots)) if c and mots[i:i + len(c)] == c), None)
        if j is not None: pos.append((j, p))
    def part(garder):
        n = sum((pos[k + 1][0] if k + 1 < len(pos) else len(mots)) - j for k, (j, p) in enumerate(pos) if garder(p))
        return n / max(1, len(mots))
    fixe = part(lambda p: p.get("type") in ("photo", "illustration") and not _a_motion(p)
                and not any(isinstance(w, dict) and w.get("x") for w in p.get("visuels") or [])
                and not re.search(r"abonne", str(p.get("a", "")), re.I))
    return fixe, part(_a_motion)


def sports_nommes(texte):
    """Les sports que nomme un texte (« ballon de foot … sur de la F1 » → {foot, course})."""
    from .motion3d import SPORTS
    t = str(texte or "").lower()
    return {nom for nom, motif in SPORTS if nom != "neutre" and re.search(motif, t)}


def sport_de(v):
    from . import motion3d
    th = config.themes().get(v.get("theme") or (config.comptes().get(v.get("compte")) or {}).get("theme"), {}) or {}
    return motion3d.sport_video(v.get("titre"), v.get("script"), str(th.get("decor_sport") or ""))


# 12/12 (Declan Rice, iShowSpeed jetées) : l'IA rendait des phrases de NOS consignes comme défauts (« les 2 premières secondes
# sont une image figée … le bot n'a pas l'intelligence de cadrage », « la voix décrit une ACTION (« ils sautent »…) »), puis la
# contre-vérification les « confirmait ». Un défaut dont la plupart des suites de 6 mots viennent de nos consignes est recopié.
def _mots(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "").lower())
    return re.findall(r"[a-z0-9]+", "".join(c for c in t if not unicodedata.combining(c)))


def _grammes(mots, n=6):
    return {tuple(mots[i:i + n]) for i in range(len(mots) - n + 1)}


_REFERENCE = {}


def reference():
    """Toutes les suites de 6 mots de ce qu'on dit aux IA du contrôle (consignes privées, anciennes comprises, exigences,
    toutes les leçons). Une observation réelle cite la vidéo ; une consigne recopiée cite ces textes."""
    if "g" not in _REFERENCE:
        from . import recette
        txt = [recette.texte(n) for n in ("controle.COMMUN", "controle.PLANCHE", "controle.ANCIENNES", "monteur.CONSIGNE")]
        for doc in ("exigences-montage.md", "retours-format-long.md"):
            f = config.RACINE / "docs" / doc
            if f.exists(): txt.append(f.read_text())
        try:                               # seulement ce que l'IA reçoit (jamais les symptômes : ils citent de vrais défauts passés)
            from . import lecons
            txt.append(lecons.regles("montage,ecriture,controle"))
        except Exception: pass
        _REFERENCE["g"] = _grammes(_mots("\n".join(txt)))
    return _REFERENCE["g"]


def recopie(quoi, seuil=0.6):
    """Le défaut annoncé par l'IA est-il une de nos consignes recopiée (au moins `seuil` de ses suites de 6 mots) ?"""
    q = re.sub(r"\[contre-v[ée]rifi[ée][^\]]*\]|\(IA\)", " ", str(quoi or ""))
    g = _grammes(_mots(q))
    return len(g) >= 3 and len(g & reference()) >= seuil * len(g)


def hors_video(x, v):
    """13/12 (leçon ia-hors-de-la-video : Robert Downey Jr jeté pour « la vidéo se termine par un écran noir » à 18 s, dans une
    vidéo de 14,6 s — l'IA voyait le noir du lecteur APRÈS la fin) : un défaut daté au-delà de la durée n'existe pas.
    → l'instant signalé, ou None s'il est dans la vidéo (ou si la durée est inconnue)."""
    try: d = float(v.get("duree") or (v.get("controle") or {}).get("duree") or 0)
    except (TypeError, ValueError): d = 0
    ts = [float(t.replace(",", ".")) for t in re.findall(r"(\d+(?:[.,]\d+)?)\s*s\b", str(x.get("ou", "")))]
    return min(ts) if d and ts and min(ts) > d + 0.3 else None


def fausses_alertes(v, vus, part_fixe, total_fige):
    """Corrige l'avis d'une IA avec ce que le bot sait déjà : consigne recopiée → retirée ; « images fixes » ou « gabarits »
    alors que la mesure dit peu de photos et rien de figé → moyen, sauf si l'IA nomme un autre sport que celui de la vidéo."""
    sortie, sp = [], None
    for x in vus:
        quoi = str(x.get("quoi", ""))
        if recopie(quoi):
            print(f"  avis IA ignoré (consigne recopiée, pas un défaut vu) : {quoi[:100]}", flush=True); continue
        t = hors_video(x, v)
        if t is not None:
            print(f"  avis IA ignoré (instant {t:g} s hors de la vidéo) : {quoi[:100]}", flush=True); continue
        if x.get("gravite") == GRAVE and (FIXE_IA.search(quoi) or GABARIT_IA.search(quoi)) and part_fixe <= 0.3 and total_fige < 3:
            sp = sp if sp is not None else sport_de(v)
            if not (sports_nommes(quoi) - {sp}):
                x = dict(x, gravite=MOYEN, quoi=quoi + " [carte animée voulue : ni image fixe ni gabarit]")
        sortie.append(x)
    return sortie


def contre_verifier(v, mp4, vus, maxi=3):
    """05/12 (créateur : « toutes ces fausses alertes qui nous empêchent d'avancer ») : un défaut GRAVE vu par l'IA sur la
    planche (1 image/s, petite) est revu DE PRÈS avant de jeter la vidéo : images toutes les 0,5 s autour de la seconde
    signalée, en grand. Seule une infirmation visuelle valide donne « moyen ». Hors modalité, doute, erreur ou budget épuisé restent graves."""
    import base64, subprocess, tempfile
    from .llm import demander, extraire_json
    sortie, n = [], 0
    for x in vus:
        if x.get("gravite") != GRAVE:
            sortie.append(x); continue
        motif = str(x.get("quoi") or "")
        nature = str(x.get("nature") or "").lower()
        # 14/12 : la nudité se juge à l'image → revue de près ; droits, haine, son et faits ne se prouvent pas sur une image
        if accuse_fait(x) or nature in {"droits", "haine", "audio"} or re.search(
            r"droits? d[’']auteur|copyright|discours de haine|"
            r"voix ne dit pas|son d[’']origine|voix off .*robotique|"
            r"(?<![\w-])(?:audio|volume sonore)\b", motif, re.I
        ):
            sortie.append(dict(x, contre_verification="hors_modalite")); continue
        if n >= maxi:
            sortie.append(dict(x, contre_verification="budget")); continue
        nombre = r"\d+(?:[.,]\d+)?"
        intervalles = re.finditer(
            rf"(?<![\d:])(?:(?P<debut>{nombre})\s*(?:[-–—]|à)\s*)?(?P<fin>{nombre})\s*s\b",
            str(x.get("ou", "")), re.I,
        )
        ts = [float(t.replace(",", ".")) for m in intervalles for t in (m["debut"], m["fin"]) if t]
        if not ts:
            sortie.append(dict(x, contre_verification="sans_intervalle")); continue
        n += 1
        a, b = max(0.0, min(ts) - 1.5), max(ts) + 1.5
        pas = max(0.5, round((b - a) / 8, 2)); nb = max(2, min(8, int((b - a) / pas + 0.999)))
        try:
            with tempfile.TemporaryDirectory() as d:
                img = Path(d) / "zoom.jpg"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", str(mp4), "-vf",
                                f"fps=1/{pas},scale=300:-1,drawtext=text='%{{pts\\:hms}}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black,tile={nb}x1",
                                "-frames:v", "1", str(img)], check=True, capture_output=True, timeout=120)
                url = "data:image/jpeg;base64," + base64.b64encode(img.read_bytes()).decode()
            rep, _ = demander([{"role": "user", "content": [
                {"type": "text", "text": f"Contre-vérification d'un défaut signalé sur un Short (images toutes les {pas} s, à partir de {a:.1f} s ; "
                                         f"le temps affiché part de 0 = {a:.1f} s).\nScript : {v.get('script', '')[:700]}\n"
                                         f"Défaut signalé : {x.get('quoi')} (à {x.get('ou')}).\n"
                                         "Décris d'abord ce que montrent ces images, puis dis si le défaut est RÉEL. Une action ou une "
                                         "personne visible dans une de ces images, même en petit ou 1 s plus tôt/tard, n'est PAS un défaut. "
                                         'JSON : {"vu": "…", "confirme": true|false}'},
                {"type": "image_url", "image_url": {"url": url, "detail": "high"}}]}], json_attendu=True, vision=True,
                temperature=0.1, max_tokens=600)
            r = extraire_json(rep)
            if (not isinstance(r, dict) or type(r.get("confirme")) is not bool
                    or ("vu" in r and (not isinstance(r["vu"], str) or not r["vu"].strip()))):
                sortie.append(dict(x, contre_verification="reponse_invalide")); continue
            if r["confirme"] is False:
                print(f"  contre-vérification : non confirmé ({x.get('ou')}) — {str(r.get('vu', ''))[:120]}", flush=True)
                x = dict(x, gravite=MOYEN, contre_verification="infirmee",
                         quoi=str(x.get("quoi")) + " [contre-vérifié de près : non confirmé]")
            else:
                x = dict(x, contre_verification="confirmee",
                         quoi=str(x.get("quoi")) + " [contre-vérifié de près : confirmé]")
        except Exception as e:
            print("  contre-vérification impossible :", type(e).__name__, flush=True)
            x = dict(x, contre_verification="indisponible")
        sortie.append(x)
    return sortie


def resume(c):
    return f"{c['note']}/10 — " + ("; ".join(f"[{p['gravite']}] {p['quoi']} ({p['ou']})" for p in c["problemes"]) or "rien à signaler")


def publiees(ia=False):
    """Contrôle toutes les vidéos publiées (vidéo téléchargée depuis sa release) → data/controles/<date>.md."""
    import tempfile, urllib.request
    lignes = [f"# Contrôle des vidéos publiées ({datetime.date.today()})\n"]
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        v = json.loads(f.read_text())
        if v.get("statut") not in ("envoyee", "publiee") or not v.get("video_url"): continue
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "video.mp4"
            depot = v["video_url"].split("github.com/")[-1].split("/releases")[0]
            r = subprocess.run(["gh", "release", "download", v["id"], "-R", depot, "-p", "video.mp4", "-D", tmp],
                               capture_output=True, text=True)
            if r.returncode != 0 or not mp4.exists():
                print(v["id"], "téléchargement impossible", r.stderr[-150:], flush=True); continue
            c = controler(v, mp4, ia=False)
        v["controle"] = c; f.write_text(json.dumps(v, ensure_ascii=False, indent=1))
        lignes.append(f"- **{v.get('compte')}** · {v.get('titre')} : {resume(c)}")
        print(v["id"], resume(c), flush=True)
    try:                                           # 11/12 : rythme mesuré × décrochage réel → étalon par chaîne
        from . import rythme as _ry
        for cid, e in _ry.apprendre().items(): print(f"  rythme {cid} : {e}", flush=True)
    except Exception as e: print("  étalon de rythme ignoré :", str(e)[:120], flush=True)
    sortie = config.RACINE / "data" / "controles" / f"{datetime.date.today()}.md"
    sortie.parent.mkdir(parents=True, exist_ok=True); sortie.write_text("\n".join(lignes) + "\n")
    return sortie
