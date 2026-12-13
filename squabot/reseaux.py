"""Veille TikTok et Instagram, sans compte à nous (12/12, créateur : « Utilisons Monid alors et le problème est réglé »).
Le compte 𝕏 du bot est suspendu : plus aucun clip n'entrait. Les mêmes médias publient les mêmes clips sur TikTok et
Instagram, déjà en vertical. Monid (accès gratuits, 0 $) rend les 10 derniers posts d'un compte public, sans lien de
fichier : la vidéo est prise sur la page publique au moment où le bot la regarde (x.telecharger, sans compte ni cookie).
Les posts vont dans le même index que ceux de 𝕏 (data/x/<jour>.json) : candidats, visionnage et rédacteur ne changent pas."""
import datetime, json, re, time
from . import config, monid

ACCES = {"tiktok": ("/free/tiktok/videos", "videos"), "instagram": ("/free/instagram/reels", "reels")}
DELAI_H = 6          # créateur, 11/12 : un clip posté le matin n'attend pas le soir → chaque compte relu toutes les 6 h
RESERVE_JOUR = 70    # lancements gratuits laissés aux autres usages de Monid (recherche web, transcription)
# 13/12 (leçon recherche-tiktok-actu) : 40 → 70. La veille relit les mêmes 45 comptes ; la recherche TikTok par mots vise
# directement le sujet d'actu sans clip (15 toujours gardés au bout : ~55 recherches par jour pour le rédacteur).
RESERVE_HEURE = 8
ABANDON = 3          # « introuvable » trois fois de suite : mauvais pseudo, on ne le relit plus (0 lancement gaspillé)
PAUSE = 8            # s entre deux lectures (le fournisseur coupe au-delà de ~5 appels par minute)
PAR_PASSAGE = 8      # 24 passages × 8 = 192 lectures au plus ; la réserve et la limite du jour coupent avant


def est_reseau(url):
    return bool(re.search(r"//(www\.|m\.|vm\.)?(tiktok|instagram)\.com/", str(url or "")))


def fiche():
    """sources/reseaux.yaml → [{cle, reseau, pseudo, chaine, theme}]. Un bloc porte le nom d'une chaîne (posts réservés
    à elle) ou un autre nom (posts partagés : chaque chaîne prend ceux de son thème)."""
    import yaml
    f = config.RACINE / "sources" / "reseaux.yaml"
    if not f.exists(): return []
    chaines, out, vus = set(config.comptes()), [], set()
    for bloc, c in (yaml.safe_load(f.read_text()) or {}).items():
        if not isinstance(c, dict): continue
        for reseau in ACCES:
            for pseudo in c.get(reseau) or []:
                pseudo = str(pseudo).lstrip("@").strip()
                cle = f"{reseau}:{pseudo.lower()}"
                if not pseudo or cle in vus: continue
                vus.add(cle)
                out.append({"cle": cle, "reseau": reseau, "pseudo": pseudo, "theme": c.get("theme") or "divers",
                            "chaine": bloc if bloc in chaines else None, "toutes": float(c.get("toutes") or DELAI_H)})
    return out


def _etat_f(): return config.RACINE / "data" / "x" / "reseaux.json"


def _etat():
    try: return json.loads(_etat_f().read_text())
    except Exception: return {}


def en_post(reseau, pseudo, v):
    """Un élément rendu par Monid → un post au format de la veille 𝕏 (x.lire_compte). None s'il n'est pas utilisable."""
    url = str(v.get("url") or "").split("?")[0]
    if not est_reseau(url): return None
    pid = url.rstrip("/").split("/")[-1]                 # le même identifiant que x.regarder (dossier data/x/vus/<id>)
    if not pid: return None
    n = lambda k: v.get(k) if isinstance(v.get(k), (int, float)) else 0
    return {"id": pid, "reseau": reseau, "compte": (v.get("author") or {}).get("handle") or pseudo, "url": url,
            "date": str(v.get("postedAt") or "")[:19], "texte": str(v.get("text") or ""), "langue": "",
            "likes": n("likes"), "reposts": n("shares"), "reponses": n("comments"), "vues": n("views"),
            "medias": [{"type": "video", "url": url, "duree": v.get("durationSeconds")}]}


def lire_compte(reseau, pseudo, envoyer=None):
    """Derniers posts vidéo d'un compte public. → (posts, code) ; code 404 = compte introuvable, 0 = pas lancé."""
    ep, champ = ACCES[reseau]
    code, rep = monid.appeler("run", {"provider": "sft", "endpoint": ep, "input": {"body": {"handle": pseudo, "limit": 10}}}, envoyer)
    if code == 200 and isinstance(rep, dict):
        sortie = rep.get("output")
        # 12/12 (Chat, demande 12 bis) : seul un 404 DU FOURNISSEUR dit « pseudo introuvable » ; une réponse sans sortie ni
        # statut, ou sans liste de vidéos, est illisible (-2) : ce compte est sauté sans être compté
        if sortie is None: code = ((rep.get("providerResponse") or {}).get("httpStatus")) or -2
        elif not isinstance(sortie, dict) or not isinstance(sortie.get(champ), list): code = -2
        else: return [p for p in (en_post(reseau, pseudo, v) for v in sortie[champ] if isinstance(v, dict)) if p], 200
    return [], code


def a_lire(comptes, etat, n, maintenant=None):
    """Les comptes à lire à ce passage : jamais lus d'abord, puis les plus en retard sur leur délai ; jamais avant ce
    délai (6 h, ou « toutes » du bloc), jamais un pseudo introuvable ABANDON fois de suite."""
    mnt = maintenant or datetime.datetime.utcnow()
    def age(c):
        e = etat.get(c["cle"]) or {}
        try: return (mnt - datetime.datetime.fromisoformat(e["lu_le"])).total_seconds() / 3600
        except Exception: return 1e9
    delai = lambda c: c.get("toutes") or DELAI_H          # « toutes: 12 » dans la fiche : bloc moins pressé, relu deux fois par jour
    bons = [c for c in comptes if (etat.get(c["cle"]) or {}).get("introuvable", 0) < ABANDON and age(c) >= delai(c)]
    return sorted(bons, key=lambda c: -age(c) / delai(c))[:n]


def suivre(par_passage=PAR_PASSAGE, envoyer=None):
    """Lit quelques comptes TikTok et Instagram (les moins récemment lus) et range leurs posts dans l'index du jour."""
    from . import x
    comptes, etat = fiche(), _etat()
    if not comptes: print("veille réseaux : aucun compte dans sources/reseaux.yaml", flush=True); return []
    lus, nouveaux = {}, 0
    for c in a_lire(comptes, etat, par_passage):
        j, h = monid.reste("sft")
        if j <= RESERVE_JOUR or h <= RESERVE_HEURE:
            print(f"veille réseaux : réserve gratuite atteinte (reste {j} aujourd'hui, {h} cette heure), on s'arrête", flush=True); break
        if lus and not envoyer: time.sleep(PAUSE)                # 12/12 : 5 appels d'affilée → 429 au 6e ; on s'espace
        posts, code = lire_compte(c["reseau"], c["pseudo"], envoyer)
        if code in (0, -1, 429) or (isinstance(code, int) and code >= 500):
            # pas lu (limite ou panne) : ni « lu », ni « introuvable » — il sera repris au passage suivant
            print(f"veille réseaux : Monid refuse pour l'instant (code {code}), on s'arrête", flush=True); break
        if code == -2:
            print(f"  {c['reseau']} @{c['pseudo']} : réponse illisible, repris au passage suivant", flush=True); continue
        e = etat.setdefault(c["cle"], {})
        e["lu_le"] = datetime.datetime.utcnow().isoformat(timespec="minutes")
        e["introuvable"] = 0 if code == 200 else e.get("introuvable", 0) + (1 if code == 404 else 0)
        if code == 200: e["posts"] = e.get("posts", 0) + len(posts)
        lus[c["cle"]] = (c, posts)
        print(f"  {c['reseau']} @{c['pseudo']} : {len(posts)} vidéo(s)" + ("" if code == 200 else f" (code {code})"), flush=True)
    sortie = config.RACINE / "data" / "x" / f"{datetime.date.today()}.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    tout = {p["id"]: p for p in (json.loads(sortie.read_text()) if sortie.exists() else [])}
    for c, posts in lus.values():
        for p in posts:
            p["theme"] = p["theme_compte"] = c["theme"]
            if c["chaine"]: p["chaine"] = c["chaine"]
            p["buzz"] = x.noter(p)
            nouveaux += p["id"] not in tout
            tout[p["id"]] = p
    if lus:
        sortie.write_text(json.dumps(sorted(tout.values(), key=lambda p: -p.get("buzz", 0)), ensure_ascii=False, indent=1))
        _etat_f().write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True))
    morts = [k for k, e in etat.items() if e.get("introuvable", 0) >= ABANDON]
    print(f"veille réseaux : {len(lus)} compte(s) lus, {nouveaux} nouvelle(s) vidéo(s), {len(morts)} pseudo(s) introuvable(s)", flush=True)
    return [p for _, posts in lus.values() for p in posts]


def essai(n=2):
    """Preuve que le fichier vidéo se télécharge depuis la page publique, sans compte : n clips courts par réseau, pris
    dans l'index. Le journal (public) ne dit que la taille et la durée ; le détail va dans le dépôt privé."""
    import tempfile
    from pathlib import Path
    from . import x
    posts = []
    for f in sorted((config.RACINE / "data" / "x").glob("20*.json"))[-2:]:
        posts += [p for p in json.loads(f.read_text()) if p.get("reseau")]
    bilan = []
    for reseau in ACCES:
        if not any(p["reseau"] == reseau for p in posts): posts += lire_compte(reseau, "lequipe")[0]   # rien dans l'index : un compte sûr
        courts = [p for p in posts if p["reseau"] == reseau and 4 <= (p["medias"][0].get("duree") or 0) <= 60][:n]
        for k, p in enumerate(courts, 1):
            d = Path(tempfile.mkdtemp())
            try: fichiers = [f for f in x.telecharger(p["url"], d) if f.endswith(".mp4")]
            except BaseException as e: fichiers = []; print(f"  {reseau} n° {k} : erreur {type(e).__name__}", flush=True)
            ligne = {"reseau": reseau, "id": p["id"], "ok": bool(fichiers)}
            if fichiers:
                l, h = x._dimensions(fichiers[0]); ligne.update(largeur=l, hauteur=h, octets=Path(fichiers[0]).stat().st_size)
            bilan.append(ligne)
            print(f"  {reseau} n° {k} : " + (f"{ligne['largeur']}x{ligne['hauteur']}, {ligne['octets'] // 1000} ko" if fichiers else "pas de fichier"), flush=True)
        if not courts: print(f"  {reseau} : aucun clip court dans l'index", flush=True)
    f = config.RACINE / "data" / "analyse" / "monid" / "essai_telechargement.json"
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    tk = next((p for p in posts if p.get("reseau") == "tiktok" and (p.get("reponses") or 0) >= 5), None)
    if tk:                                            # 12/12 : les commentaires du clip d'origine se lisent aussi (journal : nombres)
        cs = commentaires(tk["url"])
        print(f"  commentaires tiktok : {len(cs)} gardés, likes du premier {cs[0]['likes'] if cs else 0}", flush=True)
        (f.parent / "essai_commentaires.json").write_text(json.dumps({"id": tk["id"], "commentaires": cs}, ensure_ascii=False, indent=1))
    return bilan


# 12/12 (créateur : « On peut analyser les commentaires pour aider la narration ? ») : les commentaires les plus aimés sous
# le clip d'origine disent ce que le public y voit (la blague, le débat, la question). Ils donnent le TON et l'ANGLE au
# rédacteur, jamais des faits. Accès gratuits Monid : TikTok et YouTube (Instagram n'en a pas). Un clip = un appel au plus,
# gardé en cache (data/x/commentaires/<id>.json) : le même clip relu par le rédacteur puis par les réponses ne coûte rien.
COMMENTAIRES = {"tiktok": "/free/tiktok/comments", "youtube": "/free/youtube/comments"}


def _sorte(url):
    u = str(url or "")
    if "tiktok.com" in u: return "tiktok"
    if re.search(r"(youtube\.com/(watch|shorts/)|youtu\.be/)", u): return "youtube"
    return None


def _commentaires_trouves(x, out):
    """Tout objet qui porte un texte de commentaire, où qu'il soit rangé dans la réponse du fournisseur."""
    if isinstance(x, dict):
        texte = next((x[k] for k in ("text", "comment", "content", "textOriginal", "textDisplay") if isinstance(x.get(k), str)), None)
        if texte and texte.strip():
            likes = next((x[k] for k in ("likes", "likeCount", "diggCount", "likesCount") if isinstance(x.get(k), (int, float))), 0)
            out.append({"texte": " ".join(texte.split())[:300], "likes": int(likes or 0)})
        else:
            for v in x.values(): _commentaires_trouves(v, out)
    elif isinstance(x, list):
        for v in x: _commentaires_trouves(v, out)


def _maximum(x, champ):
    """Le « maximum » annoncé pour un champ dans une notice (schéma JSON), où qu'il soit ; None sinon."""
    if isinstance(x, dict):
        pr = x.get("properties")
        if isinstance(pr, dict) and isinstance(pr.get(champ), dict) and isinstance(pr[champ].get("maximum"), (int, float)):
            return int(pr[champ]["maximum"])
        for v in x.values():
            m = _maximum(v, champ)
            if m: return m
    elif isinstance(x, list):
        for v in x:
            m = _maximum(v, champ)
            if m: return m
    return None


def commentaires(url, n=12, envoyer=None):
    """Les n commentaires les plus aimés sous un clip public (TikTok ou YouTube) → [{texte, likes}] ; [] si rien.
    Les liens, les @ et les commentaires trop courts sont écartés : on garde ce qui dit quelque chose."""
    sorte = _sorte(url)
    if not sorte: return []
    cle = re.sub(r"[^A-Za-z0-9_-]", "", str(url).split("?")[0].rstrip("/").split("/")[-1].replace("watch", ""))[:40] or "x"
    if sorte == "youtube":
        m = re.search(r"(?:v=|shorts/|youtu\.be/)([A-Za-z0-9_-]{6,})", str(url)); cle = m.group(1) if m else cle
    cache = config.RACINE / "data" / "x" / "commentaires" / f"{sorte}-{cle}.json"
    if cache.exists():
        try: return json.loads(cache.read_text())[:n]
        except Exception: pass
    acces = {"provider": "sft", "endpoint": COMMENTAIRES[sorte]}
    champs = monid._notice(f"{sorte}_commentaires", acces, envoyer) or {}
    cible = next((k for k in champs if "url" in k.lower()), None) or next(
        (k for k in champs if k.lower() in ("video", "videoid", "video_id", "id", "post")), "video")
    entree = {cible: str(url).split("?")[0] if sorte == "tiktok" else str(url).split("&")[0]}
    try: notice = json.loads((config.RACINE / "data" / "analyse" / "monid" / f"notice_{sorte}_commentaires.json").read_text())
    except Exception: notice = {}
    for k in champs:                                  # le nombre demandé reste sous le maximum annoncé par la notice
        if k.lower() in ("limit", "count", "max", "maxresults", "max_results"):
            entree[k] = min(40, _maximum(notice, k) or 20)
    sec = monid.CHAMP.get(f"{sorte}_commentaires/section") or "body"
    code, rep = monid.appeler("run", {**acces, "input": {sec: entree}}, envoyer)
    if code == 400 and len(entree) > 1:               # 12/12 (essai réel : 400) : on redemande avec l'adresse seule
        entree = {cible: entree[cible]}
        code, rep = monid.appeler("run", {**acces, "input": {sec: entree}}, envoyer)
    out = []
    if code == 200: _commentaires_trouves((rep or {}).get("output") if isinstance(rep, dict) else rep, out)
    if not out:                                       # rien de lu : la réponse brute va au dépôt privé, la FORME au journal
        d = config.RACINE / "data" / "analyse" / "monid"; d.mkdir(parents=True, exist_ok=True)
        try: (d / f"dernier_vide_{sorte}_commentaires.json").write_text(json.dumps({"code": code, "entree_champs": list(entree), "rep": rep}, ensure_ascii=False, indent=1)[:8000])
        except Exception: pass
        print(f"  commentaires {sorte} : code {code}, champs envoyés {list(entree)}, forme {monid.forme(rep)}"[:400], flush=True)
        return []
    garde, vus = [], set()
    for c in sorted(out, key=lambda c: -c["likes"]):
        t = re.sub(r"https?://\S+|@\w+", "", c["texte"]).strip()
        if len(t) < 12 or t.lower() in vus: continue
        vus.add(t.lower()); garde.append({"texte": t, "likes": c["likes"]})
    cache.parent.mkdir(parents=True, exist_ok=True); cache.write_text(json.dumps(garde[:30], ensure_ascii=False, indent=1))
    return garde[:n]
