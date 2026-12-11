"""Familles de sujets (11/12, créateur : « on différencie les sujets par vidéo pour voir lequel marche le plus »).

Le thème déclare `familles: {nom: regex}` et `famille_gagnante`. Une vidéo sur deux reste sur la piste gagnante, l'autre
explore la famille la moins essayée parmi les clips disponibles. Le bilan (nombre de vidéos et médiane des vues par
famille) est écrit dans data/analyse/familles.json : c'est lui qui dit quel sujet marche sur l'audience."""
import json, re, statistics
from . import config

F = lambda: config.RACINE / "data" / "analyse" / "familles.json"


def famille(theme, texte):
    for nom, rx in (theme.get("familles") or {}).items():
        try:
            if re.search(rx, texte or "", re.I): return nom
        except re.error: continue
    return "autre"


def _texte_video(v):
    return f"{v.get('titre', '')} {v.get('script', '')}"


def _texte_clip(o):
    vu = o.get("vu") or {}
    return f"{o.get('texte', '')} {vu.get('resume', '') if isinstance(vu, dict) else ''}"


def bilan(cid, theme, vids):
    """{famille: {"n", "mediane_vues"}} sur les vidéos sorties de la chaîne ; écrit le fichier de suivi."""
    try: suivi = json.loads((config.RACINE / "data" / "analyse" / "suivi.json").read_text())
    except Exception: suivi = {}
    g = {}
    for v in vids:
        if v.get("compte") != cid or v.get("statut") == "rejete": continue
        s = suivi.get(v.get("youtube_id") or "") or {}
        e = g.setdefault(famille(theme, _texte_video(v)), {"n": 0, "vues": []})
        e["n"] += 1
        try:
            if int(s.get("vues") or 0) > 0: e["vues"].append(int(s["vues"]))
        except (TypeError, ValueError): pass
    out = {k: {"n": e["n"], "mediane_vues": int(statistics.median(e["vues"])) if e["vues"] else None} for k, e in g.items()}
    try:
        tout = json.loads(F().read_text()) if F().exists() else {}
        if tout.get(cid) != out:
            tout[cid] = out; F().parent.mkdir(parents=True, exist_ok=True)
            F().write_text(json.dumps(tout, ensure_ascii=False, indent=1) + "\n")
    except Exception as e: print("  familles :", e, flush=True)
    return out


def alterner(cid, theme, vids, clips):
    """Remet en tête les clips de la famille à faire maintenant (ordre conservé à l'intérieur de chaque groupe)."""
    if not theme.get("familles") or not clips: return clips
    b = bilan(cid, theme, vids)
    gagnante = theme.get("famille_gagnante")
    miennes = sorted((v for v in vids if v.get("compte") == cid and v.get("statut") != "rejete"),
                     key=lambda v: str(v.get("date_prevue", "")))
    derniere = famille(theme, _texte_video(miennes[-1])) if miennes else None
    dispo = [famille(theme, _texte_clip(o)) for o in clips]
    if gagnante and derniere != gagnante and gagnante in dispo: cible = gagnante
    else:
        autres = [f for f in dict.fromkeys(dispo) if f != gagnante and f != derniere] or [f for f in dict.fromkeys(dispo) if f != gagnante]
        cible = min(autres, key=lambda f: (b.get(f, {}).get("n", 0), f)) if autres else None
    if not cible: return clips
    print(f"  familles : dernière = {derniere}, à faire = {cible} ({dispo.count(cible)} clip(s))", flush=True)
    return [o for o, f in zip(clips, dispo) if f == cible] + [o for o, f in zip(clips, dispo) if f != cible]
