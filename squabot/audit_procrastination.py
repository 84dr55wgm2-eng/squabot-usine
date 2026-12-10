"""10/12 (créateur : « il n'a pas de quoi s'auto-surveiller pour ne pas procrastiner ? »).
Le bot range des choses (effets appris, effets de Gemini, effets voulus, effets validés sans IA) ; l'audit compare chaque
STOCK à son USAGE réel dans les vidéos, écrit le constat dans data/analyse/audit_procrastination.json et le rédacteur
le lit : tout stock jamais utilisé devient une consigne dans le script suivant, sans que personne ait à le remarquer."""
import json
from . import config

ANALYSE = lambda: config.RACINE / "data" / "analyse"


def _lignes(nom):
    f = ANALYSE() / nom
    return [l for l in (f.read_text().splitlines() if f.exists() else []) if l.strip()]


def auditer(vids, ecrire=True):
    """→ {"effets_jamais_utilises": [...], "constats": [phrases]}"""
    from .atelier_effets import EFFETS, etat
    appris = sorted(p.stem for p in EFFETS.glob("*.json")) if EFFETS.exists() else []
    utilises = {((p.get("motion") or {}).get("modele")) for v in vids for p in (v.get("plans") or []) if isinstance((p or {}).get("motion"), dict)}
    jamais = [n for n in appris if n not in utilises]
    _, e = etat()
    vus = set(e.get("gemini_vus", []))
    gem = [json.loads(l).get("nom") for l in _lignes("gemini_effets.jsonl") if l.startswith("{")]
    voulus = [l for l in _lignes("effets_voulus.txt") if not l.startswith("#") and l.strip("- ").strip() not in e.get("inventes_essayes", [])]
    meca = [p.stem for p in EFFETS.glob("*.json") if '"verifie": "mecanique"' in p.read_text()] if EFFETS.exists() else []
    c = []
    if jamais: c.append(f"{len(jamais)}/{len(appris)} effets appris n'ont jamais servi dans une vidéo")
    if [n for n in gem if n not in vus]: c.append(f"{len([n for n in gem if n not in vus])} effets écrits par Gemini jamais adoptés")
    if voulus: c.append(f"{len(voulus)} effets de la liste de courses jamais inventés")
    if meca: c.append(f"{len(meca)} effets validés sans IA, jamais revus par une IA de vision")
    res = {"effets_jamais_utilises": jamais, "constats": c}
    if ecrire:
        try: (ANALYSE() / "audit_procrastination.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        except Exception: pass
    return res


def consigne(vids):
    """Phrase ajoutée au prompt du rédacteur : les effets appris jamais utilisés, à placer dans CE script."""
    r = auditer(vids)
    for c in r["constats"]: print("  audit :", c, flush=True)
    if not r["effets_jamais_utilises"]: return ""
    return ("\nEFFETS APPRIS JAMAIS UTILISÉS (le bot se surveille : un outil appris et jamais servi est du temps perdu) : "
            + ", ".join(r["effets_jamais_utilises"][:8]) + ". Place-en AU MOINS UN dans ce script si la matière s'y prête.")
