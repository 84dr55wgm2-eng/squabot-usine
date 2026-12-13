#!/usr/bin/env python3
"""Score the M1-05 video judges offline, using blinded, normalized JSON exports.

Run: python outils/banc_juges.py reference.json juge-actuel.json qwen4.json

reference.json: {"defauts": ["audio", "cadrage"], "clips": [
    {"id": "clip-01", "defauts": ["audio"], "rejet_justifie": true,
     "proteger_du_faux_rejet": false, "rejet_critique": true}
]}
A judge export: {"juge": "provider/model@revision", "modalite": "video+audio",
    "releves": [{"id": "clip-01", "defauts": ["audio"], "rejete": true}],
    "cout": {"usd_factures": "0.00", "preuve": "reference privee du relevé",
             "usage": {"secondes_gpu": 42}}}
Use --nombre-clips 68 for the full corpus. The examples omit the other clips. Establish the taxonomy, allowed input,
thresholds and protected clips before inference. Export one verdict per model
and clip, keeping prompts and raw outputs private. Use null for an unavailable
billing record. Include retries and setup in the recorded batch cost. A blank
bill is unknown, while a measured zero bill requires a quota or billing record.
"""

import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path


def texte(valeur, champ):
    if not isinstance(valeur, str) or not valeur.strip():
        raise ValueError(f"{champ} doit être un texte non vide")
    return valeur


def indexer(lignes):
    if not isinstance(lignes, list):
        raise ValueError("Les relevés doivent former une liste")
    resultat = {}
    for ligne in lignes:
        identifiant = texte(ligne["id"], "id")
        if identifiant in resultat:
            raise ValueError(f"Clip présent plusieurs fois : {identifiant}")
        resultat[identifiant] = ligne
    return resultat


def etiquettes(valeurs):
    if not isinstance(valeurs, list):
        raise ValueError("Les défauts doivent former une liste")
    uniques = {texte(valeur, "défaut") for valeur in valeurs}
    if len(uniques) != len(valeurs):
        raise ValueError("Défaut présent plusieurs fois")
    return uniques


def analyser_ligne(ligne, taxonomie, champ):
    types = etiquettes(ligne["defauts"])
    if types - taxonomie:
        raise ValueError(f"Défaut hors taxonomie : {sorted(types - taxonomie)}")
    decision = ligne[champ]
    if type(decision) is not bool:
        raise ValueError(f"{champ} doit être un booléen")
    return types, decision


def cout_mesure(cout):
    if cout is None:
        return None
    usd = Decimal(texte(cout["usd_factures"], "usd_factures"))
    if not usd.is_finite() or usd < 0:
        raise ValueError("Montant facturé invalide")
    return {
        "usd_factures": str(usd),
        "preuve": texte(cout["preuve"], "preuve de facturation"),
        "usage": cout.get("usage"),
    }


def evaluer(reference, juges, nombre_clips=20):
    taxonomie = etiquettes(reference["defauts"])
    clips = indexer(reference["clips"])
    if len(clips) != nombre_clips or not taxonomie:
        raise ValueError(f"Il faut {nombre_clips} clips uniques et une taxonomie non vide")
    attendus = {}
    proteges = set()
    rejets_critiques = set()
    for identifiant, ligne in clips.items():
        types, rejet = analyser_ligne(ligne, taxonomie, "rejet_justifie")
        protection = ligne["proteger_du_faux_rejet"]
        if type(protection) is not bool or (protection and rejet):
            raise ValueError(f"Protection incohérente pour {identifiant}")
        if protection:
            proteges.add(identifiant)
        critique = ligne.get("rejet_critique", False)
        if type(critique) is not bool or (critique and not rejet):
            raise ValueError(f"Rejet critique incohérent pour {identifiant}")
        if critique:
            rejets_critiques.add(identifiant)
        attendus[identifiant] = (types, rejet)
    if not proteges:
        raise ValueError("Il faut des clips acceptables protégés pour mesurer les faux rejets critiques")

    resultats = {}
    for juge in juges:
        nom = texte(juge["juge"], "juge")
        if nom in resultats:
            raise ValueError(f"Juge présent plusieurs fois : {nom}")
        releves = indexer(juge["releves"])
        if releves.keys() != clips.keys():
            raise ValueError(f"{nom} doit produire exactement un relevé pour chacun des {nombre_clips} clips")
        predictions = {
            identifiant: analyser_ligne(ligne, taxonomie, "rejete")
            for identifiant, ligne in releves.items()
        }
        scores = {}
        for type_defaut in sorted(taxonomie):
            vrais = {i for i, (types, _) in attendus.items() if type_defaut in types}
            annonces = {i for i, (types, _) in predictions.items() if type_defaut in types}
            tp = len(vrais & annonces)
            scores[type_defaut] = {
                "tp": tp, "fp": len(annonces - vrais), "fn": len(vrais - annonces),
                "precision": tp / len(annonces) if annonces else None,
                "rappel": tp / len(vrais) if vrais else None,
            }
        faux_rejets = {i for i, (_, rejete) in predictions.items() if rejete and not attendus[i][1]}
        faux_laissez_passer = {i for i, (_, rejet) in attendus.items() if rejet and not predictions[i][1]}
        resultats[nom] = {
            "modalite": texte(juge["modalite"], "modalite"),
            "par_defaut": scores,
            "faux_rejets": sorted(faux_rejets),
            "faux_rejets_critiques": sorted(faux_rejets & proteges),
            "faux_laissez_passer": sorted(faux_laissez_passer),
            "faux_laissez_passer_critiques": sorted(faux_laissez_passer & rejets_critiques) if rejets_critiques else None,
            "cout_batch_mesure": cout_mesure(juge.get("cout")),
        }
    return {"clips": len(clips), "clips_proteges": len(proteges), "rejets_critiques_reference": len(rejets_critiques), "juges": resultats}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("exports", nargs="+", type=Path)
    parser.add_argument("--nombre-clips", type=int, choices=(20, 68), default=20)
    args = parser.parse_args()
    try:
        annotations, *exports = [
            json.loads(chemin.read_text(encoding="utf-8"))
            for chemin in [args.annotations, *args.exports]
        ]
        resultat = evaluer(annotations, exports, args.nombre_clips)
    except (OSError, KeyError, TypeError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
    print(json.dumps(resultat, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
