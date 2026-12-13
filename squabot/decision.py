"""Décision prise dans l'appli (bouton Valider / Rejeter), reçue via le réveil Cloudflare puis decision.yml.

    python -m squabot decision <id vidéo> <valider|rejeter>"""
import json, os, re, datetime
from . import config


def decider(vid, action):
    if not re.fullmatch(r"[a-z0-9-]{5,100}", vid) or not re.fullmatch(r"valider|rejeter|aime|aime-pas|note-([1-9]|10)", action):
        raise SystemExit("décision invalide")
    f = config.RACINE / "data" / "videos" / vid / "video.json"
    if not f.exists(): raise SystemExit(f"vidéo inconnue : {vid}")
    raw = f.read_text(); ind = 1 if raw.startswith('{\n "') else 2
    v = json.loads(raw)
    if action.startswith("note-") or action in ("aime", "aime-pas"):
        n = {"aime": "👍", "aime-pas": "👎"}.get(action) or f"{int(action[5:])}/10"; avis = " ".join((os.environ.get("AVIS") or "").split())[:500]
        v["avis_pouce" if action in ("aime", "aime-pas") else "note_createur"] = n; v["avis_createur"] = avis
        a = config.RACINE / "data" / "analyse" / "apprentissages.md"
        jour = datetime.date.today().strftime("%d/%m/%Y")
        with a.open("a") as fh:      # le cerveau relit ce fichier avant d'écrire : la note devient une leçon
            fh.write(f"\n- {jour} · avis du créateur **{n}** pour « {v.get('titre', vid)} » ({v.get('compte')}, "
                     f"{v.get('format_visuel') or v.get('forme') or 'photo'})" + (f" : {avis}" if avis else "") + "\n")
    elif action == "valider":
        v["relue"] = True
        if v.get("statut") == "a_verifier": v["statut"] = "prete"
    else:
        yid = v.get("youtube_id")
        if yid and v.get("statut") == "envoyee":          # programmée sur YouTube : on annule (gardée en privé)
            try:
                from .publier import retirer_youtube
                retirer_youtube(v["compte"], yid)
            except Exception as e: print("  annulation YouTube ratée :", e, flush=True)
        from . import verdict                      # 13/12 : décision du créateur, notée par le décideur unique
        verdict.jeter(v, "rejetée depuis l'appli", "appli", createur=True)
    f.write_text(json.dumps(v, ensure_ascii=False, indent=ind) + "\n")
    print(f"{vid} : {action}", flush=True)
