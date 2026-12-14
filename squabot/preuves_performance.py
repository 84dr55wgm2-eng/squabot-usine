"""Vues à âge borné et test randomisé par paires. Python standard, aucun appel réseau."""
from collections import defaultdict
from datetime import datetime, timezone
from math import exp, log1p
import random
import secrets
import statistics

HORIZONS = {24: 1, 48: 2, 168: 4}  # retard admissible, jamais un relevé antérieur
PAIRES = 12
ALPHA = 0.04  # marge sous 5 %; plan fixe, pas d'arrêt séquentiel
EFFET_MIN = 1.25


def date(s):
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def vues_age(historique, pub, maintenant):
    if not pub:
        return {}
    points = [(date(t), v) for p in historique or [] if isinstance(p, (list, tuple)) and len(p) == 2 for t, v in [p]]
    points = sorted((t, v) for t, v in points if t and t <= maintenant and type(v) is int and v >= 0)
    ret = {}
    for t, v in points:
        age = (t - pub).total_seconds() / 3600
        for h, retard in HORIZONS.items():
            if h <= age <= h + retard and str(h) not in ret:
                ret[str(h)] = {"vues": v, "age_h": round(age, 4)}
    return ret


def conserver(suivi, maintenant):
    """Gèle les trois fenêtres avant la purge des 96 lignes du journal courant."""
    publication = suivi.get("publiee_le")
    pub = date(publication)
    anciens = suivi.get("mesures_age") or {}
    ancre_valide = suivi.get("mesures_age_publication") == publication
    nouveaux = vues_age(suivi.get("historique"), pub, maintenant)
    ret = {}
    for cle, marge in HORIZONS.items():
        h = str(cle)
        ancien = anciens.get(h) if ancre_valide else None
        neuf = nouveaux.get(h)
        if (isinstance(ancien, dict) and type(ancien.get("age_h")) in (float, int)
                and cle <= ancien["age_h"] <= cle + marge and type(ancien.get("vues")) is int and ancien["vues"] >= 0
                and (not neuf or ancien["age_h"] < neuf["age_h"])):
            ret[h] = ancien
        elif neuf:
            ret[h] = neuf
    return ret


def creer_plan(essai, variantes, candidats, *, graine=None):
    """Contrat prospectif : exactement 24 unités fixées par l'opérateur AVANT le tirage.
    Chaque unité est (id, chaîne, thème, classe de fraîcheur, créneau prévu Paris).
    Utiliser des unités stables et distinctes, deux dates proches et une même strate par paire.
    Sauvegarder le plan horodaté et son hash dans le dépôt privé avant l'écriture.
    """
    variantes = tuple(variantes)
    if (not isinstance(essai, str) or not essai or len(variantes) != 2
            or any(not isinstance(v, str) or not v for v in variantes) or len(set(variantes)) != 2):
        raise ValueError("essai et deux variantes distinctes requis")
    groupes = defaultdict(list)
    ids = set()
    for idv, *strate in candidats:
        if (len(strate) != 4 or not isinstance(idv, str) or not idv
                or any(not isinstance(s, str) or not s for s in strate) or idv in ids):
            raise ValueError("unité unique et quatre champs prépublication requis")
        groupes[tuple(strate)].append(idv)
        ids.add(idv)
    if len(ids) != 2 * PAIRES or any(len(v) % 2 for v in groupes.values()) or len({s[0] for s in groupes}) != 1:
        raise ValueError("cohorte d'une seule chaîne et 12 paires complètes requises")
    graine = secrets.randbits(128) if graine is None else graine
    if type(graine) is not int or not 0 <= graine < 2**128:
        raise ValueError("graine entière non négative limitée à 128 bits")
    rng = random.Random(graine)
    paires = []
    for strate, unites in sorted(groupes.items()):
        for i in range(0, len(unites), 2):
            a, b = unites[i:i+2]
            if rng.getrandbits(1):
                a, b = b, a
            paires.append({"strate": list(strate), "avant": unites[i:i+2], "A": a, "B": b})
    return {"schema": 1, "essai": essai, "variantes": list(variantes), "graine": graine,
            "horizon": 48, "paires": paires}


def permutation(diffs):
    """Test bilatéral exact : échange des bras seulement au sein des paires randomisées."""
    seuil = abs(sum(diffs)) - 1e-10
    somme = [0.0]
    for d in diffs:
        somme = [s + k for s in somme for k in (-d, d)]
    return sum(abs(s) >= seuil for s in somme) / len(somme)


def mesurer(plan, lignes):
    """Pas de repêchage a posteriori : une unité planifiée absente suffit à suspendre.
    Ne réapparie pas sur la durée finale, l'horaire réel, les vues ou les rejets.
    """
    if not isinstance(plan, dict) or plan.get("schema") != 1 or plan.get("horizon") != 48:
        return {"etat": "sans_plan"}
    paires, variantes = plan.get("paires"), plan.get("variantes")
    try:
        if not isinstance(paires, list) or len(paires) != PAIRES or not isinstance(variantes, list):
            return {"etat": "plan_invalide"}
        # Rejoue les affectations sur la liste gelée. L'antériorité se vérifie
        # dans le commit privé de préenregistrement, pas via une étiquette.
        ids = [p[bras] for p in paires for bras in ("A", "B")]
        avant_tirage = [(idv, *p["strate"]) for p in paires for idv in p["avant"]]
        if creer_plan(plan["essai"], variantes, avant_tirage, graine=plan["graine"]) != plan:
            return {"etat": "plan_invalide"}
    except (KeyError, ValueError, TypeError):
        return {"etat": "plan_invalide"}
    rows = {}
    for x in lignes:
        idv = (x.get("experience") or {}).get("unite") or x.get("id")
        if idv not in ids:
            continue
        if idv in rows:
            return {"etat": "unite_dupliquee"}
        rows[idv] = x
    if len(rows) != 2 * PAIRES:
        return {"etat": "cohorte_incomplete", "n": len(rows)}
    diffs = {str(h): [] for h in HORIZONS}
    for p in paires:
        a, b = rows[p["A"]], rows[p["B"]]
        for x, valeur in zip((a, b), variantes):
            e = x.get("experience") or {}
            if x.get("compte") != p["strate"][0] or e.get("essai") != plan["essai"] or e.get("valeur") != valeur:
                return {"etat": "affectation_invalide"}
        for h, ds in diffs.items():
            deux = [(x.get("vues_age") or {}).get(h) or {} for x in (a, b)]
            if all(type(z.get("vues")) is int and z["vues"] >= 0
                   and type(z.get("age_h")) in (int, float) and int(h) <= z["age_h"] <= int(h) + HORIZONS[int(h)]
                   for z in deux):
                ds.append(log1p(deux[1]["vues"]) - log1p(deux[0]["vues"]))
    if len(diffs["48"]) != PAIRES:
        return {"etat": "horizon_incomplet", "paires_48": len(diffs["48"])}
    principal = diffs["48"]
    p = permutation(principal)
    rapport = exp(statistics.mean(principal))
    gagne = variantes[rapport > 1] if p <= ALPHA and max(rapport, 1 / rapport) >= EFFET_MIN else None
    return {"etat": "candidat" if gagne else "gain_non_etabli", "gagnant": gagne, "n": 2 * PAIRES,
            "p": p, "rapport_B_sur_A": rapport,
            "horizons": {h: {"paires": len(ds), "rapport_B_sur_A": exp(statistics.mean(ds)) if len(ds) == PAIRES else None}
                         for h, ds in diffs.items()}}
