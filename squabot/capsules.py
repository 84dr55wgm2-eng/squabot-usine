"""Capsules de rédaction (14/12, M1-26) : les deux messages envoyés au rédacteur et le contexte connu AVANT rédaction,
gardés en texte seul dans le dépôt privé (data/analyse/capsules), pour que le banc GEPA puisse rejouer et mesurer une
consigne sans réinjecter le script publié, les verdicts ni la matière découverte après coup."""
import datetime, json, re, time

from . import config

GARDER_JOURS = 21


def _texte(contenu):
    if isinstance(contenu, str): return contenu
    if isinstance(contenu, list):
        return "\n".join(p.get("text", "") if p.get("type") == "text" else "[image]" for p in contenu if isinstance(p, dict))
    return str(contenu or "")


def garder(cid, creneau, messages, contexte=None):
    d = config.RACINE / "data" / "analyse" / "capsules"
    d.mkdir(parents=True, exist_ok=True)
    limite = time.time() - GARDER_JOURS * 86400
    for f in d.glob("*.json"):
        if f.stat().st_mtime < limite: f.unlink(missing_ok=True)
    nom = f"{cid}-{re.sub(r'[^0-9]+', '-', str(creneau)).strip('-')}.json"
    capsule = {"messages": [{"role": m.get("role"), "content": _texte(m.get("content"))} for m in messages],
               "contexte": {"compte": cid, "date_prevue": str(creneau), **(contexte or {})},
               "pris_le": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")}
    (d / nom).write_text(json.dumps(capsule, ensure_ascii=False, indent=1))
    return d / nom
