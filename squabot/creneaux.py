"""Créneaux choisis d'après les vraies vues de chaque chaîne (créateur, 05/12 : « choisir les créneaux d'après les
vraies vues de chaque chaîne »).

Chaque chaîne active à 2 créneaux ou plus garde ses meilleures heures (« exploiter ») et en consacre UNE par jour à
tester une heure encore peu mesurée (« explorer »), jusqu'à ce que chaque heure candidate ait 3 vidéos sur 30 jours.
Ensuite elle prend simplement ses meilleures heures ; quand les mesures vieillissent (> 30 jours), le test reprend.
Mesure : indice du palmarès (vues à 48 h ÷ médiane de la chaîne), donc une heure n'est pas jugée sur un seul sujet.
Résultat : data/analyse/creneaux.json, lu par config.comptes() à la place de rythme.creneaux.
Une chaîne se met hors du test avec rythme.creneaux_auto: false (ex. Frigo Drama, réglée sur les clips H3)."""
import datetime, json, statistics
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
    sortie, md = {}, ["## Créneaux choisis sur les vraies vues (1 heure testée par jour tant que tout n’est pas mesuré)", ""]
    for cid, c in config._lire("comptes").items():
        r = c.get("rythme") or {}
        actuels = r.get("creneaux") or []
        if not c.get("actif") or len(actuels) < 2 or r.get("creneaux_auto") is False: continue
        mesure = mesurer(par.get(cid) or [])
        fixe = proche(r["creneau_fixe"]) if r.get("creneau_fixe") else None
        cr, essai = choisir(mesure, nombre(r), maintenant.date(), actuels, fixe)
        sortie[cid] = {"creneaux": cr, "essai": essai, "mesure": {h: [len(v), round(statistics.median(v), 2) if v else None]
                                                                  for h, v in mesure.items()}}
        md.append(f"- **{cid}** : {', '.join(ottawa(h) for h in cr)} Ottawa"
                  + (f" (dont {ottawa(essai)} en test)" if essai else " (toutes les heures mesurées)") + " — "
                  + " · ".join(f"{ottawa(h)} : {v[0]} vid." + (f" ×{v[1]}" if v[1] is not None else "")
                               for h, v in sortie[cid]["mesure"].items()))
    f = config.RACINE / "data" / "analyse" / "creneaux.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"date": maintenant.strftime("%Y-%m-%d %H:%M"), "comptes": sortie}, ensure_ascii=False, indent=1) + "\n")
    return md + [""]


def appliquer(comptes):
    """Remplace rythme.creneaux par le choix du jour (creneaux.json) pour les chaînes concernées, puis garantit à toute
    chaîne active au moins MINIMUM_JOUR créneaux (12/12, créateur : « 3 par jour minimum »), même sans creneaux.json."""
    try: d = json.loads((config.RACINE / "data" / "analyse" / "creneaux.json").read_text()).get("comptes") or {}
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
        n = nombre({**r, "creneaux": []})
        if len(r.get("creneaux") or []) < n:
            c["rythme"] = {**r, "creneaux": completer(r.get("creneaux") or [], n)}
    return comptes
