"""Répartiteur de calcul GPU (refonte du 04/12, créateur : « quand l'un est saturé, il faut de l'espace ailleurs »).

Comme llm.py pour l'écriture (6 IA en relais), chaque calcul GPU a une liste de fournisseurs gratuits dans l'ordre :
  1. Kaggle (T4, ~30 h/semaine)             — toujours essayé en premier
  2. Modal (crédits mensuels offerts)        — relais si Kaggle fait la queue (calcul/modal_job.py, même script)
  3. secours sans GPU                        — décidé par le module appelant (ex. image fixe animée), jamais un jour vide
Un fournisseur sans clé dans les secrets GitHub est simplement sauté (« inactif sans clé »).
Chaque décision est notée dans data/analyse/calcul.json : attente Kaggle, bascules, pour régler les seuils.
"""
import datetime as dt, json, os
from . import config

ATTENTE_MAX_MIN = 45        # Kaggle en file d'attente plus longtemps → relais
CALCUL_MAX_H = 6            # Kaggle « running » plus longtemps (bloqué) → relais
ABANDON_H = 10              # plus aucun espoir : le module appelant passe à son secours
RELANCE_MIN = 120           # 04/12 : Kaggle coincé « queued » 13 h sans rien d'autre en cours → on renvoie le même noyau
RELANCES_MAX = 4            # (une nouvelle version remplace celle coincée dans la file)


def fournisseurs():
    return [{"nom": "kaggle", "actif": bool(os.environ.get("KAGGLE_API_TOKEN") or os.environ.get("KAGGLE_KEY"))},
            {"nom": "modal", "actif": bool(os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET"))}]


def decider(statut_kaggle, lance, maintenant=None, relances=0, premier=None):
    """statut_kaggle : texte de `kaggle kernels status` ; lance : 'AAAA-MM-JJ HH:MM' (UTC).
    → 'recolter' | 'attendre' | 'modal' | 'abandon'."""
    s = (statut_kaggle or "").lower()
    if any(k in s for k in ("complete", "error", "cancel")): return "recolter"
    maintenant = maintenant or dt.datetime.utcnow()
    age = (maintenant - dt.datetime.strptime(lance, "%Y-%m-%d %H:%M")).total_seconds() / 60
    relais = next((f["nom"] for f in fournisseurs()[1:] if f["actif"]), None)
    bloque = ("queued" in s and age >= ATTENTE_MAX_MIN) or ("running" in s and age >= CALCUL_MAX_H * 60)
    if bloque and relais: return relais
    total = (maintenant - dt.datetime.strptime(premier or lance, "%Y-%m-%d %H:%M")).total_seconds() / 60
    if "queued" in s and age >= RELANCE_MIN and int(relances) < RELANCES_MAX and total < ABANDON_H * 60: return "relancer"
    if total >= ABANDON_H * 60: return "abandon"
    return "attendre"


def noter(noyau, decision, statut, lance):
    f = config.RACINE / "data" / "analyse" / "calcul.json"
    try: h = json.loads(f.read_text())
    except Exception: h = []
    h.append({"quand": dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "noyau": noyau, "decision": decision,
              "statut": (statut or "")[-80:], "lance": lance})
    f.write_text(json.dumps(h[-300:], ensure_ascii=False, indent=0))
