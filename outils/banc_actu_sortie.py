"""Rejeu hors ligne sur observations privées; les heures imprécises restent des intervalles."""
import argparse
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path

from squabot.actu_sortie import AGE_MAX, instant, phase


def resultat(ligne):
    s = instant(ligne.get("sortie"))
    a = instant(ligne.get("au_plus_tot"))
    b = instant(ligne.get("au_plus_tard"))
    if not (s and a and b and a <= b):
        age = "inconnu"
    elif s - b >= AGE_MAX:
        age = "perime"
    elif timedelta() <= s - b and s - a < AGE_MAX:
        age = "frais"
    else:
        age = "indetermine"
    interet = phase(ligne.get("serie"), s, s) if s else "inconnu"
    return age, interet


def rejouer(lignes):
    seen, ages, interets, resultats = set(), Counter(), Counter(), []
    for l in sorted(lignes, key=lambda x: x.get("sortie") or ""):
        age, interet = resultat(l)
        k = (l.get("compte"), l.get("jour_publication"), l.get("evenement_id"))
        doublon = all(k) and k in seen
        if all(k): seen.add(k)
        ages[age] += 1
        interets[interet] += 1
        resultats.append({"id": l.get("id"), "age": age, "interet": interet, "doublon": bool(doublon),
                          "admis": age == "frais" and not doublon and interet in {"monte", "pic"}})
    return {"n": len(lignes), "age": dict(ages), "interet": dict(interets), "lignes": resultats}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("banc", type=Path)
    a = p.parse_args()
    print(json.dumps(rejouer(json.loads(a.banc.read_text())["cas"]), ensure_ascii=False, indent=1))
