"""TikTok par l'API OFFICIELLE (Login Kit + Content Posting API) : jamais de cookies ni de navigateur.

Branchement (une fois par compte, depuis l'iPhone) : page Squabot → Chaînes → « Brancher TikTok » → TikTok demande
l'accord → retour sur le réveil Cloudflare, qui lance brancher-tiktok.yml avec le code → `brancher()` échange le code
contre les jetons, rangés chiffrés dans le coffre (data/connexions/tiktok-<compte>.chiffre).

Envoi : en BROUILLON (portée video.upload). La vidéo arrive dans la boîte de réception TikTok du compte ; le créateur
la publie en 1 tap (et peut y mettre un son TikTok). La publication directe (video.publish) viendra après l'audit
de l'appli par TikTok : sans audit, elle ne publie qu'en privé.

    python -m squabot.tiktok brancher <compte> <code>
    python -m squabot.tiktok envoyer          # vidéos parties sur YouTube depuis 48 h → brouillons TikTok
"""
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from . import coffre, config

API = "https://open.tiktokapis.com/v2/"
REDIRECTION = os.environ.get("TIKTOK_REDIRECTION", "https://squabot-reveil.squabot-reveil-8060e4.workers.dev/tiktok/retour")
PORTEES = "user.info.basic,video.upload"
MAX_JOUR = 5                       # limite TikTok : 5 brouillons en attente par 24 h et par compte
PARIS = ZoneInfo("Europe/Paris")


def _cles():
    k, s = os.environ.get("TIKTOK_CLIENT_KEY", ""), os.environ.get("TIKTOK_CLIENT_SECRET", "")
    if not k or not s: raise SystemExit("Secrets TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET absents (docs/connexions.md, TikTok).")
    return k, s


def _appel(url, donnees=None, jeton=None, forme=False, methode=None):
    h = {"Authorization": f"Bearer {jeton}"} if jeton else {}
    corps = None
    if donnees is not None:
        if forme:
            corps = urllib.parse.urlencode(donnees).encode(); h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            corps = json.dumps(donnees).encode(); h["Content-Type"] = "application/json; charset=UTF-8"
    req = urllib.request.Request(url, data=corps, headers=h, method=methode or ("POST" if corps is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=60) as r: rep = json.load(r)
    except urllib.error.HTTPError as e:
        rep = json.loads(e.read() or b"{}") if e.headers.get_content_type() == "application/json" else {"error": {"code": e.code}}
    err = rep.get("error")
    if isinstance(err, dict) and err.get("code") not in (None, "ok"):
        raise RuntimeError(f"TikTok : {err.get('code')} {err.get('message', '')}".strip())
    if isinstance(err, str): raise RuntimeError(f"TikTok : {err} {rep.get('error_description', '')}".strip())
    return rep


def _ranger(compte, r, extra=None):
    d = dict(extra or {})
    d.update(refresh_token=r["refresh_token"], open_id=r.get("open_id"), portees=r.get("scope", ""),
             refresh_expire=(datetime.datetime.now(datetime.timezone.utc)
                             + datetime.timedelta(seconds=int(r.get("refresh_expires_in", 0)))).isoformat(timespec="minutes"))
    coffre.ranger("tiktok", compte, d)
    return d


def brancher(compte, code):
    k, s = _cles()
    r = _appel(API + "oauth/token/", {"client_key": k, "client_secret": s, "code": code,
                                      "grant_type": "authorization_code", "redirect_uri": REDIRECTION}, forme=True)
    nom = ""
    try:
        u = _appel(API + "user/info/?fields=open_id,display_name", jeton=r["access_token"])
        nom = (u.get("data") or {}).get("user", {}).get("display_name", "")
    except Exception as e:
        print("  nom du compte TikTok illisible :", e)
    _ranger(compte, r, {"nom": nom, "branche_le": datetime.datetime.now(PARIS).strftime("%Y-%m-%d %H:%M")})
    print(f"TikTok branché : {compte} → {nom or 'compte TikTok'} (portées : {r.get('scope', '')})")
    if "video.upload" not in r.get("scope", ""):
        print("::warning::l'accord TikTok ne contient pas video.upload : refaire le branchement en cochant l'envoi de vidéos")


def _jeton(compte):
    d = coffre.lire("tiktok", compte)
    if not d: raise RuntimeError(f"{compte} : TikTok non branché")
    k, s = _cles()
    r = _appel(API + "oauth/token/", {"client_key": k, "client_secret": s, "grant_type": "refresh_token",
                                      "refresh_token": d["refresh_token"]}, forme=True)
    if r.get("refresh_token") and r["refresh_token"] != d["refresh_token"]:
        _ranger(compte, r, {x: d[x] for x in ("nom", "branche_le") if x in d})    # TikTok peut renouveler le jeton long
    return r["access_token"]


def envoyer_brouillon(compte, fichier):
    """Envoie la vidéo dans la boîte de réception TikTok du compte. Renvoie le publish_id."""
    taille = Path(fichier).stat().st_size
    if taille > 64 * 1024 * 1024: raise RuntimeError("vidéo > 64 Mo : envoi en un seul morceau impossible")
    jeton = _jeton(compte)
    r = _appel(API + "post/publish/inbox/video/init/", {"source_info": {"source": "FILE_UPLOAD", "video_size": taille,
               "chunk_size": taille, "total_chunk_count": 1}}, jeton=jeton)
    d = r["data"]
    req = urllib.request.Request(d["upload_url"], data=Path(fichier).read_bytes(), method="PUT",
                                 headers={"Content-Type": "video/mp4", "Content-Length": str(taille),
                                          "Content-Range": f"bytes 0-{taille - 1}/{taille}"})
    with urllib.request.urlopen(req, timeout=300) as rep:
        if rep.status not in (200, 201): raise RuntimeError(f"envoi du fichier : HTTP {rep.status}")
    from .conso import noter; noter("tiktok:brouillon")
    return d["publish_id"]


def a_envoyer(videos, branches, maintenant):
    """Vidéos à mettre en brouillon TikTok : parties sur YouTube depuis moins de 48 h, compte branché à TikTok,
    pas déjà envoyées, au plus MAX_JOUR par compte sur 24 h (envois passés compris)."""
    recents = {}
    for v in videos:
        le = v.get("tiktok_le")
        if le and maintenant - datetime.datetime.fromisoformat(le).replace(tzinfo=PARIS) < datetime.timedelta(hours=24):
            recents[v["compte"]] = recents.get(v["compte"], 0) + 1
    out = []
    for v in sorted(videos, key=lambda x: x.get("envoyee_le", "")):
        if v.get("tiktok_id") or not v.get("youtube_id") or "tiktok" not in branches.get(v.get("compte"), []): continue
        if v.get("statut") not in ("envoyee", "publiee") or not v.get("envoyee_le"): continue
        if maintenant - datetime.datetime.fromisoformat(v["envoyee_le"]).replace(tzinfo=PARIS) > datetime.timedelta(hours=48): continue
        if recents.get(v["compte"], 0) >= MAX_JOUR: continue
        recents[v["compte"]] = recents.get(v["compte"], 0) + 1
        out.append(v)
    return out


def envoyer():
    if not os.environ.get("TIKTOK_CLIENT_KEY"): print("TikTok : pas encore de clés, rien à envoyer"); return
    dossier = config.RACINE / "data" / "videos"
    fichiers = {json.loads(f.read_text())["id"]: f for f in dossier.glob("*/video.json")}
    videos = [json.loads(f.read_text()) for f in fichiers.values()]
    maintenant = datetime.datetime.now(PARIS)
    for v in a_envoyer(videos, coffre.branches(), maintenant):
        d = fichiers[v["id"]].parent
        nom = "video_h3.mp4" if v.get("video_h3_url") else "video.mp4"
        if not (d / nom).exists():
            depot = os.environ.get("SQUABOT_DEPOT_DONNEES", "84dr55wgm2-eng/squabot")
            os.system(f"gh release download {v['id']} --repo {depot} --pattern {nom} --dir {d} --clobber")
        if not (d / nom).exists(): print(f"{v['id']} : vidéo introuvable pour TikTok"); continue
        try:
            pid = envoyer_brouillon(v["compte"], d / nom)
        except Exception as e:
            print(f"{v['id']} : brouillon TikTok refusé : {e}"); continue
        v.update(tiktok_id=pid, tiktok_le=maintenant.strftime("%Y-%m-%d %H:%M"))
        fichiers[v["id"]].write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")
        print(f"{v['id']} → brouillon TikTok ({pid})")
        from .notif import envoyer as notifier
        notifier(f"TikTok : brouillon prêt ({(config.compte(v['compte']) or {}).get('nom', v['compte'])})",
                 f"« {v.get('titre')} » est dans ta boîte de réception TikTok : publie-la en 1 tap.", 3, "inbox_tray")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["brancher"] and len(a) == 3: brancher(a[1], a[2])
    elif a[:1] == ["envoyer"]: envoyer()
    else: print(__doc__); sys.exit(2)
