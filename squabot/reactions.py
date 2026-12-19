"""Réactions du public hors de 𝕏 (11/12, créateur : « pour les réponses du public il n'existe pas que X ») : les
commentaires les plus aimés sous les vidéos YouTube récentes qui parlent du même moment, par l'accès officiel YouTube
(clé YOUTUBE_API_KEY). Ils donnent le TON et ce qui fait réagir, dans la langue du public ; jamais des faits.
Coût : une recherche (100 unités) + une lecture de commentaires par vidéo (1 unité) ; plafonné par jour."""
import datetime, json, os, urllib.parse, urllib.request
from . import config

API, PAR_JOUR = "https://www.googleapis.com/youtube/v3/", 20
ETAT = lambda: config.RACINE / "data" / "analyse" / "reactions_etat.json"


def _get(chemin, **q):
    q["key"] = os.environ["YOUTUBE_API_KEY"]
    with urllib.request.urlopen(API + chemin + "?" + urllib.parse.urlencode(q), timeout=20) as r: return json.loads(r.read())


def _quota():
    """Vrai s'il reste une recherche pour aujourd'hui (et la compte)."""
    f, jour = ETAT(), datetime.date.today().isoformat()
    e = json.loads(f.read_text()) if f.exists() else {}
    if e.get("jour") != jour: e = {"jour": jour, "n": 0}
    if e["n"] >= PAR_JOUR: return False
    e["n"] += 1; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(e)); return True


def youtube(sujet, n=8, jours=4, langue="fr", videos=3):
    """→ [{"texte", "likes"}] : les commentaires les plus aimés sous les vidéos récentes sur ce sujet (vide sans clé ou sans quota)."""
    from . import conso                                # 19/12 : une recherche = 100 unités, jamais au-delà de 50 % du quota
    if not os.environ.get("YOUTUBE_API_KEY") or not sujet.strip() or not conso.lecture_youtube_permise(config.RACINE) or not _quota(): return []
    apres = (datetime.datetime.utcnow() - datetime.timedelta(days=jours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        ids = [i["id"]["videoId"] for i in _get("search", part="id", q=sujet[:90], type="video", order="relevance", maxResults=videos,
                                                publishedAfter=apres, relevanceLanguage=langue).get("items", [])]
    except Exception as e:
        print("  réactions YouTube :", str(e)[:100], flush=True); return []
    out = []
    for vid in ids:
        try: fils = _get("commentThreads", part="snippet", videoId=vid, order="relevance", maxResults=30, textFormat="plainText").get("items", [])
        except Exception: continue                       # commentaires fermés
        for f in fils:
            s = f["snippet"]["topLevelComment"]["snippet"]; t = " ".join((s.get("textDisplay") or "").split())
            if 15 <= len(t) <= 240 and "http" not in t: out.append({"texte": t, "likes": s.get("likeCount") or 0})
    out.sort(key=lambda x: -x["likes"])
    vus, net = set(), []
    for x in out:
        if x["texte"].lower() not in vus: vus.add(x["texte"].lower()); net.append(x)
    return net[:n]


DEMANDE = __import__("re").compile(r"\?|\b(fais|faites|fait une|parle|la suite|partie 2|part 2|encore|qui est|c'?est qui|"
                                   r"pourquoi|comment|j'aimerais|tu peux|vous pouvez|on veut|je veux)\b", __import__("re").I)


def notre_public(cid, n=6, jours=30):
    """12/12 (créateur : « analyser les commentaires pour aider la narration ») : ce que NOTRE public écrit sous nos
    vidéos (relevé par l'analyste), questions et demandes d'abord, puis les plus aimés. Sert à choisir l'angle et à
    répondre dans la vidéo à ce qu'il demande. Jamais un fait, jamais un nom d'auteur."""
    try: coms = json.loads((config.RACINE / "data" / "analyse" / "commentaires.json").read_text()).values()
    except Exception: return []
    limite = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=jours)).strftime("%Y-%m-%d")
    out = []
    for c in coms:
        if not isinstance(c, dict) or c.get("compte") != cid or str(c.get("date") or "")[:10] < limite: continue
        t = " ".join(str(c.get("texte") or "").split())
        if len(t) < 12: continue
        demande = bool(DEMANDE.search(t))
        out.append({"texte": t[:160], "video": str(c.get("titre") or "")[:70], "demande": demande,
                    "_note": (2 if demande else 0) + min(int(c.get("likes") or 0), 20) / 5})
    out.sort(key=lambda c: -c["_note"])
    return [{k: v for k, v in c.items() if k != "_note"} for c in out[:n]]
