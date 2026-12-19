"""Fusion prudente des écritures concurrentes sur les fiches et les instantanés."""

import json
import sys
from datetime import datetime
from pathlib import Path

ABSENT = object()


def _fusion(base, distante, locale):
    if distante == locale or locale == base:
        return distante
    if distante == base:
        return locale
    if not all(isinstance(doc, dict) for doc in (base, distante, locale)):
        raise ValueError("modifications concurrentes incompatibles")
    resultat = {}
    for cle in dict.fromkeys([*distante, *locale, *base]):
        valeur = _fusion(*(doc.get(cle, ABSENT) for doc in (base, distante, locale)))
        if valeur is not ABSENT:
            resultat[cle] = valeur
    return resultat


def _dictionnaire(paires):
    resultat = dict(paires)
    if len(resultat) != len(paires):
        raise ValueError("clé JSON répétée")
    return resultat


def _plus_frais(courantes, candidates):
    """True si les relevés de la candidate dominent, False si ceux de la courante dominent, None sinon."""
    if not isinstance(courantes, dict) or not isinstance(candidates, dict) or courantes == candidates:
        return None
    cles = set(courantes) | set(candidates)
    a = [str(courantes.get(c) or "") for c in cles]
    b = [str(candidates.get(c) or "") for c in cles]
    if all(y >= x for x, y in zip(a, b)):
        return True
    if all(x >= y for x, y in zip(a, b)):
        return False
    return None


def fusionner(mode, base, distante, locale):
    ancienne, courante, candidate = (
        json.loads(texte, object_pairs_hook=_dictionnaire) if texte else ABSENT
        for texte in (base, distante, locale)
    )
    if not isinstance(courante, dict) or not isinstance(candidate, dict):
        raise ValueError("écriture concurrente sans deux objets valides")
    if mode == "releve":
        # 19/12 : relevé des vues d'une chaîne ; le plus récent l'emporte en entier (un mélange ligne à ligne
        # pourrait associer les vues d'un relevé à l'horodatage de l'autre).
        maj = [((doc.get("reseaux") or {}).get("youtube") or {}).get("maj") or "" for doc in (courante, candidate)]
        return locale if maj[1] > maj[0] else distante
    if mode == "etat":
        # L'état est un instantané, ses compteurs et listes doivent rester cohérents.
        # 19/12 (Vigie) : un état plus récent mais calculé sur des relevés plus anciens perdait 850 vues ;
        # on garde d'abord celui dont les relevés lus sont tous au moins aussi frais.
        frais = _plus_frais(courante.get("entrees"), candidate.get("entrees"))
        if frais is not None:
            return locale if frais else distante
        date_courante = datetime.strptime(courante["maj"], "%Y-%m-%d %H:%M:%S")
        date_candidate = datetime.strptime(candidate["maj"], "%Y-%m-%d %H:%M:%S")
        if date_courante != date_candidate:
            return locale if date_candidate > date_courante else distante
        if courante != candidate:
            raise ValueError("instantanés divergents au même horodatage")
        return distante
    resultat = _fusion(ancienne, courante, candidate)
    if resultat == courante:
        return distante
    if resultat == candidate:
        return locale
    return json.dumps(resultat, ensure_ascii=False, indent=1) + "\n"


def main():
    mode, base, distante, locale, sortie = sys.argv[1:]
    try:
        textes = [Path(p).read_text(encoding="utf-8") for p in (base, distante, locale)]
        Path(sortie).write_text(fusionner(mode, *textes), encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError):
        print("écriture concurrente incompatible ; contenu privé non journalisé", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
