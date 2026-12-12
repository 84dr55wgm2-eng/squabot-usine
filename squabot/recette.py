"""Savoir-faire privé (consignes d'écriture, règles de montage, stratégie) : il vit dans le dépôt de données privé,
dossier recettes/, jamais dans ce dépôt public (créateur, 07/12 : « qu'on ne puisse pas recopier ce qu'on a créé »).
Sans les données privées, le moteur tourne à vide : les consignes sont remplacées par un repère explicite."""
from pathlib import Path

from . import config

DOSSIER = config.RACINE / "recettes"


def chemin(nom):
    return DOSSIER / nom


def texte(nom, compte=None, theme=None):
    """12/12 (leçon mise-a-jour-sans-angle-mort) : une consigne ne décrit jamais une chaîne en clair ; ses repères
    ⟦chaines⟧, ⟦chaines_court⟧, ⟦nom⟧, ⟦persona⟧ sont remplis depuis les fiches et les thèmes (niche.remplir)."""
    f = chemin(nom + ".txt")
    if not f.exists(): return f"[recette privée absente : {nom}]"
    from . import niche
    return niche.remplir(f.read_text(), compte, theme)


def yaml(nom):
    import yaml as _y
    f = chemin(nom + ".yaml")
    return _y.safe_load(f.read_text()) if f.exists() else {}
