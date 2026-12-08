"""Essai « Squabot comprend le clip » : Gemini regarde les sources en entier ; découpage écrit dans data/x/vus/<id>/vu.json."""
import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import json, sys
from squabot import x
for url in sys.argv[1:]:
    tid = url.rstrip("/").split("/")[-1]
    d = x.config.RACINE / "data" / "x" / "vus" / tid / "vu.json"
    if d.exists(): d.unlink()                          # on refait le regard complet
    x.THEME_COURANT[0] = "glitch2fou (jeux cultes et tech)"
    vu = x.regarder(url)
    c = next((m.get("comprendre") for m in vu.get("medias", []) if m.get("type") == "video"), None)
    print(json.dumps(c, ensure_ascii=False, indent=1)[:6000])
