"""Veille 𝕏 : suit des comptes, garde les posts qui buzzent, télécharge leurs vidéos et photos.

Outil libre : gallery-dl (lecture des comptes, photos et vidéos). 𝕏 n'affiche les comptes qu'aux personnes
connectées : la session d'un compte secondaire est lue dans les secrets X_AUTH_TOKEN et X_CT0.

    python -m squabot x suivre            → data/x/<date>.json (posts récents des comptes suivis, notés)
    python -m squabot x telecharger <url> <dossier>   → vidéo ou photos du post dans <dossier>
"""
import datetime, json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path
import yaml
from . import config


def _conf():
    """Fichier de configuration gallery-dl avec la session 𝕏 (jamais écrit dans le dépôt)."""
    jeton, ct0 = os.environ.get("X_AUTH_TOKEN", "").strip(), os.environ.get("X_CT0", "").strip()
    if not jeton or not ct0:
        raise SystemExit("Session 𝕏 absente : ajouter les secrets X_AUTH_TOKEN et X_CT0.")
    c = {"extractor": {"twitter": {"cookies": {"auth_token": jeton, "ct0": ct0},
                                   "text-tweets": True, "retweets": False, "replies": False,
                                   "conversations": False, "videos": True,
                                   "ratelimit": "abort"}}}     # limite de 𝕏 atteinte : on passe, sans attendre des minutes
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False); json.dump(c, f); f.close()
    return f.name


def abonnements(moi, conf=None):
    """Comptes suivis par le compte secondaire du bot (sa liste « Abonnements » sur 𝕏)."""
    r = subprocess.run(["gallery-dl", "--config", conf or _conf(), "-j", f"https://x.com/{moi}/following"],
                       capture_output=True, text=True, timeout=300)
    pseudos = []
    try:
        for e in json.loads(r.stdout or "[]"):
            if isinstance(e, list) and len(e) >= 3 and e[0] == 6 and isinstance(e[2], dict):
                u = e[2]; core = u.get("core") or {}
                ps = core.get("screen_name") or (f"id:{u['rest_id']}" if u.get("rest_id") else "")
                bio = (u.get("profile_bio") or {}).get("description", "") if isinstance(u.get("profile_bio"), dict) else ""
                ab = (u.get("legacy") or {}).get("followers_count") or (u.get("relationship_counts") or {}).get("followers")
                if ps and ps != moi and ps not in [x["pseudo"] for x in pseudos]:
                    pseudos.append({"pseudo": ps, "nom": core.get("name", ""), "bio": bio, "abonnes": ab})
    except json.JSONDecodeError: pass
    if not pseudos: print(f"  abonnements de @{moi} illisibles ({(r.stderr.strip().splitlines() or ['?'])[-1][:160]})", flush=True)
    return pseudos


GROS_COMPTE = 100_000      # au-delà, on crédite le compte par son nom (gros créateur : il se reconnaîtrait)


def credit(pseudo):
    """Crédit affiché à l'écran pour un clip 𝕏 : « @pseudo sur X » pour les gros comptes, sinon juste « via 𝕏 »."""
    f = config.RACINE / "data" / "x" / "comptes.json"
    try: ab = (json.loads(f.read_text()).get(pseudo) or {}).get("abonnes")
    except (OSError, json.JSONDecodeError): ab = None
    return f"@{pseudo}" if ab and ab >= GROS_COMPTE else "via 𝕏"


# Catégories de veille en plus des thèmes de chaînes (pour ranger tout ce qui passe sur 𝕏 sans tout mélanger).
AUTRES = {
    "musique": "rap, musique, albums, clips, artistes, concerts, classements Spotify",
    "streaming": "Twitch, Kick, streamers, clips de live, drama entre streamers, événements en direct",
    "actualite": "actualité, politique, économie, société, informations du jour, alertes",
    "humour": "memes, humour, vidéos drôles, buzz absurde, trends",
    "people": "célébrités, télé-réalité, influenceurs, rumeurs, couples de stars",
    "football": "football, transferts, matchs, joueurs, Ligue 1, Ligue des champions",
}
# 12/12 (leçon mise-a-jour-sans-angle-mort) : les mots typiques de 𝕏 d'une niche vivent dans son thème (clé mots_x) ;
# la table d'ici oubliait les nouveaux thèmes (people-stars, streamers-influenceurs, multisport).
SEUIL = 0.30


def _modele():
    from fastembed import TextEmbedding
    return TextEmbedding("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")


def _vecteurs(m, textes):
    import numpy as np
    e = np.array(list(m.embed(textes))); return e / np.linalg.norm(e, axis=1, keepdims=True)


def categories():
    """{id: texte descriptif} : thèmes des chaînes + catégories de veille."""
    c = {}
    for tid, t in config.themes().items():
        c[tid] = f"{t.get('nom', tid)} : {t.get('mots_x', '')}. {t.get('description', '')} {' '.join(t.get('mots_cles', []))}"
    for k, v in AUTRES.items(): c.setdefault(k, f"{k} : {v}")
    return c


def classer(comptes, posts_par_compte, m=None):
    """Range chaque compte dans la catégorie la plus proche de sa bio et de ses derniers posts (multilingue)."""
    cats = categories(); ids = list(cats)
    m = m or _modele(); C = _vecteurs(m, [cats[i] for i in ids])
    for ps, info in comptes.items():
        if info.get("force"): continue
        import numpy as np
        textes = [p["texte"][:300].lower() for p in posts_par_compte.get(ps, []) if len(p.get("texte", "")) > 15][:15]
        textes += [f"{ps} {info.get('nom', '')}. {info.get('bio', '')}"] * 3
        if not textes: continue
        S = _vecteurs(m, textes) @ C.T                  # chaque post vote pour sa catégorie
        votes = np.zeros(len(ids))
        for ligne in S: votes[ligne.argmax()] += 1
        sc = votes / len(textes) * 0.5 + S.mean(0)       # majorité des posts + proximité moyenne
        ordre = sc.argsort()[::-1]
        info["theme"] = ids[ordre[0]] if sc[ordre[0]] >= SEUIL else "divers"
        info["score"] = round(float(sc[ordre[0]]), 3)
        info["votes"] = int(votes[ordre[0]])
        info["second"] = ids[ordre[1]]
    return comptes


def ranger_posts(posts, m=None, seuil=0.42):
    """Chaque post a son propre thème quand il est net (un compte rap qui parle de GTA 6 → jeux-video)."""
    cats = categories(); ids = list(cats)
    avec = [p for p in posts if len(p.get("texte", "")) > 20]
    if not avec: return
    m = m or _modele(); S = _vecteurs(m, [p["texte"][:300].lower() for p in avec]) @ _vecteurs(m, [cats[i] for i in ids]).T
    for p, ligne in zip(avec, S):
        if ligne.max() >= seuil: p["theme"] = ids[int(ligne.argmax())]


def comptes_suivis(conf=None):
    """{pseudo: info} : abonnements du compte du bot (data/x/comptes.json garde catégorie et dernière lecture).
    sources/x.yaml peut réserver des comptes à une chaîne : leur catégorie est alors le thème de la chaîne."""
    f = config.RACINE / "sources" / "x.yaml"
    c = yaml.safe_load(f.read_text()) if f.exists() else {}
    etat_f = config.RACINE / "data" / "x" / "comptes.json"
    etat = json.loads(etat_f.read_text()) if etat_f.exists() else {}
    moi = c.pop("compte_bot", None)
    if moi:
        for a in abonnements(moi, conf):
            if a["pseudo"] not in etat: etat[a["pseudo"]] = {"depuis": datetime.date.today().isoformat()}      # nouveau : à l'essai
            e = etat.setdefault(a["pseudo"], {}); e.update(nom=a["nom"], bio=a["bio"])
            if a.get("abonnes") is not None: e["abonnes"] = a["abonnes"]
    chaines = config.comptes()
    for chaine, pseudos in c.items():
        if chaine == "libres":          # 07/12 (créateur) : comptes partagés, lus sans être suivis, chaque post rangé à sa chaîne
            for ps in pseudos or []: etat.setdefault(ps, {})["partage_createur"] = True
            continue
        for ps in pseudos or []:
            e = etat.setdefault(ps, {}); e["force"] = True
            e["theme"] = (chaines.get(chaine) or {}).get("theme", chaine); e["chaine"] = chaine
    print(f"@{moi} : {len(etat)} comptes suivis", flush=True)
    return etat, etat_f


# 10/12 (le compte du bot suspendu par 𝕏 vers 22 h, heure de Paris : veille à 0 post, clips refusés au téléchargement) :
# l'usine doit le SAVOIR. Sans cet état, le rédacteur continuait d'écrire sur des clips 𝕏 que la fabrique ne peut plus
# télécharger : vidéos montées sans image, jetées par le contrôle, créneau réécrit, et ainsi de suite (gaspillage).
# On ne contourne pas la suspension : la décision (appel, autre source) revient au créateur.
REFUS_COMPTE = re.compile(r"suspended|DenySuspendedUsers|account is (temporarily )?locked|Could not authenticate you", re.I)
PANNE_OUBLI_H = 3                         # sans nouvelle preuve depuis 3 h, on ne suppose plus la panne


def _f_compte(): return config.RACINE / "data" / "x" / "compte.json"


def noter_compte(ok, motif=""):
    """Ce que 𝕏 vient de répondre au compte du bot : refus (suspension, verrou) ou lecture réussie."""
    f = _f_compte()
    try: e = json.loads(f.read_text())
    except Exception: e = {}
    mnt = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
    if ok:
        if not e.get("ko"): return
        e = {"ko": False, "retour": mnt, "panne_du": e.get("depuis")}
        print(f"  source 𝕏 de retour (en panne depuis {e['panne_du']} UTC)", flush=True)
    else:
        if not e.get("ko"):
            e = {"ko": True, "depuis": mnt, "motif": str(motif)[:200]}
            print(f"  SOURCE 𝕏 EN PANNE : {e['motif']}", flush=True)
        e["vu"] = mnt
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(e, ensure_ascii=False, indent=1) + "\n")


def compte_ko():
    """La source 𝕏 est-elle en panne (compte suspendu ou verrouillé) ? → {"depuis", "motif", "vu"} (heures UTC) ou None."""
    try: e = json.loads(_f_compte().read_text())
    except Exception: return None
    if not e.get("ko"): return None
    try:
        vu = datetime.datetime.strptime(e.get("vu") or e["depuis"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
        if datetime.datetime.now(datetime.timezone.utc) - vu > datetime.timedelta(hours=PANNE_OUBLI_H): return None
    except Exception: return None
    return e


_LECTURES = {"vides": 0, "pleines": 0}    # comptes lus dans ce passage : 25 comptes vides d'affilée et aucun plein = source en panne


def _refus_dans(sortie):
    """gallery-dl range aussi ses erreurs dans sa sortie JSON (entrées de type -1) : y lire un refus du compte, sans jamais
    le chercher dans le texte des posts (un post peut parler d'un joueur « suspended »)."""
    try:
        for e in json.loads(sortie or "[]"):
            if isinstance(e, list) and e and e[0] == -1:
                m = REFUS_COMPTE.search(json.dumps(e, ensure_ascii=False))
                if m: return m.group(0)
    except Exception: pass
    return None


def _compter_lecture(n_posts, refus=None):
    if n_posts and not refus: _LECTURES["pleines"] += 1; noter_compte(True)
    elif not n_posts:
        _LECTURES["vides"] += 1
        if _LECTURES["vides"] >= 25 and not _LECTURES["pleines"]: noter_compte(False, "aucun post lu sur 25 comptes d'affilée")


def est_x(url):
    return bool(re.search(r"//(www\.|mobile\.)?(x|twitter)\.com/", str(url or "")))


def clip_perdu(url, panne=None):
    """12/12 (leçon panne-x-sans-clips-x) : pendant la panne 𝕏, un clip 𝕏 ne se télécharge plus ; il reste utilisable
    seulement s'il est déjà dans la réserve (rangé avant la suspension). True = ne pas l'utiliser."""
    if not est_x(url): return False
    if panne is None: panne = compte_ko()
    if not panne: return False
    if sans_compte_prouve(): return False          # 12/12 : le fichier public se télécharge sans compte (prouvé sur un atelier)
    from . import reserve
    return not reserve.contient(url)


def lire_compte(pseudo, n=25, conf=None):
    """Derniers posts d'un compte : texte, date, stats, médias."""
    conf = conf or _conf()
    r = subprocess.run(["gallery-dl", "--config", conf, "-j", "--range", f"1-{n}", f"https://x.com/{pseudo}/tweets"],
                       capture_output=True, text=True, timeout=300)
    refus = (REFUS_COMPTE.search(r.stderr or "") or [None])[0] or _refus_dans(r.stdout)
    if refus: noter_compte(False, refus + " (lecture d'un compte)")
    if r.returncode not in (0, 4) or not r.stdout.strip():
        print(f"  @{pseudo} : lecture impossible ({(r.stderr.strip().splitlines() or ['?'])[-1][:160]})", flush=True)
        _compter_lecture(0, refus); return []
    posts = {}
    for entree in json.loads(r.stdout):
        if not isinstance(entree, list) or len(entree) < 2: continue
        m = entree[-1] if isinstance(entree[-1], dict) else {}
        tid = str(m.get("tweet_id") or "")
        if not tid: continue
        p = posts.setdefault(tid, {
            "id": tid, "compte": (m.get("author") or {}).get("name", pseudo), "url": f"https://x.com/{(m.get('author') or {}).get('name', 'i')}/status/{tid}",
            "date": str(m.get("date", "")), "texte": m.get("content", ""), "langue": m.get("lang", ""),
            "likes": m.get("favorite_count", 0), "reposts": m.get("retweet_count", 0),
            "reponses": m.get("reply_count", 0), "vues": m.get("view_count", 0), "medias": []})
        if entree[0] == 3 and isinstance(entree[1], str):          # 3 = un fichier (photo ou vidéo)
            p["medias"].append({"type": "video" if m.get("extension") == "mp4" else "photo",
                                "url": entree[1], "duree": m.get("duration")})
    _compter_lecture(len(posts), refus)
    return list(posts.values())


def chercher(requete, n=40, conf=None, depuis=None):
    """Recherche 𝕏 (posts populaires avec vidéo) : clips d'un match, d'un concert, d'une déclaration.
    → posts au format de lire_compte, triés par likes."""
    import urllib.parse
    conf = conf or _conf()
    q = urllib.parse.quote(f"{requete} filter:native_video" + (f" since:{depuis}" if depuis else ""))
    r = subprocess.run(["gallery-dl", "--config", conf, "-j", "--range", f"1-{n}", f"https://x.com/search?q={q}&f=top"],
                       capture_output=True, text=True, timeout=300)
    refus = (REFUS_COMPTE.search(r.stderr or "") or [None])[0] or _refus_dans(r.stdout)
    if refus: noter_compte(False, refus + " (recherche)")
    if not r.stdout.strip():
        print(f"  recherche 𝕏 « {requete} » : rien ({(r.stderr.strip().splitlines() or ['?'])[-1][:160]})", flush=True)
        return []
    posts = {}
    for entree in json.loads(r.stdout):
        if not isinstance(entree, list) or len(entree) < 2: continue
        m = entree[-1] if isinstance(entree[-1], dict) else {}
        tid = str(m.get("tweet_id") or "")
        if not tid: continue
        nom = (m.get("author") or {}).get("name", "i")
        p = posts.setdefault(tid, {"id": tid, "compte": nom, "url": f"https://x.com/{nom}/status/{tid}",
                                   "date": str(m.get("date", "")), "texte": m.get("content", ""),
                                   "likes": m.get("favorite_count", 0), "vues": m.get("view_count", 0), "medias": []})
        if entree[0] == 3 and isinstance(entree[1], str):
            p["medias"].append({"type": "video" if m.get("extension") == "mp4" else "photo", "url": entree[1],
                                "duree": m.get("duration")})
    out = [p for p in posts.values() if any(x["type"] == "video" for x in p["medias"])]
    if not out:                      # diagnostic : ce que 𝕏 a renvoyé
        sortes = {}
        for e in json.loads(r.stdout):
            if isinstance(e, list) and e:
                k = f"{e[0]}:{(e[-1] or {}).get('extension', '-') if isinstance(e[-1], dict) else '-'}"
                sortes[k] = sortes.get(k, 0) + 1
        print(f"  recherche 𝕏 « {requete} » : {len(posts)} post(s), aucun avec vidéo ; entrées {sortes} ; "
              f"{(r.stderr.strip().splitlines() or [''])[-1][:200]}", flush=True)
    return sorted(out, key=lambda p: -(p.get("likes") or 0))


def noter(p):
    """Buzz : interactions rapportées à l'âge du post (les vidéos comptent double pour nos montages)."""
    try: age = max(1, (datetime.datetime.utcnow() - datetime.datetime.fromisoformat(p["date"][:19])).total_seconds() / 3600)
    except (ValueError, KeyError, TypeError): age = 24
    n = lambda k: p.get(k) or 0            # 11/12 : un post sans compteur (clé absente ou vide) ne fait plus tomber la veille
    inter = n("likes") + 3 * n("reposts") + 2 * n("reponses") + n("vues") / 100
    medias = p.get("medias") or []
    bonus = 2 if any(m.get("type") == "video" for m in medias) else 1.3 if medias else 1
    return round(inter / age ** 0.8 * bonus, 1)


def rendement():
    """{pseudo en minuscules: nombre de vidéos faites avec un clip de ce compte} (lu dans les fiches des vidéos)."""
    n = {}
    for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
        try: t = f.read_text()
        except OSError: continue
        for ps in set(re.findall(r"x\.com/([A-Za-z0-9_]+)/status", t)): n[ps.lower()] = n.get(ps.lower(), 0) + 1
    return n


ESSAI_JOURS = 5      # 11/12 : mesuré sur nos 145 comptes — dans les catégories utiles, 9 comptes sur 10 ne restent jamais plus de 5 jours sans poster


def delai_compte(clips, age_jours=99, theme=None):
    """Heures entre deux lectures d'un compte (11/12, créateur : « 14 jours c'est trop long, on utilise les quotas ailleurs »).
    3 h s'il nous a donné 8 clips ou plus, 6 h s'il en a donné au moins un ; un compte nouveau est à l'essai 5 jours
    (6 h) ; passé ce délai sans un seul clip retenu, il est mis en veille : relu une fois par semaine, pour revenir s'il
    change. La veille d'outils reste à une fois par jour (elle ne sert pas aux clips)."""
    if theme == "veille_outils": return 24
    if clips >= 8: return 3
    if clips >= 1 or age_jours < ESSAI_JOURS: return 6
    return 168


def a_relire(etat, par_passage, maintenant=None, rend=None):
    """Comptes à relire à ce passage : ceux dont le délai est dépassé, les plus en retard d'abord, par_passage au plus."""
    maintenant = maintenant or datetime.datetime.utcnow()
    rend = rendement() if rend is None else rend
    retard = {}
    for ps, e in etat.items():
        try: age = (maintenant - datetime.datetime.fromisoformat(e.get("lu_le") or "2000-01-01")).total_seconds() / 3600
        except ValueError: age = 1e6
        try: connu = (maintenant - datetime.datetime.fromisoformat(e["depuis"])).total_seconds() / 86400 if e.get("depuis") else 99
        except ValueError: connu = 99
        r = age / delai_compte(rend.get(ps.lower(), 0), connu, e.get("theme"))
        if r >= 1: retard[ps] = r
    return sorted(retard, key=lambda p: -retard[p])[:par_passage]


def suivre(par_passage=int(os.environ.get("SQUABOT_X_PAR_PASSAGE", 20))):     # 11/12 : 60 comptes par passage ont coûté le compte ; 20 au plus, selon le rendement
    """Lit les comptes les moins récemment lus (par_passage à chaque fois : prudence avec 𝕏), les classe, note les posts.
    12/12 : d'abord les fils publics, sans compte (fils) ; compte du bot en panne → on s'arrête là, sans le solliciter."""
    try: fils()
    except Exception as e: print("  fils 𝕏 (sans compte) :", str(e)[:160], flush=True)
    if compte_ko():
        print("  compte 𝕏 en panne : aucune lecture avec lui, les fils publics suffisent", flush=True)
        return []
    conf = _conf()
    etat, etat_f = comptes_suivis(conf)
    a_lire = a_relire(etat, par_passage)
    # 11/12 (calendrier des matchs) : pendant un match suivi, les comptes réservés aux chaînes « calendrier » (ceux qui
    # postent les clips du match) sont lus d'abord, même s'ils ont été lus il y a une heure. Le NOMBRE de lectures par
    # passage ne change pas : on ménage le compte, on choisit mieux.
    try:
        from . import calendrier
        if calendrier.en_cours():
            chaines = {cid for cid, c in config.comptes().items() if c.get("calendrier") and c.get("actif", True)}
            devant = [ps for ps, e in etat.items() if e.get("chaine") in chaines][:max(1, par_passage // 2)]
            a_lire = (devant + [ps for ps in a_lire if ps not in devant])[:par_passage]
            print(f"  match suivi en cours : {len(devant)} compte(s) de foot lus d'abord", flush=True)
    except Exception as e: print("  calendrier illisible :", str(e)[:80], flush=True)
    lus = {}
    for ps in a_lire:
        try:
            posts = lire_compte(ps, n=20, conf=conf)
        except Exception as e:                          # compte bloqué ou trop lent : on le reprendra au passage suivant
            print(f"  @{ps} : passé ({str(e)[:80]})", flush=True); continue
        etat[ps]["lu_le"] = datetime.datetime.utcnow().isoformat(timespec="minutes")
        lus[ps] = posts
        print(f"  @{ps} : {len(posts)} posts, {sum(1 for p in posts if p['medias'])} avec médias", flush=True)
    try:
        m = _modele(); classer({p: etat[p] for p in lus}, lus, m)
        ranger_posts([q for l in lus.values() for q in l], m)
    except Exception as e: print("  classement impossible :", e, flush=True)
    sortie = config.RACINE / "data" / "x" / f"{datetime.date.today()}.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    tout = {p["id"]: p for p in (json.loads(sortie.read_text()) if sortie.exists() else [])}
    for ps, posts in lus.items():
        for p in posts:
            p["theme_compte"] = etat[ps].get("theme", "divers")
            if etat[ps].get("force") or not p.get("theme"): p["theme"] = p["theme_compte"]
            p["buzz"] = noter(p)
            if etat[ps].get("chaine"): p["chaine"] = etat[ps]["chaine"]
            tout[p["id"]] = p
    # 07/12 (créateur : « que le bot cherche lui-même des vidéos d'animaux sur 𝕏 ») : un thème peut lister ses propres
    # recherches (recherches_x) ; 2 par passage, à tour de rôle, posts des 3 derniers jours, rangés pour sa chaîne
    for cid, c in config.comptes().items():
        th = config.themes().get(c.get("theme"), {}) or {}
        qs = th.get("recherches_x") or []
        if not c.get("actif", True) or not qs: continue
        k = int(datetime.datetime.utcnow().timestamp() // 3600) % len(qs)
        for q in (qs + qs)[k:k + 2]:
            try: trouves = chercher(q, 25, conf=conf, depuis=f"{datetime.date.today() - datetime.timedelta(days=3)}")
            except Exception as e: print(f"  recherche « {q} » : {str(e)[:80]}", flush=True); continue
            for p in trouves:
                p.update(theme=c.get("theme"), chaine=cid, theme_compte=c.get("theme"), buzz=noter(p))
                tout.setdefault(p["id"], p)
            print(f"  recherche {cid} « {q} » : {len(trouves)} post(s)", flush=True)
    tout = sorted(tout.values(), key=lambda p: -p["buzz"])
    sortie.write_text(json.dumps(tout, ensure_ascii=False, indent=1))
    etat_f.write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True))
    par = {}
    for ps in lus: par.setdefault(etat[ps].get("theme", "divers"), []).append(ps)
    for th, l in sorted(par.items()): print(f"  {th} : {', '.join('@' + x for x in l)}", flush=True)
    print(f"{len(tout)} posts → {sortie}", flush=True)
    return tout


def _dimensions(mp4):
    """(largeur, hauteur) d'une vidéo ; (0, 0) si illisible."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                        str(mp4)], capture_output=True, text=True)
    try: l, h = (int(v) for v in r.stdout.strip().split(",")[:2]); return l, h
    except ValueError: return 0, 0


def _qualite(mp4):
    """(hauteur, débit vidéo) d'un fichier : pour garder la meilleure version d'une vidéo."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height,bit_rate:format=bit_rate",
                        "-of", "json", str(mp4)], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout); st = (d.get("streams") or [{}])[0]
        return int(st.get("height") or 0), int(st.get("bit_rate") or (d.get("format") or {}).get("bit_rate") or 0)
    except (ValueError, json.JSONDecodeError): return 0, 0


def normaliser(mp4, cote_max=3840):
    """08/12 (créateur : « lire n'importe quel format, même de la 8K, de façon sécuritaire » ; leçon ffmpeg-fige) :
    une source exotique est convertie UNE fois en format de montage standard : plus grand côté ≤ 3840 (4K, assez pour
    recadrer en vertical net), H.264 yuv420p 8 bits, au plus 60 images/s à cadence fixe, HDR ramené en SDR. Une source
    déjà standard n'est pas touchée (aucune perte). Délai borné : si la conversion coince, l'original reste."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,width,height,pix_fmt,avg_frame_rate,r_frame_rate,color_transfer", "-of", "json", str(mp4)],
                       capture_output=True, text=True, timeout=60)
    try: st = (json.loads(r.stdout).get("streams") or [{}])[0]
    except (ValueError, json.JSONDecodeError): return False
    def ips(x):
        try: a, b = str(x or "0/1").split("/"); return float(a) / float(b or 1)
        except (ValueError, ZeroDivisionError): return 0.0
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    hdr = st.get("color_transfer") in ("smpte2084", "arib-std-b67")
    vfr = abs(ips(st.get("avg_frame_rate")) - ips(st.get("r_frame_rate"))) > 0.5
    trop_grand, trop_rapide = max(w, h) > cote_max, ips(st.get("r_frame_rate")) > 61
    exotique = st.get("codec_name") != "h264" or st.get("pix_fmt") not in ("yuv420p", "yuvj420p")
    if not (trop_grand or trop_rapide or hdr or vfr or exotique): return False
    vf = []
    if trop_grand: vf.append(f"scale='if(gt(iw,ih),{cote_max},-2)':'if(gt(iw,ih),-2,{cote_max})':flags=lanczos")
    if hdr: vf.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")
    vf += ["fps=" + ("60" if trop_rapide or ips(st.get("r_frame_rate")) > 31 else "30"), "format=yuv420p"]
    tmp = Path(mp4).with_name(Path(mp4).stem + "_norm.mp4")
    for filtre in ([",".join(vf)] + ([",".join(x for x in vf if not x.startswith("zscale"))] if hdr else [])):
        try:
            r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", filtre, "-c:v", "libx264",
                                "-preset", "fast", "-crf", "16", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)],
                               capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired: r = subprocess.CompletedProcess([], 1, "", "délai dépassé")
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000:
            tmp.replace(mp4)
            print(f"  vidéo {Path(mp4).name} normalisée ({st.get('codec_name')} {w}×{h}"
                  f"{' HDR' if hdr else ''}{' cadence variable' if vfr else ''} → H.264)", flush=True)
            return True
    tmp.unlink(missing_ok=True); print(f"  vidéo {Path(mp4).name} : normalisation ratée, original gardé", flush=True)
    return False


def _cookies_netscape():
    jeton, ct0 = os.environ.get("X_AUTH_TOKEN", "").strip(), os.environ.get("X_CT0", "").strip()
    f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
    f.write("# Netscape HTTP Cookie File\n")
    for dom in (".x.com", ".twitter.com"):
        f.write(f"{dom}\tTRUE\t/\tTRUE\t2147483647\tauth_token\t{jeton}\n{dom}\tTRUE\t/\tTRUE\t2147483647\tct0\t{ct0}\n")
    f.close(); return f.name


MIN_COTE = 480


def trop_faible(mp4):
    """Vrai si le petit côté de la vidéo fait moins de MIN_COTE pixels (source pixelisée, refilmée, recompressée)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(mp4)], capture_output=True, text=True)
    try: w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
    except ValueError: return False
    return min(w, h) < MIN_COTE


_INDEX_MEDIAS = [None]


def lien_direct(url, fichiers=12):
    """12/12 (𝕏 sans compte) : adresse publique du fichier vidéo d'un post 𝕏 (serveur video.twimg.com), relevée par la
    veille avant la suspension (data/x/<jour>.json) → [adresses] ; [] si inconnue."""
    tid = str(url or "").rstrip("/").split("/")[-1].split("?")[0]
    if _INDEX_MEDIAS[0] is None:
        idx = {}
        for f in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-fichiers:]:
            try: posts = json.loads(f.read_text())
            except Exception: continue
            for p in posts:
                if p.get("reseau"): continue
                v = [m["url"] for m in p.get("medias") or [] if m.get("type") == "video" and "video.twimg.com" in str(m.get("url"))]
                if v: idx[str(p.get("id"))] = v
        _INDEX_MEDIAS[0] = idx
    return list(_INDEX_MEDIAS[0].get(tid, []))


FX_API = "https://api.fxtwitter.com/2/status/"
_FX = {}


def fx_post(url):
    """12/12 (Chat, demande 18, piste M : FxEmbed, MIT, interface publique sans inscription ni compte) : un post 𝕏 PUBLIC →
    texte, compteurs à jour (likes, vues, réponses, partages), date et adresses directes de ses vidéos (meilleur débit
    d'abord). Vérifié le 12/12 : un post rend 4 qualités (jusqu'à 1280×720) ; la lecture des profils, elle, ne marche
    pas (3 comptes sur 4 « introuvables ») : FxEmbed sert à ENRICHIR et TÉLÉCHARGER un post trouvé ailleurs, pas à
    découvrir. Un appel par post, gardé en mémoire pour la passe. None si le service ne répond pas."""
    import urllib.request
    tid = re.sub(r"\D", "", str(url).rstrip("/").split("/status/")[-1].split("/")[0].split("?")[0])
    if not tid: return None
    if tid in _FX: return _FX[tid]
    try:
        req = urllib.request.Request(FX_API + tid, headers={"User-Agent": "Mozilla/5.0 (compatible; squabot)"})
        with urllib.request.urlopen(req, timeout=25) as r: d = json.loads(r.read().decode())
        st = d.get("status") or d.get("tweet") or {}
        if not isinstance(st, dict) or not st.get("id"): raise ValueError("pas de post")
    except Exception as e:
        print(f"  FxEmbed : pas de réponse ({type(e).__name__})", flush=True); _FX[tid] = None; return None
    vids = []
    for v in ((st.get("media") or {}).get("videos") or []):
        fs = [f for f in (v.get("formats") or v.get("variants") or []) if isinstance(f, dict)
              and str(f.get("url", "")).startswith("https://video.twimg.com/") and ".mp4" in str(f.get("url"))]
        fs.sort(key=lambda f: -(f.get("bitrate") or 0))
        liens = [f["url"] for f in fs] or ([v["url"]] if str(v.get("url", "")).startswith("https://video.twimg.com/") else [])
        if liens: vids.append({"liens": liens, "largeur": v.get("width"), "hauteur": v.get("height"), "duree": v.get("duration")})
    _FX[tid] = {"id": tid, "texte": st.get("text") or "", "likes": st.get("likes"), "vues": st.get("views"),
                "reponses": st.get("replies"), "partages": st.get("reposts"), "date": st.get("created_at"), "videos": vids}
    return _FX[tid]


def _prendre(lien, cible):
    """Télécharge une adresse publique de vidéo ; garde le fichier s'il pèse plus de 50 ko. → True si gardé."""
    import urllib.request
    try:
        req = urllib.request.Request(lien, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(cible, "wb") as out: shutil.copyfileobj(r, out)
        if cible.stat().st_size > 50_000: return True
    except Exception as e:
        print(f"  adresse directe refusée ({type(e).__name__})", flush=True)
    cible.unlink(missing_ok=True)
    return False


def sans_compte(url, dossier):
    """12/12 (créateur : « trouve un moyen de les télécharger ») : compte 𝕏 suspendu → le fichier vidéo d'un post PUBLIC
    sans aucun compte ni cookie : 1) l'adresse directe déjà relevée par la veille (serveur public video.twimg.com) ;
    2) les adresses directes données par FxEmbed (interface publique, demande 18 de Chat) ;
    3) yt-dlp par le service public d'intégration des posts (celui des tweets affichés sur les sites : api=syndication).
    Le journal (public) ne dit que le nombre de fichiers. → [fichiers mp4]."""
    import urllib.request
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    tid = re.sub(r"\D", "", str(url).rstrip("/").split("/status/")[-1].split("/")[0].split("?")[0]) or "clip"
    sortie = []
    for k, lien in enumerate(lien_direct(url), 1):
        cible = dossier / f"{tid}_{k}.mp4"
        if _prendre(lien, cible): sortie.append(cible)
    if sortie:
        print(f"  𝕏 sans compte : {len(sortie)} vidéo(s) prise(s) à l'adresse publique", flush=True)
        return [str(f) for f in sortie]
    # 12/12 (Chat, piste M) : post trouvé hors de notre veille (recherche Monid, lien du créateur) → FxEmbed donne ses
    # adresses directes ; le meilleur débit d'abord, le suivant si le premier est refusé
    for k, v in enumerate((fx_post(url) or {}).get("videos") or [], 1):
        cible = dossier / f"{tid}_{k}.mp4"
        if any(_prendre(lien, cible) for lien in v["liens"][:3]): sortie.append(cible)
    if sortie:
        print(f"  𝕏 sans compte : {len(sortie)} vidéo(s) par FxEmbed (interface publique)", flush=True)
        return [str(f) for f in sortie]
    tmp = Path(tempfile.mkdtemp())
    try:
        r = subprocess.run(["yt-dlp", "--extractor-args", "twitter:api=syndication", "-f", "bv*+ba/b", "--merge-output-format", "mp4",
                            "-o", str(tmp / "%(autonumber)s.%(ext)s"), "--yes-playlist", "--quiet", "--no-warnings", url],
                           capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        r = subprocess.CompletedProcess([], 1, "", "délai dépassé")
    for k, f in enumerate(sorted(tmp.glob("*.mp4")), 1):
        cible = dossier / f"{tid}_{k}.mp4"; shutil.move(str(f), cible); sortie.append(cible)
    print(f"  𝕏 sans compte (intégration publique) : {len(sortie)} vidéo(s)"
          + ("" if sortie else f", yt-dlp : {(r.stderr or '').strip().splitlines()[-1][-120:] if (r.stderr or '').strip() else 'rien'}"), flush=True)
    return [str(f) for f in sortie]


def sans_compte_prouve():
    """L'essai sur un atelier (essai_sans_compte) a-t-il réellement téléchargé un clip 𝕏 sans compte ? Tant que non, un
    clip 𝕏 hors réserve reste « perdu » pendant la panne (on n'écrit pas sur une promesse)."""
    try: return bool(json.loads((config.RACINE / "data" / "analyse" / "monid" / "x_sans_compte.json").read_text()).get("ok"))
    except Exception: return False


FILS_PUBLICS = {                 # 12/12 (Chat : FxEmbed v2 documente les posts d'un profil et des flux RSS) — sans compte
    "fxembed-statuses": "https://api.fxtwitter.com/2/profile/{h}/statuses",
    "fxembed-rss": "https://fxtwitter.com/{h}/feed.xml",
    "fxembed-rss-medias": "https://fxtwitter.com/{h}/media.xml",
    "integration-publique": "https://syndication.twitter.com/srv/timeline-profile/screen-name/{h}",
}


def essai_fils(comptes=None, portes=("fxembed-rss-medias", "fxembed-statuses")):
    """Teste, depuis l'atelier, chaque porte publique qui LISTE les posts récents d'un compte 𝕏 sans compte à nous :
    code HTTP, nombre de posts trouvés, date du plus récent.
    12/12 (1er essai : seul media.xml de @FabrizioRomano a répondu, 90 posts) : tous les comptes suivis sont essayés,
    une requête par seconde ; bilan dans data/analyse/monid/x_fils.json (dépôt privé) et un exemple de réponse gardé
    pour écrire la lecture."""
    import urllib.request, time
    if not comptes:
        conf = yaml.safe_load((config.RACINE / "sources" / "x.yaml").read_text()) or {}
        comptes = list(dict.fromkeys(h for k, l in conf.items() if isinstance(l, list) for h in l if isinstance(h, str)))
    bilan = {"le": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "portes": {}, "exemple": {}}
    for nom in portes:
        modele = FILS_PUBLICS[nom]; ok = []
        for h in comptes:
            url = modele.format(h=h)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; squabot-essai)"})
                with urllib.request.urlopen(req, timeout=30) as r: code, corps = r.status, r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e: code, corps = e.code, ""
            except Exception as e: code, corps = type(e).__name__, ""
            n = len(re.findall(r"<item>|\"id_str\"\s*:|\"tweet\"\s*:\s*\{|\"url\"\s*:\s*\"https://(?:x|twitter)\.com/[^/\"]+/status/", corps))
            dates = re.findall(r"<pubDate>([^<]+)</pubDate>|\"created_at\"\s*:\s*\"([^\"]+)\"", corps)
            recent = next((a or b for a, b in dates), "") if dates else ""
            print(f"{nom:22} {h:18} {code!s:>5}  {n:3} posts  {len(corps):7} octets  plus récent : {recent[:31]}", flush=True)
            if n:
                ok.append({"compte": h, "posts": n, "recent": recent[:31]})
                bilan["exemple"].setdefault(nom, corps[:20000])
            time.sleep(1.0)
        bilan["portes"][nom] = {"essayes": len(comptes), "repondent": ok}
        print(f"{nom} : {len(ok)} compte(s) sur {len(comptes)} répondent", flush=True)
    f = config.RACINE / "data" / "analyse" / "monid" / "x_fils.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    return bilan


def essai_sans_compte(n=2):
    """Preuve sur un atelier GitHub : n clips 𝕏 de la veille téléchargés sans compte (adresse directe, puis intégration
    publique seule). Journal : nombres seulement ; bilan dans data/analyse/monid/x_sans_compte.json (dépôt privé)."""
    posts = []
    for f in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-3:]:
        try: posts += [p for p in json.loads(f.read_text()) if not p.get("reseau")]
        except Exception: pass
    videos = list({p["id"]: p for p in posts if any(m.get("type") == "video" and 4 <= (m.get("duree") or 0) <= 60
                                                for m in p.get("medias") or [])}.values())
    videos.sort(key=lambda p: -(p.get("likes") or 0))
    bilan = {"le": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "direct": [], "integration": []}
    for k, p in enumerate(videos[:n], 1):
        d = Path(tempfile.mkdtemp())
        f = sans_compte(p["url"], d)
        ligne = {"id": p["id"], "ok": bool(f)}
        if f: ligne["hauteur"] = _dimensions(f[0])[1]; ligne["octets"] = Path(f[0]).stat().st_size
        bilan["direct"].append(ligne)
        print(f"  adresse directe n° {k} : " + (f"{ligne['hauteur']}p, {ligne['octets'] // 1000} ko" if f else "rien"), flush=True)
    for k, p in enumerate(videos[n:2 * n], 1):            # l'intégration publique seule (sans l'adresse relevée)
        d = Path(tempfile.mkdtemp())
        _INDEX_MEDIAS[0] = {**(_INDEX_MEDIAS[0] or {}), str(p["id"]): []}
        f = sans_compte(p["url"], d)
        ligne = {"id": p["id"], "ok": bool(f)}
        if f: ligne["hauteur"] = _dimensions(f[0])[1]; ligne["octets"] = Path(f[0]).stat().st_size
        bilan["integration"].append(ligne)
        print(f"  intégration publique n° {k} : " + (f"{ligne['hauteur']}p, {ligne['octets'] // 1000} ko" if f else "rien"), flush=True)
    try:                                                 # la recherche gratuite de Monid (une seule, journal : nombres)
        from . import monid
        r = monid.x_chercher("football", apres=(datetime.date.today() - datetime.timedelta(days=2)).isoformat(), n=10)
        bilan["recherche_monid"] = {"gardes": len(r), "avec_date": sum(1 for p in r if p.get("date")), "telecharges": 0}
        for p in r[:3]:                                  # et les clips trouvés ainsi, téléchargés sans compte
            if sans_compte(p["url"], Path(tempfile.mkdtemp())): bilan["recherche_monid"]["telecharges"] += 1
    except Exception as e:
        bilan["recherche_monid"] = {"erreur": type(e).__name__}
    bilan["ok"] = any(l["ok"] for l in bilan["direct"] + bilan["integration"])
    f = config.RACINE / "data" / "analyse" / "monid" / "x_sans_compte.json"
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    print(f"  𝕏 sans compte : {'prouvé' if bilan['ok'] else 'pas prouvé'}", flush=True)
    return bilan


# 12/12 (essai fils-x sur un atelier : 70 comptes suivis sur 73 répondent, 90 posts avec vidéo chacun, adresses directes
# video.twimg.com) : la DÉCOUVERTE des posts 𝕏 se fait sans aucun compte, par le flux public des médias d'un profil
# (FxEmbed, MIT, media.xml). Les compteurs (likes, vues) viennent ensuite de fx_post, le fichier de sans_compte.
FIL = "https://fxtwitter.com/{h}/media.xml"
FIL_PAUSE = 1.0             # s entre deux appels : un service public et gratuit, on le ménage
FIL_ENRICHIR = 150          # posts complétés (likes, vues, meilleure qualité) par passage
FIL_RAFRAICHIR = 50         # dont posts déjà vus, recomptés : un post lu à 10 likes une heure après sa sortie en a 2 000 le soir
FIL_JOURS = 3               # posts de moins de 3 jours seulement
FIL_ETAT = "fils.json"      # data/x/fils.json : par compte, dernière lecture et posts déjà complétés


def _texte_fil(description, titre=""):
    """Texte d'un post dans le flux : le HTML de la description, sans le lien « Media » ajouté par le flux."""
    import html as _html
    s = re.sub(r"<a [^>]*>\s*Media\s*</a>", "", description or "")
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = _html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
    return s or _html.unescape(titre or "").strip()


def lire_fil(pseudo, envoyer=None):
    """Flux public des médias d'un compte 𝕏 (sans compte à nous) → (posts au format de lire_compte, code HTTP).
    code : 200 lu, 404 introuvable, autre nombre = refus ou panne, -1 réseau, -2 réponse illisible."""
    import urllib.request, urllib.error, email.utils, xml.etree.ElementTree as ET
    url = FIL.format(h=pseudo)
    try:
        if envoyer: code, corps = envoyer(url)
        else:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; squabot)"})
            with urllib.request.urlopen(req, timeout=30) as r: code, corps = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return [], e.code
    except Exception: return [], -1
    if code != 200: return [], code
    try: racine = ET.fromstring(corps)
    except ET.ParseError: return [], -2
    posts = []
    for it in racine.iter("item"):
        m = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]+)/status/(\d+)", it.findtext("link") or it.findtext("guid") or "")
        if not m: continue
        auteur, tid = m.groups()
        try:
            d = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
            date = d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        except Exception: date = ""
        medias = []
        for enc in it.findall("enclosure"):
            u = enc.get("url") or ""
            if not u.startswith("https://"): continue
            video = "video" in (enc.get("type") or "") or ".mp4" in u
            medias.append({"type": "video" if video else "photo", "url": u, "duree": None})
        posts.append({"id": tid, "compte": auteur, "url": f"https://x.com/{auteur}/status/{tid}", "date": date,
                      "texte": _texte_fil(it.findtext("description"), it.findtext("title")), "langue": "",
                      "likes": None, "reposts": None, "reponses": None, "vues": None, "medias": medias,
                      "source": "fil", "lu_par": pseudo})
    return posts, 200


def completer(p):
    """Compteurs à jour et meilleure qualité d'un post (FxEmbed) → True si complété."""
    d = fx_post(p["url"])
    if not d: return False
    p.update(likes=d.get("likes") or 0, vues=d.get("vues") or 0, reponses=d.get("reponses") or 0,
             reposts=d.get("partages") or 0, complete_le=datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"))
    if d.get("texte"): p["texte"] = d["texte"]
    vids = [v for v in d.get("videos") or [] if v.get("liens")]
    if vids:
        p["medias"] = [{"type": "video", "url": v["liens"][0], "duree": v.get("duree"), "largeur": v.get("largeur"),
                        "hauteur": v.get("hauteur")} for v in vids]
    return True


def _a_recompter(p, maintenant):
    """Un post complété tôt (moins de 12 h après sa sortie) est recompté une fois, 4 h plus tard au moins."""
    try:
        sortie = datetime.datetime.fromisoformat(str(p["date"])[:19])
        fait = datetime.datetime.fromisoformat(str(p["complete_le"])[:16])
    except (KeyError, ValueError, TypeError): return False
    return not p.get("recompte") and (fait - sortie) < datetime.timedelta(hours=12) and (maintenant - fait) >= datetime.timedelta(hours=4) \
        and (maintenant - sortie) < datetime.timedelta(days=FIL_JOURS)


def comptes_des_fils(conf=None):
    """{pseudo: (chaine ou None, thème ou None)} : les comptes de sources/x.yaml (« libres » : thème lu post par post ;
    la veille d'outils n'apporte pas de clips, elle n'est pas lue ici)."""
    if conf is None:
        f = config.RACINE / "sources" / "x.yaml"
        conf = yaml.safe_load(f.read_text()) if f.exists() else {}
    chaines, out = config.comptes(), {}
    for cle, pseudos in (conf or {}).items():
        if cle in ("compte_bot", "veille_outils") or not isinstance(pseudos, list): continue
        for ps in pseudos:
            if not isinstance(ps, str) or ps in out: continue
            out[ps] = (None, None) if cle == "libres" else (cle, (chaines.get(cle) or {}).get("theme", cle))
    return out


def fils(enrichir_max=FIL_ENRICHIR, envoyer=None, pause=FIL_PAUSE, classer_libres=True):
    """Veille 𝕏 SANS COMPTE : lit le flux des médias de chaque compte suivi, garde les vidéos de moins de FIL_JOURS jours
    jamais vues, les complète (likes, vues, meilleure qualité) — les plus récentes d'abord, à tour de rôle entre les
    comptes — et recompte celles lues trop tôt. Rangé dans data/x/<jour>.json comme la veille par compte.
    → liste des posts ajoutés ou mis à jour."""
    import time
    comptes = comptes_des_fils()
    if not comptes: print("fils 𝕏 : aucun compte dans sources/x.yaml", flush=True); return []
    etat_f = config.RACINE / "data" / "x" / FIL_ETAT
    try: etat = json.loads(etat_f.read_text())
    except Exception: etat = {}
    maintenant = datetime.datetime.utcnow()
    limite = maintenant - datetime.timedelta(days=FIL_JOURS)
    dossier = config.RACINE / "data" / "x"
    connus = {}
    for f in sorted(dossier.glob("20*.json"))[-(FIL_JOURS + 1):]:
        try:
            for p in json.loads(f.read_text()):
                if isinstance(p, dict) and p.get("id"): connus[str(p["id"])] = (f, p)
        except Exception: continue
    nouveaux, refus, lus = {}, 0, 0
    for ps, (chaine, theme) in comptes.items():
        if lus and pause: time.sleep(pause)
        posts, code = lire_fil(ps, envoyer)
        lus += 1
        e = etat.setdefault(ps, {})
        if code != 200:
            e["introuvable"] = e.get("introuvable", 0) + (1 if code == 404 else 0)
            refus += 1
            print(f"  fil @{ps} : code {code}", flush=True)
            if refus >= 8 and refus * 2 > lus:
                print("fils 𝕏 : le service public refuse (8 refus, plus d'un sur deux), on s'arrête là", flush=True); break
            continue
        e.update(lu_le=maintenant.strftime("%Y-%m-%d %H:%M"), introuvable=0, posts=len(posts))
        frais = 0
        for p in posts:
            if not any(m["type"] == "video" for m in p["medias"]) or p["id"] in connus or p["id"] in nouveaux: continue
            try:
                if datetime.datetime.fromisoformat(p["date"]) < limite: continue
            except ValueError: continue
            p["theme_compte"] = theme or "divers"
            if theme: p["theme"] = theme
            if chaine: p["chaine"] = chaine
            nouveaux[p["id"]] = p; frais += 1
        print(f"  fil @{ps} : {len(posts)} post(s), {frais} vidéo(s) nouvelle(s)", flush=True)
    # à tour de rôle entre les comptes, les plus récentes d'abord : un compte très actif ne prend pas toute la passe
    par = {}
    for p in sorted(nouveaux.values(), key=lambda p: p["date"], reverse=True): par.setdefault(p["lu_par"], []).append(p)
    file = []
    while any(par.values()):
        for l in par.values():
            if l: file.append(l.pop(0))
    recompter = sorted((p for f, p in connus.values() if p.get("source") == "fil" and _a_recompter(p, maintenant)),
                       key=lambda p: p["date"], reverse=True)[:min(FIL_RAFRAICHIR, enrichir_max)]
    a_faire = file[:max(0, enrichir_max - len(recompter))]
    faits = []
    for p in a_faire + recompter:
        if pause: time.sleep(pause / 2)
        deja = p.get("complete_le")
        if not completer(p): continue
        if deja: p["recompte"] = True
        faits.append(p)
    if classer_libres:
        libres = [p for p in faits if not p.get("theme")]
        if libres:
            try: ranger_posts(libres)
            except Exception as ex: print("  classement des posts libres impossible :", str(ex)[:100], flush=True)
    for p in faits:
        p.setdefault("theme", p.get("theme_compte") or "divers")
        p["buzz"] = noter(p)
    # rangement : un nouveau post dans le fichier du jour, un post recompté reste dans le sien
    jour = dossier / f"{maintenant.date()}.json"
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers = {}
    for p in faits:
        f = connus[p["id"]][0] if p["id"] in connus else jour
        fichiers.setdefault(f, []).append(p)
    for f, l in fichiers.items():
        try: tout = {str(q["id"]): q for q in json.loads(f.read_text())} if f.exists() else {}
        except Exception: tout = {}
        for p in l: tout[str(p["id"])] = p
        f.write_text(json.dumps(sorted(tout.values(), key=lambda q: -(q.get("buzz") or 0)), ensure_ascii=False, indent=1))
    etat_f.write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True))
    _INDEX_MEDIAS[0] = None                    # les nouvelles adresses directes servent tout de suite à sans_compte
    neufs = sum(1 for p in faits if not p.get("recompte"))
    print(f"fils 𝕏 (sans compte) : {lus} compte(s) lus, {len(nouveaux)} vidéo(s) nouvelle(s), {neufs} complétée(s), "
          f"{len(faits) - neufs} recomptée(s), {max(0, len(file) - neufs)} pour la passe suivante", flush=True)
    return faits


def est_clip_reseau(url):
    """Un clip Twitch (18/12) : téléchargé par yt-dlp comme TikTok et Instagram (sans compte, une seule vidéo)."""
    return bool(re.search(r"//(www\.|m\.)?twitch\.tv/[A-Za-z0-9_]+/clip/[A-Za-z0-9_-]+|//clips\.twitch\.tv/[A-Za-z0-9_-]+", str(url or "")))


def telecharger(url, dossier):
    """Médias d'un post (voir _telecharger_brut). 12/12 : une vidéo regardée par fenêtre (voir _survol) est ramenée ici à
    cette fenêtre, pour tous ceux qui la retéléchargent (fabrique, relecture du gros œil, restauration, paysage) : les
    temps notés au visionnage restent justes partout."""
    sortie = _telecharger_brut(url, dossier)
    try: _fenetres(url, sortie)
    except Exception as e: print("  fenêtre du visionnage non appliquée :", str(e)[:100], flush=True)
    return sortie


def _duree(mp4):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip() or 0)
    except Exception: return 0.0


def _fenetres(url, sortie):
    """Ramène chaque vidéo regardée par fenêtre à sa fenêtre [début, longueur] notée dans vu.json (une seule fois)."""
    tid = url.rstrip("/").split("/")[-1].split("?")[0]
    f = config.RACINE / "data" / "x" / "vus" / tid / "vu.json"
    if not f.exists(): return
    vu = json.loads(f.read_text())
    mp4 = [x for x in sortie if str(x).endswith(".mp4")]
    for m in vu.get("medias") or []:
        fen = m.get("fenetre")
        if not fen: continue
        cible = next((x for x in mp4 if Path(x).name == m.get("fichier")), None)
        if cible is None:
            k = int(m.get("n") or 0) - 1
            cible = sortie[k] if 0 <= k < len(sortie) and str(sortie[k]).endswith(".mp4") else (mp4[0] if len(mp4) == 1 else None)
        if cible is None: continue
        debut, longueur = float(fen[0]), float(fen[1])
        if abs(_duree(cible) - longueur) < 1.5: continue                    # déjà ramenée à la fenêtre
        g = _couper(cible, debut, longueur, Path(cible).with_name(Path(cible).stem + "_fen.mp4"))
        if g:
            shutil.move(str(g), cible)
            print(f"  clip ramené à la fenêtre regardée : {debut:.0f}–{debut + longueur:.0f} s", flush=True)


def _telecharger_brut(url, dossier):
    """Médias d'un post dans <dossier> (vidéos mp4 et photos), vidéos dans la MEILLEURE qualité disponible :
    gallery-dl, puis yt-dlp (« bv*+ba/b », la variante au plus fort débit) ; on garde la meilleure des deux."""
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    # 11/12 (créateur : « ménager son utilisation sans perdre de temps ») : un même clip n'est demandé à 𝕏 qu'une fois par
    # passage (la fabrique, la restauration et le paysage le redemandaient chacun) ; la copie locale sert aux suivants.
    import hashlib
    cache = Path(tempfile.gettempdir()) / f"squabot-x-{os.getpid()}" / hashlib.sha1(url.encode()).hexdigest()[:16]
    if est_x(url) and "PYTEST_CURRENT_TEST" not in os.environ and cache.is_dir() and any(cache.iterdir()):
        for f in cache.iterdir(): shutil.copy(f, dossier / f.name)
        print(f"  clip déjà téléchargé pendant ce passage : {len(list(cache.iterdir()))} fichier(s) repris", flush=True)
        return sorted(str(f) for f in dossier.iterdir() if f.suffix.lower() in (".mp4", ".jpg", ".jpeg", ".png", ".webp"))
    if est_x(url):                                   # 11/12 : le fichier rangé au premier visionnage sert à la fabrique
        from . import reserve
        repris = reserve.reprendre(url, dossier)
        if any(f.endswith(".mp4") for f in repris):
            print(f"  clip repris de la réserve : {len(repris)} fichier(s), rien demandé à 𝕏", flush=True)
            return sorted(str(f) for f in dossier.iterdir() if f.suffix.lower() in (".mp4", ".jpg", ".jpeg", ".png", ".webp"))
    # 12/12 (compte 𝕏 suspendu) : ni gallery-dl ni cookies (refusés) ; le fichier public, sans compte
    panne_x = est_x(url) and bool(compte_ko())
    if panne_x: sans_compte(url, dossier)
    elif est_x(url) and lien_direct(url):
        # 12/12 (leçon x-fils-publics-sans-compte) : adresse publique connue (veille par les fils) → le fichier public d'abord,
        # au meilleur débit, et le compte n'est pas sollicité pour un clip déjà trouvé sans lui
        sans_compte(url, dossier)
        if any(f.suffix.lower() == ".mp4" for f in dossier.iterdir()): panne_x = True
    # 12/12 (veille TikTok / Instagram sans compte) : hors 𝕏, ni session ni cookie : la page publique seulement
    if panne_x: conf = None
    elif est_x(url): conf = _conf()
    else:
        _f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False); json.dump({}, _f); _f.close(); conf = _f.name
    reseau = bool(re.search(r"//(www\.|m\.|vm\.)?(tiktok|instagram)\.com/", url)) or est_clip_reseau(url)
    bloque = False
    try:    # 05/12 : un gallery-dl bloqué (TimeoutExpired) faisait planter toute la fabrication ; yt-dlp prend le relais
        # TikTok / Instagram : yt-dlp seul (gallery-dl y ajoute couvertures et avatars, que le bot prendrait pour des photos du post)
        g = subprocess.CompletedProcess([], 0, "", "") if (reseau or panne_x) else subprocess.run(
            ["gallery-dl", "--config", conf, "-D", str(dossier), "-f", "{tweet_id}_{num}.{extension}", url],
            capture_output=True, text=True, timeout=600)
        if g.returncode and not any(dossier.iterdir()): print("  gallery-dl :", (g.stderr or "")[-160:], flush=True)
        if est_x(url) and REFUS_COMPTE.search(g.stderr or ""): noter_compte(False, REFUS_COMPTE.search(g.stderr).group(0) + " (téléchargement d'un clip)")
    except subprocess.TimeoutExpired:
        print("  gallery-dl : délai dépassé, on passe à yt-dlp", flush=True); bloque = True
    videos = sorted(f for f in dossier.iterdir() if f.suffix.lower() == ".mp4")
    # 07/12 (leçon reddit-yt-dlp) : r/StupidFood donnait « 0 média regardé » — gallery-dl ne sort pas les vidéos Reddit
    # (v.redd.it, image et son séparés) ; yt-dlp les assemble.
    reddit = "reddit.com" in url or "redd.it" in url
    # 11/12 : sur 𝕏, une vidéo déjà en 720p ou plus n'est pas redemandée une deuxième fois par yt-dlp (deux appels par clip)
    assez = est_x(url) and videos and not bloque and all(min(_dimensions(f)) >= 720 for f in videos)
    if assez: print("  gallery-dl a déjà la bonne qualité : pas de deuxième téléchargement", flush=True)
    if not panne_x and not assez and (videos or "/video/" in url or reseau or bloque or (reddit and not any(dossier.iterdir()))):
        tmp = Path(tempfile.mkdtemp())
        try:
            r = subprocess.run(["yt-dlp", *(["--cookies", _cookies_netscape()] if est_x(url) else []), "-f", "bv*+ba/b", "--merge-output-format", "mp4",
                                "-o", str(tmp / "%(autonumber)s.%(ext)s"), "--no-playlist" if ("/video/" in url or reseau or reddit) else "--yes-playlist",
                                "--quiet", "--no-warnings", url], capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            r = subprocess.CompletedProcess([], 1, "", "yt-dlp : délai dépassé")
        meilleures = sorted(tmp.glob("*.mp4"))
        for k, f in enumerate(meilleures):
            nom = url.rstrip('/').split('/status/')[-1].split('/')[0].split('?')[0] if est_x(url) else re.sub(r"[^\w-]", "", url.split("?")[0].rstrip("/").split("/")[-1])[:40] or "clip"
            cible = videos[k] if k < len(videos) else dossier / f"{nom}_{k + 1}.mp4"
            if not cible.exists() or _qualite(f) > _qualite(cible):
                shutil.move(str(f), cible)
                print(f"  yt-dlp : meilleure version gardée ({_qualite(cible)[0]}p)", flush=True)
        if r.returncode != 0 and not meilleures: print("  yt-dlp :", (r.stderr or "")[-160:], flush=True)
    for f in dossier.glob("*.mp4"):
        normaliser(f)
        h, b = _qualite(f); print(f"  vidéo {f.name} : {h}p, {b // 1000} kb/s", flush=True)
        if trop_faible(f):                   # 04/12 (créateur) : basse qualité refusée partout, on ne la montre jamais
            print(f"  vidéo {f.name} refusée : moins de {MIN_COTE} px de côté", flush=True); f.unlink()
    sortie = sorted(str(f) for f in dossier.iterdir() if f.suffix.lower() in (".mp4", ".jpg", ".jpeg", ".png", ".webp"))
    if est_x(url) and sortie and "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            cache.mkdir(parents=True, exist_ok=True)
            for f in sortie: shutil.copy(f, cache / Path(f).name)
        except OSError: pass
        from . import reserve
        if reserve.ranger(url, sortie): print("  clip rangé dans la réserve", flush=True)
    return sortie


THEME_COURANT = [""]      # chaîne pour qui on regarde (posé par le rédacteur), donné à Gemini


PLANCHE_MAX = 128      # images au plus sur la planche d'un clip


def instants_planche(duree, pas, coupes):
    """Les instants montrés sur la planche d'un clip : un toutes les `pas` secondes, plus le milieu de chaque plan (entre
    deux coupes) qui n'en contient aucun. 10/12 (biryani) : sur un clip de 166 s monté serré, la planche à une image
    toutes les 2 s sautait un plan sur deux ; « Ensuite le poulet » a été minuté sur un plan que personne n'avait vu
    (un couvercle). Si la place manque, les plans les plus longs passent d'abord."""
    ts, t = [], 0.0
    while t < duree: ts.append(round(t, 2)); t += pas
    bornes = [0.0] + sorted(float(c) for c in (coupes or []) if 0 < float(c) < duree) + [float(duree)]
    trous = [(b - a, round((a + b) / 2, 2)) for a, b in zip(bornes, bornes[1:]) if b - a >= 0.3 and not any(a <= t < b for t in ts)]
    place = max(0, PLANCHE_MAX - len(ts))
    return sorted(ts + [m for _, m in sorted(trous, reverse=True)[:place]])


def plan_vu(media, debut, duree_plan=1.0):
    """Le début d'un passage écrit d'après la planche tombe-t-il dans un plan dont on a montré une image ? Sinon, celui qui a
    écrit n'a pas vu ce plan : on part du plan VU le plus proche (celui de l'image qu'il regardait), calé pour y tenir.
    → (début, vrai si déplacé)."""
    try:
        duree = float(media.get("duree") or 0); pas = float(media.get("pas") or 0)
        cp = sorted(float(c) for c in (media.get("coupes") or []) if 0 < float(c) < duree)
        ts = [float(t) for t in (media.get("instants") or [])]
        if not ts and pas > 0: ts = [k * pas for k in range(int(duree / pas) + 1)]
        if not cp or not ts or not duree: return debut, False
        bornes = [0.0] + cp + [duree]
        def plan(t): return next(((a, b) for a, b in zip(bornes, bornes[1:]) if a <= t < b), (bornes[-2], bornes[-1]))
        a, b = plan(debut)
        if any(a <= t < b for t in ts): return debut, False
        T = min(ts, key=lambda t: abs(t - debut))
        if abs(T - debut) > max(2.0, 1.5 * pas): return debut, False
        a, b = plan(T)
        return round(min(max(a + 0.05, T - duree_plan / 2), max(a + 0.05, b - duree_plan)), 2), True
    except Exception:
        return debut, False


def regarder(url, gros_oeil=None, tri=None):
    """« Regarde » un post avant d'écrire dessus : planche d'images minutées (1/s) + ce qui est dit dans la vidéo.
    Résultat dans data/x/vus/<id>/ : planche_<n>.jpg et vu.json. Le script doit décrire CE QU'ON VOIT, plan par plan.
    12/12 (leçon trier-avant-comprendre : WTF Club, 80 min pour jeter APRÈS compréhension et gros œil 6 clips sur 8 —
    sous-titres incrustés, sans rapport avec le sujet) : `tri(vu, quand)` → raison d'écarter le clip, ou None. Demandé dès
    que les textes de l'image sont lus (quand="textes" : le média est laissé de côté, sans transcription ni intérêt), puis
    avant la compréhension (quand="avant" : ni compréhension ni gros œil, vu["ecarte_tot"] dit pourquoi)."""
    import cv2
    from PIL import Image, ImageDraw
    tid = url.rstrip("/").split("/")[-1].split("?")[0]
    d = config.RACINE / "data" / "x" / "vus" / tid; d.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    medias = _telecharger_brut(url, tmp)          # brut : la fenêtre se choisit ici
    vu = {"url": url, "medias": [], "v": 2}
    video_1 = None             # v2 : Reddit réessayé par yt-dlp (07/12)
    for k, f in enumerate(medias, 1):
        if not f.endswith(".mp4"):
            im = Image.open(f).convert("RGB"); im.thumbnail((720, 720)); im.save(d / f"photo_{k}.jpg", quality=85)
            vu["medias"].append({"n": k, "type": "photo", "image": f"photo_{k}.jpg"}); continue
        cap = cv2.VideoCapture(f); fps = cap.get(cv2.CAP_PROP_FPS) or 30
        duree = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
        # 12/12 (créateur : « pourquoi il ne regarde pas où c'est intéressant AVANT d'analyser ? ») : on survole d'abord
        t_etape = time.time(); entree = {"fichier": Path(f).name}
        if duree > DUREE_MAX_CLIP:                # 26,7 min d'analyse pour une vidéo de 499 s écartée juste après (12/12)
            cap.release()
            print(f"  vidéo de {duree:.0f} s : compilation, pas analysée (le rédacteur écarte tout ce qui dépasse {DUREE_MAX_CLIP} s)", flush=True)
            vu["medias"].append({"n": k, "type": "video", "duree": round(duree, 1), "ecarte": "compilation", "pas": 1.0,
                                 "instants": [], "paroles": [], "coupes": [], "textes_ecran": [], "planche": "", **entree})
            continue
        if duree > REGARD_MAX + 5:
            try:
                debut, longueur, note = _survol(f, duree)
                g = _couper(f, debut, longueur, Path(f).with_name(Path(f).stem + "_fenetre.mp4")) if longueur < duree - 3 else None
            except Exception as e:
                g = None; print("  survol impossible, vidéo regardée en entier :", str(e)[:100], flush=True)
            if g:
                cap.release(); f = str(g); cap = cv2.VideoCapture(f); fps = cap.get(cv2.CAP_PROP_FPS) or 30
                vraie = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
                entree.update({"fenetre": [debut, round(vraie, 3)], "duree_source": round(duree, 1)})
                print(f"  vidéo de {duree:.0f} s : survol en {time.time() - t_etape:.0f} s → seule la fenêtre {debut:.0f}–{debut + vraie:.0f} s "
                      f"est regardée (note {note})", flush=True)
                duree = vraie
            t_etape = time.time()
        pas = 0.5 if duree <= 40 else (1.0 if duree <= 90 else 2.0)        # plus d'images quand le clip est court
        lu = coupes_et_textes(f, duree)
        coupes, textes = lu[0], lu[1]
        lectures = lu[2] if len(lu) > 2 else []          # 12/12 : relevé de chaque instant lu (leçon sous-titres-plage-par-plage)
        raison = tri({"url": url, "medias": vu["medias"] + [{"n": k, "type": "video", "duree": round(duree, 1),
                                                             "textes_ecran": textes, "lectures": lectures}]}, "textes") if tri else None
        if raison:                                # leçon trier-avant-comprendre : rien de plus sur un clip qu'on jettera
            cap.release()
            print(f"  clip écarté dès la lecture de l'image : {raison} (ni transcription, ni compréhension)", flush=True)
            vu["medias"].append({"n": k, "type": "video", "duree": round(duree, 1), "ecarte": raison, "pas": pas,
                                 "instants": [], "paroles": [], "coupes": coupes, "textes_ecran": textes, "lectures": lectures,
                                 "planche": "", **entree})
            _chrono("planche et coupes", t_etape)
            continue
        video_1 = video_1 or f
        instants = instants_planche(duree, pas, coupes)                 # chaque plan du clip a son image (leçon passage-ecrit-sur-une-image-vue)
        vignettes = []
        for t in instants:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
            if not ok: break
            im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)); im.thumbnail((240, 240))
            c = Image.new("RGB", (240, 240 + 26), (0, 0, 0)); c.paste(im, ((240 - im.width) // 2, 26))
            ImageDraw.Draw(c).text((6, 4), (f"{t:.0f} s" if abs(t - round(t)) < 0.01 else f"{t:.1f} s"), fill=(255, 230, 0)); vignettes.append(c)
        instants = instants[:len(vignettes)]
        cap.release()
        col = 8; rangs = -(-len(vignettes) // col)
        planche = Image.new("RGB", (240 * col, 266 * max(1, rangs)))
        for i, v in enumerate(vignettes): planche.paste(v, ((i % col) * 240, (i // col) * 266))
        planche.save(d / f"planche_{k}.jpg", quality=80)
        t_etape = _chrono("planche et coupes", t_etape)
        if k == 1 and vignettes:                       # vignette pour l'appli : l'image du milieu du clip
            vignettes[len(vignettes) // 2].crop((0, 26, 240, 266)).save(d / "vignette.jpg", quality=82)
        dit, son = [], None
        try:
            from faster_whisper import WhisperModel
            a = tmp / "son.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", f, "-ar", "16000", "-ac", "1", str(a)], check=True)
            import soundfile as sf
            son, _ = sf.read(str(a), dtype="float32")
            segs, info = WhisperModel("small", device="cpu", compute_type="int8").transcribe(son, vad_filter=True)
            dit = [{"de": round(s.start, 1), "a": round(s.end, 1), "texte": s.text.strip()} for s in segs]
        except Exception as e:
            dit = [{"erreur": str(e)[:120]}]
        t_etape = _chrono("transcription", t_etape)
        try:
            from .interet import calculer
            interet = calculer(f, duree, son, [p for p in dit if p.get("texte")], coupes, textes, url)
        except Exception as e:
            interet = {"erreur": str(e)[:120]}; print("  intérêt :", e, flush=True)
        vu["medias"].append({"n": k, "type": "video", "duree": round(duree, 1), "pas": pas, "instants": instants,
                             "planche": f"planche_{k}.jpg", "paroles": dit, "coupes": coupes, "textes_ecran": textes, "lectures": lectures,
                             "interet": interet, "montrable": montrable(f, textes),
                             # 07/12 (créateur, Højbjerg : « pourquoi la vidéo est de mauvaise qualité ? ») : qualité réelle
                             "qualite": dict(zip(("hauteur", "debit"), _qualite(f))), **entree})
        t_etape = _chrono("intérêt et cadre montrable", t_etape)
    try: vu["post"] = contexte(url)
    except Exception as e: vu["post"] = {"erreur": str(e)[:160]}
    # 08/12 (créateur : « le bot est aveugle ») : Gemini regarde la 1re vidéo EN ENTIER avec le son → découpage minuté
    vid = [m for m in vu["medias"] if m.get("type") == "video" and not m.get("ecarte")]
    raison = tri(vu, "avant") if tri and vid and video_1 else None
    if raison:
        vu["ecarte_tot"] = raison; vid = []
        print(f"  clip écarté avant la compréhension : {raison} (ni compréhension, ni gros œil)", flush=True)
    if vid and video_1:
        from . import comprendre, oreille
        # 11/12 : l'oreille note les réactions (sifflet, choc, cri, foule) à la seconde ; seuils pas encore calibrés →
        # on enregistre pour mesurer, le rédacteur ne les reçoit pas encore
        t_etape = time.time()
        vid[0]["oreille"] = oreille.ecouter(video_1)
        t_etape = _chrono("oreille", t_etape)
        # 10/12 : les réponses du public sont des indices (« passe de Valverde », « pied gauche »), jamais des faits
        vid[0]["comprendre"] = comprendre.clip(video_1, vid[0].get("paroles"), (vu.get("post") or {}).get("texte", ""), THEME_COURANT[0],
                                               coupes=vid[0].get("coupes"), indices=_indices(vu), preuve=d / "mesures_1.jpg",
                                               gros_oeil=gros_oeil)
        _chrono("compréhension (mesures + yeux)", t_etape)
    (d / "vu.json").write_text(json.dumps(vu, ensure_ascii=False, indent=1))
    print(f"{url} : {len(vu['medias'])} média(s) regardé(s) → {d}", flush=True)
    return vu


def _indices(vu):
    """Réponses du public au post (≥ 5 likes), mentions retirées : des indices pour savoir quoi chercher à l'image, jamais des faits."""
    rep = [str(r.get("texte") or "") for r in ((vu.get("post") or {}).get("reponses") or []) if (r.get("likes") or 0) >= 5]
    return " | ".join(re.sub(r"@\w+\s*", "", t).strip() for t in rep[:8] if len(t) > 25)


def approfondir(url):
    """Le gros œil sur carte graphique relit un clip DÉJÀ regardé, parce qu'il est retenu pour un script (10/12 : la veille
    parcourt 350 clips par jour, la carte est comptée — elle ne sert qu'aux clips qu'on va vraiment montrer).
    → vu mis à jour, ou None si rien n'a changé (pas de carte, plafond atteint, déjà fait, échec : l'ancienne lecture reste)."""
    from . import oeil_gpu, comprendre
    if not oeil_gpu.disponible(): return None
    tid = url.rstrip("/").split("/")[-1].split("?")[0]
    d = config.RACINE / "data" / "x" / "vus" / tid; f = d / "vu.json"
    try: vu = json.loads(f.read_text())
    except Exception: return None
    vid = [m for m in vu.get("medias", []) if m.get("type") == "video"]
    if not vid or str((vid[0].get("comprendre") or {}).get("modele", "")).startswith("gros œil"): return None
    tmp = Path(tempfile.mkdtemp())
    try:
        mp4 = next((m for m in telecharger(url, tmp) if m.endswith(".mp4")), None)
        if not mp4: return None
        c = comprendre.clip(mp4, vid[0].get("paroles"), (vu.get("post") or {}).get("texte", ""), THEME_COURANT[0],
                            coupes=vid[0].get("coupes"), indices=_indices(vu), preuve=d / "mesures_1.jpg", gros_oeil="seul")
        if not isinstance(c, dict) or c.get("erreur") or not str(c.get("modele", "")).startswith("gros œil"): return None
        vid[0]["comprendre"] = c
        f.write_text(json.dumps(vu, ensure_ascii=False, indent=1))
        print(f"  gros œil : {url} relu ({len(c.get('moments') or [])} moments)", flush=True)
        return vu
    except Exception as e:
        print("  gros œil : relecture impossible", str(e)[:100], flush=True); return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


REGARD_MAX = 150             # s : au-delà, on ne regarde finement que la meilleure fenêtre de cette longueur (12/12)


def _survol(mp4, duree, largeur=REGARD_MAX):
    """12/12 (créateur : « utiliser l'outil où regarder après avoir tout analysé, c'est nul ») : survol BON MARCHÉ de toute
    la vidéo AVANT l'analyse fine — son par seconde, rires / ovations (SenseVoice), mouvement lu en flux — puis la fenêtre
    de `largeur` s qui en a le plus. → (début calé sur une image clé, longueur, note moyenne)."""
    import numpy as np
    from . import interet
    n = max(1, int(duree))
    ajuste = lambda v: np.pad(np.asarray(v, float), (0, max(0, n - len(v))))[:n]
    a, ev, m = np.zeros(n), np.zeros(n), np.zeros(n)
    tmp = Path(tempfile.mkdtemp())
    try:
        w = tmp / "survol.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-ar", "16000", "-ac", "1", str(w)],
                       check=True, timeout=180)
        import soundfile as sf
        son, _ = sf.read(str(w), dtype="float32")
        a = ajuste(interet.son_par_seconde(son)); ev = ajuste(interet.evenements_son(son)[0])
    except Exception as e: print("  survol : son illisible", str(e)[:80], flush=True)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    try: m = ajuste(interet._norm(interet.mouvement_flux(mp4, duree)))
    except Exception as e: print("  survol : mouvement illisible", str(e)[:80], flush=True)
    note = 0.45 * a + 0.35 * m + 0.2 * ev
    L = min(int(largeur), n)
    cs = np.concatenate([[0.0], np.cumsum(note)])
    sommes = cs[L:] - cs[:-L]
    meilleur = int(np.argmax(sommes))
    if sommes[meilleur] < 1.08 * sommes[0]: meilleur = 0           # pas nettement mieux ailleurs : le début (la mise en place)
    debut = _image_cle(mp4, meilleur)
    return round(debut, 3), round(min(duree - debut, L + (meilleur - debut)), 3), round(float(sommes[meilleur]) / max(1, L), 3)


def _image_cle(mp4, t):
    """Dernière image clé à t s ou avant (temps comptés depuis le début du fichier) : y couper ne demande aucun réencodage."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags",
                            "-of", "csv=p=0", str(mp4)], capture_output=True, text=True, timeout=120)
        z = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0", str(mp4)],
                           capture_output=True, text=True, timeout=60)
        zero = float(z.stdout.strip() or 0)
        cles = sorted(float(l.split(",")[0]) - zero for l in r.stdout.splitlines()
                      if ",K" in l and l.split(",")[0] not in ("", "N/A"))
        avant = [k for k in cles if k <= t + 1e-3]
        return max(0.0, max(avant)) if avant else 0.0
    except Exception: return 0.0


def _couper(mp4, debut, longueur, sortie):
    """Fenêtre [début, début + longueur] d'une vidéo, sans réencodage (le début est une image clé). → sortie ou None."""
    sortie = Path(sortie)
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{debut:.3f}", "-i", str(mp4), "-t", f"{longueur:.3f}",
                        "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart",
                        str(sortie)], capture_output=True, text=True, timeout=180)
    if r.returncode or not sortie.exists() or sortie.stat().st_size < 1000: return None
    return sortie


def _chrono(nom, t0, seuil=15):
    """12/12 : chaque étape du visionnage qui dépasse `seuil` s est notée dans le journal (on voit enfin OÙ part le temps)."""
    d = time.time() - t0
    if d >= seuil: print(f"  ⏱ {nom} : {d:.0f} s", flush=True)
    return time.time()


DUREE_MAX_CLIP = 300         # s : au-delà, c'est une compilation ou une émission entière, pas UN moment fort

SCORE = re.compile(r"\b\d{1,3}\s*[-–:]\s*\d{1,3}\b|^[A-Z]{2,4}\s*\d{1,3}$|^\d{1,3}\s*[A-Z]{2,4}$")


def montrable(mp4, textes=()):
    """05/12 (3 vidéos jetées le même jour pour un clip source abîmé : sous-titres incrustés, écran noir) : ce qu'on peut
    vraiment montrer du clip, mesuré AVANT d'écrire. {"part": 0-1, "plus_long_s", "propres": [[de, à], …] (≥ 3 s)}."""
    try:
        from .passages import profil, PAS
        prof = profil(str(mp4), textes)
    except Exception as e:
        return {"erreur": str(e)[:100]}
    if not prof: return {"part": 0, "plus_long_s": 0, "propres": []}
    fen, a = [], None
    for t, d in prof + [(prof[-1][0] + PAS, "fin")]:
        if d is None and a is None: a = t
        elif d is not None and a is not None: fen.append([a, round(t, 1)]); a = None
    defauts = {}
    for _, d in prof:
        if d: defauts[d] = defauts.get(d, 0) + 1
    return {"part": round(sum(1 for _, d in prof if d is None) / len(prof), 2),
            "plus_long_s": round(max((b - a for a, b in fen), default=0), 1),
            "propres": [f for f in fen if f[1] - f[0] >= 3][:8], "defauts": defauts}


def coupes_et_textes(mp4, duree):
    """Coupes du clip (changements de plan, PySceneDetect) et texte affiché à l'écran (OCR RapidOCR) : le cerveau sait
    quelle action commence où, et ce qui est écrit sur l'image à quelle seconde. → (coupes, textes, lectures)."""
    coupes, textes, lectures = [], [], []
    try:
        from scenedetect import detect, ContentDetector
        coupes = [round(a.get_seconds(), 2) for a, _ in detect(mp4, ContentDetector(threshold=27))]
    except Exception as e:
        print("  coupes :", str(e)[:100], flush=True)
    try:
        import cv2
        from rapidocr import RapidOCR
        ocr = RapidOCR(); cap = cv2.VideoCapture(mp4); vus = set()
        moments = sorted(set([round(c + 0.4, 1) for c in coupes] + [round(x * 2.0, 1) for x in range(int(duree / 2) + 1)]))
        for t in moments:
            if t >= duree: continue
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
            if not ok: continue
            res = ocr(fr); hh, ww = fr.shape[:2]
            boites = list(res.boxes) if getattr(res, "boxes", None) is not None else [None] * len(res.txts or [])
            # 12/12 (leçon sous-titres-plage-par-plage) : relevé de CHAQUE instant lu, vides et textes répétés compris
            # (« textes » ne note un texte qu'à sa 1re lecture) : le rédacteur sait où le clip n'a aucun sous-titre
            pts = []
            for txt, conf, b in zip(res.txts or [], res.scores or [], boites):
                if conf > 0.75 and len(txt.strip()) > 1 and b is not None:
                    pts.append([round(float(sum(p[0] for p in b)) / 4 / ww, 2), round(float(sum(p[1] for p in b)) / 4 / hh, 2),
                                re.sub(r"[^a-z0-9À-￿]", "", txt.lower())[:8]])
            lectures.append([t, pts])
            for txt, conf, b in zip(res.txts or [], res.scores or [], boites):
                txt = txt.strip()
                if conf > 0.75 and len(txt) > 1 and txt.lower() not in vus:
                    vus.add(txt.lower()); e = {"t": t, "texte": txt}
                    if b is not None:                 # où c'est écrit (0-1) : sert à zoomer sur le score incrusté
                        e["pos"] = [round(float(sum(p[0] for p in b)) / 4 / ww, 2), round(float(sum(p[1] for p in b)) / 4 / hh, 2)]
                    if SCORE.search(txt): e["score"] = True
                    textes.append(e)
        cap.release()
    except Exception as e:
        print("  texte à l'écran :", str(e)[:100], flush=True)
    return coupes, textes[:80], lectures


def _cherche(obj, mots):
    """Valeurs dont la clé contient l'un des mots (ex. note de la communauté), où qu'elles soient dans le JSON."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if any(m in k.lower() for m in mots) and v: out.append(v)
            out += _cherche(v, mots)
    elif isinstance(obj, list):
        for v in obj: out += _cherche(v, mots)
    return out


def contexte(url):
    """Le post (texte, vues, likes), ses réponses les plus aimées et la note de la communauté s'il y en a une."""
    base = json.loads(Path(_conf()).read_text())
    base["extractor"]["twitter"].update({"conversations": True, "replies": True, "videos": False})
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False); json.dump(base, f); f.close()
    r = subprocess.run(["gallery-dl", "--config", f.name, "-j", "--range", "1-12", url], capture_output=True, text=True, timeout=300)   # 11/12 : 25 au lieu de 60 (on garde 15 réponses)
    tid = url.rstrip("/").split("/")[-1].split("?")[0]
    vus, post, reponses = set(), {}, []
    for e in json.loads(r.stdout or "[]"):
        if not (isinstance(e, list) and len(e) >= 2 and isinstance(e[-1], dict)): continue
        k = e[-1]; i = str(k.get("tweet_id", ""))
        if not i or i in vus: continue
        vus.add(i)
        info = {"auteur": (k.get("author") or {}).get("name"), "texte": (k.get("content") or "")[:500],
                "likes": k.get("favorite_count"), "vues": k.get("view_count"), "reposts": k.get("retweet_count")}
        if i == tid:
            post = info
            note = _cherche(k, ("birdwatch", "community_note", "note_tweet_results"))
            if note: post["note_communaute"] = json.dumps(note[0], ensure_ascii=False)[:800]
        elif info["texte"]:
            reponses.append(info)
    reponses.sort(key=lambda x: -(x.get("likes") or 0))
    post["reponses"] = [{"texte": x["texte"][:240], "likes": x["likes"]} for x in reponses[:15]]
    return post


def candidats(par_chaine=15, heures=96, regarder_aussi=True, enregistrer=True, regarder_max=None):
    """Pour chaque chaîne active : les meilleurs posts récents de son thème avec une vidéo, pas encore utilisés.
    Les regarde (planche + paroles) pour que le cerveau écrive d'après les images. → data/x/candidats/<date>.json"""
    dossier = config.RACINE / "data" / "x"
    posts = {}
    for f in sorted(dossier.glob("20*.json"))[-3:]:
        for p in json.loads(f.read_text()): posts[p["id"]] = p
    deja = set()
    for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
        v = json.loads(f.read_text())
        deja |= {s.split("?")[0].rstrip("/").split("/")[-1] for s in (v.get("sources") or [])
                 if re.search(r"(x|tiktok|instagram)\.com/|twitch\.tv/", str(s))}
    limite = datetime.datetime.utcnow() - datetime.timedelta(hours=heures)
    choix, themes = {}, config.themes()             # 12/12 : lus une fois (relus pour chaque post : 2 min de perdues)
    from . import droits                            # 12/12 (monétisation) : un compte qui fait réclamer nos vidéos est écarté
    eviter = droits.a_eviter()
    # 12/12 (leçon panne-x-sans-clips-x) : compte 𝕏 suspendu → ses clips ne se téléchargent plus ; sinon les vieux posts 𝕏
    # très aimés prennent les 15 places et les clips TikTok / Instagram du jour ne deviennent jamais candidats
    panne = compte_ko()
    if panne: print(f"candidats : source 𝕏 en panne depuis {panne.get('depuis')} UTC, clips 𝕏 seulement s'ils sont en réserve", flush=True)
    for cid, c in config.comptes().items():
        if not c.get("actif", True): continue
        bons = []
        from .redacteur import motif_exclus as _r_ex
        for p in posts.values():
            if p["id"] in deja or not any(m["type"] == "video" for m in p["medias"]): continue
            if panne and clip_perdu(p.get("url"), panne): continue
            if eviter and (droits.compte_source(p.get("url")) in eviter
                           or f"{p.get('reseau') or 'x'}:{str(p.get('compte') or '').lower()}" in eviter): continue
            # 07/12 (leçon clip-pas-compilation : Frigo Drama jetée, le « clip » était une compilation de 59 min de sketchs
            # chinois sous-titrés ; on y a pioché des moments qui ne suivaient pas la voix) : un clip source fait au plus 3 min
            if all((m.get("duree") or 0) > DUREE_MAX_CLIP for m in p["medias"] if m["type"] == "video"): continue
            th = themes.get(c.get("theme"), {})
            acceptes = {c.get("theme")} | set(th.get("categories_x") or [])   # thème large : plusieurs catégories de veille
            if p.get("chaine") not in (None, cid): continue
            txt = p.get("texte") or ""   # 07/12 (leçon sujet-du-theme) : le sujet de la chaîne est vérifié par le code
            # 13/12 (leçon reserve-suit-la-niche) : un post rangé pour la chaîne SOUS SON ANCIENNE NICHE (Glitch2fou :
            # « gaming-tech » de SourceVI, GtaGameClips ; Frigo Drama : « cuisine-wtf ») restait candidat, puisqu'il suffisait
            # d'être rangé pour elle. Son thème doit être celui de la niche actuelle (ou une catégorie qu'elle accepte).
            from .redacteur import post_de_la_niche
            if not post_de_la_niche(p, cid, th): continue
            if c.get("sport_seul"):                                 # 12/12 : un média poste tous les sports (L'Équipe) :
                from . import redacteur as _r                       # le foot à la chaîne foot, le reste à la chaîne multisport
                foot = bool(_r.FOOT.search(txt) or _r.FOOT_SIGLES.search(txt))
                if c["sport_seul"] == "hors-foot" and foot: continue
                if c["sport_seul"] == "foot" and not foot and _r.AUTRE_SPORT.search(txt): continue
            if th.get("sujet_interdit") and re.search(th["sujet_interdit"], txt, re.I): continue
            if th.get("mots_requis_x") and not re.search(th["mots_requis_x"], txt, re.I): continue
            exclus = th.get("exclure") or []
            if exclus and _r_ex(exclus).search(p.get("texte") or ""): continue     # 13/12 : pluriels compris
            try:
                if datetime.datetime.fromisoformat(p["date"][:19]) < limite: continue
            except ValueError: pass
            bons.append(p)
        bons.sort(key=lambda p: -p.get("buzz", 0))
        choix[cid] = bons[:par_chaine]
    if not enregistrer: return choix
    sortie = dossier / "candidats" / f"{datetime.date.today()}.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(choix, ensure_ascii=False, indent=1))
    regardes = 0
    # 12/12 (𝕏 en panne, clips TikTok / Instagram) : le rédacteur rafraîchit la liste à chaque passage et ne regarde que
    # quelques nouveaux clips (regarder_max), les plus viraux de chaque chaîne à tour de rôle
    ordre = [(cid, p) for k in range(par_chaine) for cid, l in choix.items() if k < len(l) for p in [l[k]]]
    for cid, l in choix.items(): print(f"{cid} : {len(l)} posts candidats", flush=True)
    if regarder_aussi:
        for cid, p in ordre:
                if regarder_max is not None and regardes >= regarder_max: break
                if (dossier / "vus" / p["id"] / "vu.json").exists(): continue
                if est_x(p["url"]) and compte_ko(): continue          # compte 𝕏 refusé : ce clip ne se téléchargerait pas
                regardes += 1
                try: regarder(p["url"])
                except Exception as e: print(f"  {p['url']} : impossible à regarder ({e})", flush=True)
    return choix


def tendances_x():
    """Tendances de la page Explorer de 𝕏, avec la session du compte de veille (Scweet, maintenu, sans API payante).
    → data/x/tendances.json ; fusionnées dans les tendances de l'appli et lues par le cerveau."""
    if compte_ko(): print("tendances 𝕏 : compte en panne, sautées (on ne sollicite pas un compte refusé)", flush=True); return []
    jeton = os.environ.get("X_AUTH_TOKEN", "").strip()
    if not jeton: print("session 𝕏 absente", flush=True); return []
    from Scweet import Scweet
    import tempfile
    ct0 = os.environ.get("X_CT0", "").strip()
    try:
        s = Scweet(cookies={"auth_token": jeton, "ct0": ct0} if ct0 else None, auth_token=None if ct0 else jeton,
                   db_path=str(Path(tempfile.mkdtemp()) / "scweet.db"))
        brut = s.get_trending() or []
    except Exception as e:
        import traceback; traceback.print_exc(); print("tendances 𝕏 indisponibles :", str(e)[:200], flush=True); return []
    out = []
    for t in brut:
        if isinstance(t, str): out.append({"sujet": t}); continue
        out.append({"sujet": t.get("name"), "contexte": t.get("context"), "id": t.get("trend_id")})
    out = [t for t in out if t.get("sujet")]
    f = config.RACINE / "data" / "x" / "tendances.json"
    f.write_text(json.dumps({"maj": datetime.datetime.utcnow().isoformat(timespec="minutes"), "tendances": out},
                            ensure_ascii=False, indent=1))
    print(f"{len(out)} tendances 𝕏 → {f}", flush=True)
    return out
