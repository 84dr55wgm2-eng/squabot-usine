"""Essai (06/12) : Shorts remontés en vrai 16:9 depuis leurs clips d'origine + miniatures 2026, pour validation du
créateur avant de rallumer les compilations. Usage : python outils/essai_paysage.py <sortie> <id[:haut|bas]>..."""
import json, shlex, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from squabot import config, paysage

sortie = Path(sys.argv[1]); sortie.mkdir(parents=True, exist_ok=True)
cache = sortie / "cache"
for n, arg in enumerate([a for x in sys.argv[2:] for a in shlex.split(x)], 1):
    vid, _, mots = arg.partition(":")
    d = config.RACINE / "data" / "videos" / vid
    v = json.loads((d / "video.json").read_text())
    mp4 = d / "video.mp4"
    if not mp4.exists():
        subprocess.run(["gh", "release", "download", vid, "-p", "video.mp4", "-D", str(d)], check=False)
    print(f"== {vid}", flush=True)
    try:
        h = paysage.histoire(v, mp4, cache, sortie / f"{n:02d}_{vid}.mp4", numero=n, titre=v.get("titre"))
        if h:
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(h), "-vf",
                            "fps=1,scale=480:270,tile=6x6", "-frames:v", "1", str(sortie / f"{n:02d}_{vid}_planche.jpg")])
    except Exception as e: print("  montage paysage :", repr(e)[:300], flush=True)
    haut, _, bas = (mots or "").partition("|")
    pm = paysage.plans_minutes(v)
    c = (config.compte(v["compte"]) or {}).get("theme_detail", {}).get("style_visuel", {}).get("couleurs", {})
    accent = {"glitch2fou": "#2EE6FF", "story2fou": "#FFD400", "wtfclub": "#FF3B6B"}.get(v["compte"], "#FFD400")
    for k, (p, a, b) in enumerate(pm[:4]):        # le moment fort est souvent dans les premiers plans
        vis = next((w for w in (p.get("visuels") or []) if w.get("x")), None)
        if not vis: continue
        src = paysage.clip_de(vis["x"], cache)
        if not src: continue
        deb = float(vis["debut"]) if isinstance(vis.get("debut"), (int, float)) else 0.0
        fin = min(paysage.duree(src), deb + max(3.0, b - a))
        for style in ("cote", "derriere"):
            try:
                r = paysage.miniature(src, deb, fin, haut or "À VOIR", bas, sortie / f"{n:02d}_{vid}_mini_{k}_{style}.jpg",
                                      accent, style)
                print("  miniature :", r, flush=True)
            except Exception as e: print("  miniature :", repr(e)[:300], flush=True)
