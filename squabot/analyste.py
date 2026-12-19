"""Analyste : suit chaque vidéo publiée (vues, likes), lit les commentaires, et prévient quand quelque chose cloche.
Tourne à chaque publication (toutes les 30 min). Le cerveau (Opus) lit data/analyse/ et en tire des actions.

- vidéo publique depuis ≥ 3 h avec < 25 vues → alerte « ne décolle pas » (une fois) ;
- nouveau commentaire → notification + rangé dans data/analyse/commentaires.json ;
- commentaire qui parle du son (« on entend pas », « musique trop forte »…) → marqué « son » pour le cerveau."""
import datetime, json, re, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
from . import config, conso, preuves_performance

OTTAWA = ZoneInfo("America/Toronto")
SON = re.compile(r"entend|voix|son\b|musique trop|trop fort|volume|audio|can.?t hear|hear the voice", re.I)


def _api(url, jeton):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
        return json.load(r)


def commentaires_a_relire(suivi_video, ncom):
    """19/12 (quota YouTube épuisé : 24 vidéos commentées relues à chaque passage, 48 fois par jour) : les commentaires
    d'une vidéo ne sont relus que si leur nombre a augmenté depuis la dernière lecture."""
    return ncom > int((suivi_video or {}).get("commentaires") or 0)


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
                relire = commentaires_a_relire(s, ncom)        # 19/12 (quota) : avant que le suivi prenne le nouveau compte
                avant_com = s.get("commentaires")
                s.update(vues=vues, likes=int(st.get("likeCount", 0)), commentaires=ncom,
                         visibilite=it.get("status", {}).get("privacyStatus"), publiee_le=sn.get("publishedAt"))
                s.setdefault("historique", []).append([maintenant.strftime("%Y-%m-%dT%H:%M"), vues])
                if s["visibilite"] == "public":
                    s["mesures_age"] = preuves_performance.conserver(s, maintenant)
                    s["mesures_age_publication"] = s["publiee_le"]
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
                if relire and not conso.lecture_youtube_permise(config.RACINE):
                    s["commentaires"] = avant_com                # réserve du quota : relus au prochain passage, jamais perdus
                elif relire:
                    try:
                        import os
                        cle_api = (os.environ.get("YOUTUBE_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
                        url = f"https://www.googleapis.com/youtube/v3/commentThreads?part=snippet&maxResults=50&videoId={vid}"
                        # commentaires publics : une simple clé API Google suffit (l'autorisation des chaînes n'inclut pas la lecture)
                        r = json.load(urllib.request.urlopen(url + f"&key={cle_api}", timeout=30)) if cle_api else _api(url, j)
                    except Exception as e:
                        corps = e.read().decode(errors="replace")[:300] if hasattr(e, "read") else ""
                        s["commentaires"] = avant_com
                        print(f"  commentaires {vid} : {e} {corps}", flush=True); continue
                    for th in r.get("items", []):
                        c = th["snippet"]["topLevelComment"]["snippet"]
                        cle = th["id"]
                        if cle in coms: continue
                        texte = c.get("textOriginal") or c.get("textDisplay") or ""
                        coms[cle] = {"video": vid, "compte": cid, "titre": v.get("titre"), "auteur": c.get("authorDisplayName"),
                                     "texte": texte, "likes": c.get("likeCount", 0), "date": c.get("publishedAt"),
                                     "sujet": "son" if SON.search(texte) else "", "traite": False,
                                     "de_la_chaine": c.get("authorChannelId", {}).get("value") == sn.get("channelId")}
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


AGES = {"age13-17": "13-17 ans", "age18-24": "18-24 ans", "age25-34": "25-34 ans", "age35-44": "35-44 ans",
        "age45-54": "45-54 ans", "age55-64": "55-64 ans", "age65-": "65 ans et plus"}
PAYS = {"FR": "France", "BE": "Belgique", "CA": "Canada", "CH": "Suisse", "CI": "Côte d'Ivoire", "SN": "Sénégal", "MA": "Maroc",
        "DZ": "Algérie", "TN": "Tunisie", "CD": "RD Congo", "CM": "Cameroun", "RE": "La Réunion", "US": "États-Unis", "GA": "Gabon"}


def audience(cid, diag=None):
    """07/12 (créateur : « adapter les vidéos aux audiences, âge, pays ») : le public réel de la chaîne en une phrase,
    lue par le rédacteur. "" si YouTube n'a pas encore assez de données."""
    if diag is None:
        f = config.RACINE / "data" / "analyse" / "diagnostic.json"
        diag = json.loads(f.read_text()) if f.exists() else {}
    c = (diag.get("chaines") or {}).get(cid) or {}
    morceaux = []
    age = c.get("age") if isinstance(c.get("age"), dict) else {}
    if age:
        tri = sorted(age.items(), key=lambda kv: -kv[1])
        morceaux.append("âge : " + ", ".join(f"{AGES.get(k, k)} {v:.0f} %" for k, v in tri[:3]))
    sexe = c.get("sexe") if isinstance(c.get("sexe"), dict) else {}
    if sexe:
        morceaux.append(" / ".join(f"{'hommes' if k == 'male' else 'femmes' if k == 'female' else k} {v:.0f} %"
                                   for k, v in sorted(sexe.items(), key=lambda kv: -kv[1])))
    pays = c.get("pays") if isinstance(c.get("pays"), dict) else {}
    if pays and sum(pays.values()) >= 50:
        tot = sum(pays.values())
        morceaux.append("pays : " + ", ".join(f"{PAYS.get(k, k)} {100 * v / tot:.0f} %" for k, v in list(pays.items())[:4]))
    return " ; ".join(morceaux)


def diagnostic(forcer=False, toutes_les_h=6):
    """05/12 (créateur : « 2 chaînes floppent, je veux des vues ») : POURQUOI une chaîne ne décolle pas, mesuré et non
    deviné. Par vidéo : d'où viennent les vues (fil Shorts, recherche, chaîne…), blocage droits d'auteur (pays bloqués,
    contenu sous licence), limite d'âge, « conçue pour les enfants ». Par chaîne (28 j) : sources de trafic, pays, âge.
    → data/analyse/diagnostic.json + diagnostic.md (lus par le cerveau et le rédacteur). Au plus toutes les 6 h."""
    from . import publier
    dossier = config.RACINE / "data" / "analyse"; f = dossier / "diagnostic.json"
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    ancien = json.loads(f.read_text()) if f.exists() else {}
    if not forcer and ancien.get("le") and (maintenant - datetime.datetime.fromisoformat(ancien["le"])).total_seconds() < toutes_les_h * 3600:
        return ancien
    vids = [json.loads(x.read_text()) for x in sorted((config.RACINE / "data" / "videos").glob("*/video.json"))]
    debut, fin = (maintenant - datetime.timedelta(days=28)).strftime("%Y-%m-%d"), maintenant.strftime("%Y-%m-%d")
    out = {"le": maintenant.isoformat(timespec="minutes"), "chaines": {}}
    def rapport(j, **p):
        try: return _api("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(
                {"ids": "channel==MINE", "startDate": debut, "endDate": fin, **p}), j)
        except Exception as e: return {"erreur": f"{e} {getattr(e, 'read', lambda: b'')()[:200]!r}"}
    for cid in config.comptes():
        mes = {v["youtube_id"]: v for v in vids if v.get("compte") == cid and v.get("youtube_id")
               and v.get("statut") not in ("rejete", "remplacee")}
        if not mes: continue
        try: j = publier._jeton(cid)
        except Exception as e: out["chaines"][cid] = {"erreur": str(e)[:200]}; continue
        c = out["chaines"][cid] = {"videos": {}}
        # 19/12 (Chef, une chaîne à 5 vues) : réglage « conçue pour les enfants » de la CHAÎNE (coupe le fil Shorts)
        try:
            ch = (_api("https://www.googleapis.com/youtube/v3/channels?part=status&mine=true", j).get("items") or [{}])[0]
            st = ch.get("status") or {}
            c["chaine_enfants"] = {"madeForKids": st.get("madeForKids"), "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids")}
        except Exception as e: c["chaine_enfants"] = {"erreur": str(e)[:200]}
        for k, (dim, met) in {"trafic": ("insightTrafficSourceType", "views"), "pays": ("country", "views"),
                              "age": ("ageGroup", "viewerPercentage"), "sexe": ("gender", "viewerPercentage")}.items():
            r = rapport(j, dimensions=dim, metrics=met, sort=f"-{met}", maxResults=10)
            c[k] = {a: b for a, b in r.get("rows", [])} if "rows" in r else r.get("erreur", "aucune donnée")
        ids = list(mes)
        for k in range(0, len(ids), 50):
            try: items = _api("https://www.googleapis.com/youtube/v3/videos?part=contentDetails,status,statistics&id="
                              + ",".join(ids[k:k + 50]), j).get("items", [])
            except Exception as e: c["erreur_videos"] = str(e)[:200]; items = []
            for it in items:
                cd, st = it.get("contentDetails", {}), it.get("status", {})
                bloque = (cd.get("regionRestriction") or {}).get("blocked") or []
                d = {"titre": mes[it["id"]].get("titre"), "vues": int(it.get("statistics", {}).get("viewCount", 0)),
                     "sous_licence": cd.get("licensedContent"), "pays_bloques": len(bloque), "bloque_fr": "FR" in bloque,
                     "limite_age": (cd.get("contentRating") or {}).get("ytRating") == "ytAgeRestricted",
                     "enfants": st.get("madeForKids"), "statut": st.get("uploadStatus"), "refus": st.get("rejectionReason"),
                     "duree": cd.get("duration")}
                r = rapport(j, dimensions="insightTrafficSourceType", metrics="views", filters=f"video=={it['id']}")
                d["trafic"] = {a: b for a, b in r.get("rows", [])} if "rows" in r else None
                c["videos"][it["id"]] = d
    f.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    lignes = [f"# Diagnostic des chaînes ({out['le'][:16]} UTC)", "_Sources de trafic 28 j ; SHORTS = fil Shorts. Une vidéo "
              "sans vues « SHORTS » n'a jamais été montrée dans le fil._", ""]
    for cid, c in out["chaines"].items():
        lignes += [f"## {cid}", f"- trafic : {c.get('trafic')}", f"- pays : {c.get('pays')}", f"- âge : {c.get('age')}",
                   f"- sexe : {c.get('sexe')}", f"- résumé : {audience(cid, out)}"]
        for vid, d in (c.get("videos") or {}).items():
            alertes = [x for x, ok in (("BLOQUÉE EN FRANCE", d["bloque_fr"]), (f"bloquée dans {d['pays_bloques']} pays", d["pays_bloques"]),
                                       ("limite d'âge", d["limite_age"]), ("conçue pour enfants", d["enfants"]),
                                       (f"refus {d['refus']}", d["refus"])) if ok]
            lignes.append(f"- {d['vues']} vues · trafic {d.get('trafic')} · {' · '.join(alertes) or 'rien de bloquant'} · « {d['titre']} »")
        lignes.append("")
    (dossier / "diagnostic.md").write_text("\n".join(lignes))
    print("\n".join(lignes)[:6000], flush=True)
    return out
