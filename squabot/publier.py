"""Publication : chaque vidéo « prete » part sur YouTube à son créneau.

Mode `manuel` :
la vidéo est rangée dans data/A-POSTER.md, avec son lien de téléchargement, son titre et sa description à copier.
Mode `auto` : envoi par l'API YouTube en privé avec passage en public programmé à `date_prevue` (au moins 12 min plus tard).
Réglage : `publication.mode` dans cerveau.yaml.

    python -m squabot publier
"""
import datetime, json, os, re, urllib.error, urllib.request, urllib.parse
from zoneinfo import ZoneInfo
import yaml
from . import config, coffre, vitrine

PARIS = ZoneInfo("Europe/Paris")
VIDEOS = config.RACINE / "data" / "videos"


def reglages():
    f = config.RACINE / "cerveau.yaml"
    c = yaml.safe_load(f.read_text()) if f.exists() else {}
    return (c.get("publication") or {}) | {"mode": (c.get("publication") or {}).get("mode", "manuel")}


def _date(v):
    try: return datetime.datetime.strptime(v.get("date_prevue", "")[:16], "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
    except ValueError: return None


def _jeton(compte):
    r = coffre.lire("youtube", compte)
    corps = urllib.parse.urlencode({"client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                    "refresh_token": r["refresh_token"], "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", corps, timeout=30) as rep:
        return json.load(rep)["access_token"]


def _decalage(v):
    """10/12 (créateur : « qu'on sente un humain derrière ») : jamais pile sur une heure ronde, +3 à +19 min, stable par vidéo."""
    import zlib
    return datetime.timedelta(minutes=3 + zlib.crc32(str(v.get("id", "")).encode()) % 17)


def heure_youtube(v, quand, maintenant):
    if quand and quand.minute % 5 == 0: quand += _decalage(v)
    return max(quand or maintenant, maintenant + datetime.timedelta(minutes=12))


class EnvoiGele(Exception):
    """AUDIT-4PORTES-1812@1 : `publication.envoi: gel` (cerveau.yaml) ; aucun envoi ni reprogrammation vers YouTube."""


def _gel(quoi):
    if str(reglages().get("envoi", "")).lower() == "gel":
        print(f"envoi gelé : {quoi} non fait (publication.envoi: gel)", flush=True)
        raise EnvoiGele(quoi)


def envoyer_youtube(v, fichier, quand):
    """Envoi « resumable » de l'API YouTube Data v3. Renvoie l'identifiant de la vidéo."""
    _gel(f"envoi de {v.get('id')}")
    _oublier(v.get("compte"))
    from . import actu_sortie
    maintenant = datetime.datetime.now(PARIS)
    # Toujours « privée + passage en public programmé » : un envoi direct en public depuis un projet non audité
    # est verrouillé en privé par YouTube, une programmation passe (essai du 29/11/2026 : vidéo publique).
    quand = heure_youtube(v, quand, maintenant)
    mode_actu = actu_sortie.mode()
    if mode_actu in {"observer", "strict"} and not _longue(v):
        data, stock = actu_sortie.finaliser(config.RACINE, VIDEOS, v, maintenant)
        avis = actu_sortie.decision(v, quand, maintenant, data, stock)
        print(f"actu-sortie {avis}", flush=True)
        if mode_actu == "strict" and (quand - maintenant > datetime.timedelta(minutes=20) or avis not in {"monte", "pic"}):
            raise actu_sortie.AttenteActu(avis if avis not in {"monte", "pic"} else "sortie_trop_lointaine")
    jeton = _jeton(v["compte"])
    if mode_actu in {"observer", "strict"} and not _longue(v):
        v["sortie_youtube"] = quand.isoformat()
    statut = {"privacyStatus": "private", "publishAt": quand.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "selfDeclaredMadeForKids": False, "embeddable": True, "publicStatsViewable": True}
    meta = {"snippet": {"title": v["titre"][:100], "description": (v.get("description", "") + ("\n\nÉmojis : Twemoji (CC-BY 4.0)" if any("Twemoji" in c for c in v.get("credits_images") or []) else ""))[:4900],
                        "tags": vitrine.tags_video(v), "categoryId": str((config.themes().get(v.get("theme")) or {}).get("categorie_youtube") or 24),
                        "defaultLanguage": "fr", "defaultAudioLanguage": "fr"},
            "status": statut}
    taille = os.path.getsize(fichier)
    req = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode(), method="POST",
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(taille)})
    with urllib.request.urlopen(req, timeout=60) as rep:
        url = rep.headers["Location"]
    with open(fichier, "rb") as f:
        req = urllib.request.Request(url, data=f.read(), method="PUT",
                                     headers={"Authorization": f"Bearer {jeton}", "Content-Type": "video/mp4"})
    with urllib.request.urlopen(req, timeout=600) as rep:
        vid = json.load(rep)["id"]
    mini = fichier.parent / "miniature.jpg"
    if mini.exists():
        try:
            req = urllib.request.Request(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}",
                                         data=mini.read_bytes(), method="POST",
                                         headers={"Authorization": f"Bearer {jeton}", "Content-Type": "image/jpeg"})
            urllib.request.urlopen(req, timeout=60).read()
        except Exception as e:
            print("  miniature refusée (chaîne non vérifiée par téléphone ?) :", e, flush=True)
    return vid


def raison_http(e):
    """19/12 : « HTTP 403 quotaExceeded » plutôt que « Forbidden » seul (raison de l'API Google, jamais le jeton)."""
    try: r = ",".join(x.get("reason", "") for x in json.loads(e.read().decode())["error"].get("errors") or [])
    except Exception: r = ""
    return RuntimeError(f"HTTP {e.code} {r or e.reason}".strip())


def _get(url, jeton):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e: raise raison_http(e) from None


def etat_videos(compte, ids):
    """{id: (vues, confidentialité, publishAt)} lus par identifiant (lecture authentifiée), pour des vidéos hors des
    derniers envois."""
    jeton, out = _jeton(compte), {}
    ids = list(ids)
    for k in range(0, len(ids), 50):
        for x in _get("https://www.googleapis.com/youtube/v3/videos?part=statistics,status&id=" + ",".join(ids[k:k + 50]), jeton).get("items", []):
            out[x["id"]] = (int(x["statistics"].get("viewCount", 0)), x["status"].get("privacyStatus"), x["status"].get("publishAt"))
    return out


_ENVOIS = {}     # 19/12 (quota) : (chaîne, n) → liste lue à ce passage ; vidée pour la chaîne à chaque écriture YouTube


def _oublier(compte):
    for k in [k for k in _ENVOIS if k[0] == compte]: _ENVOIS.pop(k, None)


def envois_recents(compte, n=50):
    """[(id, titre, vues)] des derniers envois de la chaîne (liste « uploads », privés et programmés compris).
    19/12 (quota YouTube épuisé) : lue UNE fois par passage (3 unités), relue seulement après une écriture sur la chaîne."""
    if (compte, n) not in _ENVOIS: _ENVOIS[(compte, n)] = _envois_recents(compte, n)
    return list(_ENVOIS[(compte, n)])


def _envois_recents(compte, n=50):
    jeton = _jeton(compte)
    pl = _get("https://www.googleapis.com/youtube/v3/channels?part=contentDetails&mine=true", jeton)["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    it = _get(f"https://www.googleapis.com/youtube/v3/playlistItems?part=snippet&maxResults={n}&playlistId={pl}", jeton).get("items", [])
    ids = [x["snippet"]["resourceId"]["videoId"] for x in it]
    vues = {}
    if ids:
        for x in _get("https://www.googleapis.com/youtube/v3/videos?part=statistics,status&id=" + ",".join(ids), jeton).get("items", []):
            vues[x["id"]] = (int(x["statistics"].get("viewCount", 0)), x["status"].get("privacyStatus"), x["status"].get("publishAt"))
    return [(i, x["snippet"]["title"], *vues.get(i, (0, None, None))) for i, x in zip(ids, it)]


def deja_envoyee(v):
    """04/12 (doublon Michael Caine) : un envoi réussi dont l'enregistrement git a échoué ne doit pas repartir.
    → identifiant d'une vidéo de même titre déjà sur la chaîne, sinon None."""
    try:
        return next((i for i, t, *_ in envois_recents(v["compte"]) if t == v["titre"][:100] and i != v.get("remplace")), None)
    except Exception as e:
        print("  vérification des envois impossible :", e, flush=True); return None


def doublons():
    """Même titre envoyé 2 fois sur une chaîne : on garde la plus vue (ou celle notée dans video.json), l'autre repasse
    en privé (réversible, rien n'est supprimé)."""
    connus, anciens = {}, set()          # anciennes versions remplacées : jamais gardées
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("youtube_id"): connus[v["youtube_id"]] = v
        anciens.update(x for x in (v.get("remplace"), v.get("supprimee")) if x)
    for cid, br in coffre.branches().items():
        if "youtube" not in br: continue
        try: env = envois_recents(cid)
        except Exception as e: print(f"{cid} : liste des envois impossible : {e}", flush=True); continue
        par = {}
        for i, t, vues, priv, quand in env: par.setdefault(t, []).append((i, vues, priv, quand))
        for t, l in par.items():
            vivants = [x for x in l if x[2] != "private" or x[3]]          # public ou programmée
            if len(vivants) < 2: continue
            garde = max(vivants, key=lambda x: (x[0] not in anciens, x[1], x[0] in connus))
            for i, *_ in vivants:
                if i == garde[0]: continue
                try: retirer_youtube(cid, i); print(f"{cid} : doublon « {t} » {i} repassé en privé (gardé {garde[0]})", flush=True)
                except Exception as e: print(f"{cid} : doublon {i} non retiré : {e}", flush=True)
            for v in connus.values():
                if v.get("compte") == cid and v.get("titre", "")[:100] == t and v["youtube_id"] != garde[0]:
                    v["youtube_id"] = garde[0]
                    (VIDEOS / v["id"] / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


def jetees():
    """06/12 (créateur, Frigo : « la vidéo en privé, c'est les séquences du 1er épisode ») : une vidéo jetée qui avait
    déjà été envoyée restait en privé sur la chaîne et passait pour un épisode en ligne. Jetée + encore privée sur
    YouTube + presque pas vue → supprimée de YouTube (leçon jetee-retiree-de-youtube). Une vidéo publique n'est jamais
    supprimée ici."""
    par_compte = {}
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("statut") == "rejete" and v.get("youtube_id") and not v.get("supprimee_youtube") and v.get("retiree_par") != "createur":
            par_compte.setdefault(v["compte"], []).append((f, v))
    # 18/12 (Chef, preuve pour Dot) : toute vidéo supprimée ou retirée de YouTube depuis moins de 2 jours est cherchée dans
    # la liste authentifiée des envois ; encore présente et non privée → repassée en privé
    seuil = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).isoformat()[:16]
    retraits = {}
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if str(((v.get("decisions") or [{}])[-1]).get("le") or "") < seuil: continue
        for y in {v.get("supprimee_youtube"), v.get("retiree_youtube")} - {None, v.get("youtube_id") if v.get("statut") != "rejete" else None}:
            retraits.setdefault(v["compte"], set()).add(y)
    for cid, ys in retraits.items():
        try: env = {i: (vues, priv) for i, _t, vues, priv, _q in envois_recents(cid)}
        except Exception as e: print(f"{cid} : liste des envois impossible : {e}", flush=True); continue
        for y in sorted(ys):
            if y not in env: print(f"{cid} : retirée {y} : absente de la liste authentifiée des envois", flush=True); continue
            if env[y][1] == "private": print(f"{cid} : retirée {y} : présente, privée", flush=True); continue
            try: retirer_youtube(cid, y); print(f"{cid} : retirée {y} : encore présente ({env[y][1]}), repassée en privé", flush=True)
            except Exception as e: print(f"{cid} : retirée {y} : encore présente, retrait refusé ({e})", flush=True)
    for cid, l in par_compte.items():
        try: env = {i: (vues, priv) for i, _t, vues, priv, _q in envois_recents(cid)}
        except Exception as e: print(f"{cid} : liste des envois impossible : {e}", flush=True); continue
        # 19/12 (RETRAIT-FILIGRANES) : une jetée plus ancienne que les derniers envois est lue par son identifiant,
        # sinon elle était notée « déjà absente » et restait publique
        manque = [v["youtube_id"] for _f, v in l if v["youtube_id"] not in env]
        if manque:
            try: env.update({i: (x[0], x[1]) for i, x in etat_videos(cid, manque).items()})
            except Exception as e: print(f"{cid} : lecture par identifiant impossible : {e}", flush=True); continue
        for f, v in l:
            yid = v["youtube_id"]
            # 18/12 (Chef/Dot, VIDEO-1S) : preuve au journal de l'état réel d'une vidéo jetée dans les 2 derniers jours,
            # lu dans la liste authentifiée des envois de la chaîne
            dec = str(((v.get("decisions") or [{}])[-1]).get("le") or "")
            if dec >= (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).isoformat()[:16]:
                print(f"{cid} : jetée {yid} : " + ("absente de la liste authentifiée des envois" if yid not in env
                      else f"présente, {env[yid][1]}, {env[yid][0]} vue(s)"), flush=True)
            # 18/12 (copie d'un autre créateur, Content ID) : une vidéo jetée pour copie ou droits repasse en privé
            # même vue ; jamais supprimée (réversible).
            from .controle import COPIE_CREATEUR
            droits = bool(COPIE_CREATEUR.search(v.get("rejet") or "") or re.search(r"droits? d.auteur|content id|vid[ée]o tronqu[ée]e", v.get("rejet") or "", re.I))
            if yid in env and env[yid][0] >= 50 and not droits: continue
            if droits and yid in env and env[yid][0] >= 50:
                if v.get("retiree_youtube") == yid or env[yid][1] == "private": continue
                try:
                    retirer_youtube(cid, yid); v["retiree_youtube"] = yid
                    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                    print(f"{cid} : vidéo jetée pour copie/droits {yid} ({v['id']}) repassée en privé", flush=True)
                except Exception as e: print(f"{cid} : {yid} non repassée en privé : {e}", flush=True)
                continue
            if yid in env and env[yid][1] != "private":
                # 06/12 (leçon compilation-controlee : compilations ratées déjà passées publiques, 0 vue) : une vidéo
                # jetée publique et presque pas vue repasse en privé (réversible), jamais supprimée.
                if v.get("retiree_youtube") == yid: continue
                try:
                    retirer_youtube(cid, yid); v["retiree_youtube"] = yid
                    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                    print(f"{cid} : vidéo jetée {yid} ({v['id']}) publique, repassée en privé", flush=True)
                except Exception as e: print(f"{cid} : {yid} non repassée en privé : {e}", flush=True)
                continue
            try:
                if yid in env: supprimer_youtube(cid, yid)
                v["supprimee_youtube"] = yid; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                print(f"{cid} : vidéo jetée {yid} ({v['id']}) {'supprimée de YouTube' if yid in env else 'déjà absente'}", flush=True)
            except Exception as e: print(f"{cid} : {yid} non supprimée : {e}", flush=True)


def supprimer_youtube(compte, video_id):
    """Supprime définitivement une vidéo (ancienne version remplacée)."""
    _oublier(compte)
    req = urllib.request.Request(f"https://www.googleapis.com/youtube/v3/videos?id={video_id}", method="DELETE",
                                 headers={"Authorization": f"Bearer {_jeton(compte)}"})
    urllib.request.urlopen(req, timeout=30).read()


def marquer_remplacee(video_id, par):
    """Leçon remplacee-fantome (05/12) : l'ancienne version supprimée de YouTube passe en « remplacee », sinon elle restait
    « envoyee » et l'appli la montrait programmée en double (Yamal, manège)."""
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("youtube_id") == video_id and v.get("id") != par and v.get("statut") != "remplacee":
            v.update(statut="remplacee", remplacee_par=par); f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


def separer_creneaux(maintenant=None):
    """14/12 (R-CRENEAU-DOUBLE, correctif rétroactif) : deux Shorts déjà programmés sur YouTube à la même minute → le premier
    envoyé garde son heure, l'autre est reprogrammé sur le premier créneau libre de la grille (config.creneaux_du) du jour,
    sinon des 3 jours suivants. Si YouTube refuse, rien ne bouge. → [(id, avant, après)]."""
    maintenant = maintenant or datetime.datetime.now(PARIS)
    seuil = (maintenant + datetime.timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M")
    lots, faits = {}, []
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        q = str(v.get("date_prevue", ""))[:16]
        if v.get("statut") == "envoyee" and v.get("youtube_id") and not _longue(v) and q > seuil:
            lots.setdefault((v["compte"], q), []).append((f, v))
    comptes = config.comptes()
    for (cid, q), lot in sorted(lots.items()):
        if len(lot) < 2: continue
        for f, v in sorted(lot, key=lambda x: str(x[1].get("envoyee_le", "")))[1:]:
            pris = _creneaux_envoyes()
            jour0 = datetime.date.fromisoformat(q[:10]); cible = None
            for k in range(4):
                j = jour0 + datetime.timedelta(days=k)
                cible = next((f"{j} {h}" for h in sorted(config.creneaux_du((comptes.get(cid) or {}).get("rythme"), j))
                              if f"{j} {h}" > seuil and (cid, f"{j} {h}") not in pris), None)
                if cible: break
            if not cible: continue
            try: reprogrammer_youtube(cid, v["youtube_id"], datetime.datetime.strptime(cible, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS))
            except Exception as e:
                print(f"{v['id']} : séparation refusée par YouTube ({e})", flush=True); continue
            v["doublon_de"] = q; v["date_prevue"] = cible
            f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
            faits.append((v["id"], q, cible)); print(f"{v['id']} : même créneau qu'un autre Short ({q}) → {cible}", flush=True)
    return faits


def reprogrammer_youtube(compte, video_id, quand, restaurer=False):
    """Change l'heure de sortie d'une vidéo déjà envoyée (privée programmée). 05/12 (leçon combler-dans-l-ordre).
    `restaurer` : une retenue dont toutes les portes repassent retrouve sa date. Pendant le gel, AUCUN chemin n'écrit de
    date, restauration comprise (Chat, PR n° 4, cause du dégel raté du 19/12) : la retenue attend le dégel."""
    _gel(f"{'restauration' if restaurer else 'reprogrammation'} de {video_id}")
    _oublier(compte)
    jeton = _jeton(compte)
    corps = json.dumps({"id": video_id, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                        "publishAt": quand.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}).encode()
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=status", data=corps, method="PUT",
                                 headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()


def retirer_youtube(compte, video_id):
    """Repasse une vidéo en privé (sans programmation)."""
    _oublier(compte)
    jeton = _jeton(compte)
    corps = json.dumps({"id": video_id, "status": {"privacyStatus": "private", "publishAt": None,
                                                   "selfDeclaredMadeForKids": False}}).encode()
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=status", data=corps, method="PUT",
                                 headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()
    print(f"  {video_id} repassée en privée (remplacée)", flush=True)


def a_poster(videos):
    """data/A-POSTER.md : la liste à publier à la main, la plus proche en premier."""
    depot = os.environ.get("SQUABOT_DEPOT_DONNEES", "84dr55wgm2-eng/squabot")
    comptes = config.comptes()
    lignes = ["# À poster", "",
              "Vidéos prêtes, dans l'ordre. Pour chacune : télécharger, publier depuis l'appli YouTube (Short), "
              "coller le titre et la description, puis cocher la case dans `video.json` (`\"statut\": \"publie\"`) "
              "ou laisser le bot la voir en ligne.", ""]
    for d, v in videos:
        nom = (comptes.get(v["compte"]) or {}).get("nom", v["compte"])
        lignes += [f"## {v.get('date_prevue', '?')} · {nom}", "",
                   f"**{v['titre']}**", "",
                   f"- Vidéo : https://github.com/{depot}/releases/download/{v['id']}/video.mp4",
                   f"- Miniature : https://github.com/{depot}/releases/download/{v['id']}/miniature.jpg", "",
                   "Description :", "", "```", v.get("description", ""), "```", ""]
    if not videos: lignes.append("Rien à poster pour l'instant.")
    (config.RACINE / "data" / "A-POSTER.md").write_text("\n".join(lignes) + "\n")


def avancer_actu(pretes, maintenant):
    """13/12 (leçon actu-avancee-a-demain ; créateur : « toutes les vidéos sport doivent être d'actualité ») : une chaîne
    `rythme.avance_jours` ne garde aucune vidéo programmée au-delà de cette avance. Le stock écrit avant la règle (UFC 335,
    NBA Cup… prévus 3 jours plus tard) est ramené au dernier jour permis, même heure décalée de 20 min si elle est prise."""
    comptes = config.comptes()
    pris = {(v["compte"], v.get("date_prevue", "")[:16]) for _, v in pretes}
    pris |= _creneaux_envoyes()          # 14/12 (R-CRENEAU-DOUBLE) : les vidéos déjà sur YouTube occupent leur créneau
    for d, v in pretes:
        n = ((comptes.get(v.get("compte")) or {}).get("rythme") or {}).get("avance_jours")
        quand = _date(v)
        # 13/12 (créateur : « on peut poster des vidéos pas forcément inscrites dans la temporalité ») : seule l'actu
        # (vérifiée, tirée d'articles) court après sa fraîcheur ; un moment viral intemporel garde son créneau.
        if not n or not quand or _longue(v) or v.get("verite") == "virale-non-verifiee": continue
        limite = maintenant.date() + datetime.timedelta(days=int(n))
        if quand.date() <= limite: continue
        r = (comptes.get(v.get("compte")) or {}).get("rythme") or {}
        plafond = max(6, 2 * int(r.get("videos_par_jour") or 3))      # ne jamais inonder demain (Glitch2fou : 10 en stock)
        if sum(1 for c, k in pris if c == v["compte"] and k[:10] == str(limite)) >= plafond: continue
        q = quand.replace(year=limite.year, month=limite.month, day=limite.day)
        while (v["compte"], q.strftime("%Y-%m-%d %H:%M")) in pris: q += datetime.timedelta(minutes=20)
        pris.discard((v["compte"], v.get("date_prevue", "")[:16]))
        v["date_prevue"] = q.strftime("%Y-%m-%d %H:%M"); pris.add((v["compte"], v["date_prevue"]))
        print(f"{v.get('id')} : actu ramenée au {v['date_prevue']} (avance {n} j)", flush=True)
        (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


def replanifier(pretes, maintenant):
    """Vidéos en retard (accumulées avant l'audit) : étalées sur les prochains créneaux libres de leur chaîne,
    jamais envoyées d'un coup. Trop vieilles (> 10 jours) : écartées, le buzz est passé."""
    comptes = config.comptes()
    pris = {(v["compte"], v.get("date_prevue", "")[:16]) for _, v in pretes}
    for d, v in pretes:
        quand = _date(v)
        if not quand or quand >= maintenant: continue
        if v.get("express") and maintenant - quand < datetime.timedelta(hours=3): continue   # 08/12 : actu express = tout de suite
        if (maintenant - quand).days > 10:
            v["statut"] = "perimee"; (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n"); continue
        rythme_v = (comptes.get(v["compte"]) or {}).get("rythme") or {}
        jour = maintenant.date()
        while True:
            creneaux = config.creneaux_du(rythme_v, jour, ["08:30", "12:30", "19:00"])
            n = int(((comptes.get(v["compte"]) or {}).get("rythme") or {}).get("tous_les_n_jours") or 1)
            libres = [f"{jour} {h}" for h in sorted(creneaux)
                      if jour.toordinal() % n == 0 and datetime.datetime.strptime(f"{jour} {h}", "%Y-%m-%d %H:%M").replace(tzinfo=PARIS) > maintenant
                      and (v["compte"], f"{jour} {h}") not in pris]
            if libres: break
            jour += datetime.timedelta(days=1)
        pris.add((v["compte"], libres[0])); v["date_prevue"] = libres[0]
        (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
    pretes[:] = [(d, v) for d, v in pretes if v.get("statut") != "perimee"]


def _longue(v):
    return v.get("type") == "compilation" or v.get("format") == "long"


def minimum_jour(cid, comptes=None):
    """12/12 (créateur : « 3 par jour minimum » ; leçon jour-couvert-au-minimum) : le nombre de Shorts qu'une chaîne doit
    sortir par jour (3, 4 sur les chaînes sport) ; même calcul que les créneaux (creneaux.nombre)."""
    from .creneaux import nombre
    return nombre(((comptes or config.comptes()).get(cid) or {}).get("rythme"))


def _creneaux_envoyes():
    """{(chaîne, "AAAA-MM-JJ HH:MM")} des Shorts déjà sur YouTube (envoyés ou publiés)."""
    out = set()
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("statut") in ("envoyee", "publie") and v.get("youtube_id") and not _longue(v):
            out.add((v.get("compte"), str(v.get("date_prevue", ""))[:16]))
    return out


def creneau_deja_pris(v, quand):
    """Vrai si un autre Short de la chaîne est déjà programmé sur YouTube à cette minute (dernier garde-fou avant l'envoi)."""
    if not quand or _longue(v) or v.get("remplace"): return False
    k = quand.astimezone(PARIS).strftime("%Y-%m-%d %H:%M")
    for f in VIDEOS.glob("*/video.json"):
        try: e = json.loads(f.read_text())
        except Exception: continue
        if (e.get("id") != v.get("id") and e.get("compte") == v.get("compte") and e.get("statut") in ("envoyee", "publie")
                and e.get("youtube_id") and str(e.get("date_prevue", ""))[:16] == k and not _longue(e)): return True
    return False


def heures_du_jour(cid, jour, pretes):
    """Heures (« HH:MM ») des Shorts de la chaîne qui sortent ce jour-là : envoyés ou publiés (disque) + prêts (`pretes`)."""
    h = []
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("compte") == cid and v.get("statut") in ("envoyee", "publie") and not _longue(v) and str(v.get("date_prevue", "")).startswith(jour):
            h.append(str(v["date_prevue"])[11:16])
    return h + [str(v["date_prevue"])[11:16] for _, v in pretes if not _longue(v) and v.get("compte") == cid and v.get("statut") == "prete"
                and str(v.get("date_prevue", "")).startswith(jour)]


def videos_du_jour(cid, jour, pretes):
    """Nombre de Shorts de la chaîne qui sortent ce jour-là."""
    return len(heures_du_jour(cid, jour, pretes))


def _jour_couvert(cid, jour, pretes, mini=1):
    """Le jour a-t-il au moins `mini` Shorts ? mini=1 : « rien ne sort » (règle 3, combler) ; minimum_jour : la règle 1."""
    return videos_du_jour(cid, jour, pretes) >= mini


def attend_h3(v, maintenant):
    """Un épisode drama ne part qu'avec ses clips H3. 05/12 : plus jamais la version plans fixes (diaporama banni par le
    créateur le 03/12, défaut grave = jetée, règle 7) : sans clips, l'épisode attend ; le pilote les relance."""
    return bool(v.get("h3_attendu") and not v.get("video_h3_url") and not v.get("youtube_id"))


def jour_de_publication(compte, jour):
    """Chaîne au ralenti (rythme.tous_les_n_jours) : un jour sur n seulement (même règle que le rédacteur)."""
    n = int(((compte or {}).get("rythme") or {}).get("tous_les_n_jours") or 1)
    return datetime.date.fromisoformat(str(jour)[:10]).toordinal() % n == 0


def combler(pretes, maintenant, jours=2):
    """Règle 3 du créateur (03/12) : si RIEN ne sort un jour sur une chaîne (aujourd'hui ET demain, 04/12), sa prochaine vidéo
    prête est avancée. 12/12 : un jour qui a déjà une vidéo mais moins du minimum (3, 4 sport) n'est pas vidé ailleurs pour
    autant : la garantie relance le rédacteur et rationner déplace seulement le surplus. Si une chaîne n'a
    rien qui sort ce jour-là, sa prochaine vidéo prête (plus tard) est avancée à ce jour : au créneau s'il n'est pas passé,
    sinon dans 40 min."""
    comptes = config.comptes()
    # 11/12 (leçon avance-sans-video-prete) : une chaîne dont tout le stock est DÉJÀ ENVOYÉ (programmé sur YouTube)
    # n'avait aucune vidéo « prête » et n'était donc jamais regardée ici : son jour vide restait vide.
    cids = {v["compte"] for _, v in pretes}
    for f in VIDEOS.glob("*/video.json"):
        try: e = json.loads(f.read_text())
        except Exception: continue
        if e.get("statut") == "envoyee" and e.get("youtube_id") and str(e.get("date_prevue", "")) > maintenant.strftime("%Y-%m-%d %H:%M"):
            cids.add(e.get("compte"))
    for k in range(jours):
        jour = (maintenant + datetime.timedelta(days=k)).strftime("%Y-%m-%d")
        for cid in sorted(c for c in cids if c):
            if _jour_couvert(cid, jour, pretes) or not jour_de_publication(comptes.get(cid), jour): continue
            creneaux = config.creneaux_du((comptes.get(cid) or {}).get("rythme"), jour, ["19:00"])
            quand = next((f"{jour} {h}" for h in sorted(creneaux)
                          if datetime.datetime.strptime(f"{jour} {h}", "%Y-%m-%d %H:%M").replace(tzinfo=PARIS) > maintenant + datetime.timedelta(minutes=30)),
                         None)
            if quand is None:                    # plus de créneau aujourd'hui : dans 40 min seulement en journée (créateur 09/12 : « toujours aux bons créneaux »)
                tard = maintenant + datetime.timedelta(minutes=40)
                if not 8 <= tard.hour < 22 or tard.strftime("%Y-%m-%d") != jour:
                    print(f"{cid} : rien le {jour} mais plus de créneau ni d'heure de jour : on n'avance pas la nuit", flush=True); continue
                quand = tard.strftime("%Y-%m-%d %H:%M")
            # 05/12 (leçon combler-dans-l-ordre, Frigo Drama) : d'abord la vidéo DÉJÀ ENVOYÉE et programmée plus tard
            # (sinon l'épisode 3 passait avant l'épisode 2) ; on change son heure de sortie sur YouTube.
            envoyees = []
            for f in VIDEOS.glob("*/video.json"):
                try: e = json.loads(f.read_text())
                except Exception: continue
                if (e.get("compte") == cid and e.get("statut") == "envoyee" and e.get("youtube_id")
                        and str(e.get("date_prevue", "")) > jour + " 23:59"): envoyees.append((f, e))
            if envoyees:
                f, e = min(envoyees, key=lambda x: str(x[1].get("date_prevue", "")))
                try:
                    reprogrammer_youtube(cid, e["youtube_id"], datetime.datetime.strptime(quand, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS))
                    print(f"{e['id']} : rien le {jour} sur {cid} → déjà envoyée, sortie avancée du {e.get('date_prevue')} au {quand}", flush=True)
                    e["avancee_de"] = e.get("date_prevue"); e["date_prevue"] = quand
                    f.write_text(json.dumps(e, ensure_ascii=False, indent=1) + "\n"); continue
                except Exception as x:
                    print(f"{e['id']} : sortie non avancée ({x}) ; on avance une vidéo prête", flush=True)
            plus_tard = sorted((x for x in pretes if x[1]["compte"] == cid and x[1].get("statut") == "prete"
                                and str(x[1].get("date_prevue", "")) > jour + " 23:59"), key=lambda x: x[1].get("date_prevue", ""))
            if not plus_tard: continue
            d, v = plus_tard[0]
            print(f"{v['id']} : rien le {jour} sur {cid} → avancée du {v.get('date_prevue')} au {quand}", flush=True)
            v["avancee_de"] = v.get("date_prevue"); v["date_prevue"] = quand
            (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


def etaler(pretes, maintenant):
    """Deux vidéos prêtes au même créneau sur une chaîne (remplaçante écrite pendant qu'une autre était bloquée) : la
    deuxième passe au créneau libre suivant. 05/12 (créateur : « 2 vidéos par jour », « 13 h c'est tard ») : les vidéos
    prêtes d'une chaîne sont TASSÉES, dans leur ordre, sur ses prochains créneaux libres (rythme.creneaux) : jamais deux
    au même créneau, jamais plus que ses créneaux le même jour, jamais restées à une ancienne heure ni à un jour lointain
    alors qu'un créneau plus proche est libre. Une remplaçante garde le créneau de la vidéo qu'elle remplace."""
    comptes = config.comptes()
    pris = set()                                                                  # (chaîne, "AAAA-MM-JJ HH:MM")
    remplacees = {v.get("remplace") for _, v in pretes if v.get("remplace")}     # 05/12 (Yamal v2) : la remplaçante garde
    for f in VIDEOS.glob("*/video.json"):                                         # le créneau de la vidéo qu'elle remplace
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("youtube_id") and v["youtube_id"] in remplacees: continue
        if v.get("statut") in ("envoyee", "publie"): pris.add((v.get("compte"), str(v.get("date_prevue", ""))[:16]))
    for _, v in pretes:
        if v.get("remplace") and v.get("statut") == "prete" and v.get("date_prevue"):
            pris.add((v["compte"], str(v["date_prevue"])[:16]))
    def nb_jour(cid, jour): return sum(1 for c, q in pris if c == cid and q.startswith(jour))
    depart = (maintenant + datetime.timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M")
    try:
        from . import x as _x; panne = _x.compte_ko()
    except Exception: panne = None
    for d, v in sorted([x for x in pretes if not x[1].get("express")], key=lambda x: x[1].get("date_prevue", "")):  # express : hors créneaux
        if v.get("statut") != "prete" or not v.get("date_prevue") or v.get("remplace"): continue
        cid, q = v["compte"], str(v["date_prevue"])[:16]
        if v.get("rationnee_de") and panne and q > depart and (cid, q) not in pris:   # 10/12 : stock étalé pendant la panne de
            pris.add((cid, q)); continue                                          # la source : on ne le re-tasse pas
        if v.get("avancee_de") and q[:10] == maintenant.strftime("%Y-%m-%d"):     # avancée par combler (jour vide) :
            pris.add((cid, q)); continue                                          # on n'y touche pas (bug du 05/12)
        rythme = (comptes.get(cid) or {}).get("rythme") or {}
        n = int(rythme.get("tous_les_n_jours") or 1)
        j = maintenant.date()
        while True:
            libre = None
            creneaux = sorted(config.creneaux_du(rythme, j, ["19:00"]))
            if j.toordinal() % n == 0 and nb_jour(cid, str(j)) < len(creneaux):
                libre = next((f"{j} {h}" for h in creneaux if f"{j} {h}" > depart and (cid, f"{j} {h}") not in pris), None)
            if libre: break
            j += datetime.timedelta(days=1)
        pris.add((cid, libre))
        if libre != q:
            print(f"{v['id']} : {q} → {libre} (créneaux de {cid})", flush=True)
            v["date_prevue"] = libre
            (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


RATION_JOURS = 7


def rationner(pretes, maintenant):
    """10/12 (compte 𝕏 suspendu : plus aucun clip ne se télécharge, plus rien de neuf ne s'écrit) : tant que la source est
    en panne (x.compte_ko), le stock déjà monté et contrôlé est ÉTALÉ au lieu de sortir tout le même jour puis de laisser
    des jours vides (règle 1 : un jour vide est une panne). 11/12 (créateur : « une vidéo peut sortir mais pas 2 ») : sur les RATION_JOURS jours à venir, un jour sans rien sur une
    chaîne reçoit la dernière vidéo d'un jour précédent qui en a au moins deux ; elle garde son heure (toujours un créneau de
    la chaîne). On ne déplace que le surplus, jamais vers le passé, jamais une express ni une longue. Une vidéo déjà
    envoyée est reprogrammée sur YouTube ; si YouTube refuse, elle ne bouge pas. → [(id, avant, après)]."""
    from . import x
    if not x.compte_ko(): return []
    comptes, faits = config.comptes(), []
    depart = maintenant + datetime.timedelta(minutes=60)
    stock = {}
    connus = {v["id"]: (d / "video.json", v) for d, v in pretes if v.get("statut") == "prete"}
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("statut") == "envoyee" and v.get("youtube_id"): connus.setdefault(v["id"], (f, v))
    for f, v in connus.values():
        if _longue(v) or v.get("express") or v.get("tel_quel"): continue
        from . import actu_sortie
        if actu_sortie.mode() == "strict": continue  # stock non décalé au-delà de la fraîcheur prouvée
        q = _date(v)
        if not q or q <= depart: continue
        stock.setdefault(v["compte"], []).append((f, v))
    for cid, lot in stock.items():
        if (comptes.get(cid) or {}).get("actif") is False: continue
        jours = [(depart + datetime.timedelta(days=k)).strftime("%Y-%m-%d") for k in range(RATION_JOURS)]
        jours = [j for j in jours if jour_de_publication(comptes.get(cid), j)]
        def du(j): return sorted((x for x in lot if str(x[1]["date_prevue"]).startswith(j)), key=lambda x: str(x[1]["date_prevue"]))
        mini = minimum_jour(cid, comptes)
        for j in jours:
            n = videos_du_jour(cid, j, pretes)
            if n >= mini: continue
            # 12/12 (leçon jour-couvert-au-minimum) : un jour vide prend à un jour qui en a deux (11/12) ; un jour sous le
            # minimum ne prend que le SURPLUS d'un jour au-dessus du minimum (jamais faire passer un autre jour sous la règle)
            riches = [k for k in jours if k < j and len(du(k)) >= (2 if n == 0 else mini + 1)]
            if not riches: continue
            f, v = du(riches[-1])[-1]                      # le surplus le plus proche, la dernière de son jour
            avant = str(v["date_prevue"])[:16]
            # 12/12 : le jour visé peut déjà avoir des vidéos : jamais deux au même créneau (son heure, sinon un créneau libre)
            prises = set(heures_du_jour(cid, j, pretes))
            heure = next((h for h in [avant[11:16]] + sorted(config.creneaux_du((comptes.get(cid) or {}).get("rythme"), j))
                          if h not in prises), None)
            if not heure: continue
            apres = f"{j} {heure}"
            if v.get("statut") == "envoyee":
                try: reprogrammer_youtube(cid, v["youtube_id"], datetime.datetime.strptime(apres, "%Y-%m-%d %H:%M").replace(tzinfo=PARIS))
                except Exception as e:
                    print(f"{v['id']} : sortie non reculée ({str(e)[:80]})", flush=True); continue
            v["rationnee_de"] = v.get("rationnee_de") or avant; v["date_prevue"] = apres
            f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
            faits.append((v["id"], avant, apres))
            print(f"{v['id']} : source en panne, stock étalé sur {cid} : {avant} → {apres}", flush=True)
    return faits


def garantie(maintenant=None, jours=2):
    """04/12 (créateur) : chaque chaîne active a ses vidéos aujourd'hui et demain (12/12 : son minimum, 3 ou 4 sport). → [(chaîne, jour)] sans vidéo
    envoyée ni prête ; écrit data/analyse/garantie.json (le workflow relance alors rédacteur + fabrication)."""
    maintenant = maintenant or datetime.datetime.now(PARIS)
    pretes = []
    for f in VIDEOS.glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("statut") == "prete" and not v.get("tel_quel"): pretes.append((f.parent, v))      # 10/12 : un essai écrit tel quel ne part jamais
    trous = []
    for cid, c in config.comptes().items():
        if c.get("actif") is False or "youtube" not in (c.get("publier_sur") or {"youtube": 1}): continue
        for k in range(jours):
            jour = (maintenant + datetime.timedelta(days=k)).strftime("%Y-%m-%d")
            mini = minimum_jour(cid)              # 12/12 : 3 vidéos par jour minimum (4 sport), plus « au moins une »
            if jour_de_publication(c, jour) and not _jour_couvert(cid, jour, pretes, mini): trous.append((cid, jour))
    (config.RACINE / "data" / "analyse").mkdir(parents=True, exist_ok=True)
    (config.RACINE / "data" / "analyse" / "garantie.json").write_text(json.dumps(
        {"date": maintenant.strftime("%Y-%m-%d %H:%M"), "trous": trous}, ensure_ascii=False))
    for cid, jour in trous:
        print(f"MANQUE : {cid} n'a que {videos_du_jour(cid, jour, pretes)}/{minimum_jour(cid)} vidéo(s) le {jour} → rédacteur + "
              "fabrication relancés", flush=True)
    return trous


def _ayant_droit(v):
    """AUDIT-4PORTES-1812@1 : blocage ou refus YouTube relevé par la lecture authentifiée (data/stats, écrit par etat)."""
    try:
        x = json.loads((config.RACINE / "data" / "stats" / f"{v['compte']}.json").read_text())["reseaux"]["youtube"]["videos"][v["youtube_id"]]
    except Exception: return ""
    if x.get("bloque"): return f"ayant droit : vidéo bloquée dans {len(x['bloque'])} pays"
    if x.get("rejet"): return f"ayant droit : refusée par YouTube ({x['rejet']})"
    return ""


def mesurer_portes(f, v):
    """AUDIT-4PORTES-1812@1 : mesure le fichier RÉELLEMENT envoyé (durée ffprobe, LUFS, plus long silence), une fois,
    dans v["portes"]. Hors atelier (pas de SQUABOT_DEPOT_DONNEES) rien n'est téléchargé."""
    if (v.get("portes") or {}).get("silence_max_s") is not None: return
    from . import controle
    d = f.parent; nom = "video_h3.mp4" if v.get("video_h3_url") else "video.mp4"; fichier = d / nom
    depot = os.environ.get("SQUABOT_DEPOT_DONNEES")
    if not fichier.exists() and depot:
        os.system(f"gh release download {v['id']} --repo {depot} --pattern {nom} --dir {d} --clobber")
    if not fichier.exists():
        if depot: v["portes"] = {"erreur": "fichier envoyé introuvable"}
        return
    try:
        v["portes"] = {"duree": round(controle.probe_duree(fichier), 1), "lufs": controle.lufs(fichier),
                       "silence_max_s": controle.silence_max(fichier), "le": datetime.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M")}
    except Exception as e: v["portes"] = {"erreur": f"mesure impossible ({type(e).__name__})"}
    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


def _motif_retenue(v):
    """Raison pour laquelle droits, sources ou portes (AUDIT-4PORTES-1812@1) ne sont pas prouvés (échec FERMÉ), ou ""
    (RETENUE-DROITS-1812@1)."""
    from . import qualite, auteurs
    try: qualite.controler(v)
    except Exception as e: return f"contrôle indisponible ({type(e).__name__}) : jamais un accord"
    m = [auteurs.preuve_manquante(v), _ayant_droit(v)]
    # AUDIT-4PORTES-1812@1 (porte c, échec fermé) : clip ni officiel ni témoin → retenue ; un auteur refusé suit la
    # leçon gelée ayants-droit-bloquants-sans-retrait-du-publie (retiré et jeté par le contrôle)
    m += [f"source « {t} » ni officielle ni témoin : {u}" for u, t in auteurs.source_non_admise(v) if t != "refuse"][:2]
    if (v.get("portes") or {}).get("erreur"): m.append("portes non vérifiables : " + v["portes"]["erreur"])
    m += qualite.portes(v, v.get("portes") or None)
    return " ; ".join(x for x in m if x)


def retenir_programmee(f, v, maintenant):
    """18/12 (Chef, RETENUE des programmées) : une vidéo déjà programmée sur YouTube sans preuve de droits ni de source
    perd sa date de publication et reste privée (« retenue », réversible, jamais supprimée) ; combler prend la suivante.
    Dès que la preuve revient, elle est reprogrammée à sa date (dans l'heure si la date est passée). → True si retenue."""
    motif, yid = _motif_retenue(v), v["youtube_id"]
    if motif:
        if v.get("statut") == "retenue": v["retenue"]["motif"] = motif[:300]
        else:
            try: retirer_youtube(v["compte"], yid)
            except Exception as e: print(f"{v['id']} : programmation non retirée ({type(e).__name__}), on réessaiera", flush=True); return True
            v["retenue"] = {"motif": motif[:300], "depuis": maintenant.strftime("%Y-%m-%d %H:%M"), "statut_avant": "envoyee"}
            v["statut"] = "retenue"
            print(f"{v['id']} : programmée sans preuve → retenue, date retirée sur YouTube ({motif[:120]})", flush=True)
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        return True
    if v.get("statut") != "retenue": return False
    try: quand = _date(v)
    except Exception: quand = maintenant
    if quand <= maintenant + datetime.timedelta(minutes=15):
        quand = (maintenant + datetime.timedelta(hours=1)).replace(second=0, microsecond=0)
    try: reprogrammer_youtube(v["compte"], yid, quand, restaurer=True)
    except Exception as e: print(f"{v['id']} : reprogrammation refusée ({type(e).__name__}), on réessaiera", flush=True); return True
    v.pop("retenue", None)
    v.update(statut="envoyee", date_prevue=quand.strftime("%Y-%m-%d %H:%M"))
    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
    print(f"{v['id']} : retenue levée, reprogrammée le {v['date_prevue']}", flush=True)
    return True


def revoir_programmees(maintenant):
    """05/12 (leçon voix-secours-programmee) : une vidéo déjà envoyée et programmée, fabriquée avant une règle, repasse
    aussi le contrôle. Voix de secours → refabriquée avec la voix de la chaîne (v2 qui remplace l'envoi, même créneau)."""
    from . import qualite
    remplacees = set()
    for f in VIDEOS.glob("*/video.json"):
        try:
            x = json.loads(f.read_text())
            if x.get("youtube_id"): remplacees.add(x.get("remplace"))     # seul un remplacement ENVOYÉ remplace
        except Exception: pass
    for f in sorted(VIDEOS.glob("*/video.json")):
        v = json.loads(f.read_text())
        yid = v.get("youtube_id")
        retenue = v.get("statut") == "retenue" and (v.get("retenue") or {}).get("statut_avant") == "envoyee"
        # AUDIT-4PORTES-1812@1 (U4HPzESJT4w) : un remplacement jamais envoyé (rejeté, jeté, absent) ne dispense pas
        # l'original encore programmé du contrôle
        rp = VIDEOS / str(v.get("remplacee_par") or "_") / "video.json"
        try: remplace_vraiment = bool(v.get("remplacee_par")) and bool(json.loads(rp.read_text()).get("youtube_id"))
        except Exception: remplace_vraiment = False
        # 19/12 (Vigie, Torres jX2DUCw_5-E) : une fiche rejetée qui garde une date à venir sur YouTube la perd, gel ou pas
        # (privée, sans date, jamais supprimée) ; une vidéo déjà sortie n'est jamais touchée
        if v.get("statut") == "rejete" and yid and not v.get("date_retiree") and v.get("supprimee_youtube") != yid:
            try: futur = _date(v) > maintenant
            except Exception: futur = False
            if futur:
                try: retirer_youtube(v["compte"], yid)
                except Exception as e: print(f"{v['id']} : date non retirée ({type(e).__name__}), on réessaiera", flush=True); continue
                v["date_retiree"] = maintenant.strftime("%Y-%m-%d %H:%M")
                f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                print(f"{v['id']} : rejetée mais datée sur YouTube ({yid}) → date retirée, privée", flush=True)
            continue
        if (v.get("statut") != "envoyee" and not retenue) or not yid or yid in remplacees or remplace_vraiment: continue
        try:
            if _date(v) <= maintenant and not retenue: continue
        except Exception: continue
        mesurer_portes(f, v)
        _m = _motif_retenue(v)
        print(f"portes {v['id']} {yid} {v.get('date_prevue')} : " + (_m[:160] if _m else "OK"), flush=True)
        if retenir_programmee(f, v, maintenant): continue
        if not qualite.voix_refusee(v):
            # 06/12 (créateur : « les correctifs ne corrigent pas ce qui a déjà été fait ? ») : une vidéo programmée
            # repasse TOUT le contrôle d'aujourd'hui, pas seulement la voix. Un défaut bloquant → retirée de YouTube et
            # jetée ; le rédacteur réécrit le créneau (règle 2). Un rejet déjà levé à la main n'est pas rejoué.
            try: bloq, _ = qualite.controler(v)
            except Exception as e: print(f"{v['id']} : recontrôle impossible ({e})", flush=True); continue
            # 13/12 (Kane illustré par Bellingham : « hors-sujet » grave confirmé à la fabrication, gardé puis programmé) :
            # les défauts graves du contrôle de la vidéo finie sont relus par le décideur d'aujourd'hui
            from . import verdict as _vd, controle
            for p in (v.get("controle") or {}).get("problemes") or []:
                if p.get("gravite") != "grave": continue
                # 14/12 (revue de Chat) : avant de retirer de YouTube, le défaut ancien doit encore tenir avec les règles
                # d'aujourd'hui (consigne recopiée, fausse alerte déjà démentie : controle.encore_grave), pas seulement matcher
                try: tient = controle.encore_grave(p, v)
                except Exception as e: print(f"{v['id']} : défaut ancien non revérifiable ({e}), vidéo gardée", flush=True); tient = False
                if not tient: continue
                q = str(p.get("quoi") or "") + (f" [nature : {p['nature']}]" if p.get("nature") and p["nature"] != "autre" else "")
                if _vd.grave(q): bloq.append("contrôle de la vidéo finie : " + q[:300])
            leve = str(v.get("rejet_leve") or "")
            bloq = [b for b in bloq if b[:40] not in leve]
            if not bloq: continue
            # 13/12 (leçon decideur-unique) : seul un défaut grave retire de YouTube une vidéo programmée ; un défaut non
            # grave est noté et la vidéo garde son créneau (règle 2 du créateur).
            from . import verdict
            pourquoi = "règles d'aujourd'hui (vidéo programmée) : " + " ; ".join(bloq)
            if verdict.decider(v, pourquoi, "programmee") == "garde":
                avant = json.dumps(v, ensure_ascii=False, sort_keys=True)
                verdict.jeter(v, pourquoi, "programmee")
                if json.dumps(v, ensure_ascii=False, sort_keys=True) != avant:
                    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                    print(f"{v['id']} : programmée, défaut non grave noté, gardée ({pourquoi[:140]})", flush=True)
                continue
            try: supprimer_youtube(v["compte"], yid)
            except Exception as e: print(f"{v['id']} : {yid} non supprimée de YouTube ({e}), on réessaiera", flush=True); continue
            if v.get("serie") and verdict.decider(v, pourquoi, "programmee") == "rejete":
                from . import drama
                drama.rejeter_episode(v, pourquoi); v = json.loads(f.read_text())
            action = verdict.jeter(v, pourquoi, "programmee"); v["supprimee_youtube"] = yid
            if action == "a_fabriquer": v.pop("youtube_id", None)          # réparée : refabriquée puis renvoyée
            f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
            print(f"{v['id']} : programmée mais ratée aujourd'hui → retirée de YouTube, "
                  + ("refabriquée une fois" if action == "a_fabriquer" else "jetée") + f" ({pourquoi[:160]})", flush=True)
            continue
        nid = v["id"] + "-v2"
        d = VIDEOS / nid
        if d.exists(): continue
        garder = {k: v[k] for k in v if k not in ("youtube_id", "envoyee_le", "voix_utilisee", "video_url", "controle", "minutage",
                                                    "rejet_leve", "fabriquee_le", "mesures_fond", "duree", "alerte", "rejet")}
        garder.update(id=nid, statut="a_fabriquer", remplace=yid, refaire=f"voix de secours « {v.get('voix_utilisee') or 'inconnue'} » → voix de la chaîne")
        d.mkdir(parents=True); (d / "video.json").write_text(json.dumps(garder, ensure_ascii=False, indent=1) + "\n")
        v["remplacee_par"] = nid; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{v['id']} : voix de secours sur une vidéo programmée → {nid} à fabriquer (remplace {yid})", flush=True)


def _version_suivante(vid):
    m = re.match(r"^(.*)-v(\d+)$", vid)
    return f"{m.group(1)}-v{int(m.group(2)) + 1}" if m else vid + "-v2"


def refaire_audites():
    """05/12 (leçon audit-applique, créateur : « je l'avais moi-même auditée avec toi et elle est restée pareille ») :
    une leçon réglée qui cite des vidéos (`videos:`) fait refaire CES vidéos avec le moteur corrigé : prête → refabriquée ;
    déjà envoyée ou en ligne → nouvelle version qui la remplace. Une fois par leçon et par vidéo."""
    from . import lecons
    for l in lecons.charger(restaurer_sur_disque=False):
        if l.get("statut") != "reglee": continue
        for vid in l.get("videos") or []:
            f = VIDEOS / vid / "video.json"
            if not f.exists(): continue
            v = json.loads(f.read_text())
            if v.get("remplacee_par") or l["id"] in (v.get("refaite_pour") or []) or v.get("statut") in ("rejete", "remplacee"): continue
            raison = f"leçon {l['id']} : {str(l.get('regle', ''))[:200]}"
            if v.get("statut") in ("prete", "a_valider", "a_verifier") and not v.get("youtube_id"):
                v.update(statut="a_fabriquer", refaire=raison); v.setdefault("refaite_pour", []).append(l["id"])
                f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n"); print(f"{vid} : refabriquée ({raison[:80]})", flush=True)
                continue
            if v.get("youtube_id") and v.get("statut") in ("envoyee", "publie"):
                nid = _version_suivante(vid); d = VIDEOS / nid
                if d.exists(): continue
                garder = {k: v[k] for k in v if k not in ("youtube_id", "envoyee_le", "voix_utilisee", "video_url", "controle", "minutage",
                                                            "rejet_leve", "fabriquee_le", "mesures_fond", "duree", "alerte", "rejet", "refaite_pour")}
                garder.update(id=nid, statut="a_fabriquer", remplace=v["youtube_id"], refaire=raison, refaite_pour=[l["id"]])
                d.mkdir(parents=True); (d / "video.json").write_text(json.dumps(garder, ensure_ascii=False, indent=1) + "\n")
                v["remplacee_par"] = nid; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                print(f"{vid} : auditée ({l['id']}) → {nid} à fabriquer (remplace {v['youtube_id']})", flush=True)


REPECHE_JOURS = 3
ECRAN_CASSE = re.compile(r"image blanche|[ée]cran (?:noir|blanc)|passages? (?:noir|blanc|uni)|fond noir|noir uni", re.I)


def sans_nudite(v):
    """Rejoue le filtre de nudité d'aujourd'hui sur le fichier de la vidéo. Vrai seulement s'il ne voit plus rien ;
    fichier introuvable ou outil absent → Faux (dans le doute, la vidéo reste jetée)."""
    import tempfile
    from pathlib import Path
    from . import surete
    try: import nudenet  # noqa: F401
    except ImportError: return False
    d = tempfile.mkdtemp()
    depot = os.environ.get("SQUABOT_DEPOT_DONNEES", "84dr55wgm2-eng/squabot")
    os.system(f"gh release download {v['id']} --repo {depot} --pattern video.mp4 --dir {d} --clobber >/dev/null 2>&1")
    mp4 = Path(d) / "video.mp4"
    if not mp4.exists() or mp4.stat().st_size < 100000: return False
    return not surete.nudite(mp4)


def repecher(maintenant):
    """10/12 (créateur : « on gaspille plus qu'on produit ») : une règle du contrôle corrigée vaut aussi pour ce qu'elle avait
    jeté à tort. Une vidéo jetée par le contrôle automatique revient « prête » si, avec la règle d'aujourd'hui, AUCUN de ses
    défauts n'est encore grave (controle.encore_grave), qu'elle a moins de 3 jours, que son fichier existe et que son jour
    n'est pas déjà couvert sur la chaîne. Une seule fois par vidéo, une par chaîne et par passage ; elle repasse ensuite le
    recontrôle d'avant publication comme toute vidéo prête. → identifiants repêchés."""
    from . import controle
    faits, chaines = [], set()
    tous = []
    for f in sorted(VIDEOS.glob("*/video.json")):
        try: tous.append((f, json.loads(f.read_text())))
        except Exception: continue
    def couvert(cid, jour):                      # 12/12 : couvert = le minimum de la chaîne (3, 4 sport), plus une seule vidéo
        return sum(1 for _, v in tous if v.get("compte") == cid and v.get("statut") in ("prete", "envoyee", "publie") and not _longue(v)
                   and str(v.get("date_prevue", "")).startswith(jour)) >= minimum_jour(cid)
    for f, v in sorted(tous, key=lambda x: str(x[1].get("date_prevue", ""))):
        retiree = bool(v.get("youtube_id")) and v.get("supprimee_youtube") == v.get("youtube_id")   # retirée de YouTube par nous
        if v.get("statut") != "rejete" or v.get("repechee") or (v.get("youtube_id") and not retiree) or not v.get("video_url"): continue
        if retiree and v.get("retiree_par") == "createur": continue
        if _longue(v) or v.get("compte") in chaines: continue
        r_ancien = str(v.get("rejet", ""))
        pbs = (v.get("controle") or {}).get("problemes") or []
        # 13/12 (leçon repechage-recontrole) : une vidéo finie jetée au recontrôle d'avant publication par une règle que le
        # décideur unique classe aujourd'hui « non grave » (carte 3D prise pour une image fixe, script un peu long…) revient
        # aussi, sauf si sa planche montre un écran cassé (blanc, noir, uni), qu'il faut réparer et non publier.
        # 13/12 (leçon programmee-jetee-a-tort : Simpsons Hit & Run, drone sur l'Everest, notes 8,5 et 5,5, retirées de YouTube
        # le 12/12 pour « 1 clip différent » avant le décideur unique) : un rejet de vidéo programmée suit la même règle.
        recontrole = r_ancien.startswith(("recontrôle avant publication", "règles d'aujourd'hui (vidéo programmée)"))
        if v.get("serie") and r_ancien.startswith("règles d'aujourd'hui"): continue
        if recontrole:
            from . import verdict
            if verdict.decider(v, r_ancien, "recontrole") == "rejete": continue
            if any(ECRAN_CASSE.search(str(p.get("quoi", ""))) for p in pbs): continue
        elif not r_ancien.startswith("contrôle auto"): continue
        nudite = "nudit" in str(v.get("rejet", "")).lower() or "nudit" in str(v.get("alerte", "")).lower()
        if any(controle.encore_grave(p, v) for p in pbs) or (not pbs and not nudite and not recontrole): continue   # 12/12 : avec la vidéo (cartes animées, consignes recopiées)
        try:
            prevue = datetime.datetime.strptime(str(v.get("date_prevue"))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
            quand = (datetime.datetime.strptime(str(v.get("rejet_auto")), "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
                     if v.get("rejet_auto") else prevue)       # le recontrôle ne date pas son rejet : son créneau en tient lieu
        except Exception: continue
        if maintenant - quand > datetime.timedelta(days=REPECHE_JOURS): continue
        # créneau passé : etaler la replace au prochain créneau libre ; seulement une actu d'un jour au plus
        if prevue < maintenant + datetime.timedelta(minutes=30) and (not recontrole or maintenant - prevue > datetime.timedelta(days=1)): continue
        c = config.compte(v.get("compte")) or {}
        if c.get("actif") is False or str(c.get("validation", "auto")).startswith("manuel"): continue
        # 13/12 (Ninho, Orelsan : bonnes vidéos restées jetées parce que leur jour d'origine était couvert, alors que le
        # lendemain manquait de vidéos) : le premier jour non couvert d'ici 2 jours, à partir de son jour d'origine ou
        # d'aujourd'hui ; etaler la pose ensuite au premier créneau libre.
        jour0 = max(prevue.date(), maintenant.date())
        # 13/12 (leçon repechage-jour-lointain : BMF, prévue le 16/12, nudité levée le 13/12, restait jetée car son jour
        # était à plus de 2 jours d'aujourd'hui) : son propre jour, même lointain, puis les 2 suivants
        jour = next((str(jour0 + datetime.timedelta(days=k)) for k in range(3)
                     if not couvert(v.get("compte"), str(jour0 + datetime.timedelta(days=k)))), None)
        if not jour: continue
        if jour != str(v["date_prevue"])[:10]:
            v["repechee_de"] = str(v["date_prevue"])[:16]; v["date_prevue"] = f"{jour} {str(v['date_prevue'])[11:16] or '12:00'}"
        if nudite and not sans_nudite(v): continue      # 11/12 : l'alerte de nudité n'est levée que par le filtre rejoué sur le fichier
        for p in pbs:                            # le contrôle gardé dit la gravité d'aujourd'hui
            if p.get("gravite") == "grave": p["gravite"] = "moyen"; p["declasse"] = True
        if retiree:                              # retirée de YouTube : elle sera renvoyée comme une vidéo neuve
            for k in ("youtube_id", "envoyee_le", "tags_retires"): v.pop(k, None)
        v.update(statut="prete", repechee=maintenant.strftime("%Y-%m-%d %H:%M"), rejet_ancien=v.pop("rejet", ""))
        for k in ("alerte", "statut_force", "lecon"): v.pop(k, None)
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        chaines.add(v.get("compte")); faits.append(v["id"])
        print(f"{v['id']} : repêchée (jetée pour « {v['rejet_ancien'][15:90]} », plus grave avec la règle du jour)", flush=True)
    return faits


def rejet_perime(v):
    """10/12 (poisson Frigo Drama, prête mais jamais envoyée, sans un mot dans le journal) : tout rejet met la vidéo en
    « rejete » ; une vidéo « prete » qui porte encore un motif de rejet de la machine a donc été refabriquée depuis. Le motif
    est périmé : on le range (rejet_ancien) et le recontrôle d'avant publication juge la vidéo telle qu'elle est. → True si rangé."""
    r = str(v.get("rejet") or "")
    if v.get("statut") != "prete" or v.get("alerte") or not r.startswith(("recontrôle", "contrôle auto", "monteur")): return False
    v["rejet_ancien"] = v.pop("rejet")
    print(f"{v.get('id')} : refabriquée depuis son rejet (« {r[:70]} ») : motif périmé rangé, recontrôle", flush=True)
    return True


def verifier_droits(f, v):
    """18/12 (RETENUE-DROITS-1812@1, Chat vérifié par Vigie) : recontrôle avant publication, en échec FERMÉ pour les droits
    et les sources. Recontrôle en panne, ou clip externe sans auteur prouvé (auteurs.preuve_manquante) → la vidéo passe
    « retenue » avec son motif (ni jetée ni retirée : réversible) et ne part pas ; combler prend la suivante. Une retenue
    dont le contrôle passe redevient publiable. → (peut partir, défauts du recontrôle)."""
    from . import qualite, auteurs
    motif, bloq = "", []
    try: bloq, _ = qualite.controler(v)
    except Exception as e: motif = f"contrôle indisponible ({type(e).__name__}) : jamais un accord"
    motif = motif or auteurs.preuve_manquante(v)
    # 19/12 (DEGEL-1912@1) : une source ni officielle ni témoin (média, reprise, alerte) n'est pas un motif « grave » pour
    # le décideur : elle aurait été gardée, donc publiée. Avant tout nouvel envoi, elle retient la vidéo.
    if not motif:
        try:
            n = [f"source « {t} » ni officielle ni témoin : {u}" for u, t in auteurs.source_non_admise(v)]
            if n: motif = " ; ".join(n[:2])
        except Exception as e: motif = f"sources des clips non vérifiées ({type(e).__name__}) : droits non prouvés"
    if motif:
        if v.get("statut") != "retenue":
            v["retenue"] = {"motif": motif[:300], "depuis": datetime.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M"),
                            "statut_avant": v.get("statut")}
            v["statut"] = "retenue"
        else: v["retenue"]["motif"] = motif[:300]
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{v['id']} : retenue ({motif[:120]})", flush=True)
        return False, bloq
    if v.get("statut") == "retenue":
        v["statut"] = (v.pop("retenue", None) or {}).get("statut_avant") or "prete"
        f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{v['id']} : retenue levée, droits prouvés", flush=True)
    return True, bloq


def _poster_alerte(texte):
    """Une ligne sur la PR n° 1 du dépôt privé (guichet lu par Chat et Vigie). → True si posée."""
    from . import doc_chat
    jeton = os.environ.get("SQUABOT_TOKEN")
    if not jeton: return False
    import requests
    try:
        r = requests.post(doc_chat.SONNETTE, json={"body": texte + "\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_"},
                          timeout=20, headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"})
        if r.status_code != 201: print(f"alerte des retenues refusée par GitHub (code {r.status_code})", flush=True)
        return r.status_code == 201
    except Exception as e:
        print(f"alerte des retenues impossible ({type(e).__name__})", flush=True); return False


def alerter_retenues(maintenant, pretes):
    """Garde-fou contre le jour vide (RETENUE-DROITS-1812@1) : une chaîne dont les vidéos du jour sont toutes retenues et
    qui n'a plus rien de couvert aujourd'hui → une alerte (une fois par chaîne et par jour), au lieu de publier sans
    preuve. → chaînes alertées."""
    jour = maintenant.astimezone(PARIS).strftime("%Y-%m-%d")
    retenues = {}
    for g in VIDEOS.glob("*/video.json"):
        try: v = json.loads(g.read_text())
        except Exception: continue
        if v.get("statut") == "retenue" and str(v.get("date_prevue", "")).startswith(jour):
            retenues[v.get("compte")] = retenues.get(v.get("compte"), 0) + 1
    f = config.RACINE / "data" / "analyse" / "retenues_alertes.json"
    try: deja = json.loads(f.read_text())
    except Exception: deja = {}
    alertees = []
    for cid, n in sorted(retenues.items()):
        if f"{cid}|{jour}" in deja or _jour_couvert(cid, jour, pretes, 1): continue
        texte = (f"🔔 Vigie — RETENUE-DROITS | {cid} : {n} vidéo(s) du {jour} retenue(s) (droits ou sources non prouvés), "
                 "aucune autre vidéo ne couvre le jour. Rien n'est publié sans preuve : prouver la source ou remplacer.")
        print(f"ALERTE : {cid} n'a que des vidéos retenues aujourd'hui ({n})", flush=True)
        _poster_alerte(texte)
        deja[f"{cid}|{jour}"] = maintenant.strftime("%Y-%m-%d %H:%M"); alertees.append(cid)
    if alertees:
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(deja, ensure_ascii=False))
    return alertees


def publier():
    from . import actu_sortie
    mode = reglages()["mode"]
    maintenant = datetime.datetime.now(PARIS)
    if str(reglages().get("envoi", "")).lower() == "gel":
        print("envoi gelé : aucun nouvel envoi ni reprogrammation YouTube ce passage (retraits permis)", flush=True)
    revoir_programmees(maintenant)
    try: repecher(maintenant)
    except Exception as e: print("repêchage :", e, flush=True)
    try: refaire_audites()
    except Exception as e: print("refaire_audites :", e, flush=True)
    pretes = []
    for f in sorted(VIDEOS.glob("*/video.json")):
        v = json.loads(f.read_text())
        if v.get("statut") not in ("prete", "a_valider", "retenue"): continue     # 18/12 : une retenue est rejugée à chaque passage
        if v.get("statut") == "retenue" and v.get("youtube_id"): continue      # programmée retenue : revoir_programmees la rejuge
        if rejet_perime(v):                     # refabriquée après un rejet : le vieux motif ne la retient plus, le
            f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")      # recontrôle ci-dessous juge la vidéo d'aujourd'hui
        if v.get("alerte") or v.get("rejet"): continue
        c = config.compte(v.get("compte")) or {}
        if c.get("actif") is False and not v.get("relue"):       # chaîne en préparation : seul ce que le créateur a validé part (04/12)
            print(f"{v['id']} : chaîne {v.get('compte')} inactive", flush=True); continue
        if str(c.get("validation", "auto")).startswith("manuel") and not v.get("relue"):
            print(f"{v['id']} : attend la validation du créateur dans l'appli", flush=True); continue
        # 03/12 (créateur) : une vidéo fabriquée avant une nouvelle règle repasse le contrôle d'aujourd'hui avant de
        # partir (ex. verre WTF du 29/11 : début flou, interdit depuis le 02/12). Ratée → jetée, le rédacteur réécrit.
        # 05/12 (leçon compilation-publiee) : une compilation n'a pas de plans, elle n'assemble que des Shorts déjà
        # contrôlés et publiés : pas de recontrôle par plan (sinon « aucun plan » la jette).
        # 06/12 (leçon compilation-controlee) : la compilation repasse aussi le contrôle (ses Shorts + sa miniature)
        if not v.get("youtube_id") and not str(c.get("validation", "auto")).startswith("manuel"):
            # 18/12 (RETENUE-DROITS-1812@1) : un recontrôle qui plante ne vaut plus accord ; droits et sources en échec FERMÉ
            ok, bloq = verifier_droits(f, v)
            if not ok: continue
            if bloq and all(b.startswith("voix de secours") for b in bloq):
                # 06/12 (leçon voix-gemini-seule) : seule la voix est en cause → le script est bon, on refait la voix
                v.update(statut="a_fabriquer", refaire="voix de secours → voix Gemini de la chaîne")
                f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                print(f"{v['id']} : voix de secours → refabriquée avec la voix de la chaîne", flush=True); continue
            if bloq:
                # 13/12 (leçon decideur-unique) : grave → jetée ; réparable → refabriquée une fois ; non grave → publiée,
                # défaut noté (avant, « script trop long » ou une carte sans clip jetaient une vidéo finie).
                from . import verdict
                motif = "recontrôle avant publication : " + " ; ".join(bloq)
                avant = json.dumps(v, ensure_ascii=False, sort_keys=True)
                action = verdict.jeter(v, motif, "recontrole")
                if json.dumps(v, ensure_ascii=False, sort_keys=True) != avant:
                    f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                if action == "rejete":
                    print(f"{v['id']} : {v['rejet'][:160]}", flush=True); continue
                if action == "a_fabriquer":
                    print(f"{v['id']} : {motif[:140]} → réparée une fois (refabriquée)", flush=True); continue
        if attend_h3(v, maintenant):                             # drama : on attend les vrais clips, sauf créneau proche
            print(f"{v['id']} : attend ses clips H3 (version plans fixes en secours 3 h avant)", flush=True); continue
        th = config.themes().get(v.get("theme") or c.get("theme"), {})      # leçon theme-de-la-video
        if th.get("relecture_obligatoire") and not v.get("relue"):     # actu : la planche doit avoir été relue
            print(f"{v['id']} : en attente de relecture de la planche", flush=True); continue
        pretes.append((f.parent, v))
    pretes.sort(key=lambda x: x[1].get("date_prevue", ""))
    try: alerter_retenues(maintenant, pretes)
    except Exception as e: print(f"alerte des retenues impossible ({type(e).__name__})", flush=True)
    if mode != "auto":
        a_poster(pretes)
        print(f"Mode manuel : {len(pretes)} vidéo(s) dans data/A-POSTER.md", flush=True)
        return
    branches = coffre.branches()
    # 05/12 (leçon compilation-publiee) : la compilation longue du dimanche sort EN PLUS des Shorts : elle ne prend pas
    # de créneau de Short, ne comble pas un jour vide et n'est pas tassée.
    longues = [x for x in pretes if _longue(x[1])]
    pretes = [x for x in pretes if not _longue(x[1])]
    if actu_sortie.mode() != "strict":
        avancer_actu(pretes, maintenant)
        replanifier(pretes, maintenant)
        combler(pretes, maintenant)
        etaler(pretes, maintenant)
        try: rationner(pretes, maintenant)
        except Exception as e: print("étalement du stock :", e, flush=True)
    pretes += longues
    pretes.sort(key=lambda x: x[1].get("date_prevue", ""))
    mode_actu = actu_sortie.mode()
    def ajuster(v, q):
        return heure_youtube(v, q.astimezone(PARIS) if q else None, maintenant)
    slots = (actu_sortie.trier_sorties(pretes, actu_sortie.catalogue(config.RACINE), maintenant, ajuster, _longue)
             if mode_actu == "strict" else [_date(v) for _, v in pretes])
    for (d, v), quand in sorted(zip(pretes, slots), key=lambda p: p[1] or maintenant):
        if quand: quand = quand.astimezone(PARIS)
        if mode_actu == "strict" and not _longue(v):
            q = ajuster(v, quand)
            if quand and quand < maintenant - datetime.timedelta(minutes=35): continue
            if q > maintenant + datetime.timedelta(minutes=20): continue
        if quand and quand > maintenant + datetime.timedelta(hours=24): continue      # trop tôt
        if "youtube" not in branches.get(v["compte"], []): print(f"{v['id']} : chaîne non reliée", flush=True); continue
        nom = "video_h3.mp4" if v.get("video_h3_url") else "video.mp4"     # drama : la version en vrais clips
        fichier = d / nom
        if not fichier.exists():
            depot = os.environ.get("SQUABOT_DEPOT_DONNEES", "84dr55wgm2-eng/squabot")
            os.system(f"gh release download {v['id']} --repo {depot} --pattern {nom} --dir {d} --clobber")
        if _longue(v) and not (d / "miniature.jpg").exists():
            os.system(f"gh release download {v['id']} --repo {os.environ.get('SQUABOT_DEPOT_DONNEES', '84dr55wgm2-eng/squabot')} "
                      f"--pattern miniature.jpg --dir {d} --clobber")
        if not fichier.exists(): print(f"{v['id']} : vidéo introuvable", flush=True); continue
        if _longue(v) and not (d / "miniature.jpg").exists():     # leçon compilation-controlee : jamais de longue sans miniature
            print(f"{v['id']} : pas de miniature, pas d'envoi", flush=True); continue
        # 07/12 (leçon monteur-gemini, correctif rétroactif) : une vidéo fabriquée avant le monteur Gemini est regardée et
        # écoutée en entier avant de partir ; un défaut grave confirmé de près → jetée, le rédacteur réécrit le créneau.
        if not _longue(v) and not (v.get("controle") or {}).get("monteur"):
            try:
                from . import controle
                c = controle.controler(v, fichier, ia=True)
                if c.get("monteur"):
                    v["controle"] = c
                    graves = [p["quoi"] for p in c["problemes"] if p["gravite"] == "grave"]
                    if graves and not v.get("statut_force"):
                        from . import verdict              # 13/12 : le décideur unique tranche (leçon decideur-unique)
                        verdict.jeter(v, "monteur Gemini avant publication : " + " ; ".join(graves), "monteur")
                    (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
                    if v["statut"] in ("rejete", "a_fabriquer"):
                        print(f"{v['id']} : {v['rejet'][:200]}", flush=True); continue
            except Exception as e:
                print(f"{v['id']} : monteur impossible ({e}), vidéo déjà contrôlée à la fabrication", flush=True)
        try:
            vid = deja_envoyee(v)
            if vid: print(f"{v['id']} : déjà sur la chaîne ({vid}), pas de nouvel envoi", flush=True)
            elif creneau_deja_pris(v, quand):        # 14/12 (R-CRENEAU-DOUBLE) : jamais deux Shorts au même créneau
                print(f"{v['id']} : créneau {quand:%Y-%m-%d %H:%M} déjà pris sur YouTube, replacé au prochain passage", flush=True)
                continue
            else:
                vid = envoyer_youtube(v, fichier, quand)
                from .conso import noter; noter("youtube:envoi")
        except actu_sortie.AttenteActu:
            continue
        except EnvoiGele:
            continue
        except Exception as e:
            from .conso import noter; noter("youtube:envoi", refus=True, jour="quota" in (str(e) + str(getattr(e, 'reason', ''))).lower() or getattr(e, 'code', 0) == 403)
            print(f"{v['id']} : envoi refusé : {e}", flush=True); continue
        if quand and mode_actu == "strict" and not _longue(v):
            v["date_prevue"] = quand.strftime("%Y-%m-%d %H:%M")
        v.update(statut="envoyee", youtube_id=vid, tags_poses=True, envoyee_le=maintenant.strftime("%Y-%m-%d %H:%M"))
        if v.get("remplace"):                      # ancienne version : supprimée (demande du créateur, pas de doublon en privé)
            try:
                supprimer_youtube(v["compte"], v["remplace"]); v["supprimee"] = v.pop("remplace")
                marquer_remplacee(v["supprimee"], v["id"])
            except Exception as e:
                print(f"  ancienne version {v['remplace']} non retirée : {e}", flush=True)
        (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{v['id']} → https://youtu.be/{vid}", flush=True)
        from .notif import envoyer
        envoyer(f"{(config.compte(v['compte']) or {}).get('nom', v['compte'])} : vidéo programmée",
                f"« {v.get('titre')} » sort {quand.astimezone(ZoneInfo('America/Toronto')).strftime('%d/%m à %H:%M') + ' (Ottawa)' if quand else 'bientôt'}.", 2, "clapper",
                f"https://youtu.be/{vid}")
    a_poster([x for x in pretes if x[1].get("statut") != "envoyee"])


def sans_tags():
    """Retire les tags des vidéos envoyées avant le 14/12 (demande du créateur, 29/11). Depuis le 14/12 (créateur : « des bons
    tags pour le référencement, pour les vidéos aussi »), les vidéos partent avec leurs tags (tags_poses) : on n'y touche pas."""
    for f in sorted(VIDEOS.glob("*/video.json")):
        v = json.loads(f.read_text())
        if not v.get("youtube_id") or v.get("tags_retires") or v.get("tags_poses") or v.get("statut") == "rejete": continue
        try:
            jeton = _jeton(v["compte"])
            h = {"Authorization": f"Bearer {jeton}"}
            with urllib.request.urlopen(urllib.request.Request(
                    f"https://www.googleapis.com/youtube/v3/videos?part=snippet&id={v['youtube_id']}", headers=h), timeout=30) as r:
                items = json.load(r).get("items") or []
            if not items: continue
            sn = items[0]["snippet"]
            corps = {"id": v["youtube_id"], "snippet": {"title": sn["title"], "description": sn.get("description", ""),
                                                        "categoryId": sn.get("categoryId", "24"), "tags": [],
                                                        "defaultLanguage": sn.get("defaultLanguage", "fr")}}
            req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=snippet", data=json.dumps(corps).encode(),
                                         method="PUT", headers={**h, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).read()
            v["tags_retires"] = True; f.write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
            print(f"{v['id']} : tags retirés", flush=True)
        except Exception as e:
            print(f"{v['id']} : tags non retirés : {e}", flush=True)
