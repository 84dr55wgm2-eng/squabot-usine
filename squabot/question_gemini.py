"""Questions libres à Gemini par la clé gratuite du bot (secours quand l'appli Gemini est à sa limite, créateur 15/12).

Claude dépose `organisation/questions/<id>.md` dans le dépôt privé ; l'atelier écrit `<id>-reponse.md` à côté.
Le journal public n'affiche que des nombres : ni la question ni la réponse.
"""
from pathlib import Path


def a_traiter(dossier):
    d = Path(dossier)
    if not d.exists():
        return []
    return [f for f in sorted(d.glob("*.md"))
            if not f.stem.endswith("-reponse") and not (d / f"{f.stem}-reponse.md").exists()]


def traiter(dossier, demander=None):
    if demander is None:
        from .llm import demander
    faits = echecs = 0
    for f in a_traiter(dossier):
        try:
            texte, modele = demander([{"role": "user", "content": f.read_text()}], max_tokens=8000,
                                     temperature=0.5, seulement="gemini/")
            (f.parent / f"{f.stem}-reponse.md").write_text(f"<!-- {modele} -->\n{texte}\n")
            faits += 1
        except Exception:
            echecs += 1
    return faits, echecs


if __name__ == "__main__":
    from . import config
    f, e = traiter(config.RACINE / "organisation" / "questions")
    print(f"réponses écrites : {f}, échecs : {e}")
