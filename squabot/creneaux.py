"""Créneaux de départ France/Paris, corrigés prudemment par vues de même âge.
Les horaires d'audience publics sont des proxys, pas des optimaux Shorts prouvés.
Les choix éditoriaux et les heures fixes configurées restent prioritaires.
"""
import datetime, json, statistics
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo
from . import config

PARIS, OTTAWA = ZoneInfo("Europe/Paris"), ZoneInfo("America/Toronto")
# Heure de Paris (celle du bot) = Ottawa 01 h, 03 h, 04 h, 06 h 30, 09 h, 11 h 30 ; la limite « pas après 13 h Ottawa » du 05/12 est levée pour le TEST du soir (14/12).
# 12/12 : 09:00 ajoutée (créateur, 11/12 : « la première vers 9 h en France » sur LE BALLON ; elle était écrasée par 10:00).
# 14/12 (créateur : « des créneaux qui maximisent nos vues ») : 19:00 et 20:30 ajoutées (13 h et 14 h 30 Ottawa). Le soir
# est le pic connu des Shorts et n'avait jamais été mesuré chez nous ; le test d'une heure par jour le mesure, puis décide.
CANDIDATS = ["07:00", "09:00", "10:00", "12:30", "15:00", "17:30", "19:00", "20:30"]
MINI, JOURS = 3, 30
# 12/12 (créateur : « 3 par jour minimum » ; « les chaînes sport sont souples avec un minimum de 3, je veux plus de 3,
# surtout en période de compétition ») : jamais moins de MINIMUM_JOUR créneaux sur une chaîne active.
MINIMUM_JOUR = 3


def nombre(rythme):
    """Nombre de créneaux du jour : au moins MINIMUM_JOUR, plus si la fiche en demande plus (rythme.videos_par_jour)."""
    r = rythme or {}
    try: voulu = int(r.get("videos_par_jour") or 0)
    except (TypeError, ValueError): voulu = 0
    return min(len(CANDIDATS), max(MINIMUM_JOUR, voulu, len(r.get("creneaux") or [])))


def completer(creneaux, n):
    """Complète une liste d'heures jusqu'à n créneaux distincts avec les heures candidates les plus proches de midi."""
    out = list(dict.fromkeys(creneaux or []))
    for c in sorted(CANDIDATS, key=lambda c: abs(_m(c) - _m("12:30"))):
        if len(out) >= n: break
        if all(abs(_m(c) - _m(h)) >= 60 for h in out): out.append(c)
    for c in CANDIDATS:
        if len(out) >= n: break
        if c not in out: out.append(c)
    return sorted(out)


def _m(h):
    a, b = map(int, h.split(":")); return a * 60 + b


def proche(h):
    """« HH:MM » (Paris) → l'heure candidate à 90 min au plus, sinon None."""
    c = min(CANDIDATS, key=lambda c: abs(_m(c) - _m(h)))
    return c if abs(_m(c) - _m(h)) <= 90 else None


def ottawa(h, jour=None):
    jour = jour or datetime.date.today()
    t = datetime.datetime.combine(jour, datetime.time(*map(int, h.split(":"))), PARIS).astimezone(OTTAWA)
    return t.strftime("%H h %M").replace(" h 00", " h")


@lru_cache(maxsize=1)
def _prior():
    return json.loads(Path(__file__).with_name("audience_fr_creneaux.json").read_text())


def a_priori(jour):
    grille = _prior()
    cle = ("lun", "mar", "mer", "jeu", "ven", "sam", "dim")[jour.weekday()]
    return {h: p["poids"] * grille["jours"][cle].get(h, 1) for h, p in grille["heures"].items()}


def comparer(lignes, jour, *, n_min=4):
    """Descriptif, même chaîne, 48–50 h, même thème/fraîcheur et semaine ou week-end.
    Chaque strate doit recouvrir plusieurs heures, sans quoi le sujet n'est pas séparable.
    Lissage fort : les petites séries ne remplacent pas le signal externe.
    """
    strates = {}
    for x in lignes:
        h = x.get("heure_paris")
        j = x.get("jour_paris")
        age = x.get("age_h")
        obs = (x.get("vues_age") or {}).get("48") or {}
        vues, mesure_age = obs.get("vues"), obs.get("age_h")
        theme, fraicheur = x.get("theme"), x.get("fraicheur_avant")
        if (not h or type(j) is not int or not 0 <= j <= 6 or (jour.weekday() >= 5) != (j >= 5)
                or type(age) not in (int, float) or not 48 <= age <= JOURS * 24
                or type(vues) is not int or vues < 0
                or type(mesure_age) not in (int, float) or not 48 <= mesure_age <= 50
                or not theme or not fraicheur):
            continue
        try:
            h = proche(h)
        except (ValueError, TypeError):
            continue
        if h:
            strates.setdefault((theme, fraicheur), {}).setdefault(h, []).append(vues)
    mesures = {h: [] for h in CANDIDATS}
    for par in strates.values():
        eligibles = {h: v for h, v in par.items() if len(v) >= 2}
        if len(eligibles) < 2:
            continue
        med = statistics.median(statistics.median(v) for v in eligibles.values())
        if med < 10:  # éviter les ratios instables sur une strate peu distribuée
            continue
        for h, v in eligibles.items():
            mesures[h].extend(min(2, max(0.5, x / med)) for x in v)
    return {h: (len(v), ((len(v) * statistics.median(v) + 12) / (len(v) + 12)) if len(v) >= n_min else 1)
            for h, v in mesures.items()}


def recommander(lignes, n, jour, *, fixe=None):
    mesures, prior = comparer(lignes, jour), a_priori(jour)
    classement = sorted(CANDIDATS, key=lambda h: (-prior[h] * mesures[h][1], h))
    garder = [fixe] if fixe else []
    n = min(len(CANDIDATS), max(1, n))
    # Conserve un soir et un autre moment quand la cadence le permet, au lieu d'entasser les heures.
    soir = next(h for h in classement if h >= "19:00")
    if n >= 3 and not any(h >= "19:00" for h in garder):
        garder.append(soir)
    exploration = n >= 3 and any(k < 4 for k, _ in mesures.values())
    # Les ancrages couvrent des moments différents; le créneau à tester peut s'en écarter.
    for separation in (150, 0):
        for h in classement:
            if len(garder) >= n - exploration:
                break
            if h not in garder and all(abs(_m(h) - _m(g)) >= separation for g in garder):
                garder.append(h)
    essai = None
    if exploration:
        reste = [h for h in CANDIDATS if h not in garder]
        k = jour.toordinal()
        minimum = min(mesures[h][0] for h in reste)
        moins_vus = [h for h in reste if mesures[h][0] == minimum]
        essai = moins_vus[k % len(moins_vus)]
        garder.append(essai)
    return sorted(garder), essai, {h: {"prior": prior[h], "n": mesures[h][0],
                                       "correction": round(mesures[h][1], 4)} for h in CANDIDATS}


def _effectif(c):
    r = c.get("rythme") or {}
    return max(nombre(r), 4 if c.get("sport_seul") or c.get("theme") in {"foot", "multisport"} else 3)


def mesurer(lignes):
    """{heure candidate: [indices]} pour les vidéos mûres (≥ 48 h) des 30 derniers jours."""
    par = {c: [] for c in CANDIDATS}
    for x in lignes:
        if x.get("jeune") or not x.get("heure_paris") or (x.get("age_h") or 0) > JOURS * 24 or x.get("indice") is None: continue
        c = proche(x["heure_paris"])
        if c: par[c].append(x["indice"])
    return par


def choisir(mesure, n, jour, actuels=(), fixe=None):
    """n créneaux : les meilleurs mesurés + (tant que tout n'est pas mesuré) 1 heure à tester, qui tourne chaque jour.
    Toujours n créneaux distincts (jamais moins de vidéos par jour) ; faute de mesure, les heures actuelles complètent."""
    # 12/12 : une heure jugée sur UNE vidéo (×8 par hasard) passait devant une heure mesurée sur 9 vidéos (×6,5) :
    # la médiane est tirée vers 1 (la médiane de la chaîne) tant qu'il y a peu de vidéos (K vidéos fictives à ×1).
    K = 2
    med = {c: (len(v) * statistics.median(v) + K) / (len(v) + K) for c, v in mesure.items() if v}
    rang = sorted(med, key=lambda c: -med[c])
    if fixe:                                                # heure imposée par le créateur : toujours gardée
        rang = [fixe] + [c for c in rang if c != fixe]
    if all(len(mesure[c]) >= MINI for c in CANDIDATS):
        return sorted(rang[:n]), None
    garder = rang[:n - 1]
    for h in list(actuels) + CANDIDATS:                     # pas assez de mesures : les heures actuelles d'abord
        p = proche(h) or h
        if len(garder) >= n - 1: break
        if p in CANDIDATS and p not in garder: garder.append(p)
    reste = [c for c in CANDIDATS if c not in garder]
    k = jour.toordinal()
    essai = min(reste, key=lambda c: (len(mesure[c]) >= MINI, len(mesure[c]), (CANDIDATS.index(c) - k) % len(CANDIDATS)))
    return sorted(garder + [essai]), essai


def calculer(par, maintenant=None):
    """par = palmarès {chaîne: lignes avec indice} → écrit creneaux.json ; renvoie les lignes markdown du palmarès."""
    maintenant = maintenant or datetime.datetime.now(PARIS)
    maintenant = maintenant.astimezone(PARIS) if maintenant.tzinfo else maintenant.replace(tzinfo=PARIS)
    sortie, md = {}, ["## Créneaux France/Paris (prior public, correction descriptive à 48 h)", ""]
    for cid, c in config._lire("comptes").items():
        if not c.get("actif"):
            continue
        r = c.get("rythme") or {}
        jour = maintenant.astimezone(PARIS).date()
        fixe = r.get("creneau_fixe")
        cr, essai, mesure = recommander(par.get(cid) or [], _effectif(c), jour, fixe=fixe)
        manuel = r.get("creneaux_auto") is False or (jour.weekday() >= 5 and bool(r.get("creneaux_weekend")))
        if not manuel:
            sortie[cid] = {"creneaux": cr, "essai": essai, "mesure": mesure}
        md.append(f"- **{cid}** : {', '.join(cr)} Paris"
                  + (f" (dont {essai} en exploration)" if essai else "")
                  + (" ; avis seulement, grille éditoriale conservée" if manuel else ""))
    f = config.RACINE / "data" / "analyse" / "creneaux.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"date": maintenant.strftime("%Y-%m-%d %H:%M"), "comptes": sortie}, ensure_ascii=False, indent=1) + "\n")
    return md + [""]


def appliquer(comptes):
    """Remplace rythme.creneaux par le choix du jour (creneaux.json) pour les chaînes concernées, puis garantit à toute
    chaîne active au moins MINIMUM_JOUR créneaux (12/12, créateur : « 3 par jour minimum »), même sans creneaux.json."""
    try:
        cache = json.loads((config.RACINE / "data" / "analyse" / "creneaux.json").read_text())
        aujourd = datetime.datetime.now(PARIS).date()
        # Le cache d'ancienne version n'est pas repris comme grille sourcée.
        d = (cache.get("comptes") or {}) if cache.get("date", "")[:10] == str(aujourd) else {}
    except Exception: d = {}
    for cid, x in d.items():
        c = comptes.get(cid)
        if not c or (c.get("rythme") or {}).get("creneaux_auto") is False or not x.get("creneaux"): continue
        cr = list(x["creneaux"])
        fixe = proche((c.get("rythme") or {}).get("creneau_fixe") or "") if (c.get("rythme") or {}).get("creneau_fixe") else None
        if fixe and fixe not in cr:                     # heure imposée par le créateur : jamais perdue (creneaux.json ancien)
            cr = sorted([h for h in cr if h != x.get("essai")] + [fixe]) if x.get("essai") in cr else sorted(cr + [fixe])
        c["rythme"] = {**(c.get("rythme") or {}), "creneaux": cr, "creneaux_yaml": (c.get("rythme") or {}).get("creneaux")}
    for cid, c in comptes.items():
        if not isinstance(c, dict) or c.get("actif") is False: continue
        r = c.get("rythme") or {}
        n = _effectif({**c, "rythme": {**r, "creneaux": []}})
        if r.get("creneaux_weekend") and len(set(r["creneaux_weekend"])) < n:
            r = {**r, "creneaux_weekend": completer(r["creneaux_weekend"], n)}
            c["rythme"] = r
        if len(set(r.get("creneaux") or [])) < n:
            c["rythme"] = {**r, "creneaux": completer(r.get("creneaux") or [], n)}
    return comptes
