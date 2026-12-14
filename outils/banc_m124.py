"""Banc hors réseau : python -m outils.banc_m124 [--repetitions 500]."""
import argparse
import json
import math
import random
from statistics import median

from squabot.preuves_performance import PAIRES, creer_plan, mesurer

VAR = ["A", "B"]
SCENARIOS = ("nul", "effet_25pc", "effet_50pc", "sujets_10x", "desequilibre", "48h_manquantes", "viral_isole")


def donnees(rng, cas):
    bases = ([100] * PAIRES + [1000] * PAIRES if cas in {"sujets_10x", "desequilibre"} else
             [b for _ in range(PAIRES) for b in [rng.choice((100, 220, 400, 900))] * 2])
    sujets = [(str(i), "exemple", str(base), "H24", "soir") for i, base in enumerate(bases)]
    plan = creer_plan("essai", VAR, sujets, graine=rng.getrandbits(128))
    facteur = {"effet_25pc": 1.25, "effet_50pc": 1.5}.get(cas, 1)
    vues = [round(b * math.exp(rng.gauss(0, 0.40))) for b in bases]
    vieilles = []
    for i, v in enumerate(vues):
        # Ancien protocole : alternance/promotion sur les seules lignes visibles.
        val = "B" if (i >= PAIRES if cas in {"sujets_10x", "desequilibre"} else i % 2) else "A"
        if cas == "desequilibre" and val == "A" and i > 3:
            continue
        # L'ancien âge pouvait être suppléé par les vues courantes, sans laisser de trace.
        multiplicateur = (3 if cas == "48h_manquantes" else facteur) if val == "B" else 1
        vieilles.append((val, v * multiplicateur * (25 if cas == "viral_isole" and i == 1 else 1)))
    lignes = []
    for j, p in enumerate(plan["paires"]):
        for bras in VAR:
            i = int(p[bras])
            if cas == "desequilibre" and bras == "A" and j > 3:
                continue
            val = round(vues[i] * (facteur if bras == "B" else 1) * (25 if cas == "viral_isole" and i == 1 else 1))
            lignes.append({"id": str(i), "compte": "exemple", "experience": {"essai": "essai", "valeur": bras},
                           "vues_age": {} if cas == "48h_manquantes" and bras == "B" else {"48": {"vues": val, "age_h": 48}}})
    return plan, lignes, vieilles


def ancien(rows):
    ar = {k: [v for a, v in rows if a == k] for k in VAR}
    if min(map(len, ar.values())) < 3:
        return None
    med = {k: median(ar[k]) for k in VAR}
    haut, bas = sorted(VAR, key=med.get, reverse=True)
    return haut if round(med[haut] / max(med[bas], 0.05), 1) >= 1.5 else None


def banc(n=500, seed=124):
    rng = random.Random(seed)
    resultat = {}
    for cas in SCENARIOS:
        r = {"ancien_promu": 0, "nouveau_candidat": 0, "nouveau_B": 0, "abstention": 0}
        for _ in range(n):
            plan, x, legacy = donnees(rng, cas)
            r["ancien_promu"] += bool(ancien(legacy))
            res = mesurer(plan, x)
            r["nouveau_candidat"] += res["etat"] == "candidat"
            r["nouveau_B"] += res.get("gagnant") == "B"
            r["abstention"] += res["etat"] not in {"candidat", "gain_non_etabli"}
        resultat[cas] = r
    return {"repetitions_par_scenario": n, "graine": seed, "resultats": resultat}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repetitions", type=int, default=500)
    p.add_argument("--graine", type=int, default=124)
    a = p.parse_args()
    print(json.dumps(banc(a.repetitions, a.graine), indent=2))
