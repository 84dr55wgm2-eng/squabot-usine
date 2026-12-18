"""Monid : une seule porte vers des lectures publiques gratuites (TikTok d'abord : recherche, profil, vidéos d'un compte,
transcription). 11/12, créateur : « ils proposent bien plus encore ». On n'appelle que leur API officielle, avec notre clé
(secret MONID_API_KEY) ; on n'installe pas leur outil. Le gratuit a une limite (50 appels/heure, 200/jour) : le bot
s'arrête AVANT, il ne paie jamais."""
import datetime as dt, re, json, os, urllib.error, urllib.request, uuid
from . import config

BASE = "https://api.monid.ai/v1"
PAR_JOUR, PAR_HEURE = 180, 45          # sous la limite gratuite, avec de la marge


def _compteur():
    return config.RACINE / "data" / "analyse" / "monid" / "compteur.json"


AUTRES_JOUR, AUTRES_HEURE = 400, 100   # TinyFish et les autres annoncent bien plus (500/heure) : marge large


def _cles(groupe):
    n = dt.datetime.now(dt.timezone.utc); p = "" if groupe == "sft" else groupe + ":"
    return p + n.strftime("%Y-%m-%d"), p + n.strftime("%Y-%m-%dT%H")


# 13/12 (leçon compteur-monid-par-passage) : l'ancien compteur commun (compteur.json) était réécrit par chaque atelier ;
# à l'enregistrement, chacun gardait SA version et effaçait les appels des autres (125 comptés, plus de 200 faits :
# Monid a coupé jusqu'à minuit UTC). Chaque passage écrit maintenant son propre fichier (appels/<jour>_<passage>.json),
# jamais touché par un autre, et le reste du jour est la somme de tous. L'ancien fichier est encore lu, plus écrit.
_MOI = f"{os.environ.get('GITHUB_RUN_ID', 'local')}-{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}-{uuid.uuid4().hex[:6]}"


def _appels():
    return config.RACINE / "data" / "analyse" / "monid" / "appels"


def _bloque_f():
    return config.RACINE / "data" / "analyse" / "monid" / "bloque.json"


def _tous():
    """Somme des compteurs de tous les passages (et de l'ancien fichier commun)."""
    total = {}
    d = _appels()
    for f in [_compteur()] + (sorted(d.glob("*.json")) if d.is_dir() else []):
        try: c = json.loads(f.read_text())
        except Exception: continue
        for k, v in (c.items() if isinstance(c, dict) else ()):
            if isinstance(v, int): total[k] = total.get(k, 0) + v
    return total


def bloque(groupe="sft", maintenant=None):
    """Heure (UTC) jusqu'à laquelle Monid a dit « limite atteinte » pour ce fournisseur, ou None."""
    try: b = json.loads(_bloque_f().read_text()).get(groupe)
    except Exception: return None
    try: fin = dt.datetime.fromisoformat(b)
    except (TypeError, ValueError): return None
    return fin if (maintenant or dt.datetime.now(dt.timezone.utc)) < fin else None


def _bloquer(groupe, rep, maintenant=None):
    """Un 429 de Monid : plus aucun appel de ce fournisseur, dans AUCUN atelier, jusqu'à l'heure qu'il donne (1 h sans heure)."""
    m = re.search(r"retry after (\d+)", json.dumps(rep, ensure_ascii=False) if not isinstance(rep, str) else rep, re.I)
    fin = (maintenant or dt.datetime.now(dt.timezone.utc)) + dt.timedelta(seconds=max(60, int(m.group(1)) if m else 3600))
    try: b = json.loads(_bloque_f().read_text())
    except Exception: b = {}
    b[groupe] = fin.isoformat(timespec="seconds")
    _bloque_f().parent.mkdir(parents=True, exist_ok=True); _bloque_f().write_text(json.dumps(b) + "\n")
    print(f"  monid : limite gratuite atteinte chez le fournisseur ({groupe}), plus d'appel avant {fin:%H:%M} UTC", flush=True)


def reste(groupe="sft"):
    """(lancements restants aujourd'hui, cette heure) pour un fournisseur, en UTC. La limite gratuite la plus basse est
    celle des outils « sft » (réseaux sociaux) ; chaque autre fournisseur a la sienne. Seuls les lancements comptent :
    chercher un accès ou lire sa notice ne consomme rien. Monid a dit « limite atteinte » : (0, 0) jusqu'à l'heure donnée."""
    if bloque(groupe): return 0, 0
    j, h = _cles(groupe)
    c = _tous()
    pj, ph = (PAR_JOUR, PAR_HEURE) if groupe == "sft" else (AUTRES_JOUR, AUTRES_HEURE)
    return pj - (c.get(j) or 0), ph - (c.get(h) or 0)


def _noter(groupe="sft"):
    n = dt.datetime.now(dt.timezone.utc); jour, heure = n.strftime("%Y-%m-%d"), n.strftime("%Y-%m-%dT%H")
    j, h = _cles(groupe)
    d = _appels(); d.mkdir(parents=True, exist_ok=True)
    hier = (n - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    for f in d.glob("*.json"):                      # les jours passés ne servent plus (avant-hier et plus vieux)
        if f.name[:10] < hier:
            try: f.unlink()
            except OSError: pass
    f = d / f"{jour}_{_MOI}.json"
    try: c = json.loads(f.read_text())
    except Exception: c = {}
    c = {k: v for k, v in c.items() if k.split(":")[-1] in (jour, heure)}
    c[j] = (c.get(j) or 0) + 1; c[h] = (c.get(h) or 0) + 1
    f.write_text(json.dumps(c))


GRATUIT = {}


def _prix_nul(x):
    """Vrai si la notice annonce un prix PAR APPEL de 0 (un prix par paliers ou absent n'est pas « gratuit »)."""
    if isinstance(x, dict):
        p = x.get("price")
        if isinstance(p, dict):
            return p.get("type") in ("PER_CALL", "PER_RESULT") and (p.get("amount") or {}).get("value") == 0 and not p.get("tiers")
        return any(_prix_nul(v) for v in x.values() if isinstance(v, (dict, list)))
    if isinstance(x, list): return any(_prix_nul(v) for v in x[:3])
    return False


def est_gratuit(provider, endpoint, envoyer=None):
    """« /free/… » est gratuit pour de bon ; une promotion n'est gratuite que si sa notice dit 0 $ AU MOMENT de l'appel."""
    if str(endpoint or "").startswith("/free/"): return True
    cle = f"{provider}{endpoint}"
    if cle not in GRATUIT:
        code, notice = appeler("inspect", {"provider": provider, "endpoint": endpoint}, envoyer)
        GRATUIT[cle] = code == 200 and _prix_nul(notice)
    return GRATUIT[cle]


def appeler(action, corps, envoyer=None):
    """Un appel (discover, inspect ou run). Rend (code, réponse) ; (0, raison) sans clé ou limite du jour atteinte."""
    if action == "run" and not est_gratuit(corps.get("provider"), corps.get("endpoint"), envoyer):
        return 0, "accès payant : refusé"                 # jamais un centime : seuls les accès à 0 $ partent
    cle = os.environ.get("MONID_API_KEY", "")
    if not cle and not envoyer: return 0, "pas de clé"
    if action == "run":
        g = str(corps.get("provider") or "sft")
        j, h = reste(g)
        if j <= 0 or h <= 0: return 0, "limite gratuite atteinte"
        if bloque(_acces(corps)): return 0, "limite gratuite atteinte pour cet accès"
        _noter(g)
    if envoyer: code, rep = envoyer(action, corps)
    else: code, rep = _http(action, corps, cle)
    # 13/12 : la limite de Monid est PAR ACCÈS (recherche TikTok : « retry after 49418 s », recherche 𝕏 : 57731 s) ;
    # un refus de la recherche ne bloque plus la lecture des comptes (veille muette 19 h le 13/12)
    if action == "run" and code == 429: _bloquer(_acces(corps), rep)
    return code, rep


def _acces(corps):
    """Clé de blocage d'un accès Monid : fournisseur + adresse (« sft/free/tiktok/search »)."""
    return str(corps.get("provider") or "sft") + str(corps.get("endpoint") or "")


def _http(action, corps, cle):
    r = urllib.request.Request(f"{BASE}/{action}", data=json.dumps(corps).encode(), method="POST",
                               headers={"Authorization": f"Bearer {cle}", "Content-Type": "application/json", "User-Agent": "squabot"})
    try:
        with urllib.request.urlopen(r, timeout=90) as f: return f.status, json.loads(f.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read().decode() or "{}")
        except Exception: return e.code, {}
    except Exception as e:
        return -1, {"erreur": type(e).__name__}


def _champ_url(schema):
    """Le nom du champ qui reçoit l'adresse, lu dans la notice de l'accès (inspect) ; "url" par défaut."""
    trouves = []
    def voir(x):
        if isinstance(x, dict):
            pr = x.get("properties")
            if isinstance(pr, dict): trouves.extend(pr.keys())
            for v in x.values(): voir(v)
        elif isinstance(x, list):
            for v in x: voir(v)
    voir(schema)
    for k in trouves:
        if "url" in k.lower(): return k
    for k in trouves:
        if "video" in k.lower() or k.lower() in ("id", "link"): return k
    return "url"


def _textes(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, str) and k.lower() in ("text", "transcript", "content", "caption", "captions") and len(v) > 1: out.append(v)
            else: _textes(v, out)
    elif isinstance(x, list):
        for v in x: _textes(v, out)


CHAMP = {}


def transcription(url, sorte="youtube", envoyer=None):
    """Ce qui est dit dans une vidéo publique (YouTube ou TikTok), en texte, par l'accès gratuit ; "" si rien."""
    acces = {"provider": "sft", "endpoint": f"/free/{sorte}/transcript"}
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    if sorte not in CHAMP:
        code, notice = appeler("inspect", acces, envoyer)
        if code == 0: return ""
        CHAMP[sorte] = _champ_url(notice) if code == 200 else "url"
        try: (d / f"notice_{sorte}.json").write_text(json.dumps(notice, ensure_ascii=False, indent=1))
        except Exception: pass
    code, rep = appeler("run", {**acces, "input": {CHAMP[sorte]: url}}, envoyer)
    out = []; _textes(rep, out)
    texte = " ".join(" ".join(t.split()) for t in out)
    if len(texte) < 200:
        try: (d / f"dernier_refus_{sorte}.json").write_text(json.dumps({"code": code, "rep": rep}, ensure_ascii=False, indent=1)[:6000])
        except Exception: pass
        print(f"  monid {sorte} : code {code}, {len(texte)} caractères", flush=True)
    return texte


def _champs(schema):
    """Les champs d'entrée d'un accès (nom → type), lus dans sa notice."""
    out = {}
    def voir(x):
        if isinstance(x, dict):
            pr = x.get("properties")
            if isinstance(pr, dict):
                for k, v in pr.items(): out.setdefault(k, (v or {}).get("type") if isinstance(v, dict) else None)
            for v in x.values(): voir(v)
        elif isinstance(x, list):
            for v in x: voir(v)
    voir(schema)
    return out


def _notice(nom, acces, envoyer=None):
    """La notice d'un accès, lue une fois par passage et rangée dans le dépôt privé."""
    if nom not in CHAMP:
        code, notice = appeler("inspect", acces, envoyer)
        if code != 200: return None
        CHAMP[nom] = _champs(notice)
        entree = notice.get("input") if isinstance(notice, dict) else None      # « body », « queryParams »… : où vont les champs
        CHAMP[nom + "/section"] = next((k for k, v in (entree or {}).items() if isinstance(v, dict) and "properties" in v), None)
        d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
        try: (d / f"notice_{nom}.json").write_text(json.dumps(notice, ensure_ascii=False, indent=1))
        except Exception: pass
    return CHAMP[nom]


def _lancer(nom, acces, champs, envoyer=None):
    """Lance un accès. Si l'envoi à plat est refusé (400), réessaie une fois rangé sous la section de la notice
    (« queryParams » pour un accès en lecture). Le refus est gardé dans le dépôt privé, pas dans le journal public."""
    code, rep = appeler("run", {**acces, "input": champs}, envoyer)
    sec = CHAMP.get(nom + "/section")
    if code == 400 and sec and sec != "body":
        code, rep = appeler("run", {**acces, "input": {sec: champs}}, envoyer)
    if code != 200:
        d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
        try: (d / f"dernier_refus_{nom}.json").write_text(json.dumps({"code": code, "rep": rep}, ensure_ascii=False, indent=1)[:6000])
        except Exception: pass
    return code, rep


def _resultats(x, out):
    if isinstance(x, dict):
        lien = next((x[k] for k in ("url", "link", "href") if isinstance(x.get(k), str) and x[k].startswith("http")), None)
        titre = next((x[k] for k in ("title", "name", "headline") if isinstance(x.get(k), str) and x[k].strip()), None)
        if lien and titre:
            texte = max((x[k] for k in ("snippet", "description", "content", "text", "summary", "markdown") if isinstance(x.get(k), str)),
                        key=len, default="")                       # le plus long : le texte de la page, pas son résumé
            out.append({"titre": " ".join(titre.split())[:200], "lien": lien, "texte": " ".join(texte.split())[:3000]})
        else:
            for v in x.values(): _resultats(v, out)
    elif isinstance(x, list):
        for v in x: _resultats(v, out)


def recherche(q, n=5, envoyer=None):
    """Recherche web gratuite (TinyFish) → [{titre, lien, texte}] ; [] si rien. Sert au dossier de contexte."""
    acces = {"provider": "tinyfish", "endpoint": "/free/search"}
    ch = _notice("recherche", acces, envoyer)
    if ch is None: return []
    cle = next((k for k in ch if k.lower() in ("query", "q", "search", "keyword", "keywords")), None) \
        or next((k for k in ch if "quer" in k.lower()), "query")
    code, rep = _lancer("recherche", acces, {cle: str(q)[:300]}, envoyer)
    out = []; _resultats(rep, out)
    if not out:
        print(f"  monid recherche : code {code}, forme {json.dumps(forme(rep), ensure_ascii=False)[:300]}", flush=True)
    vus, uniques = set(), []
    for r in out:
        if r["lien"] not in vus: vus.add(r["lien"]); uniques.append(r)
    return uniques[:n]


X_RESERVE_VEILLE = 60    # 12/12 : la recherche 𝕏 laisse toujours 60 lancements du jour à la veille TikTok / Instagram


def _posts_x(x, out):
    """Les posts 𝕏 d'une réponse de /free/x/search (id, url, author, text, likes…), où qu'ils soient rangés."""
    if isinstance(x, dict):
        url = str(x.get("url") or "")
        if re.search(r"//(www\.)?(x|twitter)\.com/[^/]+/status/\d+", url) and (x.get("text") is not None or x.get("id")):
            out.append(x)
        else:
            for v in x.values(): _posts_x(v, out)
    elif isinstance(x, list):
        for v in x: _posts_x(v, out)


def x_chercher(q, apres=None, n=10, envoyer=None):
    """12/12 (compte 𝕏 suspendu ; créateur : « utilise Monid intelligemment pour repérer les clips ») : recherche GRATUITE
    de posts 𝕏 publics (sft /free/x/search, par Google : 10 posts au plus, pas forcément les plus récents). → posts au
    format de la veille (x.lire_compte) ; seuls ceux dont la vignette est celle d'une vidéo sont rendus. Ne lance rien
    s'il ne reste pas X_RESERVE_VEILLE lancements gratuits du jour pour la veille TikTok / Instagram."""
    j, h = reste("sft")
    if j <= X_RESERVE_VEILLE or h <= 5:
        print(f"  recherche 𝕏 gratuite : quota gardé pour la veille (reste {j} aujourd'hui, {h} cette heure)", flush=True)
        return []
    acces = {"provider": "sft", "endpoint": "/free/x/search"}
    if _notice("x_recherche", acces, envoyer) is None: return []
    requete = " ".join(str(q).split())[:250] + (f" after:{apres}" if apres else "")
    code, rep = _lancer("x_recherche", acces, {"query": requete, "limit": max(1, min(10, int(n)))}, envoyer)
    trouves = []; _posts_x(rep, trouves)
    try:                                         # la réponse brute, dans le dépôt PRIVÉ seulement (le journal est public)
        d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
        (d / "dernier_x_recherche.json").write_text(json.dumps({"requete": requete, "code": code, "posts": trouves},
                                                               ensure_ascii=False, indent=1)[:40000])
    except Exception: pass
    out, sortes = [], {"video": 0, "photo": 0, "inconnu": 0}
    for v in trouves:
        url = str(v.get("url")).split("?")[0]
        vignette = str(v.get("thumbnailUrl") or v.get("thumbnail") or "")
        # 12/12 : vignette de vidéo → vidéo ; vignette de photo → écarté ; pas de vignette → on laisse le téléchargement
        # sans compte trancher (gratuit, ne coûte aucun lancement Monid)
        sorte = "video" if re.search(r"video_thumb|amplify_video|ext_tw_video", vignette) else ("photo" if vignette else "inconnu")
        sortes[sorte] += 1
        if sorte == "photo": continue
        def nb(k):                               # 12/12 : la recherche rend les nombres en texte (« 2850 »)
            try: return int(float(str(v.get(k)).replace(",", "")))
            except (TypeError, ValueError): return 0
        auteur = v.get("author")
        out.append({"id": url.rstrip("/").split("/")[-1], "compte": (auteur.get("handle") or auteur.get("username") or auteur.get("name"))
                    if isinstance(auteur, dict) else str(auteur or ""), "url": url,
                    "date": str(v.get("postedAt") or "")[:19].replace("T", " "), "texte": str(v.get("text") or ""), "langue": "",
                    "likes": nb("likes"), "reposts": nb("reposts"), "reponses": nb("comments"), "vues": nb("views"),
                    "medias": [{"type": "video", "url": None, "duree": None}], "par": "monid"})
    print(f"  recherche 𝕏 gratuite : code {code}, {len(trouves)} post(s), vignettes {sortes}", flush=True)
    from . import auteurs                        # 18/12 (leçon auteur-du-clip-trie-a-la-source) : pas de page de reprise
    out = auteurs.filtrer(out, quoi="𝕏")
    if envoyer is None and out:
        # 12/12 (Chat, demande 18, piste M) : FxEmbed dit si le post a VRAIMENT une vidéo, sa durée, ses compteurs à jour
        # et sa date exacte (Google rend souvent des compteurs vieux ou absents) ; post sans vidéo écarté
        from . import x
        gardes = []
        for p in out:
            fx = x.fx_post(p["url"])
            if fx is None: gardes.append(p); continue                      # service muet : on garde, le téléchargement tranchera
            if not fx["videos"]: continue
            v = fx["videos"][0]
            p["medias"] = [{"type": "video", "url": v["liens"][0], "duree": v.get("duree")}]
            for k, cle in (("likes", "likes"), ("vues", "vues"), ("reponses", "reponses"), ("reposts", "partages")):
                if isinstance(fx.get(cle), int) and fx[cle] > (p.get(k) or 0): p[k] = fx[cle]
            if fx.get("date"):
                try: p["date"] = dt.datetime.strptime(fx["date"], "%a %b %d %H:%M:%S %z %Y").strftime("%Y-%m-%d %H:%M:%S")
                except ValueError: pass
            gardes.append(p)
        print(f"  FxEmbed : {len(gardes)} post(s) vidéo confirmé(s) sur {len(out)}", flush=True)
        out = gardes
    return out


TIKTOK_RESERVE = 15      # 13/12 : la recherche TikTok par mots laisse toujours 15 lancements du jour au reste
TIKTOK_PAR_PASSAGE = 3   # au plus 3 recherches par passage (un passage du rédacteur = une chaîne)
_TIKTOK_FAITES = [0]


def _videos_tiktok(x, out):
    """Les vidéos d'une réponse de /free/tiktok/search (url …/@compte/video/<id>), où qu'elles soient rangées."""
    if isinstance(x, dict):
        url = str(x.get("url") or x.get("webVideoUrl") or x.get("link") or "")
        if re.search(r"tiktok\.com/@[^/]+/video/\d+", url): out.append({**x, "url": url})
        else:
            for v in x.values(): _videos_tiktok(v, out)
    elif isinstance(x, list):
        for v in x: _videos_tiktok(v, out)


def date_tiktok(vid):
    """L'heure de mise en ligne d'une vidéo TikTok, lue dans son identifiant (ses 32 bits de poids fort sont l'heure Unix) :
    le web ne la donne pas, et sans elle un vieux clip passerait pour l'actu du jour. « » si l'identifiant est illisible."""
    try: t = int(str(vid)) >> 32
    except ValueError: return ""
    if not 1_400_000_000 < t < 2_200_000_000: return ""
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _tiktok_par_web(q, n=10, envoyer=None):
    """13/12 : repli quand l'accès TikTok gratuit est coupé (limite du jour) : la recherche web gratuite (TinyFish, un
    autre quota) avec « site:tiktok.com » rend des liens de vidéos TikTok. Compteurs et date inconnus ; la vidéo est
    téléchargée sans compte puis regardée comme les autres (un clip sans rapport est écarté plus loin)."""
    out = []
    for r in recherche(f"site:tiktok.com {' '.join(str(q).split())[:200]}", 10, envoyer):
        m = re.search(r"https?://(?:www\.|m\.)?tiktok\.com/@([^/?#]+)/video/(\d+)", r["lien"])
        if not m or m.group(2) in {p["id"] for p in out}: continue
        url = f"https://www.tiktok.com/@{m.group(1)}/video/{m.group(2)}"
        out.append({"id": m.group(2), "reseau": "tiktok", "compte": m.group(1), "url": url, "date": date_tiktok(m.group(2)),
                    "texte": f"{r['titre']} {r['texte'][:300]}", "langue": "", "likes": 0, "reposts": 0, "reponses": 0,
                    "vues": 0, "medias": [{"type": "video", "url": url, "duree": None}], "par": "web-tiktok"})
    print(f"  recherche TikTok par le web : {len(out)} vidéo(s)", flush=True)
    from . import auteurs                        # 18/12 (leçon auteur-du-clip-trie-a-la-source) : pas de page de reprise
    return auteurs.filtrer(out, quoi="TikTok par le web")[:n]


def tiktok_chercher(q, n=10, envoyer=None):
    """13/12 (leçon recherche-tiktok-actu ; Glitch2fou n'écrivait plus rien : 14 sujets d'actu sans clip, 𝕏 coupé) :
    recherche GRATUITE de vidéos TikTok publiques par mots (sft /free/tiktok/search). → posts au format de la veille,
    téléchargés ensuite sans compte comme ceux de la veille TikTok. Plafonnée : TIKTOK_PAR_PASSAGE recherches par
    passage, et rien quand il ne reste que TIKTOK_RESERVE lancements du jour."""
    j, h = reste("sft")
    if _TIKTOK_FAITES[0] >= TIKTOK_PAR_PASSAGE:
        print(f"  recherche TikTok : {_TIKTOK_FAITES[0]} recherche(s) déjà faites ce passage", flush=True); return []
    if j <= TIKTOK_RESERVE or h <= 3:
        print(f"  recherche TikTok gratuite : quota gardé (reste {j} aujourd'hui, {h} cette heure) : repli par le web", flush=True)
        _TIKTOK_FAITES[0] += 1
        return _tiktok_par_web(q, n, envoyer)
    acces = {"provider": "sft", "endpoint": "/free/tiktok/search"}
    ch = _notice("tiktok_recherche", acces, envoyer)
    if ch is None: return []
    cle = next((k for k in ch if k.lower() in ("query", "q", "keyword", "keywords", "search", "term")), None) \
        or next((k for k in ch if "quer" in k.lower() or "keyword" in k.lower()), "query")
    champs = {cle: " ".join(str(q).split())[:200]}
    if "limit" in ch: champs["limit"] = max(1, min(10, int(n)))
    _TIKTOK_FAITES[0] += 1
    code, rep = _lancer("tiktok_recherche", acces, champs, envoyer)
    if code in (0, 429): return _tiktok_par_web(q, n, envoyer)        # coupé en cours de route : repli par le web
    trouves = []; _videos_tiktok(rep, trouves)
    from . import reseaux
    out = []
    for v in trouves:
        a = v.get("author")
        if not isinstance(a, dict): v = {**v, "author": {"handle": str(a or "")}}
        pseudo = re.search(r"tiktok\.com/@([^/]+)/", v["url"]).group(1)
        p = reseaux.en_post("tiktok", pseudo, v)
        if p and p["id"] not in {o["id"] for o in out}: out.append({**p, "date": p["date"].replace("T", " "), "par": "monid-tiktok"})
    try:                                         # la réponse brute, dans le dépôt PRIVÉ seulement (le journal est public)
        d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
        (d / "dernier_tiktok_recherche.json").write_text(json.dumps({"requete": champs, "code": code, "rep": rep},
                                                                    ensure_ascii=False, indent=1)[:40000])
    except Exception: pass
    print(f"  recherche TikTok gratuite : code {code}, {len(out)} vidéo(s)"
          + ("" if out or code != 200 else f", forme {json.dumps(forme(rep), ensure_ascii=False)[:300]}"), flush=True)
    from . import auteurs                        # 18/12 (leçon auteur-du-clip-trie-a-la-source) : pas de page de reprise
    return auteurs.filtrer(out, quoi="TikTok")


def lire(liens, envoyer=None):
    """Le texte propre de pages publiques (TinyFish, 10 adresses au plus) → {lien: texte}."""
    liens = [l for l in liens if isinstance(l, str) and l.startswith("http")][:10]
    if not liens: return {}
    acces = {"provider": "tinyfish", "endpoint": "/free/fetch"}
    ch = _notice("lire", acces, envoyer)
    if ch is None: return {}
    cle = next((k for k in ch if "url" in k.lower()), "urls")
    code, rep = _lancer("lire", acces, {cle: liens if ch.get(cle) == "array" or cle.endswith("s") else liens[0]}, envoyer)
    out = []; _resultats(rep, out)
    pages = {r["lien"]: r["texte"] for r in out if len(r["texte"]) > 200}
    if not pages:
        seuls = []; _textes(rep, seuls)
        if seuls and len(liens) == 1: pages = {liens[0]: " ".join(" ".join(t.split()) for t in seuls)[:3000]}
        else: print(f"  monid lire : code {code}, forme {json.dumps(forme(rep), ensure_ascii=False)[:300]}", flush=True)
    return pages


def forme(x, prof=0):
    """La FORME d'une réponse (clés et types, aucune valeur) : seule chose qu'on imprime, le journal est public."""
    if isinstance(x, dict): return {k: forme(v, prof + 1) for k, v in list(x.items())[:25]} if prof < 4 else "{…}"
    if isinstance(x, list): return [forme(x[0], prof + 1)] + [f"×{len(x)}"] if x else []
    return type(x).__name__


def essai():
    """Premier contact : découvre les accès TikTok et YouTube gratuits, range les réponses dans le dépôt privé."""
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    for nom, action, corps in (("decouvrir_tiktok", "discover", {"query": "tiktok transcript free"}),
                               ("decouvrir_youtube", "discover", {"query": "youtube transcript free"}),
                               ("decouvrir_videos", "discover", {"query": "tiktok user videos free"})):
        code, rep = appeler(action, corps)
        (d / f"{nom}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) if not isinstance(rep, str) else json.dumps({"raison": rep}))
        print(f"  monid {nom} : code {code}, forme {json.dumps(forme(rep), ensure_ascii=False)[:400]}", flush=True)
    print("  monid, reste (jour, heure) :", reste(), flush=True)


def x_inventaire():
    """12/12 (compte 𝕏 du bot suspendu) : la famille /free/x/… de Monid, gratuite pour de bon, remplace la lecture de 𝕏."""
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    x = {}
    for q in ("free x twitter user tweets", "free x twitter user timeline posts", "free x twitter search tweets",
              "free x twitter tweet details media video", "free x twitter replies", "free x twitter user profile"):
        code, rep = appeler("discover", {"query": q})
        for r in (rep.get("results") or []) if isinstance(rep, dict) else []:
            if str(r.get("endpoint", "")).startswith("/free/x/") or "twitter" in json.dumps(r).lower():
                x[f"{r.get('provider')}{r.get('endpoint')}"] = r
    notices = {}
    for k, r in x.items():
        if True:                                       # lire une notice ne consomme rien, gratuit ou non
            code, n = appeler("inspect", {"provider": r.get("provider"), "endpoint": r.get("endpoint")})
            notices[k] = n if code == 200 else {"code": code, "raison": str(n)[:300]}
    (d / "x_acces.json").write_text(json.dumps({"vus": x, "notices": notices}, ensure_ascii=False, indent=1))
    print(f"  monid 𝕏 : {len(x)} accès vus, {sum(1 for k in x if '/free/' in k)} gratuits : {sorted(x)[:12]}", flush=True)
    return x


def clips_essai(comptes=("lequipe", "rmcsport")):
    """12/12 : les médias de sport publient les mêmes clips sur TikTok et Instagram, déjà en vertical. Essai des accès
    gratuits « dernières vidéos d'un compte » : la réponse entière est rangée dans le dépôt privé, le journal ne dit que sa forme."""
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    bilan = {}
    for nom, ep in (("tiktok_videos", "/free/tiktok/videos"), ("instagram_reels", "/free/instagram/reels"), ("tiktok_video", "/free/tiktok/video")):
        acces = {"provider": "sft", "endpoint": ep}
        champs = _notice(nom, acces)
        if not champs: print(f"  monid {nom} : notice illisible", flush=True); continue
        if nom == "tiktok_video": continue                                    # notice seulement : il faut un lien de vidéo
        cle = next((k for k in champs if k.lower() in ("handle", "username", "user", "account", "profile", "url")), next(iter(champs)))
        for c in comptes:
            code, rep = _lancer(nom, acces, {cle: c})
            (d / f"essai_{nom}_{c}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1)[:60000])
            bilan[f"{nom}:{c}"] = code
            print(f"  monid {nom} : code {code}, champs {sorted(champs)[:6]}, forme {json.dumps(forme(rep), ensure_ascii=False)[:500]}", flush=True)
    return bilan


RECHERCHES = ("free web search", "free fetch web page content", "free youtube search", "free youtube channel videos",
              "free youtube comments", "free tiktok search", "free tiktok comments", "free instagram reels",
              "free image generation promo", "free video editing promo", "free file storage", "free text to speech voices",
              "free news search", "free sports scores", "free google trends")


def inventaire():
    """Le bot fait lui-même la liste de ce qui est à 0 $ chez Monid (créateur, 11/12 : « tout ce qu'ils ont de gratuit,
    on va utiliser »), rangée dans le dépôt privé. Le catalogue bouge : la liste est refaite chaque semaine."""
    vus = {}
    for q in RECHERCHES:
        code, rep = appeler("discover", {"query": q})
        for r in (rep.get("results") or []) if isinstance(rep, dict) else []:
            if _prix_nul(r):
                vus[f"{r.get('provider')}{r.get('endpoint')}"] = {k: r.get(k) for k in ("provider", "providerName", "endpoint", "description", "label", "limits")}
    d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
    f = d / "gratuits.json"
    try: avant = json.loads(f.read_text())
    except Exception: avant = {}
    avant.update(vus); f.write_text(json.dumps(avant, ensure_ascii=False, indent=1))
    print(f"  monid : {len(vus)} accès gratuits vus à ce passage, {len(avant)} connus ; reste (jour, heure) {reste()}", flush=True)
    r = recherche("Kylian Mbappé Real Madrid dernier match", 4)                # essai réel, sujet public
    p = lire([x["lien"] for x in r[:2]])
    (d / "essai_recherche.json").write_text(json.dumps({"resultats": r, "pages": {k: v[:600] for k, v in p.items()}}, ensure_ascii=False, indent=1))
    print(f"  monid recherche : {len(r)} résultats, {len(p)} pages lues", flush=True)
    x_inventaire(); clips_essai()
    return avant
