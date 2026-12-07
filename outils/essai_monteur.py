"""Essai du monteur Gemini sur de vraies vidéos de chaque chaîne (résultat en annotations de l'atelier)."""
import json, sys, tempfile, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config, monteur

vids = []
for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
    try: v = json.loads(f.read_text())
    except Exception: continue
    if v.get("video_url") and v.get("statut") in ("publiee", "programmee", "prete") and v.get("type") != "compilation":
        vids.append(v)
par = {}
for v in sorted(vids, key=lambda v: str(v.get("date_prevue") or v.get("id")), reverse=True):
    par.setdefault(v.get("compte"), v)
for compte, v in par.items():
    with tempfile.TemporaryDirectory() as d:
        mp4 = Path(d) / "v.mp4"
        try: urllib.request.urlretrieve(v["video_url"], mp4)
        except Exception as e:
            print(f"::warning title={compte}::téléchargement impossible {e}"); continue
        r = monteur.regarder(v, mp4)
    if not r:
        print(f"::warning title={compte}::Gemini n'a pas pu regarder {v['id']}"); continue
    pb = " | ".join(f"[{p['gravite']}] {p['quoi']} ({p['ou']})" for p in r["problemes"])
    mt = " | ".join(f"{m['ou']} {m['action']} : {m['quoi']}" for m in r["montage"])
    print(f"::notice title={compte} {r['note_spectateur']}/10 ({r['modele']})::{v['titre']} — accroche : {r['accroche']} — décroche : {r['decroche_a']}")
    print(f"::notice title={compte} défauts::{pb or 'aucun'}")
    print(f"::notice title={compte} retouches::{mt or 'aucune'}")
