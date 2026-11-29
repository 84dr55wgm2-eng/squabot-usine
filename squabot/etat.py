"""État compact pour l'appli tablette et ses widgets (data/etat.json), avec les vraies statistiques YouTube.

    python -m squabot etat        # relève les stats YouTube puis écrit data/etat.json
"""
import datetime, json, os, urllib.request
from zoneinfo import ZoneInfo
from . import config

PARIS = ZoneInfo("Europe/Paris")
VIDEOS = config.RACINE / "data" / "videos"
ETAPES = {"a_fabriquer": "fabrication", "en_fabrication": "fabrication", "a_verifier": "a_verifier", "prete": "prete",
          "a_valider": "prete", "envoyee": "programmee", "publiee": "publiee", "suspendue": "a_verifier", "a_refaire": "fabrication"}


def _api(url, jeton):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
        return json.load(r)


def stats_youtube():
    """Abonnés, vues et compteurs par vidéo, pour chaque chaîne reliée. Quelques unités de quota par appel."""
    from . import coffre, publier
    branches = coffre.branches()
    videos = [json.loads(f.read_text()) for f in sorted(VIDEOS.glob("*/video.json"))]
    for cid in config.comptes():
        if "youtube" not in branches.get(cid, []): continue
        try:
            j = publier._jeton(cid)
            ch = (_api("https://www.googleapis.com/youtube/v3/channels?part=statistics&mine=true", j).get("items") or [{}])[0]
            ids = [v["youtube_id"] for v in videos if v.get("compte") == cid and v.get("youtube_id")]
            par = {}
            for k in range(0, len(ids), 50):
                for it in _api("https://www.googleapis.com/youtube/v3/videos?part=statistics,status&id=" + ",".join(ids[k:k + 50]), j).get("items", []):
                    s, st = it.get("statistics", {}), it.get("status", {})
                    par[it["id"]] = {"vues": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                                     "commentaires": int(s.get("commentCount", 0)), "visibilite": st.get("privacyStatus"),
                                     "publication": st.get("publishAt")}
        except Exception as e:
            print(f"  stats {cid} : {e}", flush=True); continue
        s = ch.get("statistics", {})
        f = config.RACINE / "data" / "stats" / f"{cid}.json"; f.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads(f.read_text()) if f.exists() else {}
        yt = (old.get("reseaux") or {}).get("youtube", {})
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
    for f in sorted(VIDEOS.glob("*/video.json")):
        v = json.loads(f.read_text())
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
                     "vues": s.get("vues"), "likes": s.get("likes"), "commentaires": s.get("commentaires")})
        if v.get("alerte") and v.get("statut") not in ("rejete", "perimee"):
            alertes.append({"id": v["id"], "compte": v.get("compte"), "texte": v["alerte"]})
    a_venir = sorted((x for x in vids if x["etape"] == "programmee" and x["quand"] >= maintenant.strftime("%Y-%m-%d %H:%M")),
                     key=lambda x: x["quand"])
    publiees = sorted((x for x in vids if x["etape"] == "publiee"), key=lambda x: x["quand"], reverse=True)
    compte = lambda e: sum(1 for x in vids if x["etape"] == e)
    etat = {
        "maj": maintenant.strftime("%Y-%m-%d %H:%M"), "fuseau": "Europe/Paris",
        "prochaine": a_venir[0] if a_venir else None,
        "usine": {"fabrication": compte("fabrication"), "a_verifier": compte("a_verifier"), "prete": compte("prete"),
                  "programmee": compte("programmee"), "publiee": compte("publiee")},
        "chaines": [{"id": cid, "nom": c.get("nom", cid), "theme": c.get("theme"),
                     "abonnes": st[cid].get("abonnes"), "vues_total": st[cid].get("vues_total"),
                     "publiees": sum(1 for x in publiees if x["compte"] == cid),
                     "a_venir": sum(1 for x in a_venir if x["compte"] == cid)} for cid, c in comptes.items() if c.get("actif", True)],
        "a_venir": a_venir[:10], "dernieres": publiees[:12], "alertes": alertes[:10],
    }
    (config.RACINE / "data" / "etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1) + "\n")
    print(f"data/etat.json : {len(a_venir)} à venir, {len(publiees)} publiée(s), {len(alertes)} alerte(s)", flush=True)
    return etat


def main():
    if os.environ.get("GOOGLE_CLIENT_ID"): stats_youtube()
    ecrire()
