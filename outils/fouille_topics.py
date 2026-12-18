"""05/12 (créateur : « tu n'as pas exploré les topics en profondeur ») — leçon recherche-github-profonde.
Exploration profonde des topics GitHub : pour chaque topic, repos triés par étoiles, jusqu'à 10 pages de 100 (max API).
Vague 1 : topics de départ. Vague 2 : topics voisins trouvés dans les repos de la vague 1 (liés à la vidéo / l'audio / l'IA)."""
import json, subprocess, time, sys, collections, re
from pathlib import Path
import os
# 18/12 : le relevé (descriptions et adresses de tiers) ne va jamais dans le dépôt public : données privées.
DOSSIER = Path(os.environ.get("FOUILLE_DOSSIER") or (Path(os.environ["SQUABOT_DONNEES"]) / "data/analyse/fouille"
               if os.environ.get("SQUABOT_DONNEES") else Path.home() / ".cache/squabot-fouille")); DOSSIER.mkdir(parents=True, exist_ok=True)
OUT = DOSSIER / "repos.jsonl"; FAIT = DOSSIER / "topics_faits.txt"
if len(sys.argv) > 1: globals()["_DEPART"] = sys.argv[1:]
faits = set(FAIT.read_text().split()) if FAIT.exists() else set()
DEPART = """ai-video-generator content-creation short-video subtitles text-to-speech tiktok video-automation video-workflow
workflow-automation youtube-shorts instagram-reels ffmpeg youtube-automation faceless-video ai-shorts viral-video auto-subtitles
video-captions video-dubbing dubbing voice-cloning tts elevenlabs-alternative speech-synthesis videoeditor video-editor
video-editing opusclip-alternative capcut blender blender-mcp blender-addon 3d-animation agent-skills claude-code-skills
claude-skills motion-graphics motion-design remotion hyperframes video-generation ai-video video-production sfx sound-design
sound-effects music-generation background-music animation 2d-animation cartoon lottie kinetic-typography creative-coding
threejs glsl p5js image-to-video text-to-video comfyui flux character-consistency storyboard lip-sync talking-head avatar
frame-interpolation video-upscaling super-resolution background-removal stock-footage twitter-scraper twitter-api tiktok-api
youtube-api youtube-uploader youtube-downloader virtual-browser remote-control remote-desktop self-hosted webrtc docker
media-streaming golang mcp llm generative-ai content-generation social-media-automation clip-generator video-clipping
podcast audiobook transcription whisper speech-to-text""".split()
PERTINENT = re.compile(r"video|audio|voice|speech|tts|sound|music|sfx|anim|motion|3d|blender|image|diffus|flux|comfy|caption|subtit|"
                       r"short|tiktok|youtube|reel|clip|edit|render|remotion|ffmpeg|avatar|lip|talking|dub|story|comic|cartoon|"
                       r"character|scene|camera|gaussian|nerf|upscal|interpol|matting|segment|whisper|transcri|podcast|faceless|viral|"
                       r"social|twitter|x-|scrap|agent-skill|claude|skills|kaggle|colab|gpu|text-to|image-to|generat", re.I)
# Recherche sur un autre sujet (ex. remplaçants de Kaggle) : FOUILLE_PERTINENT="gpu|colab|notebook" et FOUILLE_MAX=40
if os.environ.get("FOUILLE_PERTINENT"): PERTINENT = re.compile(os.environ["FOUILLE_PERTINENT"], re.I)

def appel(t, page):
    while True:
        r = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q=topic:{t}", "-f", "sort=stars",
                            "-f", "order=desc", "-f", "per_page=100", "-f", f"page={page}"], capture_output=True, text=True)
        if r.returncode == 0: return json.loads(r.stdout)
        if "rate limit" in (r.stdout + r.stderr).lower() or "403" in r.stderr or "429" in r.stderr:
            time.sleep(30); continue
        print("erreur", t, page, r.stderr[:120], flush=True); return {"items": []}

def topic(t):
    n = 0
    with OUT.open("a") as f:
        for page in range(1, 6):
            d = appel(t, page); it = d.get("items") or []
            for x in it:
                f.write(json.dumps({"t": t, "r": x["full_name"], "s": x["stargazers_count"], "l": (x.get("license") or {}).get("spdx_id"),
                                    "p": (x.get("pushed_at") or "")[:10], "d": (x.get("description") or "")[:300],
                                    "tp": x.get("topics") or [], "a": x.get("archived")}, ensure_ascii=False) + "\n")
            n += len(it); time.sleep(2.05)
            if len(it) < 100 or n >= d.get("total_count", 0): break
    faits.add(t); FAIT.write_text("\n".join(sorted(faits)))
    print(f"{t} : {n} repos (total {d.get('total_count')})", flush=True)

for t in globals().get("_DEPART", DEPART):
    if t not in faits: topic(t)
# vague 2 : topics voisins
c = collections.Counter()
for l in OUT.read_text().splitlines():
    for tp in json.loads(l)["tp"]: c[tp] += 1
voisins = [t for t, k in c.most_common() if k >= 4 and t not in faits and PERTINENT.search(t)][:int(os.environ.get("FOUILLE_MAX", 120))]
print("VAGUE 2 :", len(voisins), "topics :", " ".join(voisins), flush=True)
for t in voisins: topic(t)
print("FINI", flush=True)
