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
        print("  téléchargement impossible :", (r.stderr or r.stdout)[-300:], flush=True); return None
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
    (d / "etude.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    mp4.unlink()                                        # on ne garde jamais la vidéo d'un autre créateur, seulement l'étude
    print(f"  référence {identifiant(url)} : {meta['coupes_par_minute']} coupes/min, plan moyen {meta['plan_moyen_s']} s, "
          f"{len(meta['planches'])} planches", flush=True)
    return meta
