"""Bilan chiffré (refonte du 04/12) : par chaîne, vidéos envoyées / prêtes / jetées et motifs de rejet, sur N jours.
Le taux de rejet doit baisser ; s'il remonte, le motif dominant dit quoi corriger en premier."""
import collections, datetime, json, re
from . import config


def compter(jours=3):
    """(depuis, {chaîne: Counter(statut)}, Counter(motif)) sur les vidéos écrites depuis `jours` jours."""
    lim = (datetime.date.today() - datetime.timedelta(days=jours)).isoformat()
    par, motifs = collections.defaultdict(collections.Counter), collections.Counter()
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        if f.parent.name[:10] < lim: continue
        v = json.loads(f.read_text()); s = v.get("statut") or "?"
        par[v.get("compte") or "?"][s] += 1
        if s == "rejete":
            m = re.sub(r"^contrôle auto : (contrôle( IA)? : )?(\(IA\) )?", "", v.get("rejet") or "sans motif")
            motifs[re.split(r"[:,(]", m)[0].strip()[:60]] += 1
    return lim, par, motifs


def bilan(jours=3):
    lim, par, motifs = compter(jours)
    lignes = [f"Bilan {jours} jours (depuis {lim})"]
    for c, n in sorted(par.items()):
        faites = n["envoyee"] + n["publiee"] + n["prete"]
        tot = faites + n["rejete"]
        lignes.append(f"- {c} : {faites} bonnes, {n['rejete']} jetées" + (f" ({100 * n['rejete'] // tot} % de rejet)" if tot else ""))
    lignes.append("Motifs : " + " ; ".join(f"{m} ×{k}" for m, k in motifs.most_common(6)))
    return "\n".join(lignes)
