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


NICHES = {
    "wtfclub": ["animaux drôles", "chat drôle", "chien mignon", "vidéo insolite", "animal incroyable"],
    "story2fou": ["histoire vraie incroyable", "légende du football", "anecdote célébrité", "destin incroyable"],
    "glitch2fou": ["histoire jeu vidéo", "anecdote jeux vidéo", "record jeu vidéo", "secret jeu vidéo"],
}


def _yt(chemin, **q):
    import urllib.parse
    q["key"] = os.environ["YOUTUBE_API_KEY"]
    with urllib.request.urlopen(f"https://www.googleapis.com/youtube/v3/{chemin}?" + urllib.parse.urlencode(q), timeout=30) as r:
        return json.load(r)


def chercher_viraux(par_chaine=7, jours=45):
    """Shorts francophones les plus vus des derniers jours, par niche de chaque chaîne."""
    import datetime
    apres = (datetime.datetime.utcnow() - datetime.timedelta(days=jours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for compte, requetes in NICHES.items():
        ids = []
        for q in requetes:
            try:
                r = _yt("search", part="id", q=q + " #shorts", type="video", videoDuration="short", order="viewCount",
                        regionCode="FR", relevanceLanguage="fr", publishedAfter=apres, maxResults=10)
                ids += [it["id"]["videoId"] for it in r.get("items", [])]
            except Exception as e:
                print("  recherche ratée :", q, e, flush=True)
        ids = list(dict.fromkeys(ids))
        stats = []
        for i in range(0, len(ids), 50):
            r = _yt("videos", part="statistics,contentDetails,snippet", id=",".join(ids[i:i + 50]))
            for it in r.get("items", []):
                stats.append({"id": it["id"], "titre": it["snippet"]["title"], "chaine": it["snippet"]["channelTitle"],
                              "vues": int(it["statistics"].get("viewCount", 0)), "duree": it["contentDetails"]["duration"]})
        stats.sort(key=lambda s: -s["vues"])
        out[compte] = stats[:par_chaine]
    return out


def viraux(par_chaine=7):
    """Cherche les Shorts viraux de nos niches, les fait regarder par Gemini, puis en tire les recettes par chaîne
    → data/analyse/recettes.md (lu par le cerveau avant d'écrire)."""
    from .llm import demander
    dossier = config.RACINE / "data" / "analyse" / "modeles"
    trouves = chercher_viraux(par_chaine)
    (config.RACINE / "data" / "analyse" / "viraux.json").write_text(json.dumps(trouves, ensure_ascii=False, indent=1))
    resume = []
    for compte, liste in trouves.items():
        textes = []
        for s in liste:
            f = dossier / f"{s['id']}.md"
            if not f.exists():
                try: decortiquer(f"https://www.youtube.com/shorts/{s['id']}")
                except SystemExit as e: print("  ", s["id"], e, flush=True); continue
            textes.append(f"## {s['titre']} ({s['vues']:,} vues, {s['duree']}, {s['chaine']})\n" + f.read_text()[:6000])
        if not textes: continue
        txt, qui = demander([{"role": "user", "content":
            f"Voici l'analyse de {len(textes)} Shorts francophones très vus dans la niche de notre chaîne « {compte} ».\n"
            "Écris en français, court et concret, la RECETTE à appliquer à nos vidéos :\n"
            "1. Les 2 premières secondes : 5 modèles d'accroche (phrase exacte + image), tirés de ces vidéos.\n"
            "2. Durée idéale et rythme (secondes par plan, mots par seconde).\n"
            "3. Structure en temps (0-2 s, 2-10 s, …, fin) et comment faire boucler la fin sur le début.\n"
            "4. Sous-titres, sons, musique, voix.\n"
            "5. Les 10 règles à suivre, et les 5 erreurs à éviter.\n"
            "Ne recopie aucun contenu des auteurs, seulement le format.\n\n" + "\n\n".join(textes)[:60000]}],
            temperature=0.4, max_tokens=3000)
        resume.append(f"# {compte}\n_(synthèse de {len(textes)} Shorts viraux, par {qui})_\n\n{txt}\n")
    if resume:
        (config.RACINE / "data" / "analyse" / "recettes.md").write_text(
            "# Recettes tirées des Shorts viraux de nos niches\n\nRelire avant d'écrire chaque vidéo.\n\n" + "\n".join(resume))
    print("\n".join(resume))
