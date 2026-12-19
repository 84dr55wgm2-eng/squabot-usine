"""État compact pour l'appli tablette et ses widgets (data/etat.json), avec les vraies statistiques YouTube.

    python -m squabot etat        # relève les stats YouTube puis écrit data/etat.json
"""
import datetime, json, os, urllib.request
from zoneinfo import ZoneInfo
from . import config

PARIS = ZoneInfo("Europe/Paris")
VIDEOS = config.RACINE / "data" / "videos"
ETAPES = {"a_fabriquer": "fabrication", "en_fabrication": "fabrication", "a_verifier": "a_verifier", "prete": "prete",
          "a_valider": "prete", "envoyee": "programmee", "publiee": "publiee", "suspendue": "a_verifier", "retenue": "a_verifier", "a_refaire": "fabrication"}


def _api(url, jeton):
    import urllib.error
    from .publier import raison_http
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e: raise raison_http(e) from None


def stats_youtube():
    """Abonnés, vues et compteurs par vidéo, pour chaque chaîne reliée. Quelques unités de quota par appel."""
    from . import coffre, publier
    branches = coffre.branches()
    videos = [json.loads(f.read_text()) for f in sorted(VIDEOS.glob("*/video.json"))]
    for cid in config.comptes():
        if "youtube" not in branches.get(cid, []): continue
        try:
            j = publier._jeton(cid)
            ch = (_api("https://www.googleapis.com/youtube/v3/channels?part=statistics,snippet&mine=true", j).get("items") or [{}])[0]
            ids = [v["youtube_id"] for v in videos if v.get("compte") == cid and v.get("youtube_id")]
            par = {}
            for k in range(0, len(ids), 50):
                # 12/12 (monétisation) : contentDetails ne coûte rien de plus et montre les vidéos bloquées par un ayant droit
                for it in _api("https://www.googleapis.com/youtube/v3/videos?part=statistics,status,contentDetails&id=" + ",".join(ids[k:k + 50]), j).get("items", []):
                    s, st = it.get("statistics", {}), it.get("status", {})
                    rr = (it.get("contentDetails") or {}).get("regionRestriction") or {}
                    par[it["id"]] = {"vues": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                                     "commentaires": int(s.get("commentCount", 0)), "visibilite": st.get("privacyStatus"),
                                     "publication": st.get("publishAt"), "bloque": rr.get("blocked") or [],
                                     "autorise": rr.get("allowed"), "rejet": st.get("rejectionReason")}
        except Exception as e:
            print(f"  stats {cid} : {e}", flush=True); continue
        s = ch.get("statistics", {})
        f = config.RACINE / "data" / "stats" / f"{cid}.json"; f.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(f.read_text()) if f.exists() else {}
        yt = (old.get("reseaux") or {}).get("youtube", {})
        sn = ch.get("snippet") or {}
        yt.update(avatar=((sn.get("thumbnails") or {}).get("medium") or (sn.get("thumbnails") or {}).get("default") or {}).get("url"),
                  titre=sn.get("title"), handle=sn.get("customUrl"))
        yt.update(abonnes=int(s.get("subscriberCount", 0)), vues_total=int(s.get("viewCount", 0)),
                  nb_videos=int(s.get("videoCount", 0)), videos=par, vues_30j=sum(x["vues"] for x in par.values()),
                  maj=datetime.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M"))
        old.setdefault("reseaux", {})["youtube"] = yt
        f.write_text(json.dumps(old, ensure_ascii=False, indent=1) + "\n")
        print(f"  {cid} : {yt['abonnes']} abonnés, {yt['vues_total']} vues", flush=True)


def ecrire():
    maintenant = datetime.datetime.now(PARIS)
    comptes = config.comptes()
    st = {}
    for cid in comptes:
        f = config.RACINE / "data" / "stats" / f"{cid}.json"
        st[cid] = ((json.loads(f.read_text()).get("reseaux") or {}).get("youtube") or {}) if f.exists() else {}
    vids, alertes = [], []
    try: suivi = json.loads((config.RACINE / "data" / "analyse" / "suivi.json").read_text())
    except Exception: suivi = {}
    fiches = []
    for f in sorted(VIDEOS.glob("*/video.json")):
        try: fiches.append((f, json.loads(f.read_text())))
        except ValueError: continue
    supprimees = {v.get("supprimee") for _, v in fiches if v.get("supprimee")}   # leçon remplacee-fantome
    for f, v in fiches:
        if v.get("statut") == "remplacee" or (v.get("youtube_id") in supprimees and not v.get("supprimee") == v.get("youtube_id")): continue
        v.setdefault("id", f.parent.name)            # 03/12 : une vidéo sans « id » faisait planter tout publier.yml
        if v["id"].startswith("zz-"): continue
        etape = ETAPES.get(v.get("statut"), v.get("statut"))
        yid = v.get("youtube_id")
        s = (st.get(v.get("compte"), {}).get("videos") or {}).get(yid, {}) if yid else {}
        quand = v.get("date_prevue", "")
        if etape == "programmee" and (s.get("visibilite") == "public"):
            etape = "publiee"
        vids.append({"id": v["id"], "compte": v.get("compte"), "titre": v.get("titre"), "etape": etape,
                     "quand": quand, "youtube_id": yid,
                     "miniature": f"https://i.ytimg.com/vi/{yid}/hqdefault.jpg" if yid else None,
                     "vues": s.get("vues"), "likes": s.get("likes"), "commentaires": s.get("commentaires"),
                     "a_relire": bool(config.themes().get((comptes.get(v.get("compte")) or {}).get("theme"), {}).get("relecture_obligatoire")) and not v.get("relue")
                                 and v.get("statut") in ("prete", "a_valider", "a_verifier"),
                     "regarde_pct": (suivi.get(yid) or {}).get("pourcentage_regarde"),
                     "duree_vue_s": (suivi.get(yid) or {}).get("duree_moyenne_s")})
        c = v.get("controle") or {}           # 05/12 (créateur) : l'appli montre pourquoi une vidéo est bloquée
        if etape != "publiee" and c:
            vids[-1]["note"] = c.get("note")
            vids[-1]["problemes"] = [(p.get("gravite", "") + " · " + str(p.get("quoi", ""))[:160] + (f" ({p['ou']})" if p.get("ou") else ""))
                                     for p in (c.get("problemes") or [])[:6] if isinstance(p, dict)]
        if v.get("video_url"): vids[-1]["_video"] = v["video_url"]
        if v.get("alerte") and v.get("statut") not in ("rejete", "perimee"):
            alertes.append({"id": v["id"], "compte": v.get("compte"), "texte": v["alerte"]})
    a_venir = sorted((x for x in vids if x["etape"] == "programmee" and x["quand"] >= maintenant.strftime("%Y-%m-%d %H:%M")),
                     key=lambda x: x["quand"])
    publiees = sorted((x for x in vids if x["etape"] == "publiee"), key=lambda x: x["quand"], reverse=True)
    compte = lambda e: sum(1 for x in vids if x["etape"] == e)
    try:
        from .__main__ import argent
        arg = argent(vids)
    except Exception:
        arg = {"comptes": {}}
    def rev(cid):
        lignes = (arg.get("comptes", {}).get(cid) or {}).get("reseaux") or (arg.get("comptes", {}).get(cid) or {})
        lo = hi = 0.0
        for l in (lignes.values() if isinstance(lignes, dict) else []):
            if isinstance(l, dict):
                e = l.get("estime") or l.get("estime_eur") or [0, 0]
                if isinstance(e, (list, tuple)) and len(e) == 2: lo += e[0]; hi += e[1]
        return [round(lo, 2), round(hi, 2)]
    chaines = []
    try:                                  # leçon etat-sans-coffre (05/12) : un atelier sans « cryptography » ne plante plus
        from . import coffre
        coffre_branches = coffre.branches()
    except Exception as e:
        print("  réseaux des chaînes indisponibles :", e, flush=True); coffre_branches = {}
    for cid, c in comptes.items():
        y = st.get(cid, {})       # 03/12 : les chaînes en préparation figurent aussi dans l'appli, marquées
        nom = (y.get("titre") or c.get("nom", cid)) + ("" if c.get("actif", True) else " · en préparation")
        chaines.append({"id": cid, "nom": nom, "theme": c.get("theme"), "actif": c.get("actif", True),
                        "handle": y.get("handle") or ((c.get("publier_sur") or {}).get("youtube") or {}).get("compte"),
                        "avatar": y.get("avatar"), "abonnes": y.get("abonnes"), "vues_total": y.get("vues_total"),
                        "vues_30j": y.get("vues_30j"), "revenus": rev(cid), "couleur": (config.themes().get(c.get("theme")) or {}).get("couleur"),
                        "publiees": sum(1 for x in publiees if x["compte"] == cid),
                        "a_venir": sum(1 for x in a_venir if x["compte"] == cid),
                        "par_jour": (c.get("rythme") or {}).get("videos_par_jour"),
                        "reseaux": coffre_branches.get(cid, [])})
    # photos de profil gardées dans les données (les applis les affichent sans dépendre de YouTube)
    for ch in chaines:
        if ch.get("avatar"):
            f = config.RACINE / "data" / "avatars" / f"{ch['id']}.jpg"
            if not f.exists():
                try:
                    import urllib.request
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(urllib.request.urlopen(ch["avatar"], timeout=20).read())
                except Exception as e: print("avatar", ch["id"], e)
            if f.exists(): ch["avatar_fichier"] = f"data/avatars/{ch['id']}.jpg"
    # sujets : les meilleurs posts 𝕏 retenus pour chaque chaîne (avec leur vignette quand ils ont été regardés)
    sujets = []
    cand = sorted((config.RACINE / "data" / "x" / "candidats").glob("*.json"))
    if cand:
        for cid, posts in json.loads(cand[-1].read_text()).items():
            for p in posts[:8]:
                vg = config.RACINE / "data" / "x" / "vus" / str(p["id"]) / "vignette.jpg"
                sujets.append({"id": str(p["id"]), "chaine": cid, "texte": (p.get("texte") or "")[:700], "auteur": p.get("compte"),
                               "image": f"s/{p['id']}.jpg" if vg.exists() else None, "date": p.get("date"),
                               "url": p.get("url"), "likes": int(float(p.get("likes") or 0)), "vues": int(float(p.get("vues") or 0)),
                               "vignette": f"data/x/vus/{p['id']}/vignette.jpg" if vg.exists() else None})
    tendances = []
    tf = sorted((config.RACINE / "data" / "tendances").glob("*.json"))
    if tf:
        for t in ((json.loads(tf[-1].read_text()).get("langues") or {}).get("fr") or {}).get("sujets", [])[:15]:
            tendances.append({"sujet": t.get("sujet"), "score": t.get("score"), "plateformes": t.get("plateformes", []),
                              "exemples": [e.get("sujet") or e.get("titre") for e in (t.get("exemples") or [])[:6] if (e.get("sujet") or e.get("titre"))]})
    fx = config.RACINE / "data" / "x" / "tendances.json"          # tendances de la page Explorer de 𝕏
    if fx.exists():
        for t in json.loads(fx.read_text()).get("tendances", [])[:15]:
            tendances.append({"sujet": t.get("sujet"), "score": 0, "plateformes": ["x-explorer"],
                              "exemples": [x for x in [t.get("contexte"), t.get("posts") and f"{t['posts']} posts"] if x]})
    a_poster = sorted((x for x in vids if x["etape"] in ("prete", "programmee")), key=lambda x: x["quand"])
    a_traiter = [x for x in vids if x["etape"] == "a_verifier"]   # 07/12 : rien à voir ni à régler en fabrication
    etat = {
        "maj": maintenant.strftime("%Y-%m-%d %H:%M:%S"), "fuseau": "Europe/Paris",
        # 19/12 (Vigie) : horodatage des relevés réellement lus ; la fusion des écritures concurrentes garde la vue
        # calculée sur les relevés les plus frais (outils/fusion_ecriture.py), puis la recalcule (outils/pousser.sh).
        "entrees": {cid: (st.get(cid) or {}).get("maj") for cid in comptes},
        "publication": ((json.loads(json.dumps(__import__("yaml").safe_load((config.RACINE / "cerveau.yaml").read_text()))) or {}).get("publication") or {}).get("mode", "manuel")
                       if (config.RACINE / "cerveau.yaml").exists() else "manuel",
        "prochaine": a_venir[0] if a_venir else None,
        "usine": {"fabrication": compte("fabrication"), "a_verifier": compte("a_verifier"), "prete": compte("prete"),
                  "programmee": compte("programmee"), "publiee": compte("publiee")},
        "revenus": [round(sum(c["revenus"][0] for c in chaines), 2), round(sum(c["revenus"][1] for c in chaines), 2)],
        "vues": sum(c["vues_total"] or 0 for c in chaines), "abonnes": sum(c["abonnes"] or 0 for c in chaines),
        "chaines": chaines, "a_venir": a_venir[:20], "dernieres": [x for x in publiees if sum(1 for y in publiees[:publiees.index(x) + 1] if y["compte"] == x["compte"]) <= 30], "a_poster": a_poster[:30],
        "a_traiter": a_traiter[:30],
        # 07/12 (créateur : « tes vidéos d'essai, passe-les dans l'application ») : essais à regarder (data/essais/appli)
        "essais": (json.loads(f.read_text()) if (f := config.RACINE / "data" / "essais" / "appli" / "essais.json").exists() else [])[:10],
        "alertes": alertes[:10], "sujets": sujets[:40], "tendances": tendances,
        "decision_url": ((__import__("yaml").safe_load((config.RACINE / "cerveau.yaml").read_text()) or {}).get("appli") or {}).get("decision_url")
                        if (config.RACINE / "cerveau.yaml").exists() else None,
    }
    # miniatures publiées avec l'état (branche « etat » : m/<id>.jpg) ; revenus affichés en dollars canadiens
    for liste in ("a_venir", "dernieres", "a_poster", "a_traiter"):
        for x in etat[liste] or []:
            if (VIDEOS / x["id"] / "miniature.jpg").exists(): x["image"] = f"m/{x['id']}.jpg"
            if x["etape"] != "publiee" and (VIDEOS / x["id"] / "planche.jpg").exists(): x["planche"] = f"p/{x['id']}.jpg"   # toutes les vidéos à venir
            # 05/12 (créateur : « je ne peux même pas voir la vidéo ») : aperçu léger lisible dans l'appli (branche etat, v/<id>.mp4)
            if x.pop("_video", None) and liste in ("a_traiter", "a_venir") and x["etape"] != "publiee": x["apercu"] = f"v/{x['id']}.mp4"
    if etat["prochaine"] and (VIDEOS / etat["prochaine"]["id"] / "miniature.jpg").exists():
        etat["prochaine"]["image"] = f"m/{etat['prochaine']['id']}.jpg"
    EUR_CAD = 1.5
    etat["devise"] = "$ CA"
    try:                                     # 05/12 : carte « Capacité » (services gratuits consommés et refus)
        from . import conso
        etat["capacite"] = conso.carte(config.RACINE)
    except Exception as e:
        print("capacité illisible :", e)
    try:                                     # 12/12 : vidéos réclamées par un ayant droit (monétisation)
        d = json.loads((config.RACINE / "data" / "analyse" / "droits.json").read_text())
        etat["droits"] = {"videos": len(d.get("videos") or []), "a_eviter": d.get("a_eviter") or []}
    except Exception:
        pass
    try:                                     # 12/12 : feuille de route commune (en cours, à faire, fait)
        from . import route as feuille
        etat["feuille"] = feuille.resume(feuille.lire()[0])
    except Exception as e:
        print("feuille de route illisible :", e)
    etat["revenus"] = [round(x * EUR_CAD, 2) for x in etat["revenus"]]
    for c in etat["chaines"]: c["revenus"] = [round(x * EUR_CAD, 2) for x in c["revenus"]]
    (config.RACINE / "data" / "etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1) + "\n")
    print(f"data/etat.json : {len(a_venir)} à venir, {len(publiees)} publiée(s), {len(alertes)} alerte(s)", flush=True)
    return etat


def recalculer():
    """19/12 : refait la vue sur les fichiers présents (après fusion de deux écritures), sans appel réseau.
    Si un relevé déjà pris en compte est plus frais que ceux présents, la vue existante est gardée (False)."""
    f = config.RACINE / "data" / "etat.json"
    avant = f.read_text() if f.exists() else None
    try: anciennes = (json.loads(avant) if avant else {}).get("entrees") or {}
    except ValueError: anciennes = {}
    ecrire()
    nouvelles = json.loads(f.read_text()).get("entrees") or {}
    if avant is not None and any(str(v or "") > str(nouvelles.get(c) or "") for c, v in anciennes.items()):
        f.write_text(avant)
        print("vue gardée : elle repose sur des relevés plus frais que ceux enregistrés", flush=True)
        return False
    return True


def main():
    if os.environ.get("GOOGLE_CLIENT_ID"): stats_youtube()
    try:                                     # 12/12 : vidéos réclamées par un ayant droit → comptes sources à éviter
        from . import droits
        d = droits.relever()
        print(f"droits : {len(d['videos'])} vidéo(s) réclamée(s) ou bloquée(s), {len(d['a_eviter'])} compte(s) source à éviter", flush=True)
    except Exception as e:
        print("droits illisibles :", e, flush=True)
    ecrire()
