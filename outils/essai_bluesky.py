"""Essai (11/12) : Bluesky comme source de clips. Réseau ouvert : son interface publique est faite pour être lue sans
compte. On mesure, par recherche, combien de posts ont une vidéo et si le clip se télécharge. Journal public : on n'y
écrit que des comptes et des tailles, jamais de texte de post."""
import json, subprocess, sys, tempfile, urllib.request, urllib.parse
from pathlib import Path

def lire(url):
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "squabot-essai"}), timeout=30).read())

def clip(url):
    tmp = Path(tempfile.mkdtemp())
    r = subprocess.run(["yt-dlp", "-f", "bv*+ba/b", "--merge-output-format", "mp4", "-o", str(tmp / "c.%(ext)s"), "--quiet", "--no-warnings", url],
                       capture_output=True, text=True, timeout=300)
    f = next(iter(tmp.glob("*.mp4")), None)
    if not f: return "ÉCHEC " + (r.stderr or "")[-120:]
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "csv=p=0", str(f)], capture_output=True, text=True).stdout.split()
    return f"OK {f.stat().st_size // 1024} Ko {' '.join(p)}"

for q in sys.argv[1].split(","):
    for base in ("https://api.bsky.app", "https://public.api.bsky.app"):
        try:
            p = lire(f"{base}/xrpc/app.bsky.feed.searchPosts?q={urllib.parse.quote(q)}&sort=top&limit=50").get("posts", [])
        except Exception as e:
            print(f"« {q} » ({base.split('//')[1]}) : ÉCHEC {type(e).__name__} {str(e)[:70]}", flush=True); continue
        v = [x for x in p if "video" in str((x.get("embed") or {}).get("$type", ""))]
        print(f"« {q} » : {len(p)} posts, {len(v)} avec vidéo, j'aime max {max((x.get('likeCount') or 0 for x in p), default=0)}, "
              f"j'aime max des vidéos {max((x.get('likeCount') or 0 for x in v), default=0)}", flush=True)
        if v:
            m = max(v, key=lambda x: x.get("likeCount") or 0)
            print("   clip :", clip(f"https://bsky.app/profile/{m['author']['handle']}/post/{m['uri'].split('/')[-1]}"), flush=True)
        break
