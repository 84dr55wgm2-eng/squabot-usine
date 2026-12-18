"""Coordinateur en OMBRE (COORD-OMBRE-1812@1, Chef 18/12 ; créateur : « que chacun connaisse son rôle… une planète qui
s'auto-régule »). LECTURE SEULE du registre canonique (organisation/FILE-TRAVAIL.md, tenu par Dot) : il calcule, pour
chaque membre, ses cartes prêtes, prises, bloquées, sa dernière livraison et son état, et écrit l'ANNUAIRE à côté
(organisation/ANNUAIRE.md + annuaire.json). Il n'écrit jamais dans le registre. Les canaux d'entrée viennent du fichier
privé organisation/annuaire-canaux.json (membre → canal) ; les formules de priorité (Chat, ALGO-PILOTE-1812@1) se
branchent dans `etat_membre`.

    python -m squabot coord        # rend l'annuaire dans les données privées
"""
import datetime as dt, json, re
from collections import Counter

REGISTRE = ("organisation", "FILE-TRAVAIL.md")
CANAUX = ("organisation", "annuaire-canaux.json")
ETATS = ("PRÊT", "PRIS", "FAIT", "BLOQUÉ", "INTERROMPU", "RÉSERVE", "EN FILE")
_ETAT = re.compile(r"^\s*(PRÊT|PRIS|FAIT|BLOQUÉ|INTERROMPU|RÉSERVE|EN FILE)\b", re.I)


def _cellules(ligne):
    return [c.strip() for c in ligne.strip().strip("|").split("|")]


def cartes(texte):
    """Lignes des tables « | ID | Catégorie | État | … » → [{id, membre, role, etat, detail}] dans l'ordre du registre."""
    out, dans = [], False
    for l in texte.splitlines():
        if not l.strip().startswith("|"):
            dans = False; continue
        c = _cellules(l)
        if len(c) >= 3 and c[0] == "ID" and c[1].startswith("Cat"):
            dans = True; continue
        if not dans or set(c[0]) <= set("-: ") or len(c) < 3: continue
        cat = c[1]; membre, _, role = cat.partition("·")
        m = _ETAT.match(c[2])
        out.append({"id": c[0], "membre": re.sub(r"\s*\(.*\)\s*$", "", membre).strip(), "role": role.strip(),
                    "etat": m.group(1).upper() if m else "?", "detail": (c[3] if len(c) > 3 else "")[:200]})
    return out


def etat_membre(m):
    """travail (une carte prise) > bloqué > inactif (des cartes prêtes, aucune prise : le signal n'a pas sonné) > repos."""
    if m["en_cours"]: return "travail"
    if m["bloquees"]: return "bloqué"
    if m["pretes"]: return "inactif"
    return "repos"


def annuaire(cs, canaux=None):
    canaux = canaux or {}
    par = {}
    for c in cs: par.setdefault(c["membre"], []).append(c)
    res = []
    for nom, l in par.items():
        f = lambda e: [c["id"] for c in l if c["etat"] == e]
        roles = Counter(c["role"] for c in l if c["role"])
        m = {"membre": nom, "role": roles.most_common(1)[0][0] if roles else "", "canal": canaux.get(nom, "?"),
             "en_cours": f("PRIS"), "pretes": f("PRÊT"), "bloquees": f("BLOQUÉ"), "reserve": f("RÉSERVE"),
             "derniere_livraison": (f("FAIT") or [None])[-1]}
        m["etat"] = etat_membre(m)
        res.append(m)
    return res


def markdown(membres, genere):
    l = [f"# Annuaire (OMBRE, généré le {genere} par le coordinateur ; ne pas éditer, le registre fait foi)", "",
         "| Membre | Rôle | Canal | État | En cours | Prêtes | Dernière livraison |", "|---|---|---|---|---|---|---|"]
    c = lambda x: str(x).replace("|", "\\|")
    for m in membres:
        l.append(f"| {c(m['membre'])} | {c(m['role'])} | {c(m['canal'])} | {m['etat']} | {c(', '.join(m['en_cours']) or '—')} | "
                 f"{c(', '.join(m['pretes']) or '—')} | {c(m['derniere_livraison'] or '—')} |")
    alertes = [m["membre"] for m in membres if m["etat"] == "inactif"]
    if alertes: l += ["", "Inactifs anormaux (cartes prêtes, aucune prise) : " + ", ".join(alertes)]
    return "\n".join(l) + "\n"


def rendre(racine=None, maintenant=None):
    from pathlib import Path
    if racine is None:
        from . import config; racine = config.RACINE
    racine = Path(racine)
    reg = racine.joinpath(*REGISTRE)
    if not reg.exists(): return None
    try: canaux = json.loads(racine.joinpath(*CANAUX).read_text())
    except (OSError, ValueError): canaux = {}
    genere = maintenant or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    membres = annuaire(cartes(reg.read_text()), canaux)
    org = reg.parent
    try: avant = json.loads((org / "annuaire.json").read_text()).get("membres")
    except (OSError, ValueError): avant = None
    if avant == membres: return membres        # rien de neuf : pas de réécriture (l'atelier tourne toutes les 10 min)
    (org / "ANNUAIRE.md").write_text(markdown(membres, genere))
    (org / "annuaire.json").write_text(json.dumps({"genere": genere, "membres": membres}, ensure_ascii=False, indent=1) + "\n")
    return membres
