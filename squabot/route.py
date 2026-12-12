"""Feuille de route commune (12/12, créateur : « un dossier à part que toi et Chat vous allez mettre à jour de façon
commune, où vous stockez les idées et pistes d'amélioration… comme ça on sait toujours quoi faire, ce qu'on a déjà fait,
où on en est, ce qu'on va faire, avec moi comme chef »).

Source unique : feuille-de-route/taches.yaml (dépôt privé). Claude et ChatGPT y écrivent ; le créateur tranche.
Ce module la lit, la vérifie, rend le tableau lisible (feuille-de-route/TABLEAU.md), donne la prochaine tâche au relais
horaire et un résumé à l'appli. Une feuille mal écrite ne bloque jamais l'usine : les erreurs sont listées, pas levées."""
import datetime as dt, re
from . import config

PRIORITES = ("P0", "P1", "P2", "P3")       # P0 : bloque l'argent ou la production ; P1 : qualité qui garde les gens ;
                                           # P2 : confort, outils ; P3 : plus tard (formats longs, nouvelles chaînes)
ETATS = ("en-cours", "a-faire", "attente-createur", "idee", "fait", "abandonnee")
QUI = ("claude", "chat", "createur", "bot", "gemini")
CHAMPS = ("id", "titre", "priorite", "etat", "qui", "source", "depuis")


def dossier():
    return config.RACINE / "feuille-de-route"


def lire(chemin=None):
    """→ (tâches, erreurs). Une tâche fautive est gardée (pour qu'on la voie) avec ses erreurs."""
    import yaml
    f = chemin or dossier() / "taches.yaml"
    if not f.exists(): return [], [f"{f.name} absent"]
    try: brut = yaml.safe_load(f.read_text()) or []
    except Exception as e: return [], [f"YAML illisible : {str(e)[:160]}"]
    if isinstance(brut, dict): brut = brut.get("taches") or []
    taches, erreurs, vus = [], [], set()
    for i, t in enumerate(brut, 1):
        if not isinstance(t, dict): erreurs.append(f"entrée {i} : pas une tâche"); continue
        nom = t.get("id") or f"entrée {i}"
        for c in CHAMPS:
            if not t.get(c): erreurs.append(f"{nom} : champ « {c} » manquant")
        if t.get("id") in vus: erreurs.append(f"{nom} : id en double")
        vus.add(t.get("id"))
        if t.get("priorite") and t["priorite"] not in PRIORITES: erreurs.append(f"{nom} : priorité « {t['priorite']} » inconnue")
        if t.get("etat") and t["etat"] not in ETATS: erreurs.append(f"{nom} : état « {t['etat']} » inconnu")
        if t.get("qui") and str(t["qui"]).split("+")[0].strip() not in QUI: erreurs.append(f"{nom} : « qui » inconnu ({t['qui']})")
        if t.get("etat") == "fait" and not t.get("preuve"): erreurs.append(f"{nom} : « fait » sans preuve (commit, fichier, run)")
        if t.get("id") and not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", str(t["id"])): erreurs.append(f"{nom} : id en minuscules-avec-tirets")
        taches.append(t)
    return taches, erreurs


def _cle(t):
    return (ETATS.index(t.get("etat")) if t.get("etat") in ETATS else 9,
            PRIORITES.index(t.get("priorite")) if t.get("priorite") in PRIORITES else 9, str(t.get("depuis") or ""))


def prochaine(taches, qui="claude"):
    """La tâche à prendre maintenant pour « qui » : d'abord ce qui est en cours, puis la plus haute priorité, la plus ancienne."""
    pour = [t for t in taches if t.get("etat") in ("en-cours", "a-faire") and qui in str(t.get("qui") or "")]
    return min(pour, key=_cle) if pour else None


def tableau(taches, erreurs=(), aujourd_hui=None):
    """Le tableau lisible (Markdown), rangé : en cours, à faire par priorité, attente du créateur, idées, fait (14 j)."""
    j = aujourd_hui or dt.date.today()
    ligne = lambda t: (f"| {t.get('priorite', '?')} | **{t.get('titre', '')}** | {t.get('qui', '')} | {t.get('source', '')} | "
                       f"{str(t.get('notes') or t.get('preuve') or '').replace('|', '/')[:160]} |")
    tete = "| Prio | Tâche | Qui | Source | Notes / preuve |\n|---|---|---|---|---|"
    out = ["# Feuille de route Squabot", "",
           f"Rendu le {j.isoformat()} depuis `taches.yaml` (ne pas modifier ce fichier à la main : il est refait). "
           "Règles : `LISEZ-MOI.md`.", ""]
    if erreurs: out += ["## ⚠ À corriger dans taches.yaml", ""] + [f"- {e}" for e in erreurs] + [""]
    blocs = [("En cours", lambda t: t.get("etat") == "en-cours"),
             *[(f"À faire — {p}", lambda t, p=p: t.get("etat") == "a-faire" and t.get("priorite") == p) for p in PRIORITES],
             ("En attente du créateur", lambda t: t.get("etat") == "attente-createur"),
             ("Idées (à trier)", lambda t: t.get("etat") == "idee")]
    for titre, garde in blocs:
        ts = sorted((t for t in taches if garde(t)), key=_cle)
        if ts: out += [f"## {titre} ({len(ts)})", "", tete] + [ligne(t) for t in ts] + [""]
    limite = (j - dt.timedelta(days=14)).isoformat()
    faits = sorted((t for t in taches if t.get("etat") == "fait" and str(t.get("fait_le") or t.get("depuis")) >= limite),
                   key=lambda t: str(t.get("fait_le") or ""), reverse=True)
    if faits: out += [f"## Fait ces 14 derniers jours ({len(faits)})", "", "| Le | Tâche | Qui | Preuve |", "|---|---|---|---|"] + \
                     [f"| {t.get('fait_le', '')} | {t.get('titre', '')} | {t.get('qui', '')} | {str(t.get('preuve', '')).replace('|', '/')[:160]} |"
                      for t in faits] + [""]
    return "\n".join(out)


def resume(taches):
    """Pour l'appli (data/etat.json) : nombres par état et les 5 prochaines tâches."""
    n = {e: sum(1 for t in taches if t.get("etat") == e) for e in ETATS}
    suite = sorted((t for t in taches if t.get("etat") in ("en-cours", "a-faire")), key=_cle)[:5]
    return {"nombres": n, "suite": [{k: t.get(k) for k in ("titre", "priorite", "etat", "qui")} for t in suite]}


def rendre():
    """Refait TABLEAU.md ; rend (tâches, erreurs). Appelé par `python -m squabot route` et par le relais."""
    taches, erreurs = lire()
    if dossier().exists(): (dossier() / "TABLEAU.md").write_text(tableau(taches, erreurs) + "\n")
    return taches, erreurs
