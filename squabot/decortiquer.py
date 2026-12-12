"""Décortique une vidéo qui marche (Gemini la regarde vraiment : images, son, rythme, textes) et en tire un modèle
réutilisable par le cerveau. → data/analyse/modeles/<id>.md

    python -m squabot decortiquer <lien YouTube>"""
import json, os, re, urllib.request
from . import config, niche, recette

CONSIGNE = recette.texte("decortiquer.CONSIGNE")


def decortiquer(url):
    cle = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not cle: raise SystemExit("GEMINI_API_KEY absente")
    revus = ""
    try:                                   # « moments les plus revus » de YouTube : le public a déjà voté
        from .interet import heatmap_youtube
        hm = heatmap_youtube(url)
        if hm:
            top = sorted(hm, key=lambda p: -p[2])[:3]
            revus = ("\n\nDONNÉE YOUTUBE — moments les plus revus par le public : "
                     + ", ".join(f"{a:.0f}-{b:.0f} s ({v:.0%})" for a, b, v in sorted(top))
                     + ". Explique ce qui se passe à ces moments-là et pourquoi on les revoit (point 9).")
    except Exception as e:
        print("  heatmap :", e, flush=True)
    corps = {"contents": [{"parts": [{"file_data": {"file_uri": url, "mime_type": "video/*"}}, {"text": CONSIGNE + revus}]}]}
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
    f.write_text(f"# Modèle : {url}\n{revus.strip()}\n\n{texte}\n")
    print(texte)
    return f


# 12/12 (leçon niche-change-tout) : plus de liste figée de niches ici ; les requêtes du radar viennent du thème de chaque
# chaîne (requetes_par_chaine, champ radar ou mots_cles du thème).


def _yt(chemin, **q):
    import urllib.parse
    q["key"] = os.environ["YOUTUBE_API_KEY"]
    with urllib.request.urlopen(f"https://www.googleapis.com/youtube/v3/{chemin}?" + urllib.parse.urlencode(q), timeout=30) as r:
        return json.load(r)


def requetes_par_chaine():
    """12/12 (leçon niche-change-tout) : les requêtes du radar viennent du thème ACTUEL de chaque chaîne active (champ
    radar, sinon mots_cles), plus d'une liste figée dans le code (WTF Club cherchait encore des chats après être passée
    au multisport). Un thème sans requête est signalé par niche.audit()."""
    out = {}
    for cid, c in config.comptes().items():
        if c.get("actif") is False: continue
        q = niche.requetes(cid)
        if q: out[cid] = q
    return out


def chercher_viraux(par_chaine=7, jours=14):
    """Radar des Shorts « hors norme » de nos niches (méthode outlier de darkzOGx/youtube-automation-agent, MIT) :
    multiplicateur = vues de la vidéo ÷ vues moyennes par vidéo de SA chaîne. Une petite chaîne qui fait ×10 montre un
    FORMAT qui marche (reproductible) ; une grosse chaîne à sa moyenne ne montre que sa notoriété."""
    import datetime
    apres = (datetime.datetime.utcnow() - datetime.timedelta(days=jours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for compte, requetes in requetes_par_chaine().items():
        ids = []
        for q in requetes:
            try:
                r = _yt("search", part="id", q=q + " #shorts", type="video", videoDuration="short", order="viewCount",
                        regionCode="FR", relevanceLanguage="fr", publishedAfter=apres, maxResults=15)
                ids += [it["id"]["videoId"] for it in r.get("items", [])]
            except Exception as e:
                print("  recherche ratée :", q, e, flush=True)
        ids = list(dict.fromkeys(ids))
        stats = []
        for i in range(0, len(ids), 50):
            r = _yt("videos", part="statistics,contentDetails,snippet", id=",".join(ids[i:i + 50]))
            for it in r.get("items", []):
                stats.append({"id": it["id"], "titre": it["snippet"]["title"], "chaine": it["snippet"]["channelTitle"],
                              "chaine_id": it["snippet"]["channelId"], "publiee": it["snippet"].get("publishedAt", "")[:10],
                              "vues": int(it["statistics"].get("viewCount", 0)), "likes": int(it["statistics"].get("likeCount", 0)),
                              "commentaires": int(it["statistics"].get("commentCount", 0)), "duree": it["contentDetails"]["duration"]})
        chaines = list({x["chaine_id"] for x in stats})
        moy = {}
        for i in range(0, len(chaines), 50):
            try:
                for it in _yt("channels", part="statistics", id=",".join(chaines[i:i + 50])).get("items", []):
                    st = it["statistics"]
                    moy[it["id"]] = int(st.get("viewCount", 0)) / max(int(st.get("videoCount", 1)), 1)
            except Exception as e: print("  chaînes :", e, flush=True)
        for x in stats:
            x["multiplicateur"] = round(x["vues"] / max(moy.get(x["chaine_id"], x["vues"]), 1), 1)
            x["engagement"] = round(100 * (x["likes"] + 3 * x["commentaires"]) / max(x["vues"], 1), 1)
        stats = [x for x in stats if x["vues"] >= 20000]
        stats.sort(key=lambda x: -(min(x["multiplicateur"], 30) * (x["vues"] ** 0.5)))
        for x in stats: x["theme"] = niche.theme(compte)       # chaque trouvaille sait pour quelle niche elle a été cherchée
        out[compte] = stats[:par_chaine]
    return out


def radar_md(trouves):
    """data/analyse/radar.md : ce qui explose en ce moment dans nos niches (relu par le rédacteur)."""
    import datetime
    l = [f"# Radar des Shorts hors norme ({datetime.date.today():%d/%m/%Y})",
         "_Multiplicateur = vues ÷ moyenne de la chaîne. On copie le FORMAT, jamais le contenu._", ""]
    for compte, xs in trouves.items():
        l += [f"## {compte}", ""] + [f"- ×{x['multiplicateur']} · {x['vues']:,} vues · {x['engagement']} % engag. · « {x['titre']} » "
                                     f"({x['chaine']}, {x['publiee']}) https://youtube.com/shorts/{x['id']}" for x in xs] + [""]
    (config.RACINE / "data" / "analyse" / "radar.md").write_text("\n".join(l) + "\n")


def viraux(par_chaine=7):
    """Cherche les Shorts viraux de nos niches, les fait regarder par Gemini, puis en tire les recettes par chaîne
    → data/analyse/recettes.md (lu par le cerveau avant d'écrire)."""
    from .llm import demander
    dossier = config.RACINE / "data" / "analyse" / "modeles"
    trouves = chercher_viraux(par_chaine)
    (config.RACINE / "data" / "analyse" / "viraux.json").write_text(json.dumps(trouves, ensure_ascii=False, indent=1))
    radar_md(trouves)
    import datetime
    rec = config.RACINE / "data" / "analyse" / "recettes.md"
    a_jour = rec.exists() and all(f"# {c} — thème {niche.theme(c)}" in rec.read_text() for c in trouves)
    if datetime.date.today().weekday() != 0 and a_jour:                  # 12/12 : refaites aussi dès qu'une niche change
        print("radar mis à jour ; recettes refaites seulement le lundi (ménage Gemini)", flush=True); return
    resume = []
    for compte, liste in trouves.items():
        textes, nouveaux = [], 0
        for s in liste:
            f = dossier / f"{s['id']}.md"
            if not f.exists():
                if nouveaux >= 3: continue                # 3 vidéos regardées par niche et par passage, pas plus
                nouveaux += 1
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
        resume.append(f"# {compte} — thème {niche.theme(compte)}\n_(synthèse de {len(textes)} Shorts viraux, par {qui})_\n\n{txt}\n")
    if resume:
        (config.RACINE / "data" / "analyse" / "recettes.md").write_text(
            "# Recettes tirées des Shorts viraux de nos niches\n\nRelire avant d'écrire chaque vidéo.\n\n" + "\n".join(resume))
    print("\n".join(resume))
