"""07/12 (créateur : « j'espère qu'on perd pas en qualité ») : Gemini écoute UNE fois chaque morceau de la banque libre
(Mixkit) utilisé par une chaîne active et le note pour cette chaîne. Clé GRATUITE seulement (aucune dépense).
Résultat : data/analyse/musiques_notes.json ; son.choisir_musique écarte ensuite les morceaux notés < 6 pour la chaîne."""
import json, os, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config, lyria

os.environ.pop("GEMINI_CLE_PRO", None)                  # gratuit seulement
import yaml
cat = yaml.safe_load((config.RACINE / "musiques.yaml").read_text())
f = config.RACINE / "data" / "analyse" / "musiques_notes.json"
notes = json.loads(f.read_text()) if f.exists() else {}
for cid, c in config.comptes().items():
    if not c.get("actif", True): continue
    th = config.themes().get(c.get("theme"), {}) or {}
    hum = th.get("musique") or []
    hum = [hum] if isinstance(hum, str) else hum
    for h in hum:
        for m in cat.get(h) or []:
            k = str(m["id"])
            if cid in notes.get(k, {}): continue
            try: mp3 = urllib.request.urlopen(f"https://assets.mixkit.co/music/{k}/{k}.mp3", timeout=60).read()
            except Exception as e: print(f"  {k} : téléchargement impossible ({e})"); continue
            note, avis = lyria.juger(mp3, c.get("nom", cid), th.get("description", ""))
            if note is None: print(f"  {k} : pas d'écoute (quota ?) — arrêt"); break
            notes.setdefault(k, {})[cid] = {"note": note, "avis": avis, "titre": m.get("titre")}
            print(f"{cid} · {m.get('titre')} : {note:g}/10 — {avis}", flush=True)
            f.write_text(json.dumps(notes, ensure_ascii=False, indent=1))
            time.sleep(4)
