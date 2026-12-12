"""Droits et monétisation (12/12, créateur : « on doit pouvoir monétiser toutes nos chaînes et les futures »).
Une vidéo réclamée par un ayant droit (Content ID) ne rapporte rien à la chaîne ; bloquée dans des pays, elle perd son
public. L'API YouTube le laisse voir sans coût en plus : contentDetails.regionRestriction (pays bloqués ou seuls
autorisés) et status.rejectionReason (« claim », « copyright »…). On relève ces vidéos chaque fois que les statistiques
sont lues (etat.stats_youtube), on remonte au compte source du clip, et un compte qui fait réclamer deux vidéos n'est
plus proposé au rédacteur (x.candidats). Résultat : data/analyse/droits.json (dépôt privé)."""
import json, re
from . import config

SEUIL_A_EVITER = 2           # deux vidéos réclamées ou bloquées venues du même compte → on ne le prend plus


def fichier():
    return config.RACINE / "data" / "analyse" / "droits.json"


def touchee(info):
    """Vrai si les statistiques d'une vidéo montrent une réclamation : refus pour droits, pays bloqués, ou liste blanche."""
    return bool((info or {}).get("rejet") in ("claim", "copyright", "trademark")
                or (info or {}).get("bloque") or (info or {}).get("autorise") is not None)


def compte_source(url):
    """Le compte d'origine d'un clip : « tiktok:433 », « instagram:nba », « x:sciencegirl » ; None sinon."""
    u = str(url or "")
    m = re.search(r"tiktok\.com/@([^/?#]+)", u)
    if m: return "tiktok:" + m.group(1).lower()
    m = re.search(r"(?:x|twitter)\.com/([^/?#]+)/status", u)
    if m: return "x:" + m.group(1).lower()
    m = re.search(r"instagram\.com/([^/?#]+)/(?:reel|p)/", u)
    if m and m.group(1) not in ("reel", "p"): return "instagram:" + m.group(1).lower()
    return None


def relever():
    """Relit data/stats/<chaîne>.json et les fiches vidéo → droits.json {videos, comptes, a_eviter}."""
    stats = {}
    for f in (config.RACINE / "data" / "stats").glob("*.json"):
        try: stats.update(((json.loads(f.read_text()).get("reseaux") or {}).get("youtube") or {}).get("videos") or {})
        except Exception: pass
    fiches = {}
    for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("youtube_id"): fiches[v["youtube_id"]] = v
    index = {}                               # un reel Instagram n'a pas le compte dans son lien : on le lit dans la veille
    for f in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-30:]:
        try:
            for p in json.loads(f.read_text()):
                if p.get("id") and p.get("compte"): index[str(p["id"])] = f"{p.get('reseau') or 'x'}:{str(p['compte']).lower()}"
        except Exception: pass
    videos, comptes = [], {}
    for yid, info in stats.items():
        if not touchee(info): continue
        v = fiches.get(yid) or {}
        sources = sorted({c for c in (compte_source(s) or index.get(str(s).split("?")[0].rstrip("/").split("/")[-1])
                                      for s in v.get("sources") or []) if c})
        videos.append({"youtube_id": yid, "id": v.get("id"), "chaine": v.get("compte"), "titre": v.get("titre"),
                       "rejet": info.get("rejet"), "pays_bloques": len(info.get("bloque") or []),
                       "liste_blanche": info.get("autorise") is not None, "sources": sources})
        for c in sources: comptes[c] = comptes.get(c, 0) + 1
    out = {"videos": videos, "comptes": comptes, "a_eviter": sorted(c for c, n in comptes.items() if n >= SEUIL_A_EVITER)}
    fichier().parent.mkdir(parents=True, exist_ok=True)
    fichier().write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return out


def a_eviter():
    """Les comptes sources à ne plus proposer (lu par x.candidats) ; vide si rien n'a encore été relevé."""
    try: return set(json.loads(fichier().read_text()).get("a_eviter") or [])
    except Exception: return set()
