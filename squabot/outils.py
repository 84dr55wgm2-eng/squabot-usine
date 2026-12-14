"""Boîte à outils d'illustration (règle 8 du créateur : d'abord ce qui existe déjà, gratuit et libre).

- logos de marques : simple-icons (CC0 ; les logos restent des marques, montrés seulement pour parler de la marque)
- drapeaux : flag-icons (MIT) ;  émojis : Twemoji (@twemoji/svg, MIT, graphismes CC-BY 4.0 : crédit dans la description)
- chiffres Steam en direct : API publique Steam, sans clé (joueurs connectés)
- archives libres : Library of Congress (loc.gov, JSON sans clé), photos « no known restrictions » seulement
  (Gallica écarté : réutilisation commerciale payante pour une partie du fonds)
Les trois premiers sont installés dans habillage/node_modules (npm, versions figées) : aucun accès réseau au rendu.
"""
import json, re, unicodedata, urllib.parse, urllib.request
from pathlib import Path

NM = Path(__file__).resolve().parent.parent / "habillage" / "node_modules"
UA = {"User-Agent": "squabot/1.0 (+https://github.com/84dr55wgm2-eng/squabot-usine)"}


def _n(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFD", str(s).lower()))


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# ---------- logos ----------
_LOGOS = []


def logo(nom):
    """{"svg": chemin, "hex": "#rrggbb", "titre": …} pour une marque (« Ubisoft », « PlayStation »), sinon None."""
    if not _LOGOS:
        try: _LOGOS.extend(json.loads((NM / "simple-icons/data/simple-icons.json").read_text()))
        except Exception: return None
    q = _n(nom)
    for x in _LOGOS:
        noms = [x.get("slug", ""), x["title"]] + list((x.get("aliases") or {}).get("aka") or [])
        if q in {_n(a) for a in noms}:
            slug = x.get("slug") or _n(x["title"])
            f = NM / "simple-icons/icons" / f"{slug}.svg"
            if f.exists(): return {"svg": f, "hex": "#" + x["hex"], "titre": x["title"]}
    return None


# ---------- équipes (couleurs + logo, TheSportsDB gratuit, cache local) ----------
def _cache_equipes():
    import os
    d = Path(os.environ.get("SQUABOT_DONNEES") or ".") / "data" / "cache" / "equipes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _hex(c):
    c = str(c or "").strip().lower()
    return c if re.fullmatch(r"#[0-9a-f]{6}", c) else None


def equipe(nom):
    """{"c1", "c2", "logo" (data URI ou "")} d'une équipe (« PSG », « OM »…), sinon None. Jamais d'exception."""
    import base64
    try:
        from . import calendrier
        cle = calendrier.club(nom)
        for k, al in calendrier.ALIAS.items():
            if calendrier._plat(nom) in [calendrier._plat(a) for a in al]: cle = k
        f = _cache_equipes() / (re.sub(r"[^a-z0-9]+", "-", cle).strip("-") + ".json")
        if f.exists():
            e = json.loads(f.read_text()); return e or None
        e = None
        for q in dict.fromkeys([cle, str(nom)]):
            d = json.loads(_get("https://www.thesportsdb.com/api/v1/json/123/searchteams.php?t=" + urllib.parse.quote(q)))
            t = (d.get("teams") or [None])[0]
            if t and _hex(t.get("strColour1")):
                logo = ""
                if t.get("strBadge"):
                    try:
                        b = _get(t["strBadge"] + "/small")
                        if b[:8] == b"\x89PNG\r\n\x1a\n": logo = "data:image/png;base64," + base64.b64encode(b).decode()
                    except Exception: pass
                e = {"c1": _hex(t["strColour1"]), "c2": _hex(t.get("strColour2")) or _hex(t["strColour1"]), "logo": logo}
                break
        f.write_text(json.dumps(e or {}))
        return e
    except Exception:
        return None


# ---------- drapeaux ----------
PAYS_FR = {"france": "fr", "espagne": "es", "allemagne": "de", "italie": "it", "angleterre": "gb-eng", "royaumeuni": "gb",
           "ecosse": "gb-sct", "paysdegalles": "gb-wls", "irlande": "ie", "portugal": "pt", "belgique": "be", "suisse": "ch",
           "paysbas": "nl", "etatsunis": "us", "usa": "us", "canada": "ca", "quebec": "ca", "mexique": "mx", "bresil": "br",
           "argentine": "ar", "chine": "cn", "japon": "jp", "coreedusud": "kr", "inde": "in", "russie": "ru", "ukraine": "ua",
           "maroc": "ma", "algerie": "dz", "tunisie": "tn", "senegal": "sn", "cotedivoire": "ci", "cameroun": "cm",
           "afriquedusud": "za", "egypte": "eg", "nigeria": "ng", "australie": "au", "nouvellezelande": "nz", "hongrie": "hu",
           "pologne": "pl", "suede": "se", "norvege": "no", "danemark": "dk", "grece": "gr", "turquie": "tr", "israel": "il",
           "arabiesaoudite": "sa", "qatar": "qa", "emiratsarabesunis": "ae", "iran": "ir", "croatie": "hr", "serbie": "rs"}


def drapeau(pays):
    """Chemin du SVG du drapeau (code ISO « fr » ou nom français « France »), sinon None."""
    p = str(pays).strip().lower()
    code = p if re.fullmatch(r"[a-z]{2}(-[a-z]{3})?", p) else PAYS_FR.get(_n(p))
    if not code:
        try:
            for c in json.loads((NM / "flag-icons/country.json").read_text()):
                if _n(c["name"]) == _n(p): code = c["code"]; break
        except Exception: pass
    f = NM / "flag-icons/flags/4x3" / f"{code}.svg" if code else None
    return f if f and f.exists() else None


# ---------- émojis ----------
def emoji(car):
    """Chemin du SVG Twemoji d'un émoji (« 🔥 »), sinon None."""
    s = str(car).strip()
    for code in ("-".join(f"{ord(c):x}" for c in s), "-".join(f"{ord(c):x}" for c in s if ord(c) != 0xFE0F)):
        f = NM / "@twemoji/svg" / f"{code}.svg"
        if f.exists(): return f
    return None


def badge(spec):
    """Badge d'un plan : {"logo": …} | {"drapeau": …} | {"emoji": …} → {"svg": chemin, "fond": couleur, "nom": …} ou None."""
    if not isinstance(spec, dict): return None
    if spec.get("logo"):
        l = logo(spec["logo"])
        return l and {"svg": l["svg"], "fond": l["hex"], "nom": l["titre"], "mono": True}
    if spec.get("drapeau"):
        f = drapeau(spec["drapeau"]); return f and {"svg": f, "fond": None, "nom": str(spec["drapeau"]), "mono": False}
    if spec.get("emoji"):
        f = emoji(spec["emoji"]); return f and {"svg": f, "fond": None, "nom": "emoji", "mono": False}
    return None


# ---------- Steam ----------
def steam(nom):
    """Chiffres en direct d'un jeu Steam : {"appid", "nom", "joueurs", "image", "url"} ou None (jamais d'exception)."""
    try:
        r = json.loads(_get("https://store.steampowered.com/api/storesearch/?" +
                            urllib.parse.urlencode({"term": nom, "cc": "fr", "l": "french"})))
        items = r.get("items") or []
        if not items: return None
        it = next((x for x in items if _n(x["name"]) == _n(nom)), items[0])
        j = json.loads(_get(f"https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={it['id']}"))
        return {"appid": it["id"], "nom": it["name"], "joueurs": (j.get("response") or {}).get("player_count"),
                "image": f"https://cdn.akamai.steamstatic.com/steam/apps/{it['id']}/header.jpg",
                "url": f"https://store.steampowered.com/app/{it['id']}/"}
    except Exception as e:
        print(f"  Steam « {nom} » : {e}"[:160], flush=True); return None


# ---------- archives libres ----------
def archives(requete, n=6):
    """Photos d'archives libres (histoires anciennes) : [{"url", "titre", "source", "page"}] depuis loc.gov."""
    out = []
    try:
        r = json.loads(_get("https://www.loc.gov/photos/?" + urllib.parse.urlencode({"q": requete, "fo": "json", "c": n * 2})))
        for x in r.get("results") or []:
            it = x.get("item") or {}
            im = [re.sub(r"#.*$", "", u) for u in (x.get("image_url") or []) if u.startswith("https://tile.loc.gov/") and ".jpg" in u]
            if not im: continue
            libre = "no known restrictions" in str(it.get("rights_advisory", "")).lower()
            annees = [int(a) for a in re.findall(r"\b(1[5-9]\d\d)\b", f"{it.get('created_published_date', '')} {x.get('date', '')}")]
            ancien = bool(annees) and max(annees) <= 1925          # publié avant 1926 : domaine public
            if libre or ancien:
                grand = next((u for u in im if u.endswith("v.jpg")), im[-1])
                out.append({"url": grand, "titre": x.get("title", ""), "source": "Library of Congress",
                            "page": x.get("url", ""), "annee": max(annees) if annees else None})
    except Exception as e: print(f"  loc.gov : {e}"[:160], flush=True)
    vus, uniques = set(), []
    for x in out:
        if x["url"] not in vus: vus.add(x["url"]); uniques.append(x)
    return uniques[:n]
