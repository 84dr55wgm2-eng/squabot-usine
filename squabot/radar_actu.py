"""Sondes sobres et publiques : découverte et calendrier, jamais certification de demande."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from .actu_sortie import empreinte_source, instant, normaliser

GEO = ("FR", "BE", "CA")
NS = "https://trends.google.com/trending/rss"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
SPORTS = {"ldc": "soccer/uefa.champions", "mondial": "soccer/fifa.world",
          "nba": "basketball/nba", "ufc": "mma/ufc"}
TAILLE = 2_000_000


def _lit(url):
    req = Request(url, headers={"User-Agent": "SquabotRadar/1.0 (GitHub: 84dr55wgm2-eng/squabot-usine)"})
    with urlopen(req, timeout=7) as r:
        b = r.read(TAILLE + 1)
    if len(b) > TAILLE: raise ValueError("réponse trop volumineuse")
    return b


def _rss(brut):
    if b"<!DOCTYPE" in brut.upper(): raise ValueError("XML inattendu")
    root = ET.fromstring(brut)
    if root.tag != "rss": raise ValueError("flux RSS absent")
    for x in root.findall("./channel/item")[:100]:
        try:
            h = parsedate_to_datetime(x.findtext("pubDate") or "")
            if h.utcoffset() is None: continue
        except (TypeError, ValueError, OverflowError): continue
        t = (x.findtext("title") or "").strip()
        if not t: continue
        yield x, t, h.astimezone(timezone.utc)


def tendances(brut):
    return [{"requete": t, "timestamp_flux": h.isoformat(), "palier_brut": x.findtext(f"{{{NS}}}approx_traffic")}
            for x, t, h in _rss(brut)]


def actualites(brut, asof, rayon_h=36):
    """Couverture, pas demande. Un titre syndiqué ne compte qu'une fois."""
    vus, out = set(), []
    for x, t, h in _rss(brut):
        if not timedelta() <= asof - h <= timedelta(hours=rayon_h): continue
        titre, _, media = t.rpartition(" - ")
        k = normaliser(titre or t)
        if k in vus: continue
        vus.add(k)
        out.append({"titre": titre or t, "media": media, "publie_le": h.isoformat()})
    return out


def calendrier(brut, ligue, vu_le):
    """Un horaire de départ ou une durée théorique ne prouve jamais une fin réelle."""
    if ligue not in SPORTS: return []
    res = []
    for e in (json.loads(brut).get("events") or [])[:100]:
        debut, eid = instant(e.get("date")), str(e.get("id") or "")
        if not debut or not eid.isdigit(): continue
        etat = (e.get("status") or {}).get("type") or {}
        fini = etat.get("state") == "post" and etat.get("completed") is True
        res.append({"id": f"espn:{ligue}:{eid}", "titre": e.get("name"), "debut": debut.isoformat(),
                    "vu_le": vu_le.isoformat(), "etat": etat.get("state"), "final_observe": fini and debut <= vu_le,
                    "source": ESPN + SPORTS[ligue] + "/summary?" + urlencode({"event": eid})})
    return res


def creneau_post_match(match, maintenant, delai=12):
    """Priorise le passage express après une FIN observée. Ne déduit pas l'heure de l'action."""
    h, fin = instant(match.get("vu_le")), instant(match.get("fin_confirmee"))
    if not h or not fin or not match.get("final_observe"):
        return None
    if not fin <= h <= maintenant or not timedelta() <= maintenant - fin <= timedelta(minutes=90):
        return None
    return maintenant + timedelta(minutes=delai)


def sonder(requetes=(), sport=False, lire=_lit, maintenant=None):
    """3 flux, 4 requêtes presse maximum, 4 calendriers optionnels; quatre lectures simultanées maximum."""
    h = maintenant or datetime.now(timezone.utc)
    travaux = [(f"trends:{g}", "https://trends.google.com/trending/rss?" + urlencode({"geo": g}), tendances) for g in GEO]
    for q in list(dict.fromkeys(requetes))[:4]:
        url = "https://news.google.com/rss/search?" + urlencode({"hl": "fr", "gl": "FR", "ceid": "FR:fr", "q": q[:100] + " when:2d"})
        travaux.append((f"presse:{q[:100]}", url, lambda b: actualites(b, h)))
    if sport:
        jours = h.strftime("%Y%m%d")
        for ligue, chemin in SPORTS.items():
            travaux.append((f"cal:{ligue}", ESPN + chemin + "/scoreboard?" + urlencode({"dates": jours}),
                            lambda b, ligue=ligue: calendrier(b, ligue, h)))

    def faire(t):
        nom, url, parse = t
        try:
            b = lire(url)
            return nom, {"url": url, "sha256": empreinte_source(b), "items": parse(b)}
        except (OSError, ValueError, ET.ParseError, AttributeError, TypeError) as e:
            return nom, {"url": url, "erreur": str(e)[:160]}

    with ThreadPoolExecutor(max_workers=4) as pool:
        return {"version": 1, "capture_le": h.isoformat(), "sources": dict(pool.map(faire, travaux))}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dossier", type=Path, required=True, help="dossier privé hors moteur")
    p.add_argument("--requete", action="append", default=[])
    p.add_argument("--calendrier", action="store_true")
    a = p.parse_args()
    capture = sonder(a.requete, a.calendrier)
    a.dossier.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromisoformat(capture["capture_le"]).strftime("%Y%m%dT%H%M%S.%fZ")
    with (a.dossier / f"{stamp}.json").open("x") as f:
        json.dump(capture, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
