"""Nuancier de titres (12/12, créateur : « demande à Gemini… un max d'exemples dans l'image ») : une grande planche par
chaîne (polices × matières, vignettes numérotées), déposée dans le Drive, et UNE question groupée dans la passerelle.
Les planches sont fabriquées à part et rangées dans le dépôt privé (data/essais/nuancier/<style>.jpg)."""
from . import config

NOMS = {"ballon": "LE BALLON (foot)", "glitch": "Glitch2fou (jeux vidéo)", "wtf": "WTF Club (insolite, animaux)", "frigo": "Frigo Drama (cuisine)"}

def envoyer():
    from . import passerelle
    d = config.RACINE / "data" / "essais" / "nuancier"
    e = passerelle._etat(); liens = []
    for st, nom in NOMS.items():
        f = d / f"{st}.jpg"
        if f.exists(): liens.append(f"{nom} : {passerelle.deposer(f, f'nuancier-{st}.jpg', e, 'image/jpeg')}")
    passerelle._sauver_etat(e)
    if not liens: print("  nuancier : aucune planche", flush=True); return 0
    texte = ((d / "question.txt").read_text().strip() + "\n" + "\n".join(liens))
    passerelle.ecrire(texte); print(f"  nuancier : {len(liens)} planche(s) déposée(s), question écrite", flush=True)
    return len(liens)
