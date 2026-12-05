"""Analyste : suit chaque vidéo publiée (vues, likes), lit les commentaires, et prévient quand quelque chose cloche.
Tourne à chaque publication (toutes les 30 min). Le cerveau (Opus) lit data/analyse/ et en tire des actions.

- vidéo publique depuis ≥ 3 h avec < 25 vues → alerte « ne décolle pas » (une fois) ;
- nouveau commentaire → notification + rangé dans data/analyse/commentaires.json ;
- commentaire qui parle du son (« on entend pas », « musique trop forte »…) → marqué « son » pour le cerveau."""
import datetime, json, re, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
from . import config

OTTAWA = ZoneInfo("America/Toronto")
SON = re.compile(r"entend|voix|son\b|musique trop|trop fort|volume|audio|can.?t hear|hear the voice", re.I)


def _api(url, jeton):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
        return json.load(r)


def analyser():
    from . import publier
    from .notif import envoyer
    dossier = config.RACINE / "data" / "analyse"; dossier.mkdir(parents=True, exist_ok=True)
    f_com, f_suivi = dossier / "commentaires.json", dossier / "suivi.json"
    coms = json.loads(f_com.read_text()) if f_com.exists() else {}
    suivi = json.loads(f_suivi.read_text()) if f_suivi.exists() else {}
    vids = [json.loads(f.read_text()) for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json"))]
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    for cid in config.comptes():
        mes = [v for v in vids if v.get("compte") == cid and v.get("youtube_id") and v.get("statut") not in ("rejete", "remplacee")]
        if not mes: continue
        try: j = publier._jeton(cid)
        except Exception as e: print(f"  analyste {cid} : {e}", flush=True); continue
        par_id = {v["youtube_id"]: v for v in mes}
        ids = list(par_id)
        for k in range(0, len(ids), 50):
            for it in _api("https://www.googleapis.com/youtube/v3/videos?part=statistics,status,snippet&id=" + ",".join(ids[k:k + 50]), j).get("items", []):
                vid, st, sn = it["id"], it.get("statistics", {}), it.get("snippet", {})
                v = par_id[vid]
                vues, ncom = int(st.get("viewCount", 0)), int(st.get("commentCount", 0))
                s = suivi.setdefault(vid, {"titre": v.get("titre"), "compte": cid})
                s.update(vues=vues, likes=int(st.get("likeCount", 0)), commentaires=ncom,
                         visibilite=it.get("status", {}).get("privacyStatus"), publiee_le=sn.get("publishedAt"))
                s.setdefault("historique", []).append([maintenant.strftime("%Y-%m-%dT%H:%M"), vues])
                s["historique"] = s["historique"][-96:]
                # rétention (YouTube Analytics) : % moyen regardé et durée moyenne — dit POURQUOI une vidéo décroche
                if s["visibilite"] == "public" and not s.get("retention_refusee"):
                    try:
                        debut = (sn.get("publishedAt") or "2026-01-01")[:10]
                        r = _api("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(
                            {"ids": "channel==MINE", "startDate": debut, "endDate": maintenant.strftime("%Y-%m-%d"),
                             "metrics": "views,averageViewDuration,averageViewPercentage,likes,subscribersGained",
                             "filters": f"video=={vid}"}), j)
                        if not r.get("rows"): print(f"  rétention {vid} : pas encore de données", flush=True)
                        if r.get("rows"):
                            _, duree, pct, _, abos = r["rows"][0]
                            s.update(duree_moyenne_s=duree, pourcentage_regarde=pct, abonnes_gagnes=abos)
                    except Exception as e:
                        print(f"  rétention {vid} refusée :", e, getattr(e, "read", lambda: b"")()[:300], flush=True)
                        if "403" in str(e): s["retention_refusee"] = True
                # courbe de décrochage (YouTube Analytics, dimension elapsedVideoTimeRatio) : où les gens partent.
                # Méthode reprise de darkzOGx/youtube-automation-agent (MIT). Une fois toutes les 12 h, dès 30 vues.
                if s["visibilite"] == "public" and vues >= 30 and not s.get("retention_refusee"):
                    der = s.get("courbe_le") or ""
                    if not der or (maintenant - datetime.datetime.fromisoformat(der).replace(tzinfo=datetime.timezone.utc)).total_seconds() > 12 * 3600:
                        try:
                            r = _api("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(
                                {"ids": "channel==MINE", "startDate": (sn.get("publishedAt") or "2026-01-01")[:10],
                                 "endDate": maintenant.strftime("%Y-%m-%d"), "dimensions": "elapsedVideoTimeRatio",
                                 "metrics": "audienceWatchRatio,relativeRetentionPerformance", "filters": f"video=={vid}"}), j)
                            if r.get("rows"):
                                s["courbe"] = [[round(a, 3), round(b, 3), round(c, 3)] for a, b, c in r["rows"]]
                            s["courbe_le"] = maintenant.strftime("%Y-%m-%dT%H:%M")
                        except Exception as e:
                            print(f"  courbe {vid} :", e, getattr(e, "read", lambda: b"")()[:200], flush=True)
                # ne décolle pas : publique depuis 3 h et moins de 25 vues
                if s["visibilite"] == "public" and sn.get("publishedAt") and not s.get("alerte_vues"):
                    age = (maintenant - datetime.datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600
                    if age >= 3 and vues < 25:
                        s["alerte_vues"] = maintenant.strftime("%Y-%m-%dT%H:%M")
                        envoyer(f"{config.compte(cid).get('nom', cid)} : vidéo qui ne décolle pas",
                                f"« {v.get('titre')} » : {vues} vues après {age:.0f} h.", 3, "chart_with_downwards_trend",
                                f"https://youtu.be/{vid}")
                # commentaires
                if ncom:
                    try:
                        import os
                        cle_api = (os.environ.get("YOUTUBE_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
                        url = f"https://www.googleapis.com/youtube/v3/commentThreads?part=snippet&maxResults=50&videoId={vid}"
                        # commentaires publics : une simple clé API Google suffit (l'autorisation des chaînes n'inclut pas la lecture)
                        r = json.load(urllib.request.urlopen(url + f"&key={cle_api}", timeout=30)) if cle_api else _api(url, j)
                    except Exception as e:
                        corps = e.read().decode(errors="replace")[:300] if hasattr(e, "read") else ""
                        print(f"  commentaires {vid} : {e} {corps}", flush=True); continue
                    for th in r.get("items", []):
                        c = th["snippet"]["topLevelComment"]["snippet"]
                        cle = th["id"]
                        if cle in coms: continue
                        texte = c.get("textOriginal") or c.get("textDisplay") or ""
                        coms[cle] = {"video": vid, "compte": cid, "titre": v.get("titre"), "auteur": c.get("authorDisplayName"),
                                     "texte": texte, "likes": c.get("likeCount", 0), "date": c.get("publishedAt"),
                                     "sujet": "son" if SON.search(texte) else "", "traite": False}
                        envoyer(f"Commentaire sur {config.compte(cid).get('nom', cid)}", f"« {texte[:200]} » — {v.get('titre')}",
                                3, "speech_balloon", f"https://youtu.be/{vid}")
    f_com.write_text(json.dumps(coms, ensure_ascii=False, indent=1))
    f_suivi.write_text(json.dumps(suivi, ensure_ascii=False, indent=1))
    print(f"analyste : {len(suivi)} vidéos suivies, {len(coms)} commentaires", flush=True)


def posts():
    """Envoie au créateur, via ntfy, les posts du jour écrits par le cerveau (à copier-coller dans l'onglet Posts)."""
    from .notif import envoyer
    for f in sorted((config.RACINE / "data" / "posts").glob("*.json")):
        p = json.loads(f.read_text())
        if p.get("envoye"): continue
        nom = (config.compte(p.get("compte")) or {}).get("nom", p.get("compte"))
        texte = p.get("texte", "")
        if p.get("options"): texte += "\n\nSondage :\n" + "\n".join(f"• {o}" for o in p["options"])
        if envoyer(f"Post du jour à publier — {nom}", texte + "\n\n(YouTube Studio → chaîne → Posts → copier-coller)", 3, "memo"):
            p["envoye"] = True; f.write_text(json.dumps(p, ensure_ascii=False, indent=1))
