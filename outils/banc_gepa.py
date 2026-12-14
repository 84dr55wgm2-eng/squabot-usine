#!/usr/bin/env python3
"""Banc hors production du rédacteur. Installer gepa==0.1.4 dans un environnement isolé.

Exécuter depuis la racine usine avec PYTHONPATH=. et SQUABOT_DONNEES
pointant vers une copie autorisée et figée. Les entrées/sorties restent privées.

Le JSON de cas contient une liste de lignes :
  id, groupe (événement canonique), lot (train, validation, holdout),
  messages (requête de rédaction figée, texte seulement, system puis user),
  contexte (fiche limitée au contexte connu avant rédaction),
  audit (verdict M1-20 et motif de refus pour train/validation).
Le banc optimise un ajout aux consignes en gardant l'instruction d'origine.
La mesure finale vient d'une relecture indépendante et aveugle de blind.json,
portant sur le contrôle convenu et les faits (avec preuves de chaque erreur).
Copier les résultats sous la forme d'un objet : ID aveugle -> objet
{controle_ok: bool, faits_inventes: int}. Le fichier cle.json reste au pilote.
"""
from argparse import ArgumentParser
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import json
import random

LOTS = {"train", "validation", "holdout"}
CHAMPS = {"titre", "script", "description", "plans", "tags", "epingle", "mots_cles", "miniature"}
CONTEXTE = {"id", "compte", "theme", "date_prevue", "format", "sources", "forme", "niveau"}
MARGE = Fraction(15, 100)


def lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


def ecrire(chemin, valeur):
    with chemin.open("x", encoding="utf-8") as fichier:
        json.dump(valeur, fichier, ensure_ascii=False, indent=2)
        fichier.write("\n")


def empreinte(texte):
    return sha256(texte.encode()).hexdigest()


def repartir(cas):
    lots = {lot: [] for lot in LOTS}
    groupes = {}
    ids = set()
    for ligne in cas:
        ident, groupe, lot = (ligne[k] for k in ("id", "groupe", "lot"))
        messages = ligne["messages"]
        if not all(isinstance(x, str) and x.strip() for x in (ident, groupe)) or ident in ids:
            raise ValueError("ID dupliqué ou groupe/ID vide")
        if lot not in LOTS or groupes.setdefault(groupe, lot) != lot:
            raise ValueError(f"Lot invalide ou sujet présent dans plusieurs lots : {groupe}")
        if (not isinstance(messages, list) or len(messages) != 2
                or [m["role"] for m in messages] != ["system", "user"]
                or not all(isinstance(m["content"], str) and m["content"].strip() for m in messages)):
            raise ValueError(f"Deux messages textuels, system puis user, requis pour {ident}")
        if ligne["contexte"].keys() - CONTEXTE:
            raise ValueError(f"Contexte non autorisé : {ident}")
        if lot != "holdout" and not ligne.get("audit"):
            raise ValueError(f"Verdict et refus historiques requis pour {ident}")
        ids.add(ident)
        lots[lot].append(ligne)
    if not all(lots.values()):
        raise ValueError("Trois lots non vides sont requis")
    return lots


class Fournisseur:
    def __init__(self, ident, maximum):
        from squabot import llm
        gratuits = {"ovh", "groq", "cerebras", "kilo", "openrouter"}
        disponibles = [f"{nom}/{modele}" for nom, _, _, modele in llm.fournisseurs(False)]
        nom = ident.split("/", 1)[0]
        libre = nom in gratuits and (nom not in {"kilo", "openrouter"} or ident.endswith(":free"))
        if not libre or ident not in disponibles or any(
                autre != ident and autre.startswith(ident) for autre in disponibles):
            raise ValueError("Fournisseur gratuit et identifiant de modèle exact requis")
        self.llm = llm
        self.ident = ident
        self.maximum = maximum
        self.appels = 0

    def __call__(self, messages, json_attendu=False):
        if self.appels >= self.maximum:
            raise RuntimeError("Budget d'appels au rédacteur/réflecteur épuisé")
        self.appels += 1
        texte, auteur = self.llm.demander(
            messages, json_attendu=json_attendu, temperature=0, vision=False,
            forts_seulement=False, seulement=self.ident, max_tokens=6000 if json_attendu else 1600,
        )
        if auteur != self.ident:
            raise RuntimeError("Le fournisseur effectif diffère du fournisseur fixé")
        return texte


class Adaptateur:
    propose_new_texts = None

    def __init__(self, appel, controle, decoder):
        self.appel = appel
        self.controle = controle
        self.decoder = decoder
        self.reponses = {}

    def brouillon(self, cas, ajout):
        cle = (cas["id"], ajout)
        if cle not in self.reponses:
            systeme, sujet = cas["messages"]
            systeme = dict(systeme)
            if ajout.strip():
                systeme["content"] += "\n\nConsignes éditoriales additionnelles :\n" + ajout
            brut = self.appel([systeme, sujet], json_attendu=True)
            try:
                v = self.decoder(brut)
                if not isinstance(v, dict) or not all(
                        isinstance(v.get(k), str) and v[k].strip() for k in ("titre", "script")):
                    raise ValueError("Titre ou script absent")
                v = {k: v[k] for k in CHAMPS if k in v}
            except (TypeError, ValueError):
                v = None
            self.reponses[cle] = v
        return self.reponses[cle]

    def evaluate(self, batch, candidate, capture_traces=False):
        from gepa.core.adapter import EvaluationBatch
        scores, sorties, traces = [], [], []
        for cas in batch:
            v = self.brouillon(cas, candidate["consignes"])
            blocages, _ = self.controle({**cas["contexte"], **v}) if v else (["JSON de rédaction invalide"], [])
            scores.append(float(not blocages))
            sorties.append(v)
            if capture_traces:
                extrait = {k: v[k][:2000] for k in ("titre", "script")} if v else None
                traces.append({
                    "Inputs": {"contexte_source": cas["messages"][1]["content"][:2200]},
                    "Generated Outputs": extrait,
                    "Feedback": {"blocages_controle": list(blocages), "audit_historique": cas["audit"]},
                })
        return EvaluationBatch(outputs=sorties, scores=scores, trajectories=traces if capture_traces else None)

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        return {composant: eval_batch.trajectories for composant in components_to_update}


def optimiser(lots, adaptateur, reflexion, budget, graine):
    import gepa
    resultat = gepa.optimize(
        seed_candidate={"consignes": ""}, trainset=lots["train"], valset=lots["validation"],
        adapter=adaptateur, reflection_lm=reflexion, max_metric_calls=budget,
        reflection_minibatch_size=min(3, len(lots["train"])),
        seed=graine, track_best_outputs=False, display_progress_bar=False,
    )
    return resultat.best_candidate["consignes"]


def aveugler(lot, adaptateur, ajout, graine):
    rng = random.Random(graine)
    brouillons, cle = [], {}
    for cas in lot:
        for bras, prompt in (("temoin", ""), ("gepa", ajout)):
            jeton = f"{rng.getrandbits(128):032x}"
            brouillon = adaptateur.brouillon(cas, prompt)
            cle[jeton] = {"id": cas["id"], "bras": bras, "present": brouillon is not None}
            brouillons.append({"jeton": jeton, "contexte_source": cas["messages"][1]["content"],
                               "contexte_video": cas["contexte"], "brouillon": brouillon})
    rng.shuffle(brouillons)
    return brouillons, cle


def verdict(cle, relecture):
    if cle.keys() != relecture.keys() or not cle:
        raise ValueError("Une relecture complète et appariée est requise")
    sujets = {}
    totaux = {bras: Counter() for bras in ("temoin", "gepa")}
    for jeton, provenance in cle.items():
        bras, ident = provenance["bras"], provenance["id"]
        note = relecture[jeton]
        passe, faits = note["controle_ok"], note["faits_inventes"]
        if type(passe) is not bool or type(faits) is not int or faits < 0:
            raise ValueError("Contrôle booléen et nombre de faits inventés attesté requis")
        if passe and not provenance["present"]:
            raise ValueError("Un brouillon absent ne peut pas passer le contrôle")
        modes = sujets.setdefault(ident, set())
        if bras in modes:
            raise ValueError("Bras dupliqué pour un sujet")
        modes.add(bras)
        totaux[bras].update({"passe": int(passe), "faits": faits, "avec_faits": int(faits > 0)})
    if any(modes != totaux.keys() for modes in sujets.values()):
        raise ValueError("Les deux bras doivent couvrir les mêmes cas")
    n = len(sujets)
    a, b = totaux["temoin"], totaux["gepa"]
    gain = Fraction(b["passe"] - a["passe"], n)
    return {"n": n, "temoin": dict(a), "gepa": dict(b), "gain_points": float(100 * gain),
            "seuil_atteint": gain >= MARGE and b["faits"] <= a["faits"] and b["avec_faits"] <= a["avec_faits"]}


def main():
    parser = ArgumentParser(description=__doc__)
    commandes = parser.add_subparsers(dest="commande", required=True)
    essai = commandes.add_parser("essai")
    essai.add_argument("cas", type=Path)
    essai.add_argument("sortie", type=Path)
    essai.add_argument("--modele", required=True)
    essai.add_argument("--budget-metriques", type=int, default=24)
    essai.add_argument("--budget-appels", type=int, default=64)
    essai.add_argument("--graine", type=int, default=26)
    score = commandes.add_parser("verdict")
    score.add_argument("cle", type=Path)
    score.add_argument("relecture", type=Path)
    args = parser.parse_args()
    if args.commande == "verdict":
        print(json.dumps(verdict(lire(args.cle), lire(args.relecture)), ensure_ascii=False))
        return

    from squabot import llm, qualite
    if not qualite.STRATEGIE:
        parser.error("La stratégie privée du contrôle est absente")
    jamais_vus = repartir(lire(args.cas))
    if args.budget_metriques <= len(jamais_vus["validation"]) or args.budget_appels <= 2 * len(jamais_vus["holdout"]):
        parser.error("Le budget doit couvrir le point de départ et conserver une réserve pour le holdout")
    args.sortie.mkdir(mode=0o700)
    appel = Fournisseur(args.modele, args.budget_appels - 2 * len(jamais_vus["holdout"]))
    adaptateur = Adaptateur(appel, qualite.controler, llm.extraire_json)

    def reflexion(prompt):
        return appel([{"role": "user", "content": prompt}])

    holdout = jamais_vus.pop("holdout")
    ajout = optimiser(jamais_vus, adaptateur, reflexion, args.budget_metriques, args.graine)
    ecrire(args.sortie / "consignes.json", {"ajout": ajout, "sha256": empreinte(ajout),
           "corpus_sha256": sha256(args.cas.read_bytes()).hexdigest(), "modele": args.modele,
           "graine": args.graine, "appels_optimisation": appel.appels})
    appel.maximum = args.budget_appels
    brouillons, cle = aveugler(holdout, adaptateur, ajout, args.graine)
    ecrire(args.sortie / "blind.json", brouillons)
    ecrire(args.sortie / "cle.json", cle)
    ecrire(args.sortie / "usage.json", {"appels_banc": appel.appels, "cout_facture": None})


if __name__ == "__main__":
    main()
