"""Décision d'actualité sans modèle : événement prouvé + séries disponibles à l'heure de décision."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
PARIS = ZoneInfo("Europe/Paris")
AGE_MAX = dt.timedelta(hours=36)
DELAI_SIGNAL = dt.timedelta(minutes=45)
ETATS_OCCUPES = {"prete", "a_valider", "a_fabriquer", "envoyee"}


def instant(val):
    try:
        p = dt.datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return p.astimezone(UTC) if p.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def date_prevue(v):
    s = str(v.get("date_prevue") or "")
    try:
        return dt.datetime.strptime(s[:16], "%Y-%m-%d %H:%M").replace(tzinfo=PARIS).astimezone(UTC)
    except ValueError:
        return None


def normaliser(texte):
    s = unicodedata.normalize("NFKD", str(texte).casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))


def lien_web(val):
    try:
        u = urlsplit(str(val))
        return u.scheme == "https" and bool(u.hostname) and not u.username
    except ValueError:
        return False


def nombre(x):
    return type(x) in (float, int) and math.isfinite(x)


def charge(f):
    try:
        data = json.loads(Path(f).read_text())
        return data if isinstance(data, dict) and data.get("version") == 1 else {}
    except (OSError, ValueError):
        return {}


def catalogue(racine):
    return charge(Path(racine) / "data" / "actu" / "registre.json")


def cle(e):
    k = e.get("evenement_id")
    return k if isinstance(k, str) and re.fullmatch(r"[a-z0-9][a-z0-9._:-]{2,119}", k) else None


def verifie(e, asof):
    """Une republication ou la date de l'article n'est pas une date d'événement."""
    d, lu = instant(e.get("date_evenement")), instant(e.get("verifie_le"))
    return bool(cle(e) and d and lu and d <= lu <= asof and lien_web(e.get("source_evenement")))


def trouver(data, cid, texte="", video_id="", asof=None):
    """Correspondance exacte d'un alias déclaré. Deux événements possibles = abstention."""
    if asof is None: return {}
    t = normaliser(texte)
    cand = {}
    for e in data.get("evenements") or []:
        if not isinstance(e, dict) or cid not in (e.get("niches") or {}) or not verifie(e, asof): continue
        # 13/12 (M1-21b) : un match est aussi reconnu quand ses DEUX équipes sont nommées dans le sujet
        eq = e.get("equipes") or []
        deux = bool(t) and len(eq) == 2 and all(any(f" {n} " in f" {t} " for n in noms) for noms in eq)
        if (video_id and video_id in (e.get("videos") or [])) or (t and t in map(normaliser, e.get("alias") or [])) or deux:
            cand[cle(e)] = e if cle(e) not in cand else None
    return (next(iter(cand.values())) or {}) if len(cand) == 1 else {}


def tranche(v, sortie, asof):
    d = instant(v.get("date_evenement"))
    if not d or not verifie(v, asof) or not sortie: return "date_non_verifiee"
    age = sortie - d
    if age < dt.timedelta(): return "evenement_futur"
    return "perime" if age >= AGE_MAX else "frais"


def phase(serie, asof, sortie):
    """3 fenêtres closes, contiguës, même source/région/requête; déclaration de comparabilité requise."""
    if not isinstance(serie, dict) or serie.get("source") not in {"google-trends-web", "google-trends-youtube"}:
        return "inconnu"
    if serie.get("comparabilite") != "meme-serie" or not lien_web(serie.get("url")): return "inconnu"
    if serie.get("geo") not in {"FR", "BE", "CA", "CA-QC"} or not serie.get("requete"): return "inconnu"
    pts = {}
    for p in serie.get("points") or []:
        if not isinstance(p, dict): continue
        h, lu, val = instant(p.get("fin")), instant(p.get("lu_le")), p.get("valeur")
        if h and lu and h <= lu <= asof and nombre(val) and 0 <= val <= 100:
            if h in pts and pts[h] != val: return "inconnu"
            pts[h] = val
    ts = sorted(pts)[-3:]
    if len(ts) < 3 or sortie - ts[-1] > DELAI_SIGNAL: return "inconnu"
    pas = ts[1] - ts[0]
    if not dt.timedelta(minutes=5) <= pas <= dt.timedelta(hours=1) or ts[2] - ts[1] != pas:
        return "inconnu"
    a, b, c = [pts[t] for t in ts]
    if c < 10: return "chute" if c < b else "inconnu"
    if c < b - max(2, b * .05): return "chute"
    if c >= max(a, b) + max(3, b * .12) and b >= a: return "monte"
    if c >= b and max(a, b, c) >= 60 and c >= max(a, b) * .95 and (b >= a * 1.12 or a >= 60):
        return "pic"  # plateau haut récent, pas une prédiction de l'avenir
    return "inconnu"


def signal(e, asof, sortie):
    s = e.get("interet")
    return phase(s, asof, sortie), str(s.get("requete") or "")[:100] if isinstance(s, dict) else ""


def jour(h):
    return h.astimezone(PARIS).date()


def deja(v, quand, stock):
    k = cle(v)
    if not k or not quand: return False
    for w in stock:
        if w.get("compte") != v.get("compte") or cle(w) != k or w.get("id") == v.get("id"): continue
        h = instant(w.get("sortie_youtube")) or date_prevue(w)
        if h and jour(h) == jour(quand) and w.get("statut") in ETATS_OCCUPES:
            return True
    return False


def decision(v, sortie, asof, data, stock=()):
    f = tranche(v, sortie, asof)
    if f != "frais": return f
    variantes = [e for e in data.get("evenements") or [] if isinstance(e, dict) and cle(e) == cle(v)]
    if len(variantes) != 1: return "date_non_verifiee"
    ref = variantes[0]
    if v.get("compte") not in (ref.get("niches") or {}):
        return "sujet_hors_niche"
    if any(ref.get(k) != v.get(k) for k in ("date_evenement", "source_evenement", "verifie_le")):
        return "date_non_verifiee"
    if deja(v, sortie, stock): return "doublon"
    for w in stock:
        h = instant(w.get("sortie_youtube")) or date_prevue(w)
        if w.get("compte") == v.get("compte") and h and abs(h - sortie) < dt.timedelta(minutes=10):
            return "creneau_occupe"
    etat, _ = signal(ref, asof, sortie)
    return etat if etat in {"monte", "pic"} else "interet_" + etat


def score(e, cid, asof, sortie):
    if tranche(e, sortie, asof) != "frais": return -1
    niche = (e.get("niches") or {}).get(cid)
    if not nombre(niche) or not 0 < niche <= 1: return -1
    etat, _ = signal(e, asof, asof)
    if etat == "chute": return -1
    age = (sortie - instant(e["date_evenement"])).total_seconds() / 3600
    return (1 - age / 36) * {"monte": 1., "pic": .9, "inconnu": .1}[etat] * niche


def ordonner(sujets, data, cid, asof, sortie):
    def rang(t):
        e = trouver(data, cid, t, asof=asof)
        return -score(e, cid, asof, sortie) if e else 0
    return sorted(sujets, key=rang)


def developper(v, e):
    for k in ("evenement_id", "date_evenement", "source_evenement", "verifie_le", "requete_recherche"):
        v.pop(k, None)  # ne jamais accepter l'heure proposée par le rédacteur IA
    if e:
        v.update({k: e[k] for k in ("evenement_id", "date_evenement", "source_evenement", "verifie_le")})
    return v


def seo(data, cid, texte, asof):
    e = trouver(data, cid, texte, asof=asof)
    etat, req = signal(e, asof, asof)
    return req if etat in {"monte", "pic"} else ""


def mode():
    return os.getenv("SQUABOT_ACTU_SORTIE", "").lower()


def finaliser(racine, videos_dir, v, maintenant):
    """Deuxième vérification sans réseau. On relit le dossier, pas un verdict mémorisé."""
    data = catalogue(racine)
    if not cle(v):
        developper(v, trouver(data, v.get("compte"), v.get("titre"), v.get("id"), asof=maintenant))
    stock = []
    for f in Path(videos_dir).glob("*/video.json"):
        try: w = json.loads(f.read_text())
        except (OSError, ValueError): continue
        if w.get("statut") != "envoyee" or w.get("id") == v.get("id"): continue
        if not cle(w): developper(w, trouver(data, w.get("compte"), w.get("titre"), w.get("id"), asof=maintenant))
        stock.append(w)
    return data, stock


def empreinte_source(brut):
    return hashlib.sha256(brut).hexdigest()


class AttenteActu(Exception):
    """Retenue éditoriale réversible : ni rejet qualité, ni échec de quota."""


def trier_sorties(pretes, data, maintenant, ajuster, est_longue):
    """Permute seulement les créneaux proches, déjà libres et documentés, sur une même chaîne."""
    slots = [date_prevue(v) for _, v in pretes]
    lots = {}
    for i, (_, v) in enumerate(pretes):
        q = slots[i]
        if not q or est_longue(v) or v.get("express") or v.get("serie") or v.get("tel_quel"):
            continue
        if not maintenant - dt.timedelta(minutes=35) <= q <= maintenant + dt.timedelta(minutes=20):
            continue
        developper(v, trouver(data, v.get("compte"), v.get("titre"), v.get("id"), asof=maintenant))
        if tranche(v, ajuster(v, q), maintenant) == "frais":
            lots.setdefault((v.get("compte"), jour(q)), []).append(i)
    for indices in lots.values():
        heures = sorted(slots[i] for i in indices)
        ordre = sorted(indices, key=lambda i: instant(pretes[i][1]["date_evenement"]), reverse=True)
        if len(set(heures)) != len(heures): continue
        propositions = [(i, q) for i, q in zip(ordre, heures)]
        if all(ajuster(pretes[i][1], q).astimezone(PARIS).date() == jour(q)
               and decision(pretes[i][1], ajuster(pretes[i][1], q), maintenant, data) in {"monte", "pic"}
               for i, q in propositions):
            for i, q in propositions: slots[i] = q
    return slots


# 19/12 (Vigie, PR n° 1 #7868706091 ; Chef) : une actu n'est tenue pour vérifiée que si une source DATÉE confirme le fait
# lui-même : qui (une personne ou équipe du sujet), quoi (le fait du titre), quand (publiée peu avant l'écriture). Cas
# Zidane : propos de Blanc rapportés le 27/07, racontés comme une nouvelle le 18/12 (145 jours plus tard).
PREUVE_AGE_MAX = dt.timedelta(days=2)
_DATE_URL = re.compile(r"(?<!\d)(20\d\d)[/_-]?(0[1-9]|1[0-2])[/_-]?(0[1-9]|[12]\d|3[01])(?!\d)")
_VIDE = set("avant apres alors comme cette celui celle leurs notre votre selon depuis entre encore toujours contre "
            "pendant pourquoi quand quoi faire avoir etre sans sous pour dans avec plus moins tout tous toute".split())


def date_source(src):
    """Date de publication d'une source : celle fournie par le collecteur, sinon celle écrite dans son adresse."""
    s = src if isinstance(src, dict) else {"lien": src}
    brut = str(s.get("date") or "").strip()
    if brut:
        for lire in (lambda b: instant(b), lambda b: dt.datetime.strptime(b, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
                     lambda b: __import__("email.utils").utils.parsedate_to_datetime(b)):
            try:
                d = lire(brut)
                if d and d.utcoffset() is not None: return d.astimezone(UTC).date()
            except (TypeError, ValueError, IndexError, OverflowError):
                pass
    try: chemin = urlsplit(str(s.get("lien") or "")).path
    except ValueError: return None
    m = _DATE_URL.search(chemin)
    if not m: return None
    try: return dt.date(*map(int, m.groups()))
    except ValueError: return None


def _mots(texte):
    return {m for m in normaliser(texte).split() if len(m) >= 4 and m not in _VIDE}


def _noms(v, e=None):
    noms = []
    for p in v.get("personnes") or []:
        n = p.get("nom") if isinstance(p, dict) else p
        if n: noms.append(normaliser(n).split())
    for eq in (e or {}).get("equipes") or []:
        noms += [normaliser(n).split() for n in eq]
    return [n for n in noms if n]


def preuve_fait(v, e=None, sources=None):
    """→ (preuve, motif) : la première source datée qui confirme qui, quoi et quand ; sinon (None, raison).
    `sources` : articles lus (lien, titre, date) ; à défaut, la fiche (`sources_datees`, puis les adresses de `sources`)."""
    ecrite = instant(v.get("ecrite_le")) or date_prevue(v)
    if not ecrite: return None, "fait non prouvé : date d'écriture inconnue"
    if sources is None:
        sources = list(v.get("sources_datees") or []) + [{"lien": u} for u in v.get("sources") or [] if isinstance(u, str)]
    noms, quoi = _noms(v, e), _mots(v.get("titre")) - {m for n in _noms(v, e) for m in n}
    d_evt = instant((e or {}).get("date_evenement"))
    raisons = []
    for s in sources:
        if not isinstance(s, dict) or not lien_web(s.get("lien")): continue
        jour_src = date_source(s)
        if not jour_src: continue
        age = ecrite.astimezone(UTC).date() - jour_src
        if not dt.timedelta() <= age <= PREUVE_AGE_MAX:
            raisons.append(f"source du {jour_src:%d/%m/%Y} pour une vidéo écrite le {ecrite.astimezone(PARIS):%d/%m/%Y}"); continue
        if d_evt and not -1 <= (jour_src - d_evt.date()).days <= 2:
            raisons.append(f"source du {jour_src:%d/%m/%Y}, événement du {d_evt:%d/%m/%Y}"); continue
        texte = f" {normaliser(str(s.get('titre') or '') + ' ' + urlsplit(s['lien']).path.replace('-', ' ').replace('_', ' '))} "
        if noms and not any(f" {n[-1]} " in texte for n in noms):
            raisons.append("source datée qui ne nomme personne du sujet"); continue
        if quoi and len(quoi & set(texte.split())) < min(2, len(quoi)):
            raisons.append("source datée qui ne reprend pas le fait du titre"); continue
        return {"lien": s["lien"], "date": jour_src.isoformat(), "titre": str(s.get("titre") or "")[:200]}, ""
    return None, "fait non prouvé : " + (raisons[0] if raisons else "aucune source datée")


def est_actu(v):
    """Une vidéo qui raconte un fait d'actualité comme vrai (mode actu du rédacteur) ou rattachée à un événement."""
    return v.get("verite") == "verifiee" or bool(cle(v))


DATES_RELIRE = dt.timedelta(hours=6)
CACHE_DATES = None          # bancs d'essai : autre fichier de cache des dates


_HOTES_CLIPS = ("tiktok.com", "instagram.com", "x.com", "twitter.com", "youtube.com", "youtu.be", "twitch.tv",
                "reddit.com", "redd.it", "facebook.com", "threads.net", "bsky.app", "kick.com", "streamable.com")


def _article(lien):
    """Une adresse d'article (preuve écrite), pas celle d'un clip de réseau social."""
    try: h = (urlsplit(str(lien)).hostname or "").lower()
    except ValueError: return False
    return bool(h) and not any(h == x or h.endswith("." + x) for x in _HOTES_CLIPS)


def mode_fait():
    """« observer » : le défaut est noté sans jeter (rejeu montré avant application) ; « strict » (défaut) : il jette."""
    from . import config
    try:
        import yaml
        c = yaml.safe_load((config.RACINE / "cerveau.yaml").read_text()) or {}
        return str((c.get("publication") or {}).get("fait_prouve") or "strict").lower()
    except Exception:
        return "strict"


def est_actualite(v):
    """La règle des 48 h ne vaut que pour l'actualité (Chef, 19/12) : thème marqué « actualite », événement rattaché ou
    moment fort. Une histoire vraie ancienne reste permise ailleurs."""
    from . import config
    th = (config.themes().get(v.get("theme")) or {}) if v.get("theme") else {}
    return bool(th.get("actualite") or cle(v) or v.get("express"))


def date_page(html):
    """Date de publication déclarée par la page (métadonnées lues par trafilatura/htmldate, Apache-2.0)."""
    try:
        import trafilatura
        d = getattr(trafilatura.extract_metadata(html), "date", None)
        return dt.date.fromisoformat(str(d)[:10]) if d else None
    except Exception:
        return None


def _lire_page(lien):
    import urllib.request
    req = urllib.request.Request(lien, headers={"User-Agent": "Mozilla/5.0 (compatible)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(800_000).decode("utf-8", "replace")


def dater(sources, racine=None, lire=None, maintenant=None):
    """Complète la date des sources qui n'en ont ni du collecteur ni dans l'adresse, en lisant la page (cache
    data/analyse/dates_sources.json). → (sources datées, illisibles) : une page injoignable n'est jamais une preuve
    d'ancienneté, on la relit plus tard."""
    from . import config
    lire = lire or _lire_page
    maintenant = maintenant or dt.datetime.now(UTC)
    f = Path(racine or config.RACINE) / "data" / "analyse" / "dates_sources.json" if racine or not CACHE_DATES else CACHE_DATES
    try: cache = json.loads(f.read_text())
    except (OSError, ValueError): cache = {}
    sorties, illisibles, change = [], [], False
    for s in sources:
        s = dict(s)
        if not date_source(s) and lien_web(s.get("lien")):
            c = cache.get(s["lien"]) or {}
            if c.get("date"): s["date"] = c["date"]
            elif not c or maintenant - (instant(c.get("lu")) or maintenant) > DATES_RELIRE:
                try:
                    d = date_page(lire(s["lien"]))
                    cache[s["lien"]] = {"date": d.isoformat() if d else None, "lu": maintenant.isoformat(timespec="minutes")}
                    change = True
                    if d: s["date"] = d.isoformat()
                except Exception:
                    illisibles.append(s["lien"])
        sorties.append(s)
    if change:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(cache, ensure_ascii=False, indent=1) + "\n")
    return sorties, illisibles


def verifier_fait(v, racine=None, lire=None):
    """Motif « fait non prouvé : … » si une actualité n'a aucune source datée qui confirme qui, quoi et quand ; "" sinon
    (ou si une page n'a pas pu être lue : on rejuge au passage suivant, jamais un rejet sur une panne)."""
    if not est_actualite(v): return ""
    from . import config
    e = next((x for x in catalogue(racine or config.RACINE).get("evenements") or []
              if isinstance(x, dict) and cle(v) and cle(x) == cle(v)), None)
    vus, brutes = set(), []
    for s in list(v.get("sources_datees") or []) + [{"lien": u} for u in v.get("sources") or [] if isinstance(u, str)]:
        if isinstance(s, dict) and s.get("lien") not in vus and _article(s.get("lien")):
            vus.add(s.get("lien")); brutes.append(s)
    sources, illisibles = dater(brutes, racine, lire)
    preuve, motif = preuve_fait(v, e, sources)
    if preuve: return ""
    return "" if illisibles else motif
