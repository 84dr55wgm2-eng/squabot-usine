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
import urllib.request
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


# 19/12 (Chef, « quotaExceeded » des lectures YouTube à 05:39 UTC sans aucun compteur) : CHAQUE appel à l'API YouTube Data
# est compté en unités, à un seul endroit (urllib.request.urlopen), donc sans oubli possible dans un module. Coûts officiels :
# lecture 1, écriture 50, recherche 100, envoi de vidéo 1600. Le quota du projet se remet à zéro à minuit, heure du Pacifique.
QUOTA_YOUTUBE = 10000
PACIFIQUE = ZoneInfo("America/Los_Angeles")
_ORIG = urllib.request.urlopen


def unites_youtube(url, methode="GET"):
    u, m = str(url), str(methode or "GET").upper()
    if "/upload/youtube/" in u and "/videos" in u: return 1600
    if "/youtube/v3/search" in u: return 100
    return 1 if m == "GET" else 50


def _urlopen(req, *a, **k):
    try:
        u = req.full_url if hasattr(req, "full_url") else str(req)
        if "googleapis.com/youtube/" in u or "googleapis.com/upload/youtube/" in u:
            m = req.get_method() if hasattr(req, "get_method") else "GET"
            n = unites_youtube(u, m)
            import re
            r = (re.search(r"youtube/v3/([A-Za-z]+)", u) or [None, "?"])[1]
            noter(f"quota-youtube:{m} {r}", n=n); evenement("quota-youtube:unites", n)
    except Exception:
        pass
    return _ORIG(req, *a, **k)


urllib.request.urlopen = _urlopen


def remise_youtube(maintenant=None):
    """Dernière remise à zéro du quota YouTube (minuit, heure du Pacifique)."""
    m = (maintenant or datetime.datetime.now(datetime.timezone.utc)).astimezone(PACIFIQUE)
    return m.replace(hour=0, minute=0, second=0, microsecond=0)


def depense_youtube(racine=None, maintenant=None):
    """Unités YouTube dépensées depuis la remise à zéro : ce passage + les fichiers de conso des autres (2 jours de Paris)."""
    try:
        depuis = remise_youtube(maintenant).timestamp()
        ev = list((_C.get("quota-youtube:unites") or {}).get("ev") or [])
        if racine is not None:
            for f in (racine / "data" / "analyse" / "conso").glob("*/*.json"):
                if f.stat().st_mtime < depuis - 3600: continue
                try: ev += (json.loads(f.read_text()).get("quota-youtube:unites") or {}).get("ev") or []
                except Exception: continue
        return sum(n for t, n in ev if t >= depuis)
    except Exception:
        return 0


def lecture_youtube_permise(racine=None, part=0.5):
    """Lectures NON essentielles (commentaires, recherches) : seulement sous `part` du quota du jour. Les écritures (retrait
    de dates) n'appellent jamais ceci : elles gardent la réserve."""
    return depense_youtube(racine) < QUOTA_YOUTUBE * part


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


# 06/12 (créateur : « des ratios, des cercles avec le pourcentage dedans, comme sur Claude ») : capacité par FAMILLE,
# en pourcentage de la limite du jour. Limite connue (Cloudflare : plafond de 9000 neurons sur 24 h) ou apprise (ce
# qu'un service avait servi les jours où il a dit « plein »).
FAMILLES = [("ecriture", "Écriture", ("ia:",)), ("voix", "Voix", ("voix:",)), ("dessins", "Dessins", ("image:", "neurons:")),
            ("youtube", "YouTube", ("youtube:",)), ("tiktok", "TikTok", ("tiktok:",))]
LIMITES_CONNUES = {"neurons:cloudflare": 9000}
REPRISE = {"ia:gemini": "vers 3 h", "voix:gemini": "vers 3 h", "neurons:cloudflare": "au fil des heures"}   # heure d'Ottawa
NOMS_SIMPLES = {"gemini-4-hydrogen": "Gemini 4 rapide", "gemini-4-carbon": "Gemini 4 fort", "gemini-3.5-flash-lite": "Gemini léger", "gemini-3.6-flash": "Gemini rapide", "gemini-3.8-flash": "Gemini fort",
                "gemini-tts": "Gemini (voix de secours)", "voxcpm": "VoxCPM (essai)", "nvidia": "NVIDIA",
                "envoi": "envois", "gemini": "Gemini"}


def nom_simple(s):
    fam, _, reste = s.partition(":")
    if s == "neurons:cloudflare": return "Cloudflare (crédit du jour)"
    if s == "image:cloudflare": return "Cloudflare (images)"
    if fam == "ia" and not reste.split("/")[-1].startswith("gemini"): return "Autres IA gratuites"
    r = reste.split("/")[-1]
    return NOMS_SIMPLES.get(r) or r.replace("-", " ")


def limite(s, b):
    if s in LIMITES_CONNUES: return LIMITES_CONNUES[s]
    vus = [j[s]["ok"] for j in b.values() if j.get(s, {}).get("plein_a") and j[s].get("ok")]
    return max(vus) if vus else None


def _detail(mesures):
    """Lignes du détail en mots simples ; les IA secondaires sont regroupées en une ligne."""
    out = {}
    for s, t, L in mesures:
        if not (t.get("ok") or t.get("plein_a")): continue
        n = nom_simple(s)
        d = out.setdefault(n, {"nom": n, "ok": 0, "limite": None, "plein": False})
        d["ok"] += t.get("ok", 0); d["plein"] = d["plein"] or bool(t.get("plein_a"))
        if L and n != "Autres IA gratuites": d["limite"] = (d["limite"] or 0) + L
    for d in out.values():
        d["etat"] = "plein" if d["plein"] else "serre" if d["limite"] and d["ok"] >= 0.8 * d["limite"] else "ok"
    return list(out.values())


def familles(b, auj):
    out = []
    for cle, nom, prefixes in FAMILLES:
        ss = sorted(s for s in {s for j in b.values() for s in j} if s.startswith(prefixes))
        if not ss: continue
        utilise = sum(auj.get(s, {}).get("ok", 0) for s in ss if not s.startswith("neurons:"))
        mesures = [(s, auj.get(s, {}), limite(s, b)) for s in ss]
        avec = [(s, t, L) for s, t, L in mesures if L]
        pleins = [s for s, t, L in mesures if t.get("plein_a")]
        tot_l = sum(L for _, _, L in avec)
        pct = None
        if avec:
            pct = round(100 * sum(L if t.get("plein_a") else min(t.get("ok", 0), L) for _, t, L in avec) / tot_l)
        libres = [s for s, t, L in mesures if t.get("ok") and not t.get("plein_a")]
        if pct is not None and pct >= 100:
            rep = next((v for k, v in REPRISE.items() if any(s.startswith(k) for s in pleins)), "demain")
            n = len({nom_simple(s) for s in libres})
            phrase = f"Plein : reprend {rep}" + (f". En attendant, le bot continue avec {n} autre{'s' if n > 1 else ''} service{'s' if n > 1 else ''} gratuit{'s' if n > 1 else ''}, plus lent{'s' if n > 1 else ''}" if n else "")
            if cle == "dessins": phrase = "Plein : se libère au fil des heures. En attendant, les dessins passent par Kaggle (plus lent)"
            etat = "plein"
        elif pleins:
            phrase = f"{', '.join(nom_simple(s) for s in pleins)} plein ; le bot continue avec les autres"
            etat = "serre"
        elif pct is not None and pct >= 80:
            phrase, etat = ("Presque plein : se libère au fil des heures, sinon les dessins passent par Kaggle (plus lent)"
                            if cle == "dessins" else "Presque plein"), "serre"
        else:
            phrase, etat = "Ça va", "ok"
        out.append({"cle": cle, "nom": nom, "pct": min(pct, 100) if pct is not None else None, "utilise": utilise,
                    "etat": etat, "phrase": phrase,
                    "detail": _detail(mesures)})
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
    return {"jours_mesures": len(b), "services": lignes, "familles": familles(b, auj)}
