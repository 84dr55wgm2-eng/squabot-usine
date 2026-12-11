"""Faits de match (11/12, créateur : « ces commentaires, le bot peut les chercher sur des sites qui traitent l'actualité
sportive ») : pour un clip de foot, le bot retrouve le match dans les tableaux de scores publics (ESPN, sans clé) et en
tire les FAITS — score, buteurs, passeurs, cartons, minute, commentaire du direct. Les réponses 𝕏 ne sont que des indices ;
ceci est une source. Rien trouvé → liste vide, le rédacteur écrit sans (jamais un fait deviné)."""
import datetime, json, re, unicodedata, urllib.request

BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
LIGUES = ("fra.1", "esp.1", "eng.1", "ita.1", "ger.1", "uefa.champions", "uefa.europa", "fifa.world", "fra.coupe_de_france",
          "esp.copa_del_rey", "eng.fa", "ksa.1", "usa.1", "por.1", "fifa.friendly")
UA = {"User-Agent": "Mozilla/5.0"}
_CACHE = {}


def _get(url):
    if url not in _CACHE:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r: _CACHE[url] = json.loads(r.read())
    return _CACHE[url]


def _n(t): return re.sub(r"[^a-z0-9 ]+", " ", unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower())


def _noms(equipe):
    """Les façons d'appeler une équipe dans un post (« Real Madrid », « Madrid », « RMA »)."""
    t = equipe.get("team") or {}
    noms = {_n(t.get(k) or "").strip() for k in ("displayName", "shortDisplayName", "name", "location")}
    return {x for x in noms if len(x) >= 4}


def trouver(texte, jours=2, ligues=LIGUES, quand=None):
    """Le match dont parle ce texte (les deux équipes y sont nommées, ou une seule si un seul match la concerne) → (ligue, évènement)."""
    t = " " + _n(texte) + " "
    quand = quand or datetime.datetime.utcnow()
    un_seul = []
    for j in range(jours + 1):
        d = (quand - datetime.timedelta(days=j)).strftime("%Y%m%d")
        for lg in ligues:
            try: ev = _get(f"{BASE}/{lg}/scoreboard?dates={d}").get("events") or []
            except Exception: continue
            for e in ev:
                eq = ((e.get("competitions") or [{}])[0].get("competitors")) or []
                cites = [any(f" {x} " in t for x in _noms(c)) for c in eq]
                if len(cites) == 2 and all(cites): return lg, e
                if any(cites): un_seul.append((lg, e))
    return un_seul[0] if len(un_seul) == 1 else None


def faits(texte, **k):
    """→ lignes de faits sourcés sur le match du clip (vide si aucun match sûr)."""
    try: m = trouver(texte, **k)
    except Exception: m = None
    if not m: return []
    lg, e = m
    c = (e.get("competitions") or [{}])[0]
    eq = c.get("competitors") or []
    nom = {str((x.get("team") or {}).get("id")): (x.get("team") or {}).get("displayName") for x in eq}
    dom = next((x for x in eq if x.get("homeAway") == "home"), eq[0]); ext = next((x for x in eq if x is not dom), eq[-1])
    etat = ((e.get("status") or {}).get("type") or {})
    if etat.get("state") == "pre":                 # pas encore joué : jamais de « 0 - 0 » pris pour un score
        return [f"{nom.get(str(dom['team']['id']))} - {nom.get(str(ext['team']['id']))} : match pas encore joué ({(e.get('date') or '')[:10]})"]
    out = [f"{nom.get(str(dom['team']['id']))} {dom.get('score')} - {ext.get('score')} {nom.get(str(ext['team']['id']))} "
           f"({etat.get('description') or '?'}, {(e.get('date') or '')[:10]})"]
    for d in c.get("details") or []:
        qui = ", ".join(a.get("displayName") or "" for a in d.get("athletesInvolved") or [])
        quoi = (d.get("type") or {}).get("text") or ""
        if qui: out.append(f"{(d.get('clock') or {}).get('displayValue', '')} {quoi} : {qui} ({nom.get(str((d.get('team') or {}).get('id')), '')})")
    try:
        s = _get(f"{BASE}/{lg}/summary?event={e['id']}")
        cles = {str(x.get("text")) for x in s.get("keyEvents") or [] if x.get("text")}
        for x in (s.get("keyEvents") or [])[:14]:
            if x.get("text"): out.append(f"{(x.get('clock') or {}).get('displayValue', '')} {x['text'][:220]}")
        for x in (s.get("commentary") or [])[-40:]:
            tx = x.get("text") or ""
            if tx not in cles and re.search(r"goal|assist|penalty|red card|saved|post|bar|VAR|own goal", tx, re.I):
                out.append(f"{(x.get('time') or {}).get('displayValue', '')} {tx[:220]}")
    except Exception: pass
    vus, net = set(), []
    for l in out:
        if l not in vus: vus.add(l); net.append(l.strip())
    return net[:24]


def recents(jours=2, ligues=LIGUES, quand=None):
    """Les matchs des derniers jours → ["Équipe A - Équipe B (ligue, date)"] (pour vérifier la source)."""
    quand = quand or datetime.datetime.utcnow(); out = []
    for j in range(jours + 1):
        d = (quand - datetime.timedelta(days=j)).strftime("%Y%m%d")
        for lg in ligues:
            try: ev = _get(f"{BASE}/{lg}/scoreboard?dates={d}").get("events") or []
            except Exception as e: out.append(f"{lg} {d} : illisible ({str(e)[:60]})"); continue
            out += [f"{e.get('name')} ({lg}, {d})" for e in ev]
    return out
