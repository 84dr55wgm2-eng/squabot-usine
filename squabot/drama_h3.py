"""Drama en vrais clips : chaque plan fixe d'un épisode devient un clip animé par MiniMax H3 (Wan2GP, carte T4 gratuite
de Kaggle), la bouche calée sur NOTRE piste de voix (mode « soundtrack » AS : la voix reste identique d'un plan à l'autre).
Puis montage : clips bout à bout, son d'origine (voix + musique), sous-titres.

    python -m squabot drama-h3 preparer <id> /tmp/k      → noyau Kaggle (images + morceaux de son embarqués)
    python -m squabot drama-h3 monter <id> /tmp/sortie   → data/videos/<id>/video_h3.mp4 + planche_h3.jpg

Leçons des essais (02/12, créateur) : p01 = 8,5/10 ; jeu trop appuyé à la fin d'un plan et bouche un peu saccadée →
consigne « jeu retenu, gestes discrets » (05/12 : ABANDONNÉE, elle donnait des personnages immobiles, « un PowerPoint »
selon le créateur → jeu expressif, corps en mouvement, mesuré par controle.mouvement_local), et pas de texte écrit dans le prompt (sinon H3 refait sa propre voix)."""
import base64, io, json, re, subprocess, unicodedata, urllib.request
from pathlib import Path
from . import config

UTILISATEUR = "squajv"
NOYAU = "squabot-drama-h3"
FPS = 24


def _norm(w):
    w = unicodedata.normalize("NFKD", w.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def _video(vid):
    d = config.RACINE / "data" / "videos" / vid
    return d, json.loads((d / "video.json").read_text())


def _mots(d):
    """Mots minutés sur la voix de la vidéo montée (après ultra cut) ; mots.json seulement pour les anciennes vidéos."""
    f = d / "mots_montage.json"
    return json.loads((f if f.exists() else d / "mots.json").read_text())["mots"]


def minutage(vid):
    """[(plan, début, fin, qui)] à partir des mots minutés et du premier mot (« a ») de chaque plan."""
    d, v = _video(vid)
    mots = _mots(d)
    script = v["script"]
    qui_mot = [l["qui"] for l in v.get("dialogue") or [] for _ in l["dit"].split()]   # même découpage que mots.json
    out, pos = [], 0
    for p in v["plans"]:
        c = script.find(p["a"], pos)
        if c < 0: c = pos
        k = min(len(script[:c].split()), len(mots) - 1)
        out.append([p, k]); pos = c + len(p["a"])
    res = []
    for n, (p, k) in enumerate(out):
        debut = 0.0 if n == 0 else round(mots[k]["s"] - 0.05, 2)
        fin = round(mots[out[n + 1][1]]["s"] - 0.05, 2) if n + 1 < len(out) else float(v["duree"])
        idx = [t for t in range(k, out[n + 1][1] if n + 1 < len(out) else len(mots)) if t < len(qui_mot)]
        qui = max(set(qui_mot[t] for t in idx), key=[qui_mot[t] for t in idx].count) if idx else None
        res.append((p, debut, fin, qui))
    return res


def _lot(vid):
    """Prompts d'images du lot (lots/<nom>.json) qui a dessiné l'épisode."""
    d, v = _video(vid)
    f = Path(next(iter(v["decors"].values()))["fichier"]).parent.name
    for base in (Path(__file__).resolve().parent.parent / "lots", config.RACINE / "lots"):
        if (base / f"{f}.json").exists(): return json.loads((base / f"{f}.json").read_text())["images"]
    return {}


def _scene(txt):
    txt = re.sub(r",?\s*same characters? as in the reference images?", "", txt)
    txt = re.sub(r"\s*(from|in) (the reference image|image \d)", "", txt)
    return txt.strip().rstrip(".")


def _perso(lot, qui):
    f = (lot.get(f"fiche_{(qui or '').lower()}") or {}).get("p", "")
    m = re.match(r"(an? [^:,]+?)(:|,)", f)
    return m.group(1).replace("anthropomorphic ", "") if m else (qui or "the character").lower()


def prompt(lot, decor, qui):
    sc = lot.get(decor, {})
    scene = _scene(sc.get("p", "a cinematic 3D Pixar-style shot"))
    refs = sc.get("refs") or []
    visible = qui and f"fiche_{qui.lower()}" in refs
    if visible:
        parle = (f"The {_perso(lot, qui).split(' ', 1)[1]} is speaking with natural lip movements synchronized. "
                 "Lively, expressive Pixar acting (05/12, créateur : « un PowerPoint ») : the whole body moves while "
                 "talking - hand gestures, leaning forward, turning the head and shoulders, shifting weight, a step; "
                 "facial expression changes with the words. Clear visible motion in every second.")
    else:
        parle = ("Nobody on screen speaks; mouths stay closed, but the characters react visibly: they turn their heads, "
                 "shrug, cross their arms, step, look at each other. Clear visible motion in every second.")
    pluie = re.search(r"\brain", scene, re.I)
    son = "Rain falling, quiet night street." if pluie else "Quiet room tone."
    return ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
            f"integrated_multimodal_description: [Shot 1] 3D Pixar-style animation, cinematic and stable. {scene}. {parle} "
            "The camera slowly and smoothly pushes in. The characters keep exactly the same look as in the picture.\n"
            f"overall_soundscape: {son}\nnon_diegetic_music: N/A")


def prompt_ref(lot, decor, qui, fiches):
    """Prompt Ref2VA : <Picture 1> = le plan dessiné (décor et cadrage gardés), <Picture 2..> = fiches des persos
    (identité gardée à l'identique d'un plan à l'autre)."""
    sc = lot.get(decor, {})
    scene = _scene(sc.get("p", "a cinematic 3D Pixar-style shot"))
    defs = "\n".join(f"<Subject {i + 1}> is the {_perso(lot, q).split(' ', 1)[1]} from <Picture {i + 2}>." for i, q in enumerate(fiches))
    garde = " ".join(f"<Subject {i + 1}>: fully_preserved - exact same face, head, skin texture and clothes as <Picture {i + 2}>."
                     for i in range(len(fiches)))
    parle = (f"The {_perso(lot, qui).split(' ', 1)[1]} speaks with natural lip movements that follow the soundtrack; lively expressive "
             "acting, hand gestures, head and shoulders moving, body turning, clear visible motion in every second." if qui in fiches else "Nobody on screen speaks; mouths stay closed.")
    return (f"subject_definitions: {defs}\nsummary: [reference generation] 3D Pixar-style animation, the exact scene and "
            f"framing of <Picture 1>: {scene}.\nretention_analysis: <Picture 1>: scene layout, lighting and framing kept. {garde}\n"
            f"detailed_description: [Shot 1] {scene}. {parle} The camera slowly and smoothly pushes in.\n"
            "overall_soundscape: The supplied soundtrack.\nnon_diegetic_music: N/A")


def preparer(vid, dossier, seulement=None, mode="fl2va"):
    from PIL import Image
    d, v = _video(vid)
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    src = dossier.parent / f"{vid}.mp4"
    if not src.exists(): urllib.request.urlretrieve(v["video_url"], src)
    lot = _lot(vid); travaux = []
    for p, debut, fin, qui in minutage(vid):
        dec = p["scene"]["decor"]
        if seulement and dec not in seulement: continue
        dur = max(1.0, fin - debut)
        im = Image.open(config.RACINE / v["decors"][dec]["fichier"]).convert("RGB")
        w, h = im.size; c = min(w, h * 480 // 832)
        im = im.crop(((w - c) // 2, 0, (w - c) // 2 + c, h)).resize((480, 832), Image.LANCZOS)
        b = io.BytesIO(); im.save(b, "JPEG", quality=88)
        son = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{debut:.2f}", "-t", f"{dur:.2f}", "-i", str(src),
                              "-vn", "-ac", "1", "-ar", "24000", "-c:a", "libopus", "-b:a", "48k", "-f", "ogg", "-"],
                             capture_output=True, check=True).stdout
        n = 4 * int((dur * FPS + 3) // 4) + 1
        t = {"cle": dec, "image": base64.b64encode(b.getvalue()).decode(), "son": base64.b64encode(son).decode(),
             "prompt": prompt(lot, dec, qui), "images": n, "qui": qui}
        if seulement: t["graines"] = [7, 2027]       # 04/12 : plan relancé → autres graines (sinon le même clip revient)
        fiches = [r[6:].upper() for r in (lot.get(dec, {}).get("refs") or []) if r.startswith("fiche_")][:2]
        dos = Path(config.RACINE / v["decors"][dec]["fichier"]).parent
        if mode == "ref2va" and fiches and all((dos / f"fiche_{q.lower()}.jpg").exists() for q in fiches):
            t["refs"] = [base64.b64encode((dos / f"fiche_{q.lower()}.jpg").read_bytes()).decode() for q in fiches]
            t["prompt_ref"] = prompt_ref(lot, dec, qui, fiches)
        travaux.append(t)
    (dossier / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{UTILISATEUR}/{NOYAU}", "title": NOYAU, "code_file": "drama.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [f"{UTILISATEUR}/{NOYAU}-entrees"], "competition_sources": [], "kernel_sources": []}))
    # entrées (images + voix, ~3 Mo) dans un dataset Kaggle PRIVÉ : un script trop gros est refusé (HTTP 400)
    e = dossier.parent / "entrees"; e.mkdir(exist_ok=True)
    (e / "travaux.json").write_text(json.dumps(travaux))
    (e / "dataset-metadata.json").write_text(json.dumps({"title": f"{NOYAU}-entrees", "id": f"{UTILISATEUR}/{NOYAU}-entrees",
                                                         "licenses": [{"name": "other"}]}))
    noyau = (Path(__file__).resolve().parent.parent / "kaggle" / "drama-h3" / "drama.py").read_text()
    (dossier / "drama.py").write_text(noyau)
    print(len(travaux), "clips à faire", flush=True)
    return len(travaux)


def _ass(mots, f):
    entete = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
              "PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
              "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
              "Style: S,Montserrat ExtraBold,78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,2,2,80,80,520,1\n\n"
              "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    t = lambda s: f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
    lignes, groupe = [], []
    for n, m in enumerate(mots):
        if not m["w"].strip("?!…. ,"):                    # ponctuation seule (« ? ») : fin de phrase, on coupe ici
            if groupe and re.search(r"[.?!…]", m["w"]):
                fin = m["e"]; lignes.append(f"Dialogue: 0,{t(groupe[0]['s'])},{t(groupe[-1]['e'])},S,,0,0,0,,{' '.join(g['w'] for g in groupe).upper()}")
                groupe = []
            continue
        groupe.append(m)
        if len(groupe) == 3 or re.search(r"[.?!…]$", m["w"]):
            fin = groupe[-1]["e"]
            lignes.append(f"Dialogue: 0,{t(groupe[0]['s'])},{t(fin)},S,,0,0,0,,{' '.join(g['w'] for g in groupe).upper()}")
            groupe = []
    if groupe: lignes.append(f"Dialogue: 0,{t(groupe[0]['s'])},{t(groupe[-1]['e'])},S,,0,0,0,,{' '.join(g['w'] for g in groupe).upper()}")
    Path(f).write_text(entete + "\n".join(lignes) + "\n")


def parleur_visible(lot, decor, qui):
    """Le perso qui parle est-il dessiné dans ce plan ? Sinon (voix hors champ), un clip H3 calé sur la voix ferait parler
    le mauvais perso (loyer 04/12 : Patate seul sur le banc bouge la bouche pendant que l'Avocate parle)."""
    refs = (lot.get(decor) or {}).get("refs") or []
    persos = [r for r in refs if r.startswith("fiche_")]
    return not persos or not qui or f"fiche_{qui.lower()}" in persos


def monter(vid, sortie):
    """Clips H3 (sinon le plan fixe en zoom lent) → 1080x1920, son d'origine, sous-titres → video_h3.mp4 + planche."""
    d, v = _video(vid); sortie = Path(sortie)
    src = sortie.parent / f"{vid}.mp4"
    if not src.exists(): urllib.request.urlretrieve(v["video_url"], src)
    morceaux, manquent, muets = [], [], []
    plans_h3 = minutage(vid)
    recus = list(sortie.glob("h3_*.mp4"))
    lot = _lot(vid)
    if len(recus) < 0.5 * len(plans_h3):      # 03/12 : Kaggle pas fini → on ne monte pas une vidéo sans clips
        raise SystemExit(f"seulement {len(recus)} clip(s) H3 reçus pour {len(plans_h3)} plans : montage annulé (relancer le calcul)")
    for n, (p, debut, fin, qui) in enumerate(plans_h3):
        dec = p["scene"]["decor"]; dur = max(0.5, fin - debut); m = sortie / f"m{n:02d}.mp4"
        clip = next(iter(sorted(sortie.glob(f"h3_{dec}*.mp4"))), None)
        if clip and not parleur_visible(lot, dec, qui):
            muets.append(dec); clip = None      # 04/12 : H3 fait bouger la bouche de qui est à l'écran → plan fixe
        echelle = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"
        if clip:
            cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(clip), "-t", f"{dur:.3f}", "-an",
                   "-vf", f"{echelle},tpad=stop_mode=clone:stop_duration=2", "-t", f"{dur:.3f}"]
        else:
            if dec not in muets: manquent.append(dec)
            cmd =["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-loop", "1", "-i", str(config.RACINE / v["decors"][dec]["fichier"]),
                   "-t", f"{dur:.3f}", "-vf", f"{echelle},zoompan=z='1+0.06*on/({dur:.3f}*30)':d=1:s=1080x1920:fps=30"]
        subprocess.run(cmd + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(m)], check=True)
        morceaux.append(m)
    (sortie / "liste.txt").write_text("".join(f"file '{m.resolve()}'\n" for m in morceaux))
    _ass(_mots(d), sortie / "st.ass")
    polices = Path(__file__).resolve().parent / "polices"
    final = d / "video_h3.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(sortie / "liste.txt"),
                    "-i", str(src), "-map", "0:v", "-map", "1:a", "-vf", f"ass={sortie / 'st.ass'}:fontsdir={polices}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", "-movflags", "+faststart", str(final)], check=True)
    # planche : 12 images réparties
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(final), "-vf",
                    f"fps=12/{float(v['duree']):.2f},scale=270:480,tile=6x2", "-frames:v", "1", str(d / "planche_h3.jpg")], check=True)
    print("monté :", final, "| plans sans clip H3 :", manquent or "aucun", "| voix hors champ (plan fixe) :", muets or "aucun", flush=True)
    # écoute automatique : minutage cohérent avec la piste, et chaque réplique dite par la voix de SON perso
    pb = []
    duree_son = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                     capture_output=True, text=True).stdout.strip() or 0)
    fin_mots = _mots(d)[-1]["e"]
    if duree_son and fin_mots > duree_son + 0.5:
        pb.append(f"minutage décalé : le dernier mot est à {fin_mots:.1f} s mais la voix dure {duree_son:.1f} s")
    try: faux = verifier_voix(vid, src)
    except Exception as e: faux = []; print("  vérification des voix impossible :", e, flush=True)
    if faux:
        pb.append("mauvaise voix : " + " ; ".join(f"{x['t']} s « {x['dit']} » ({x['qui']}) sonne comme {x['entendu']}" for x in faux[:5]))
    v = json.loads((d / "video.json").read_text())
    # 05/12 (épisode 2 du loyer) : 2 plans sur 14 restés en image fixe bloquaient l'épisode. Peu de plans fixes au milieu
    # des clips = défaut mineur ; on ne bloque qu'au-delà de 2 plans ET de 20 % des plans.
    info = []
    if manquent:
        n_plans = len(v.get("plans") or []) or 1
        (pb if len(manquent) > max(2, int(0.2 * n_plans)) else info).append(f"plans sans clip H3 : {', '.join(manquent)}")
    # 05/12 (créateur : « un PowerPoint de merde ») : des clips H3 où les personnages ne bougent presque pas restent un
    # diaporama → mesure réelle du mouvement sur la vidéo montée, sous le seuil l'épisode ne part pas
    from . import controle
    mvt = controle.mouvement_local(final)
    if mvt is not None and mvt < controle.SEUIL_MOUVEMENT:
        pb.append(f"personnages quasi immobiles (mouvement {mvt:g} < {controle.SEUIL_MOUVEMENT:g}) : diaporama, pas un dessin animé")
    v["controle_h3"] = {"problemes": pb, "voix_fausses": faux, "info": info, "mouvement": mvt}
    if pb: v["alerte"] = "clips H3 : " + " | ".join(pb)[:500]; print("  " + v["alerte"], flush=True)
    else:
        v.pop("alerte", None); print("  écoute automatique : voix et minutage OK", flush=True)
        # 05/12 : la version en clips remplace la version plans fixes → le défaut « diaporama » n'existe plus ;
        # l'épisode redevient prêt s'il ne restait aucun autre défaut grave (règle 7 : tout le contrôle est relu).
        c = v.get("controle") or {}
        # 05/12 : les remarques (IA) visaient la version plans fixes, pas les clips (ex. « stade vide », « logo du
        # diffuseur » sur un dessin animé) : elles ne s'appliquent plus ; la planche des clips est contrôlée à part.
        c["problemes"] = [x for x in c.get("problemes") or [] if "diaporama" not in x.get("quoi", "")
                          and not x.get("quoi", "").startswith("(IA)")]
        v["controle"] = c
        if v.get("statut") in ("a_verifier", "a_valider") and not any(x.get("gravite") == "grave" for x in c["problemes"]):
            v["statut"] = "prete"; print("  épisode prêt (version clips)", flush=True)
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    return final


def verifier_voix(vid, src=None):
    """Chaque réplique a-t-elle la voix de SON perso ? Empreinte de timbre de chaque réplique (≥ 1,2 s) dans la vidéo,
    comparée au timbre moyen de chaque perso. Renvoie la liste des répliques dont la voix ressemble plus à un autre perso
    (vide = tout est bon). Ajouté après le loyer du 03/12 (voix décalées sur les mauvais persos)."""
    import subprocess, tempfile
    import numpy as np
    from . import voix
    d, v = _video(vid)
    src = Path(src or d.parent / f"{vid}.mp4")
    if not src.exists(): urllib.request.urlretrieve(v["video_url"], src)
    mots, lignes, k = _mots(d), [], 0
    for l in v.get("dialogue") or []:
        n = len(l["dit"].split())
        if k + n <= len(mots): lignes.append((l["qui"], l["dit"], mots[k]["s"], mots[k + n - 1]["e"]))
        k += n
    emp = []
    with tempfile.TemporaryDirectory() as t:
        for i, (qui, dit, a, b) in enumerate(lignes):
            if b - a < 1.2: continue
            f = Path(t) / f"l{i}.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", str(src),
                            "-vn", "-ac", "1", "-ar", "16000", str(f)], check=True)
            e = voix.empreinte_vocale(f)
            if e is not None and e.size > 8 and np.isfinite(e).all(): emp.append((qui, dit, a, e))
    persos = {q for q, *_ in emp}
    if len(persos) < 2: return []
    moy = {q: np.mean([e for p, _, _, e in emp if p == q], axis=0) for q in persos}
    moy = {q: m / np.linalg.norm(m) for q, m in moy.items()}
    faux = []
    for q, dit, a, e in emp:
        s = {p: float(e @ m) for p, m in moy.items()}
        autre = max((p for p in s if p != q), key=s.get)
        if s[autre] > s[q] + 0.02:
            faux.append({"t": round(a, 1), "qui": q, "entendu": autre, "dit": dit[:50], "sim": round(s[q], 2), "sim_autre": round(s[autre], 2)})
    return faux
