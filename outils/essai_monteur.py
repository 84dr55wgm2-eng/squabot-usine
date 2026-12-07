"""Essai du monteur Gemini sur de vraies vidéos de chaque chaîne (résultat en annotations de l'atelier)."""
import json, sys, tempfile, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config, monteur

import os


def telecharger(v, mp4):
    """Les vidéos sont dans les releases du dépôt privé : on passe par l'API avec le jeton."""
    tok = os.environ["SQUABOT_TOKEN"]; dep = v["video_url"].split("github.com/")[1].split("/releases")[0]
    h = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}
    with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com/repos/{dep}/releases/tags/{v['id']}", headers=h)) as r:
        a = [x for x in json.load(r)["assets"] if x["name"] == "video.mp4"][0]
    req = urllib.request.Request(a["url"], headers={**h, "Accept": "application/octet-stream"})
    with urllib.request.urlopen(req) as r: mp4.write_bytes(r.read())


for nom, cle in (("gratuite", os.environ.get("GEMINI_API_KEY")), ("payante", os.environ.get("GEMINI_CLE_PRO"))):
    try:   # 07/12 : « Gemini 4 » annoncé sur 𝕏 : est-il ouvert à nos clés ?
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", headers={"x-goog-api-key": cle or ""})
        noms = [m["name"].split("/")[1] for m in json.load(urllib.request.urlopen(req))["models"]]
        print(f"::notice title=modèles clé {nom}::" + ", ".join(n for n in noms if n.startswith(("gemini-4", "gemini-3.8", "gemini-3.9"))))
    except Exception as e: print(f"::warning title=modèles clé {nom}::{e}")
if os.environ.get("SEULEMENT_MODELES"): sys.exit()

vids = []
for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
    try: v = json.loads(f.read_text())
    except Exception: continue
    if v.get("video_url") and v.get("statut") in ("envoyee", "prete") and v.get("type") != "compilation":
        vids.append(v)
par = {}
import importlib
for v in sorted(vids, key=lambda v: str(v.get("date_prevue") or v.get("id")), reverse=True):
    par.setdefault(v.get("compte"), v)
for compte, v in list(par.items())[:3]:
    rs = {}
    with tempfile.TemporaryDirectory() as d:
        mp4 = Path(d) / "v.mp4"
        try: telecharger(v, mp4)
        except Exception as e:
            print(f"::warning title={compte}::téléchargement impossible {e}"); continue
        for m in os.environ.get("ESSAI_MODELES", "gemini-3.8-flash").split(","):
            monteur.MODELES = (m,); import time; time.sleep(5)
            rs[m] = monteur.regarder(v, mp4)
    for m, r in rs.items():
        if not r:
            print(f"::warning title={compte} {m}::Gemini n'a pas pu regarder {v['id']} : " + " || ".join(monteur.ERREURS[-2:])); continue
        pb = " | ".join(f"[{p['gravite']}] {p['quoi']} ({p['ou']})" for p in r["problemes"])
        mt = " | ".join(f"{x['ou']} {x['action']} : {x['quoi']}" for x in r["montage"])
        print(f"::notice title={compte} {r['note_spectateur']}/10 ({r['modele']})::{v['titre']} — accroche : {r['accroche']} — décroche : {r['decroche_a']}")
        print(f"::notice title={compte} {m} défauts::{pb or 'aucun'}")
        print(f"::notice title={compte} {m} retouches::{mt or 'aucune'}")
