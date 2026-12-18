"""Pilote « mode triche » (créateur, 15/12) : les grandes IA dictent, les machines exécutent.
1) Gemini regarde TOUS les clips du sujet en une fois, avec le script minuté, et rend le découpage (clip, début, cadrage 9:16,
   habillage) en un seul JSON ; 2) ffmpeg exécute à 100 % (coupes, recadrage, mise à l'échelle, voix, sous-titres) ;
3) Gemini juge le résultat sur la grille /100. Rien n'est publié : tout part en artefact.
Entrées (env) : VIDEO_ID, MEDIAS (dossier des clips), SQUABOT_DONNEES. Sortie : triche-sortie/."""
import base64, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SORTIE = Path(os.environ.get("TRICHE_SORTIE", "triche-sortie"))
LARG, HAUT = 1080, 1920


def phrases(script, mots):
    """Découpe le script en phrases minutées à partir des mots de la voix (même ordre)."""
    lignes = [l.strip() for l in script.split("\n") if l.strip()]
    res, i = [], 0
    for l in lignes:
        n = len(re.findall(r"[\wÀ-ÿ'’-]+", l))
        bloc = mots[i:i + max(n, 1)]
        if not bloc: break
        res.append({"texte": l, "de": round(bloc[0]["s"], 2), "a": round(bloc[-1]["e"], 2)})
        i += n
    for k in range(len(res) - 1):                 # pas de trou : chaque plan tient jusqu'à la phrase suivante
        res[k]["a"] = res[k + 1]["de"]
    return res


def duree(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def leger(f, d):
    out = d / (f.stem + "-360.mp4")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(f), "-t", "30", "-vf", "scale=-2:288,fps=12", "-c:v", "libx264", "-crf", "34",
                    "-preset", "veryfast", "-c:a", "aac", "-ac", "1", "-b:a", "48k", str(out)], check=True, timeout=300)
    return out


ENVOI_MAX = 12 * 1024 * 1024     # leçon gemini-envoi-mesure : jamais plus de 12 Mo de vidéo par appel (429 du 15/12)


def paquet(legers, limite=ENVOI_MAX):
    """Garde les clips (déjà allégés, dans l'ordre de priorité) tant que leur poids total tient sous la limite."""
    res, total = [], 0
    for f in legers:
        t = Path(f).stat().st_size
        if total + t > limite: continue
        res.append(f); total += t
    return res


def appeler(parts, maxtok=8000):
    from squabot import budget
    corps = {"contents": [{"parts": parts}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": maxtok}}
    cles = [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]
    err = "pas de clé"
    for m in ("gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash"):
        for cle in cles:
            try:
                r = budget.gemini(cle, m, corps, 300, vital=True)
                t = "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
                d = json.loads(t[t.find("{"): t.rfind("}") + 1]); d["modele"] = m
                return d
            except Exception as e:
                corps_err = ""
                try: corps_err = e.read().decode()[:200]
                except Exception: pass
                err = f"{m} : {str(e)[:80]} {corps_err}"; print("  gemini", err, flush=True)
                if "429" in str(e): time.sleep(30)
    raise RuntimeError(err)


CONSIGNE = """Tu es le monteur d'une chaîne YouTube Shorts de foot (niveau des plus grosses chaînes 2026).
Sujet : {sujet}. Tu as les {n} clips ci-dessus, dans l'ordre : {noms}.
Voici la voix off, phrase par phrase, avec ses temps (secondes) :
{phrases}
Regarde TOUS les clips, comprends le moment, puis choisis pour CHAQUE phrase le meilleur passage : celui qui montre ce que dit
la phrase (action, réaction, geste), jamais un plan vide. Varie les clips. Le format final est vertical 9:16 recadré dans le clip :
donne la position horizontale du sujet (0 = bord gauche, 1 = bord droit) pour que le cadre le suive.
Donne aussi un habillage court par phrase si utile (2 à 3 mots en MAJUSCULES, en français), sinon vide.
Réponds en JSON : {{"plans": [{{"phrase": <index>, "clip": "<nom>", "debut": <s dans le clip>, "x": <0..1>, "x_fin": <0..1>,
"habillage": "<texte>", "pourquoi": "<10 mots>"}}], "accroche": "<ce que voit le spectateur à la 1re seconde>"}}"""

JURY = """Juge ce Short vertical (foot, chaîne française) comme un monteur des plus grosses chaînes. Note /10 : accroche,
image_parle (l'image montre ce que dit la voix), cadrage (sujet visible, net, centré), rythme, lisibilité (sous-titres, habillage),
son. Puis total /100. Liste les 3 défauts les plus graves avec la seconde exacte et la correction chiffrée.
JSON : {"notes": {...}, "total": <n>, "defauts": [{"t": <s>, "quoi": "...", "corriger": "..."}]}"""


def bandes(f, deb=0.0):
    """Bandes noires incrustées dans le clip (cropdetect sur 2 s) : « crop=w:h:x:y » si elles mangent plus de 6 % de l'image, sinon None."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-ss", f"{deb:.2f}", "-i", str(f), "-t", "2", "-vf", "cropdetect=24:2:0",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=120).stderr
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r)
    if not m: return None
    w, h, x, y = map(int, m[-1])
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                        str(f)], capture_output=True, text=True).stdout.strip().split(",")
    W, H = int(p[0]), int(p[1])
    if w * h >= 0.94 * W * H or w < 64 or h < 64: return None
    return f"crop={w}:{h}:{x}:{y}"


def masquer(vf, masques):
    """Flou fort sur les zones [x0, y0, x1, y1] (fractions de l'écran final) : textes incrustés d'origine."""
    for k, (x0, y0, x1, y1) in enumerate(masques or []):
        x, y = int(LARG * x0) // 2 * 2, int(HAUT * y0) // 2 * 2
        w, h = max(2, int(LARG * (x1 - x0)) // 2 * 2), max(2, int(HAUT * (y1 - y0)) // 2 * 2)
        vf += f",split[m{k}a][m{k}b];[m{k}b]crop={w}:{h}:{x}:{y},boxblur=28:3[m{k}c];[m{k}a][m{k}c]overlay={x}:{y}"
    return vf


def assembler(plans, ph, clips, voix, d):
    segs = []
    for k, p in enumerate(ph):
        pl = next((q for q in plans if int(q.get("phrase", -1)) == k), None) or {}
        f = clips.get(pl.get("clip")) or list(clips.values())[k % len(clips)]
        dur = max(0.4, p["a"] - p["de"]) if k < len(ph) - 1 else max(0.6, duree(voix) - p["de"])
        dc = duree(f); deb = float(pl.get("debut") or 0)
        deb = max(0.0, min(deb, max(0.0, dc - dur)))
        x0 = min(1.0, max(0.0, float(pl.get("x", 0.5)))); x1 = min(1.0, max(0.0, float(pl.get("x_fin", x0))))
        cx = f"({x0}+({x1}-{x0})*t/{dur:.2f})"
        bd = bandes(f, deb)
        vf = (f"{bd + ',' if bd else ''}scale=-2:{HAUT},crop={LARG}:{HAUT}:'max(0,min(iw-{LARG},{cx}*iw-{LARG}/2))':0,setsar=1,fps=30")
        if bd and "scale=-2" in vf:   # clip encadré plus étroit que 9:16 : remplir en largeur
            vf = vf.replace(f"scale=-2:{HAUT}", f"scale='if(gt(iw/ih,{LARG}/{HAUT}),-2,{LARG})':'if(gt(iw/ih,{LARG}/{HAUT}),{HAUT},-2)'", 1)
            vf = vf.replace(f"crop={LARG}:{HAUT}:'max(0,min(iw-{LARG},{cx}*iw-{LARG}/2))':0",
                            f"crop={LARG}:{HAUT}:'max(0,min(iw-{LARG},{cx}*iw-{LARG}/2))':'(ih-{HAUT})/2'", 1)
        vf = masquer(vf, pl.get("masques"))
        if dc < dur: vf = f"tpad=stop_mode=clone:stop_duration={dur - dc + 0.1:.2f}," + vf
        out = d / f"s{k:02d}.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{deb:.2f}", "-i", str(f), "-t", f"{dur:.2f}", "-an",
                        "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "fast", str(out)], check=True, timeout=600)
        segs.append((out, pl, p, dur))
    liste = d / "liste.txt"; liste.write_text("".join(f"file '{s[0]}'\n" for s in segs))
    brut = d / "brut.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy", str(brut)],
                   check=True)
    return brut, segs


def sous_titres(mots, segs, d):
    """ASS : mots par 3, mot actif rouge (DA de la chaîne foot), habillage en bandeau crème en haut."""
    def ts(s): return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
    tete = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, "
            "PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
            "Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: ST,Anton,112,&H00FFFFFF,&H00FFFFFF,&H000D0D0D,&H00000000,1,0,0,0,100,100,0,0,1,7,0,2,60,60,420,1\n"
            "Style: HB,Anton,110,&H000D0D0D,&H000D0D0D,&H00D6E6EF,&H00D6E6EF,1,0,0,0,100,100,1,-2,3,22,0,8,80,80,230,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = []
    for i in range(0, len(mots), 3):
        g = mots[i:i + 3]
        for j, w in enumerate(g):
            fin = g[j + 1]["s"] if j + 1 < len(g) else w["e"]
            txt = " ".join(("{\\c&H0006E1&}" + x["w"].upper() + "{\\c&HFFFFFF&}") if x is w else x["w"].upper() for x in g)
            ev.append(f"Dialogue: 0,{ts(w['s'])},{ts(max(fin, w['s'] + 0.05))},ST,,0,0,0,,{txt}")
    t = 0.0
    for _, pl, p, dur in segs:
        h = (pl.get("habillage") or "").strip().upper()[:24]
        if h: ev.append(f"Dialogue: 1,{ts(t + 0.05)},{ts(t + min(dur, 2.2))},HB,,0,0,0,,{{\\fad(80,120)\\frz-3}}{h}")
        t += dur
    f = d / "st.ass"; f.write_text(tete + "\n".join(ev) + "\n"); return f


def planche(mp4, out, n=8):
    dt = max(0.5, duree(mp4) / n)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(mp4), "-vf", f"fps=1/{dt:.2f},scale=270:-2,tile={n}x1",
                    "-frames:v", "1", str(out)], check=True)


def vers_drive(clips, vid, ph, fiche, d):
    """Clés API épuisées (15/12 : quota du jour + plafond du mois) : les clips partent dans le Drive pour l'appli Gemini,
    qui dicte le découpage par le Doc. Aucun lien n'est imprimé (journal public) : Claude retrouve les fichiers par leur nom."""
    from squabot import passerelle
    e = {}
    for nom, f in clips.items():
        out = d / f"{nom}-drive.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(f), "-t", "45", "-vf", "scale=-2:480,fps=24",
                        "-c:v", "libx264", "-b:v", "900k", "-maxrate", "1200k", "-bufsize", "2400k", "-c:a", "aac", "-b:a", "64k",
                        str(out)], check=True, timeout=300)
        passerelle.deposer(out, f"triche-{vid}-{nom}.mp4", e)
    txt = d / "rushs.txt"
    txt.write_text(f"Sujet : {fiche.get('titre', '')}\nSources : {fiche.get('sources', '')}\nClips : " + ", ".join(clips))
    passerelle.deposer(txt, f"triche-{vid}-rushs.txt", e, "text/plain")
    print(f"Drive : {len(clips)} rushs déposés", flush=True)


COUCHES_EXECUTEES = {"asset"}   # types de couches que ce pilote compose vraiment (16/12, LOT-TG-1612 : « asset » = PNG de la DA)
PNG = b"\x89PNG\r\n\x1a\n"


def poser_couches(video, couches, dossier, sortie):
    """Pose les couches « asset » (PNG de la DA, fond transparent) sur la vidéo, aux secondes et à la place DICTÉES par le plan :
    de/a en secondes, x/y = centre en fraction du cadre, largeur en fraction de la largeur, opacite 0-1. Le son n'est pas touché.
    Aucune couche = la vidéo d'entrée rendue telle quelle (ne rien ajouter est un choix du plan, pas un défaut)."""
    assets = [c for c in couches or [] if c.get("type") == "asset"]
    if not assets: return video
    entrees, filtres, prec = [], [], "0:v"
    for k, c in enumerate(assets, 1):
        entrees += ["-i", str(Path(dossier) / c["fichier"])]
        larg = max(2, int(LARG * min(1.0, max(0.01, float(c.get("largeur", 0.2))))) // 2 * 2)
        x, y, op = float(c.get("x", 0.5)), float(c.get("y", 0.5)), min(1.0, max(0.0, float(c.get("opacite", 1))))
        de, a = float(c.get("de", 0)), float(c.get("a", 1e6))
        filtres.append(f"[{k}:v]scale={larg}:-2,format=rgba,colorchannelmixer=aa={op}[c{k}]")
        filtres.append(f"[{prec}][c{k}]overlay=x='W*{x}-w/2':y='H*{y}-h/2':enable='between(t,{de},{a})'[v{k}]")
        prec = f"v{k}"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), *entrees, "-filter_complex", ";".join(filtres),
                    "-map", f"[{prec}]", "-map", "0:a?", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", str(sortie)], check=True, timeout=900)
    return Path(sortie)


def porte(plan, dossier=None):
    """Porte du mode triche (créateur, 15/12 18 h) : jamais le rendu de Squabot. Script et voix de Gemini, habillage = éléments de la DA.
    Vérifie des FICHIERS réels (Dot, 15/12 : une déclaration dans le JSON ne prouve rien) et que l'exécuteur sait vraiment poser
    chaque couche. Squabot ne fournit que l'exécution sûre (découpe aux secondes dictées, recadrage, assemblage).
    Renvoie la liste de ce qui manque ; vide = autorisé."""
    d = Path(dossier) if dossier else None
    def existe(nom): return bool(nom) and (d is None or (d / nom).is_file())
    def image(nom): return existe(nom) and (d is None or (d / nom).read_bytes()[:8] == PNG)
    manque = []
    if plan.get("script_par") != "gemini" or not plan.get("script"): manque.append("script de Gemini")
    if not existe(plan.get("voix")): manque.append("voix de Gemini")
    if not existe(plan.get("mots")): manque.append("mots minutés de la voix de Gemini")
    assets = [c for c in plan.get("couches") or [] if c.get("type") == "asset"]
    if not assets or not all(image(c.get("fichier")) for c in assets): manque.append("éléments graphiques de la DA")
    if any(c.get("type") not in COUCHES_EXECUTEES for c in plan.get("couches") or []):
        manque.append("moteur de couches (l'exécuteur ne sait pas poser ces couches)")
    return manque


def porte_monter(plan, clips, dossier):
    """Porte du format « monter_plan » (17/12) : le plan entier est dicté par nos IA (Gemini), la machine n'exécute que lui.
    Exige le script de Gemini, au moins une voix de Gemini présente en fichier, et des sources qui sont bien des clips reçus."""
    d = Path(dossier); manque = []
    if plan.get("script_par") != "gemini" or not plan.get("script"): manque.append("script de Gemini")
    voix = [v.get("fichier") for p in plan.get("plans") or [] for v in p.get("voix") or []]
    if not voix or not all(v and (d / v).is_file() for v in voix): manque.append("voix de Gemini")
    if not plan.get("plans") or any(p.get("source") not in clips for p in plan["plans"]): manque.append("clips sources des plans")
    if any(not (d / c.get("fichier", "")).is_file() or (d / c["fichier"]).read_bytes()[:8] != PNG
           for c in plan.get("couches") or [] if c.get("type") == "asset"): manque.append("éléments graphiques de la DA")
    if any(c.get("type") not in COUCHES_EXECUTEES for c in plan.get("couches") or []):
        manque.append("moteur de couches (l'exécuteur ne sait pas poser ces couches)")
    return manque


def monter(plan, clips, dossier, sortie, d):
    """Exécute le plan dicté avec outils/monter_plan.py (noms de clips et de voix résolus en chemins), puis pose les couches."""
    plan = json.loads(json.dumps(plan))
    for p in plan["plans"]:
        p["source"] = str(clips[p["source"]])
        for v in p.get("voix") or []: v["fichier"] = str(Path(dossier) / v["fichier"])
    (d / "plan-monter.json").write_text(json.dumps(plan, ensure_ascii=False))
    brut = d / "monte.mp4" if plan.get("couches") else Path(sortie)
    subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "monter_plan.py"), str(d / "plan-monter.json"), str(brut)],
                   check=True, timeout=1800)
    if brut != Path(sortie): poser_couches(brut, plan.get("couches"), dossier, sortie)
    return Path(sortie)


def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    vid = os.environ["VIDEO_ID"]; base = Path(os.environ.get("SQUABOT_DONNEES", "donnees")) / "data" / "videos" / vid
    fiche = json.loads((base / "video.json").read_text())   # sujet et sources seulement : jamais le script ni la voix de Squabot
    tous = sorted(Path(os.environ.get("MEDIAS", "medias")).rglob("*.mp4"), key=lambda f: (f.stem not in str(fiche.get("sources")), f.name))
    clips = {f.stem: f for f in tous[:int(os.environ.get("MAX_CLIPS") or 6)]}   # 15/12 : 20 clips d'un coup = 429
    if not clips: raise SystemExit("aucun clip")
    d = Path(tempfile.mkdtemp())
    plan_prive = base.parent.parent / "triche" / vid / "cutplan.json"
    if os.environ.get("TRICHE_DRIVE") == "1":
        vers_drive(clips, vid, [], fiche, d); return   # rushs d'abord : Gemini découpe avant tout script
    if not plan_prive.exists(): raise SystemExit("PORTE TRICHE : pas de partition de Gemini pour cette vidéo")
    plan = json.loads(plan_prive.read_text())
    if plan.get("format") == "monter_plan":
        manque = porte_monter(plan, clips, plan_prive.parent)
        if manque: raise SystemExit("PORTE TRICHE : refusé, ce serait le rendu de Squabot. Manque : " + ", ".join(manque))
        final = monter(plan, clips, plan_prive.parent, SORTIE / f"{vid}-triche.mp4", d)
        (SORTIE / "cutplan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
        planche(final, SORTIE / "planche.jpg")
        print(f"monté selon le plan de Gemini : {final.name}", flush=True)
        if os.environ.get("TRICHE_DEPOT", "1") == "1":   # 18/12 : le candidat va au Drive pour Claude et le Jury Gemini
            try:
                from squabot import passerelle
                passerelle.deposer(final, f"triche-{vid}-CANDIDAT-a-juger.mp4", {}); print("candidat déposé au Drive (lien non imprimé)", flush=True)
                ap = d / "apercu.mp4"     # aperçu < 10 Mo : lisible par le connecteur Drive de Claude (le candidat fait ~40 Mo)
                # 18/12 (JURY-PILOTE-SA-1812@3, bloqué au-delà de 10 Mo) : proxy Jury = 720×1280, H.264 CRF 27, AAC 128 kb/s, ≤ 8 Mo
                subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(final), "-vf", "scale=720:-2", "-c:v", "libx264", "-crf", "27",
                                "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(ap)],
                               check=True, timeout=600)
                if ap.stat().st_size > 8e6:      # trop lourd pour le Jury : on resserre une fois
                    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(final), "-vf", "scale=720:-2", "-c:v", "libx264",
                                    "-crf", "31", "-preset", "fast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(ap)], check=True, timeout=600)
                passerelle.deposer(ap, f"triche-{vid}-APERCU.mp4", {})
                passerelle.deposer(SORTIE / "planche.jpg", f"triche-{vid}-PLANCHE.jpg", {}, "image/jpeg")
            except Exception as e: print("dépôt Drive impossible", str(e)[:80], flush=True)
        return   # le jury, ce sont nos IA (Dot, Chat, Gemini) sur le MP4 : pas d'appel de clé ici
    manque = porte(plan, plan_prive.parent)
    if manque: raise SystemExit("PORTE TRICHE : refusé, ce serait le rendu de Squabot. Manque : " + ", ".join(manque))
    voix = plan_prive.parent / plan["voix"]; mots = json.loads((plan_prive.parent / plan["mots"]).read_text())["mots"]
    ph = phrases(plan["script"], mots)
    legers = [] if plan else paquet([leger(f, d) for f in clips.values()])
    if legers: clips = {k: f for k, f in clips.items() if any(l.name.startswith(f.stem + "-360") for l in legers)}
    print(f"envoi à Gemini : {len(legers)} clips, {sum(l.stat().st_size for l in legers) // 1024} ko", flush=True)
    parts = [{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(l.read_bytes()).decode()}} for l in legers]
    txt = "\n".join(f"{k}. [{p['de']}-{p['a']} s] {p['texte']}" for k, p in enumerate(ph))
    parts.append({"text": CONSIGNE.format(sujet=fiche.get("titre", ""), n=len(clips), noms=", ".join(clips), phrases=txt)})
    plan = plan or appeler(parts)
    (SORTIE / "cutplan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    print(f"découpage : {len(plan.get('plans', []))} plans ({plan.get('modele')})", flush=True)
    brut, segs = assembler(plan.get("plans", []), ph, clips, voix, d)
    brut = poser_couches(brut, plan.get("couches"), plan_prive.parent, d / "couches.mp4")   # sous les sous-titres, qui restent lisibles
    ass = sous_titres(mots, segs, d)
    final = SORTIE / f"{vid}-triche.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(brut), "-i", str(voix), "-vf", f"ass={ass}:fontsdir={Path(__file__).resolve().parent.parent / 'squabot' / 'polices'}",
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart", str(final)], check=True, timeout=900)
    planche(final, SORTIE / "planche.jpg")
    try:
        j = appeler([{"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(leger(final, d).read_bytes()).decode()}},
                     {"text": JURY}], 3000)
        (SORTIE / "jury.json").write_text(json.dumps(j, ensure_ascii=False, indent=1))
        print("jury :", j.get("total"), flush=True)
    except Exception as e:
        print("jury API indisponible", str(e)[:80], flush=True)
        try:
            from squabot import passerelle
            passerelle.deposer(final, f"triche-{vid}-CANDIDAT-a-juger.mp4", {}); print("candidat déposé pour le jury (jamais montré sans deux verdicts)")
        except Exception as e2: print("dépôt Drive impossible", str(e2)[:80])


if __name__ == "__main__":
    main()
