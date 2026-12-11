"""Banc d'essai fixe (créateur, 11/12 : « chaque outil testé sur les mêmes clips, chronométré, gardé seulement s'il gagne »).
Usage : python outils/banc.py <nom>=<lien>@<début en s> [...]   → <dossier>/<nom>.mp4 (8 s, résolution et son d'origine)
et <dossier>/banc.json (nom, source, début, taille, images par seconde). Les fichiers sont ensuite rangés par l'atelier
dans la release « banc » du dépôt privé : les mêmes extraits servent à tous les essais, ici comme dans les ateliers."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, subprocess, tempfile
from squabot import x

DUREE = 8.0
sortie = pathlib.Path("banc"); sortie.mkdir(exist_ok=True)
fiche = []
for arg in sys.argv[1:]:
    nom, _, reste = arg.partition("="); url, _, deb = reste.partition("@"); debut = float(deb or 0)
    d = pathlib.Path(tempfile.mkdtemp())
    try: x.telecharger(url, d)
    except Exception as e: print(nom, ": téléchargement impossible", str(e)[:120], flush=True); continue
    mp4 = max(d.glob("*.mp4"), key=lambda f: f.stat().st_size, default=None)
    if mp4 is None: print(nom, ": aucune vidéo", flush=True); continue
    but = sortie / f"{nom}.mp4"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(debut), "-i", str(mp4), "-t", str(DUREE), "-c:v", "libx264",
                        "-crf", "14", "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(but)],
                       capture_output=True, text=True)
    if r.returncode or not but.exists(): print(nom, ": découpe impossible", r.stderr[-160:], flush=True); continue
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-of", "json", str(but)], capture_output=True, text=True)
    s = (json.loads(p.stdout or "{}").get("streams") or [{}])[0]
    fiche.append({"nom": nom, "source": url, "debut": debut, "duree": DUREE, "largeur": s.get("width"),
                  "hauteur": s.get("height"), "ips": s.get("r_frame_rate")})
    print(f"{nom} : {s.get('width')}x{s.get('height')} {s.get('r_frame_rate')} ips, {but.stat().st_size // 1024} ko", flush=True)
(sortie / "banc.json").write_text(json.dumps(fiche, ensure_ascii=False, indent=1))
print(len(fiche), "extrait(s) au banc", flush=True)
