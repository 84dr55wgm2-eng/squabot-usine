"""Clips Twitch pour la veille (18/12, Chef : « brancher la collecte Twitch pour glitch2fou à chaque passage » ; la réserve
de la chaîne était vide). Source : l'API publique du site Twitch (la même que tendances.twitch_fr), sans compte à nous.
Chaînes lues : clé « twitch » des blocs de sources/reseaux.yaml (dépôt privé). Un clip d'une chaîne vient de SON live :
le post porte `streamer` = cette chaîne ; le tri par auteur (auteurs.verdict) l'admet, et au montage le clip doit être
celui du streamer dont parle la vidéo (leçon twitch-chaine-du-streamer-concerne). Les posts vont dans l'index de la veille
(data/x/<jour>.json) : candidats, visionnage (x.regarder, yt-dlp) et rédacteur ne changent pas. Le journal d'atelier est
public : des compteurs, jamais de pseudo ni d'adresse."""
import datetime, json, re, time

from . import config

GQL = "https://gql.twitch.tv/gql"
CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"     # identifiant public du site Twitch (aucun compte, aucune clé)
PAR_CHAINE = 10
DUREE_MAX = 180                                   # comme x.DUREE_MAX_CLIP : au-delà, une compilation
PAUSE = 1.5


def _envoyer(q):
    import urllib.request
    req = urllib.request.Request(GQL, data=json.dumps(q).encode(),
                                 headers={"Client-Id": CLIENT_ID, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read())


def chaines():
    """sources/reseaux.yaml → [(chaîne Twitch, chaîne Squabot ou None, thème)]."""
    import yaml
    f = config.RACINE / "sources" / "reseaux.yaml"
    if not f.exists(): return []
    nos, out, vus = set(config.comptes()), [], set()
    for bloc, c in (yaml.safe_load(f.read_text()) or {}).items():
        if not isinstance(c, dict): continue
        for t in c.get("twitch") or []:
            t = str(t).lstrip("@").strip().lower()
            if re.fullmatch(r"[a-z0-9_]{3,25}", t) and t not in vus:
                vus.add(t); out.append((t, bloc if bloc in nos else None, c.get("theme") or "divers"))
    return out


def clips_de(login, envoyer=None, n=PAR_CHAINE):
    """Les clips des dernières 24 h d'une chaîne, les plus vus d'abord → posts au format de la veille."""
    q = {"query": '{ user(login: %s) { clips(first: %d, criteria: {period: LAST_DAY, sort: VIEWS_DESC}) { edges { node { '
                  'slug title viewCount createdAt durationSeconds broadcaster { login } game { name } } } } } }'
                  % (json.dumps(login), n)}
    d = (envoyer or _envoyer)(q)
    edges = ((((d or {}).get("data") or {}).get("user") or {}).get("clips") or {}).get("edges") or []
    out = []
    for e in edges:
        c = (e or {}).get("node") or {}
        slug, b = str(c.get("slug") or ""), str(((c.get("broadcaster") or {}).get("login")) or "").lower()
        duree = c.get("durationSeconds")
        if not slug or b != login or not isinstance(duree, (int, float)) or not 0 < duree <= DUREE_MAX: continue
        url = f"https://www.twitch.tv/{b}/clip/{slug}"
        jeu = ((c.get("game") or {}).get("name")) or ""
        out.append({"id": slug, "reseau": "twitch", "compte": b, "streamer": b, "url": url,
                    "date": str(c.get("createdAt") or "")[:19], "texte": " — ".join(x for x in (str(c.get("title") or ""), jeu) if x),
                    "langue": "", "likes": 0, "reposts": 0, "reponses": 0, "vues": int(c.get("viewCount") or 0),
                    "medias": [{"type": "video", "url": url, "duree": duree}]})
    return out


def suivre(envoyer=None):
    """Lit les clips du jour des chaînes Twitch listées et les range dans l'index de la veille. → posts rangés."""
    from . import auteurs, x
    liste = chaines()
    if not liste: print("veille Twitch : aucune chaîne dans sources/reseaux.yaml", flush=True); return []
    rangs, lues, ko = [], 0, 0
    for login, chaine, theme in liste:
        if lues and not envoyer: time.sleep(PAUSE)
        try: posts = clips_de(login, envoyer)
        except Exception as e:
            ko += 1; print(f"  veille Twitch : une chaîne non lue ({type(e).__name__})", flush=True); continue
        lues += 1
        for p in auteurs.filtrer(posts, quoi="clips Twitch"):
            p["theme"] = p["theme_compte"] = theme
            if chaine: p["chaine"] = chaine
            p["buzz"] = x.noter(p)
            rangs.append(p)
    if rangs:
        sortie = config.RACINE / "data" / "x" / f"{datetime.date.today()}.json"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        tout = {p["id"]: p for p in (json.loads(sortie.read_text()) if sortie.exists() else [])}
        nouveaux = sum(p["id"] not in tout for p in rangs)
        tout.update({p["id"]: p for p in rangs})
        sortie.write_text(json.dumps(sorted(tout.values(), key=lambda p: -p.get("buzz", 0)), ensure_ascii=False, indent=1))
    else: nouveaux = 0
    print(f"veille Twitch : {lues} chaîne(s) lue(s), {ko} en échec, {len(rangs)} clip(s) du jour, {nouveaux} nouveau(x)", flush=True)
    return rangs
