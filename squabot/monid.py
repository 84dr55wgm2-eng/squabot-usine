"""Monid : une seule porte vers des lectures publiques gratuites (TikTok d'abord : recherche, profil, vidéos d'un compte,
transcription). 11/12, créateur : « ils proposent bien plus encore ». On n'appelle que leur API officielle, avec notre clé
(secret MONID_API_KEY) ; on n'installe pas leur outil. Le gratuit a une limite (50 appels/heure, 200/jour) : le bot
s'arrête AVANT, il ne paie jamais."""
import datetime as dt, json, os, urllib.error, urllib.request
from . import config

BASE = "https://api.monid.ai/v1"
PAR_JOUR, PAR_HEURE = 180, 45          # sous la limite gratuite, avec de la marge


def _compteur():
    return config.RACINE / "data" / "analyse" / "monid" / "compteur.json"


def reste():
    """(appels restants aujourd'hui, appels restants cette heure), en UTC : le gratuit se remet à zéro à 00:00 UTC."""
    n = dt.datetime.now(dt.timezone.utc); j, h = n.strftime("%Y-%m-%d"), n.strftime("%Y-%m-%dT%H")
    try: c = json.loads(_compteur().read_text())
    except Exception: c = {}
    return PAR_JOUR - (c.get(j) or 0), PAR_HEURE - (c.get(h) or 0)


def _noter():
    n = dt.datetime.now(dt.timezone.utc); j, h = n.strftime("%Y-%m-%d"), n.strftime("%Y-%m-%dT%H")
    try: c = json.loads(_compteur().read_text())
    except Exception: c = {}
    c = {k: v for k, v in c.items() if k in (j, h)}
    c[j] = (c.get(j) or 0) + 1; c[h] = (c.get(h) or 0) + 1
    _compteur().parent.mkdir(parents=True, exist_ok=True); _compteur().write_text(json.dumps(c))


def appeler(action, corps, envoyer=None):
    """Un appel (discover, inspect ou run). Rend (code, réponse) ; (0, raison) sans clé ou limite du jour atteinte."""
    cle = os.environ.get("MONID_API_KEY", "")
    if not cle and not envoyer: return 0, "pas de clé"
    j, h = reste()
    if j <= 0 or h <= 0: return 0, "limite gratuite atteinte"
    _noter()
    if envoyer: return envoyer(action, corps)
    r = urllib.request.Request(f"{BASE}/{action}", data=json.dumps(corps).encode(), method="POST",
                               headers={"Authorization": f"Bearer {cle}", "Content-Type": "application/json", "User-Agent": "squabot"})
    try:
        with urllib.request.urlopen(r, timeout=90) as f: return f.status, json.loads(f.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode() or "{}")
        except Exception: return e.code, {}
    except Exception as e:
        return -1, {"erreur": type(e).__name__}


def forme(x, prof=0):
    """La FORME d'une réponse (clés et types, aucune valeur) : seule chose qu'on imprime, le journal est public."""
    if isinstance(x, dict): return {k: forme(v, prof + 1) for k, v in list(x.items())[:25]} if prof < 4 else "{…}"
    if isinstance(x, list): return [forme(x[0], prof + 1)] + [f"×{len(x)}"] if x else []
    return type(x).__name__


def essai():
    """Premier contact : découvre les accès TikTok et YouTube gratuits, range les réponses dans le dépôt privé."""
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    for nom, action, corps in (("decouvrir_tiktok", "discover", {"query": "tiktok transcript free"}),
                               ("decouvrir_youtube", "discover", {"query": "youtube transcript free"}),
                               ("decouvrir_videos", "discover", {"query": "tiktok user videos free"})):
        code, rep = appeler(action, corps)
        (d / f"{nom}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) if not isinstance(rep, str) else json.dumps({"raison": rep}))
        print(f"  monid {nom} : code {code}, forme {json.dumps(forme(rep), ensure_ascii=False)[:400]}", flush=True)
    print("  monid, reste (jour, heure) :", reste(), flush=True)
