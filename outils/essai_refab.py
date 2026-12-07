"""Refabrique des vidéos (souvent rejetées) SANS les publier, pour vérifier un correctif de la fabrique sur une vraie vidéo.

07/12 (créateur : « tu les faisais pas profondément ») : chaque correctif de fabrique est vérifié sur la planche et le
contrôle mécanique d'une vraie refabrication avant d'être dit « réglé ». Pas d'appel Gemini payant (réalisateur coupé),
seule la voix est refaite. Résultats : annotations de l'atelier + planches en artefact.
Usage : python outils/essai_refab.py <id> [<id>…]
"""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from squabot import config, controle, fabrique, realisateur

realisateur.realiser = lambda v: None          # essai : aucun appel payant au réalisateur
sortie = Path("sortie"); sortie.mkdir(exist_ok=True)
for vid in sys.argv[1:]:
    src = next((config.RACINE / "data" / "videos").glob(vid + "*"), None)
    if not src: print(f"::warning title={vid}::introuvable"); continue
    d = config.RACINE / "data" / "videos" / ("essai-" + src.name)
    shutil.rmtree(d, ignore_errors=True); d.mkdir()
    v = json.loads((src / "video.json").read_text())
    for k in ("controle", "rejet", "rejet_auto", "video_url", "youtube_id", "retouches_monteur", "realisation"): v.pop(k, None)
    v.update({"id": d.name, "statut": "a_fabriquer"})
    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
    for g in ("voix.ogg", "mots.json"):          # 07/12 : la voix déjà faite est reprise (aucun nouvel appel)
        if (src / g).exists(): shutil.copy(src / g, d / g)
    try:
        fabrique.fabriquer(d)
        mp4 = d / "video.mp4"
        c = controle.controler(json.loads((d / "video.json").read_text()), str(mp4), ia=False)
        graves = [p for p in c["problemes"] if p["gravite"] == "grave"]
        print(f"::notice title={vid} note {c['note']}::" + (" | ".join(f"{p['quoi']} ({p.get('ou')})" for p in c["problemes"]) or "aucun défaut"))
        if graves: print(f"::warning title={vid} graves::" + " | ".join(p["quoi"] for p in graves))
        if mp4.exists():                       # 07/12 : l'essai part dans l'appli (le créateur le regarde là)
            from squabot import public
            public.essai(mp4, v.get("titre") or vid, v.get("compte", ""), f"note {c['note']}" + (f" · {len(graves)} défaut(s) grave(s)" if graves else ""))
        for f in ("planche.jpg", "video.mp4"):
            if (d / f).exists(): shutil.copy(d / f, sortie / f"{vid[:40]}_{f}")
    except Exception as e:
        print(f"::error title={vid}::{type(e).__name__}: {e}")
