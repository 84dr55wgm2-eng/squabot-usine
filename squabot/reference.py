"""Étude d'une vidéo de référence SANS Gemini (10/12, créateur : « le bot peut analyser ce qui se fait chez les autres,
les comparer aux siens et voir si c'est à niveau »).

    python -m squabot reference <lien> [secondes]

Télécharge la vidéo (yt-dlp), mesure le rythme (changements de plan par minute, durée moyenne d'un plan) et range des
planches d'images minutées dans data/analyse/references/<id>/ (dépôt privé). Ces planches servent ensuite d'étalon :
une IA de vision (yeux.py) ou Claude les compare aux planches de nos vidéos."""
import json, re, subprocess
from pathlib import Path
from . import config


def identifiant(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/|status/)([\w-]{6,})", url)
    return m.group(1) if m else re.sub(r"\W+", "-", url)[-24:]


def etudier(url, secondes=150, pas=0.5):
    d = config.RACINE / "data" / "analyse" / "references" / identifiant(url); d.mkdir(parents=True, exist_ok=True)
    mp4 = d / "source.mp4"
    r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720]/b",
                        "--merge-output-format", "mp4", "--download-sections", f"*0-{secondes}", "-o", str(mp4), url],
                       capture_output=True, text=True, timeout=900)
    if not mp4.exists():
        print("  téléchargement impossible (YouTube exige un compte) : Gemini regarde le lien à la place", flush=True)
        return par_gemini(url, d)
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,r_frame_rate",
                        "-select_streams", "v:0", "-of", "json", str(mp4)], capture_output=True, text=True).stdout
    info = json.loads(p); duree = float(info["format"]["duration"]); st = info["streams"][0]
    # rythme : changements de plan (détecteur de scène de ffmpeg)
    s = subprocess.run(["ffmpeg", "-nostdin", "-i", str(mp4), "-vf", "select='gt(scene,0.30)',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=900).stderr
    coupes = [round(float(x), 2) for x in re.findall(r"pts_time:([\d.]+)", s)]
    # planches : une image toutes les `pas` secondes, 24 par planche (6 × 4), minutées
    for f in d.glob("planche_*.jpg"): f.unlink()
    haut = st["height"] > st["width"]
    tuile = "270:480" if haut else "480:270"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-vf",
                    f"fps={1 / pas:g},scale={tuile},drawtext=text='%{{pts\\:hms}}':x=6:y=6:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.6,"
                    f"tile={'8x3' if haut else '4x6'}", "-q:v", "4", str(d / "planche_%02d.jpg")], timeout=900)
    meta = {"url": url, "duree_etudiee": round(duree, 1), "largeur": st["width"], "hauteur": st["height"],
            "coupes": coupes, "coupes_par_minute": round(len(coupes) / max(duree, 1) * 60, 1),
            "plan_moyen_s": round(duree / (len(coupes) + 1), 2), "pas_planche_s": pas,
            "planches": sorted(f.name for f in d.glob("planche_*.jpg"))}
    # 11/12 (créateur : « c'est le récit qui compte, pas l'image ») : ce qui est DIT, minuté, pour comparer une écriture.
    try:
        from faster_whisper import WhisperModel
        import numpy as np
        brut = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(mp4), "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                              capture_output=True, timeout=600).stdout
        son = np.frombuffer(brut, np.int16).astype(np.float32) / 32768
        segs, _ = WhisperModel("small", device="cpu", compute_type="int8").transcribe(son, vad_filter=True)
        meta["paroles"] = [{"de": round(x.start, 1), "a": round(x.end, 1), "texte": x.text.strip()} for x in segs]
    except Exception as e: meta["paroles_erreur"] = str(e)[:120]
    (d / "etude.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    mp4.unlink()                                        # on ne garde jamais la vidéo d'un autre créateur, seulement l'étude
    print(f"  référence {identifiant(url)} : {meta['coupes_par_minute']} coupes/min, plan moyen {meta['plan_moyen_s']} s, "
          f"{len(meta['planches'])} planches", flush=True)
    return meta


def par_gemini(url, d):
    """Gemini regarde le lien YouTube lui-même (aucun téléchargement) et rend l'inventaire minuté des effets.
    → data/analyse/references/<id>/motion.json + les effets à construire ajoutés à effets_voulus.txt (liste de courses
    de l'atelier d'effets)."""
    import os, urllib.request
    from . import recette
    consigne = recette.texte("reference.MOTION")
    corps = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}}, {"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    texte, erreurs = None, []
    for cle in [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]:
        for modele in ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash"):
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent?key={cle}",
                                         data=json.dumps(corps).encode(), headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=600) as r: rep = json.load(r)
                texte = "".join(p.get("text", "") for p in rep["candidates"][0]["content"]["parts"])
                if texte.strip(): break
            except Exception as e:
                erreurs.append(f"{modele} : {str(e)[:60]}")
        if texte: break
    if not texte:
        print("  Gemini n'a pas pu regarder la vidéo (quota ?) :", " | ".join(erreurs)[:300], flush=True); return None
    try:
        from json_repair import loads as reparer
        etude = reparer(texte)
    except Exception:
        etude = json.loads(texte)
    (d / "motion.json").write_text(json.dumps({"url": url, **etude}, ensure_ascii=False, indent=1))
    f = config.RACINE / "data" / "analyse" / "effets_voulus.txt"
    deja = f.read_text() if f.exists() else ""
    nouveaux = [str(x).strip() for x in etude.get("liste_de_courses", []) if str(x).strip() and str(x).strip() not in deja]
    if nouveaux: f.write_text(deja.rstrip("\n") + ("\n" if deja.strip() else "") + "\n".join(nouveaux) + "\n")
    print(f"  référence {identifiant(url)} : {len(etude.get('effets', []))} effets décrits, {len(nouveaux)} ajoutés à la liste de courses", flush=True)
    return etude


def depuis_drive(secondes=600, pas=1.5):
    """10/12 (créateur : « le bot peut pas mettre la vidéo dans le Drive pour que tu regardes ? ») : YouTube refuse nos machines,
    alors le créateur dépose une vidéo (ou un enregistrement d'écran) dans le dossier Drive « Passerelle » ; le robot pont la lit,
    en tire des planches d'images (une toutes les 1,5 s) et les range dans data/analyse/references/drive/<id>/. La vidéo n'est pas gardée.
    Le journal ne montre ni nom de fichier ni contenu (dépôt public)."""
    import subprocess, tempfile
    from .passerelle import _session
    s = _session()
    r = s.get("https://www.googleapis.com/drive/v3/files", params={"q": "mimeType contains 'video/' and trashed = false", "orderBy": "modifiedTime desc",
              "pageSize": 20, "fields": "files(id,name,size,mimeType)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    r.raise_for_status()
    base = config.RACINE / "data" / "analyse" / "references" / "drive"; base.mkdir(parents=True, exist_ok=True)
    faits = 0
    for f in r.json().get("files") or []:
        d = base / f["id"][:10]
        if (d / "etude.json").exists() or int(f.get("size") or 0) > 900_000_000: continue
        if not str(f.get("name") or "").lower().startswith("ref"): continue       # seules les vidéos nommées « ref… » sont des références à regarder
        d.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "v.mp4"
            with s.get(f"https://www.googleapis.com/drive/v3/files/{f['id']}", params={"alt": "media", "supportsAllDrives": "true"}, stream=True) as flux:
                flux.raise_for_status()
                with open(mp4, "wb") as sortie:
                    for bloc in flux.iter_content(1 << 20): sortie.write(bloc)
            info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", str(mp4)], capture_output=True, text=True)
            try: j = json.loads(info.stdout); l, h, duree = j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])
            except Exception: continue
            haut = h > l; vig = "216:384" if haut else "384:216"; grille = "5x4" if haut else "4x5"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-t", str(secondes), "-i", str(mp4), "-vf", f"fps=1/{pas},scale={vig},tile={grille}", "-q:v", "4", str(d / "planche_%02d.jpg")])
            (d / "etude.json").write_text(json.dumps({"nom": f.get("name"), "duree": duree, "largeur": l, "hauteur": h, "pas_s": pas, "images_par_planche": 20,
                                                      "planches": len(list(d.glob("planche_*.jpg")))}, ensure_ascii=False, indent=1))
        faits += 1
    print(f"  références du Drive : {faits} vidéo(s) mise(s) en planches", flush=True)
    return faits
