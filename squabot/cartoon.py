"""Dessin animé « cartoon » : personnages tête d'œuf dessinés par le moteur maison (animation/src/maison, Remotion),
posés sur nos décors (dessins Cloudflare ou vraies archives Commons). Le bot n'écrit que des données dans video.json.

video.json (« format_visuel »: « anime », « moteur »: « cartoon ») :
  "decors": {...} et "objets": {...} comme pour anime.py,
  "tenues": {"voleur": {"jacket": "#f4f1ea", "pants": "#5d5f66", "boots": "#5a3b2a", "hat": "cap", "cap": "#6d6f75"}},
  plans : {"a": "…", "scene": {"decor": "galerie", "camera": {"zoom": [1, 1.08], "centre": [0.5, 0.5]},
            "objets": [{"id": "joconde_cadre", "x": 0.5, "y": 0.36, "l": 0.4, "disparait": 0.6}],
            "persos": [{"id": "voleur", "chemin": [[0.5, 0.4], [1.2, 0.75]], "de": 0.1, "a": 0.9, "taille": [0.12, 0.42],
                        "expr": [[0, "plotting"], [0.6, "smug"]], "parle": false, "accessoire": "parcel"}]}}
  Temps (de, a, expr, apparait, disparait) en fractions de la durée du plan ; positions en fractions d'écran (pieds).
Rendu sans aucune clé dans l'environnement (code tiers figé, voir animation/README.md).
"""
import json, os, shutil, subprocess
from pathlib import Path
from . import config

ANIM = Path(__file__).resolve().parent.parent / "animation"


def _perso(q, d, tenues):
    o = {k: q[k] for k in ("id", "chemin", "taille", "vue", "mode", "parle", "accessoire", "bras") if k in q}
    o["tenue"] = tenues.get(q["id"]) or {"jacket": "#7b8794", "pants": "#3b3f52", "boots": "#3a2a22"}
    if len(o.get("chemin", [])) == 0: o["chemin"] = [[0.5, 0.85]]
    for k in ("de", "a", "apparait", "disparait"):
        if k in q: o[k] = round(float(q[k]) * d, 2)
    o["expr"] = [[round(float(t) * d, 2), e] for t, e in q.get("expr", [])]
    return o


def scene(v, plans, duree, mots):
    tenues, sortie, dernier = v.get("tenues") or {}, [], None
    for p in plans:
        sc = p.get("scene") or dernier
        if not sc: continue
        dernier = sc
        d = p["_fin"] - p["_debut"]
        sortie.append({"debut": round(p["_debut"], 3), "fin": round(p["_fin"], 3), "fond": f"{sc['decor']}.jpg",
                       "camera": sc.get("camera", {"zoom": [1.0, 1.06]}), "cadrage": sc.get("cadrage", "cover"),
                       "objets": [dict({"image": f"{o['id']}.png", "x": o.get("x", 0.5), "y": o.get("y", 0.4), "l": o.get("l", 0.3)},
                                       **{k: round(float(o[k]) * d, 2) for k in ("apparait", "disparait") if k in o})
                                  for o in sc.get("objets", [])],
                       "persos": [_perso(q, d, tenues) for q in sc.get("persos", [])]})
    if sortie: sortie[-1]["fin"] = max(sortie[-1]["fin"], duree)
    return {"duree": round(duree, 3), "plans": sortie,
            "mots": [{"w": m["w"], "s": m["s"], "e": m["e"]} for m in mots if m.get("s") is not None]}


def rendre(v, plans, dossier, duree, mix, mots):
    from .anime import preparer
    dossier = Path(dossier).resolve()
    a = preparer(v, dossier)                                   # décors et objets (dessinés ou Commons)
    bin_ = ANIM / "node_modules/.bin/remotion"
    if not bin_.exists(): raise RuntimeError("moteur cartoon absent (npm ci --ignore-scripts --prefix animation)")
    props = dossier / "scene_cartoon.json"
    props.write_text(json.dumps(scene(v, plans, duree, mots), ensure_ascii=False))
    muet = dossier / "cartoon_muet.mp4"
    cmd = [str(bin_), "render", "src/index.ts", "Squabot", str(muet), f"--props={props}", f"--public-dir={a}",
           "--concurrency=4", "--crf=16"]
    if os.environ.get("SQUABOT_CHROME"): cmd.append(f"--browser-executable={os.environ['SQUABOT_CHROME']}")
    # aucune clé transmise au code tiers : environnement vide sauf le strict nécessaire
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(dossier / ".maison")}
    r = subprocess.run(cmd, cwd=ANIM, env=env, capture_output=True, text=True)
    if r.returncode != 0 or not muet.exists(): raise RuntimeError("rendu cartoon : " + (r.stdout + r.stderr)[-1200:])
    fond = dossier / "fond.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(muet), "-i", str(mix), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(fond)], check=True)
    muet.unlink(missing_ok=True); shutil.rmtree(dossier / ".maison", ignore_errors=True)
    fichiers = {i: str(a / f"{(p.get('scene') or {}).get('decor')}.jpg") for i, p in enumerate(plans)
                if (p.get("scene") or {}).get("decor") and (a / f"{p['scene']['decor']}.jpg").exists()}
    return fond, fichiers
