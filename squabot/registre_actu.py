"""M1-21b (13/12) : remplit data/actu/registre.json avec les DATES RÉELLES des événements sportifs, lues à la source
directe (tableaux de scores publics ESPN, sans clé). Seul un match TERMINÉ et observé comme tel entre au registre :
sa date est l'heure du coup d'envoi, jamais la date d'un article. Le rédacteur et la publication s'en servent pour
savoir si un sujet est encore frais (actu_sortie, < 36 h)."""
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlencode

from . import match
from .actu_sortie import instant, normaliser

ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
# ligue -> (chemin ESPN, texte type du sport) ; les chaînes concernées se lisent dans leur THÈME (mots_requis,
# sujet_interdit), jamais écrites ici : une chaîne qui change de niche suit seule.
LIGUES = {**{lg: ("soccer/" + lg, "match de football, but en Ligue 1") for lg in match.LIGUES},
          "nba": ("basketball/nba", "match NBA, dunk"), "ufc": ("mma/ufc", "combat UFC, KO"),
          "nfl": ("football/nfl", "match NFL, touchdown")}


def niches(texte):
    """Les chaînes dont le thème accepte ce sport → {compte: 1.0}."""
    import re
    from . import config
    th, out = config.themes(), {}
    for cid, c in config.comptes().items():
        t = th.get(c.get("theme")) or {}
        if t.get("redaction") != "actu" or not t.get("mots_requis"): continue
        if re.search(t["mots_requis"], texte) and not (t.get("sujet_interdit") and re.search(t["sujet_interdit"], texte)):
            out[cid] = 1.0
    return out
GARDE = dt.timedelta(hours=72)


def evenements(brut, ligue, vu_le):
    """Matchs terminés d'un tableau de scores ESPN → entrées du registre (version 1, format actu_sortie)."""
    chemin, sport = LIGUES[ligue]
    qui = niches(sport)
    out = []
    for e in (brut.get("events") or [])[:200]:
        debut, eid = instant(e.get("date")), str(e.get("id") or "")
        etat = (e.get("status") or {}).get("type") or {}
        if not debut or not eid.isdigit() or etat.get("state") != "post" or etat.get("completed") is not True: continue
        if debut > vu_le: continue
        equipes = []
        for c in ((e.get("competitions") or [{}])[0].get("competitors") or [])[:2]:
            t = c.get("team") or c.get("athlete") or {}
            noms = sorted({normaliser(t.get(k) or "") for k in ("displayName", "shortDisplayName", "location", "name")}
                          - {""}, key=len)
            noms = [n for n in noms if len(n) >= 4]
            if noms: equipes.append(noms)
        if len(equipes) != 2 or not qui: continue
        out.append({"evenement_id": f"espn:{ligue}:{eid}", "titre": str(e.get("name") or "")[:120],
                    "date_evenement": debut.isoformat(), "verifie_le": vu_le.isoformat(),
                    "source_evenement": ESPN + chemin + "/summary?" + urlencode({"event": eid}),
                    "niches": qui, "alias": [normaliser(e.get("name") or "")], "equipes": equipes, "videos": []})
    return out


def alimenter(racine, maintenant=None, lire=None, jours=2):
    """Lit les tableaux de scores des `jours` derniers jours, fusionne avec le registre existant (garde 72 h),
    écrit data/actu/registre.json. Une ligue illisible est sautée. → nombre d'événements au registre."""
    maintenant = maintenant or dt.datetime.now(dt.timezone.utc)
    lire = lire or (lambda url: match._get(url))
    f = Path(racine) / "data" / "actu" / "registre.json"
    try: ancien = json.loads(f.read_text())
    except (OSError, ValueError): ancien = {}
    garde = {e["evenement_id"]: e for e in (ancien.get("evenements") or []) if isinstance(e, dict) and e.get("evenement_id")
             and (instant(e.get("date_evenement")) or maintenant) > maintenant - GARDE}
    lus = 0
    for j in range(jours + 1):
        d = (maintenant - dt.timedelta(days=j)).strftime("%Y%m%d")
        for lg, (chemin, _) in LIGUES.items():
            try: brut = lire(f"{ESPN}{chemin}/scoreboard?dates={d}")
            except Exception: continue
            lus += 1
            for e in evenements(brut, lg, maintenant):
                if e["evenement_id"] in garde:          # première vérification conservée (verifie_le ne recule jamais)
                    e["verifie_le"] = garde[e["evenement_id"]]["verifie_le"]; e["videos"] = garde[e["evenement_id"]].get("videos", [])
                garde[e["evenement_id"]] = e
    if not lus: return len(garde)                       # réseau coupé : on ne touche pas au registre
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": 1, "maj": maintenant.isoformat(), "evenements": sorted(garde.values(),
                 key=lambda e: e["date_evenement"])}, ensure_ascii=False, indent=1))
    return len(garde)
