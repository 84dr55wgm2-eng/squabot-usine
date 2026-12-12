"""Nuancier de titres (12/12, créateur : « demande à Gemini… un max d'exemples dans l'image ») : une grande planche par
chaîne (polices × matières, vignettes numérotées), déposée dans le Drive, et UNE question groupée dans la passerelle.
Les planches sont fabriquées à part et rangées dans le dépôt privé (data/essais/nuancier/<style>.jpg)."""
from . import config


def noms():
    """{identité visuelle: « Chaîne (niche) »}, lus dans les fiches et les thèmes (12/12 : la liste écrite à la main disait
    encore « Frigo Drama (cuisine) » et « WTF Club (insolite, animaux) » après le changement de niche)."""
    from . import niche
    out = {}
    for cid, c in sorted(config.comptes().items()):
        m = niche.marque(cid)
        if m and c.get("actif", True): out[m] = f"{c.get('nom') or cid} ({(config.themes().get(c.get('theme')) or {}).get('nom') or c.get('theme')})"
    return out

def envoyer():
    from . import passerelle
    d = config.RACINE / "data" / "essais" / "nuancier"
    e = passerelle._etat(); liens = []
    for st, nom in noms().items():
        f = d / f"{st}.jpg"
        if f.exists(): liens.append(f"{nom} : {passerelle.deposer(f, f'nuancier-{st}.jpg', e, 'image/jpeg')}")
    passerelle._sauver_etat(e)
    if not liens: print("  nuancier : aucune planche", flush=True); return 0
    texte = ((d / "question.txt").read_text().strip() + "\n" + "\n".join(liens))
    passerelle.ecrire(texte); print(f"  nuancier : {len(liens)} planche(s) déposée(s), question écrite", flush=True)
    return len(liens)
