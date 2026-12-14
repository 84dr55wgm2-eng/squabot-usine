"""13/12 (référentiel § 8, mission M1-14) : le tableau organisation/MESURES.md se remplit seul. Une ligne par jour et par
tableau, remplacée si on relance le même jour : production (bilan 3 jours) et compétences (fiches de savoir-faire)."""
import collections, datetime, re
from pathlib import Path
from . import config

def chaines(texte=None):
    """Identifiants des chaînes dans l'ordre des colonnes du tableau « Production » (noms affichés lus dans comptes/),
    sinon dans l'ordre de la configuration : aucun nom de chaîne écrit dans le code."""
    comptes = config.comptes()
    par_nom = {str(c.get("nom") or "").strip().lower(): k for k, c in comptes.items()}
    for k, c in comptes.items():                                       # 14/12 : chaînes renommées, anciens tableaux toujours lus
        for n in c.get("anciens_noms") or []: par_nom.setdefault(str(n).strip().lower(), k)
    if texte and "## Production" in texte:
        tete = next((l for l in texte.split("## Production", 1)[1].split("\n") if l.startswith("| Jour")), "")
        cols = [c.strip().lower() for c in tete.strip("|").split("|")[1:-1]]
        ids = [par_nom[c] for c in cols if c in par_nom]
        if ids: return ids
    return list(comptes)


def ligne_production(jours=3, aujourd_hui=None, ordre=None):
    from .bilan import compter
    lim, par, motifs = compter(jours)
    j = aujourd_hui or datetime.date.today()
    cases = []
    for cid in ordre or chaines():
        n = par.get(cid) or collections.Counter()
        bon = n["envoyee"] + n["publiee"] + n["prete"]; tot = bon + n["rejete"]
        cases.append(f"{bon} bonnes / {n['rejete']} jetées" + (f" ({100 * n['rejete'] // tot} %)" if tot else ""))
    debut = datetime.date.fromisoformat(lim)
    mot = ", ".join(f"{m} ×{k}" for m, k in motifs.most_common(5))
    return f"| {j:%d/%m} ({debut:%d} → {j:%d/%m}) | " + " | ".join(cases) + f" | {mot} |"


def ligne_fiches(racine=None, aujourd_hui=None):
    import yaml
    n = collections.Counter()
    for f in (Path(racine or config.RACINE) / "savoir-faire").glob("*/*.yaml"):
        try: n[(yaml.safe_load(f.read_text()) or {}).get("confiance") or "hypothese"] += 1
        except Exception: continue
    j = aujourd_hui or datetime.date.today()
    return f"| {j:%d/%m} | {n['hypothese']} | {n['essayee']} | {n['prouvee']} |"


def poser(texte, titre_section, ligne):
    """Remplace la ligne du même jour dans le tableau de la section, ou l'ajoute à la fin du tableau."""
    lignes = texte.split("\n")
    try: k = next(i for i, l in enumerate(lignes) if l.startswith("## ") and titre_section in l)
    except StopIteration: return texte
    jour = ligne.split("|")[1].strip()[:5]
    fin, dernier = len(lignes), None
    for i in range(k + 1, len(lignes)):
        if lignes[i].startswith("## "): fin = i; break
        if lignes[i].startswith("|"):
            dernier = i
            if lignes[i].split("|")[1].strip()[:5] == jour and not set(lignes[i]) <= set("|- "):
                lignes[i] = ligne; return "\n".join(lignes)
    if dernier is None: return texte
    lignes.insert(dernier + 1, ligne)
    return "\n".join(lignes)


def ecrire(racine=None, aujourd_hui=None):
    f = Path(racine or config.RACINE) / "organisation" / "MESURES.md"
    t = f.read_text()
    t = poser(t, "Production", ligne_production(aujourd_hui=aujourd_hui, ordre=chaines(t)))
    t = poser(t, "Compétences", ligne_fiches(racine, aujourd_hui))
    f.write_text(t)
    return f
