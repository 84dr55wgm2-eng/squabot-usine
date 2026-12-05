"""Consommation des services gratuits (05/12, créateur : « savoir avant de saturer quand on ajoute des chaînes »).

Chaque atelier note ce qu'il a utilisé (IA d'écriture, voix, YouTube, TikTok) et les REFUS reçus (limite par minute,
ou limite du JOUR atteinte). Un fichier par lancement (jamais de conflit git entre ateliers parallèles) :
data/analyse/conso/<jour de Paris>/<lancement>.json. `etat` en fait la carte « Capacité » de la page iPhone.
Ne lève jamais d'erreur : compter ne doit rien bloquer."""
import atexit
import datetime
import json
import os
import time
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
_C = {}


def noter(service, refus=False, jour=False, n=1):
    """service : « ia:gemini/gemini-3.8-flash », « voix:gemini », « youtube:envoi »… ; jour=True : limite du jour atteinte."""
    try:
        s = _C.setdefault(service, {"ok": 0, "refus": 0})
        s["refus" if refus else "ok"] += n
        if jour and "plein_a" not in s: s["plein_a"] = datetime.datetime.now(PARIS).strftime("%H:%M")
    except Exception:
        pass


def evenement(service, n):
    """Note une dépense horodatée (ex. neurons Cloudflare) : sert aux plafonds sur 24 h glissantes."""
    try:
        s = _C.setdefault(service, {"ok": 0, "refus": 0})
        s.setdefault("ev", []).append([round(time.time()), n]); s["ok"] += n
    except Exception:
        pass


def _ecrire():
    try:
        if not _C or not os.environ.get("GITHUB_ACTIONS"): return      # seuls les vrais ateliers comptent (pas les essais locaux)
        from . import config
        d = config.RACINE / "data" / "analyse" / "conso" / datetime.datetime.now(PARIS).strftime("%Y-%m-%d")
        if not (config.RACINE / "data").exists(): return
        d.mkdir(parents=True, exist_ok=True)
        nom = f"{os.environ.get('GITHUB_RUN_ID', 'local')}-{os.environ.get('GITHUB_JOB', 'x')}-{os.getpid()}-{int(time.time())}.json"
        (d / nom).write_text(json.dumps(_C, ensure_ascii=False))
    except Exception:
        pass


atexit.register(_ecrire)


def bilan(racine, jours=7, maintenant=None):
    """{jour: {service: {ok, refus, plein_a}}} sur les `jours` derniers jours (heure de Paris)."""
    maintenant = maintenant or datetime.datetime.now(PARIS)
    out = {}
    for k in range(jours):
        j = (maintenant - datetime.timedelta(days=k)).strftime("%Y-%m-%d")
        tot = {}
        for f in (racine / "data" / "analyse" / "conso" / j).glob("*.json"):
            try: d = json.loads(f.read_text())
            except Exception: continue
            for s, v in d.items():
                t = tot.setdefault(s, {"ok": 0, "refus": 0})
                t["ok"] += v.get("ok", 0); t["refus"] += v.get("refus", 0)
                if v.get("plein_a") and (not t.get("plein_a") or v["plein_a"] < t["plein_a"]): t["plein_a"] = v["plein_a"]
        if tot: out[j] = tot
    return out


def carte(racine):
    """Résumé pour l'appli : par famille de service, aujourd'hui et moyenne 7 j, et les services pleins."""
    b = bilan(racine)
    auj = b.get(datetime.datetime.now(PARIS).strftime("%Y-%m-%d"), {})
    services = sorted({s for j in b.values() for s in j})
    lignes = []
    for s in services:
        t = auj.get(s, {"ok": 0, "refus": 0})
        pleins = sum(1 for j in b.values() if j.get(s, {}).get("plein_a"))
        lignes.append({"service": s, "ok": t["ok"], "refus": t["refus"], "plein_a": t.get("plein_a"),
                       "moyenne_7j": round(sum(j.get(s, {}).get("ok", 0) for j in b.values()) / max(1, len(b)), 1),
                       "jours_pleins_7j": pleins})
    return {"jours_mesures": len(b), "services": lignes}
