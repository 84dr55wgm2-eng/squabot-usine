"""Décortique une vidéo qui marche (Gemini la regarde vraiment : images, son, rythme, textes) et en tire un modèle
réutilisable par le cerveau. → data/analyse/modeles/<id>.md

    python -m squabot decortiquer <lien YouTube>"""
import json, os, re, urllib.request
from . import config

CONSIGNE = """Tu es un monteur expert de Shorts viraux. Regarde cette vidéo EN ENTIER (image et son) et réponds en français :
1. Résumé de l'histoire en 2 phrases, et pourquoi elle est originale.
2. L'accroche : les 3 premières secondes exactes (ce qu'on voit, ce qu'on entend, le texte à l'écran) et pourquoi ça retient.
3. La structure seconde par seconde (tableau : seconde, ce qu'on voit, ce qui est dit, texte à l'écran, effet de montage).
4. Le montage : durée moyenne d'un plan, transitions, zooms, effets sonores, musique (volume par rapport à la voix),
   sous-titres (taille, position, style, mots colorés), cadrage, filtres.
5. La voix : ton, débit (mots par seconde), émotion, pauses.
6. La fin : chute, boucle, appel à l'action.
7. Les 10 règles concrètes à copier pour faire des vidéos de ce niveau (format, pas le contenu).
8. Ce qu'il ne faut PAS copier (droits, contenu de l'auteur)."""


def decortiquer(url):
    cle = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not cle: raise SystemExit("GEMINI_API_KEY absente")
    corps = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}}, {"text": CONSIGNE}]}]}
    texte, erreurs = None, []
    for modele in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"):
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent?key={cle}",
                                     data=json.dumps(corps).encode(), headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                d = json.load(r)
            texte = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"]); break
        except Exception as e:
            erreurs.append(f"{modele} : {getattr(e, 'read', lambda: b'')()[:200]!r} {e}")
    if not texte: raise SystemExit("Gemini n'a pas pu regarder la vidéo : " + " | ".join(erreurs))
    vid = (re.search(r"(?:shorts/|v=|youtu\.be/)([\w-]{11})", url) or re.search(r"([\w-]{6,})$", url)).group(1)
    f = config.RACINE / "data" / "analyse" / "modeles" / f"{vid}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"# Modèle : {url}\n\n{texte}\n")
    print(texte)
    return f
