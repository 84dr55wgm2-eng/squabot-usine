"""Résolution d'un corpus privé historique via le token de lecture du dépôt."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote, urlsplit

from banc_juges_video import empreinte, lire, pilote, sauver

REPO = "84dr55wgm2-eng/squabot"
TAILLE_MAX = 150_000_000


def adresse(url):
    u = urlsplit(url)
    morceaux = u.path.split("/")
    if (u.scheme != "https" or u.netloc != "github.com" or u.query or u.fragment
            or len(morceaux) != 7 or morceaux[1:5] != [*REPO.split("/"), "releases", "download"]):
        raise ValueError("Adresse de média hors dépôt")
    tag, nom = map(unquote, morceaux[5:])
    if (not re.fullmatch(r"[\w.-]{1,160}", tag, re.ASCII) or tag in {".", ".."}
            or not re.fullmatch(r"[\w.-]{1,160}\.mp4", nom, re.ASCII)):
        raise ValueError("Nom de média non admissible")
    return tag, nom


def choisir(meta, nom, url):
    matches = [a for a in meta["assets"] if a["name"] == nom and a["browser_download_url"] == url]
    if len(matches) != 1:
        raise ValueError("Artefact historique absent ou ambigu")
    a = matches[0]
    if (a["state"] != "uploaded" or not 0 < a["size"] <= TAILLE_MAX
            or type(a["id"]) is not int or a["id"] <= 0
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", a.get("digest") or "")):
        raise ValueError("Artefact sans empreinte vérifiable ou hors limite")
    return a


def gh(chemin, sortie=None):
    options = [] if sortie is None else ["-H", "Accept: application/octet-stream"]
    a = subprocess.run(["gh", "api", *options, "repos/" + REPO + "/" + chemin],
                       stdout=subprocess.PIPE if sortie is None else sortie,
                       stderr=subprocess.DEVNULL, timeout=65, check=True)
    return json.loads(a.stdout) if sortie is None else None


def resoudre(manifeste, donnees, sortie):
    b = manifeste["commit_coordination"]
    if not re.fullmatch(r"[0-9a-f]{40}", b):
        raise ValueError("Révision historique non épinglée")
    sortie.mkdir(mode=0o700, parents=True, exist_ok=False)
    cache, inventaire = {}, []
    for c in pilote(manifeste):
        ident = c["id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,180}", ident):
            raise ValueError("Identifiant historique invalide")
        try:
            h = subprocess.run(["git", "-C", str(donnees), "show", f"{b}:data/videos/{ident}/video.json"],
                               capture_output=True, check=True, timeout=8)
            url = json.loads(h.stdout)["video_url"]
            tag, nom = adresse(url)
            if tag not in cache:
                cache[tag] = gh("releases/tags/" + quote(tag, safe=""))
            a = choisir(cache[tag], nom, url)
            p = sortie / f"source-{c['n']:02d}.mp4"
            with p.open("xb") as f:
                gh(f"releases/assets/{a['id']}", f)
            sha = empreinte(p)
            if p.stat().st_size != a["size"] or "sha256:" + sha != a["digest"]:
                raise ValueError("Empreinte ou taille différente")
            inventaire.append({"n": c["n"], "fichier": p.name, "sha256": sha, "asset_id": a["id"],
                               "asset_updated_at": a.get("updated_at"), "commit_coordination": b})
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
            raise SystemExit(f"Média historique nº {c['n']} indisponible : {type(e).__name__}") from None
    sauver(sortie / "inventaire.json", inventaire)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pilote", type=Path)
    ap.add_argument("donnees", type=Path)
    ap.add_argument("sortie", type=Path)
    a = ap.parse_args()
    resoudre(lire(a.pilote), a.donnees, a.sortie)
