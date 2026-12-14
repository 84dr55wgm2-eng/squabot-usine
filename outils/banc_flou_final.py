"""Banc privé à lancer sur GitHub Actions, sans API d'IA ni mutation de fiches.

Le manifeste est privé et épingle l'identité des 6 témoins (révision vidéo, pas seulement tag).
Utilise exclusivement le jeton en lecture d'un atelier du dépôt de données.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from squabot.flou_final import _iou, analyser

NOM = re.compile(r"[a-zA-Z0-9_.-]+")


def gh(*args, timeout=30):
    return subprocess.run(["gh", *args], check=True, capture_output=True, timeout=timeout).stdout


def temoin(mp4, repo, ligne):
    tag = ligne["tag"]
    attendu = ligne.get("sha256")
    if not NOM.fullmatch(tag) or tag in (".", "..") or not re.fullmatch(r"[a-f0-9]{64}", attendu or ""):
        raise ValueError("un tag exact et un SHA-256 approuvé sont obligatoires")
    mp4.unlink(missing_ok=True)
    # Pas de chemin ni d'URL fournie par la fiche ; dépôt validé dans main.
    gh("release", "download", tag, "--repo", repo, "--pattern", "video.mp4",
       "--output", str(mp4), timeout=120)
    with mp4.open("rb") as f:
        reel = hashlib.file_digest(f, "sha256").hexdigest()
    if reel != attendu:
        raise ValueError("révision vidéo inattendue : contrôle annulé")
    debut = time.monotonic()
    r = analyser(mp4, ligne.get("plans", ()), ligne.get("exclus", ()))
    return {**r, "tag":tag, "sha256":reel, "seconds_cpu_wall":round(time.monotonic()-debut, 3),
            "decision": ("non_evaluable" if r["etat"] != "observe" else
                         "a_revoir" if r["alertes"] else "sans_signal")}


def verdict_temoin(resultat, ligne):
    """Vérifie la bonne zone et le bon passage, pas une alerte ailleurs."""
    if ligne["attendu"] == "sain":
        return resultat["decision"] == "sans_signal"
    z = ligne.get("preuve")
    if not z or resultat["decision"] != "a_revoir":
        return False
    return any(min(a["fin"],z["fin"])-max(a["debut"],z["debut"]) >= .375
               and _iou(a["zone"],z["zone"]) >= .5 for a in resultat["alertes"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--donnees", type=Path, required=True)
    ap.add_argument("--temoins", type=Path, required=True)
    ap.add_argument("--sortie", type=Path, required=True)
    opts = ap.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        ap.error("banc de stock réservé à GitHub Actions")
    if (not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", opts.repo)
            or gh("api", f"repos/{opts.repo}", "--jq", ".private").strip() != b"true"):
        ap.error("un dépôt réellement privé est exigé")
    manifest = json.loads(opts.temoins.read_text())
    controles = manifest["controles"]
    if len({l["sha256"] for l in controles}) != len(controles) or (
            sum(l["attendu"] == "flou" for l in controles) < 1
            or sum(l["attendu"] == "sain" for l in controles) < 5):
        ap.error("1 positif et 5 négatifs distincts étiquetés à l'aveugle au minimum")
    stock = []
    for p in sorted((opts.donnees / "data/videos").glob("*/video.json")):
        f = json.loads(p.read_text())
        if f.get("statut") == "prete":
            stock.append(p.parent.name)
    epingles = manifest.get("stock", {})
    rapport = {"revision_fiches":subprocess.check_output(
        ["git", "-C", str(opts.donnees), "rev-parse", "HEAD"], text=True).strip(),
        "stock_prete":len(stock), "controles":[], "stock":[], "ecriture":False}
    with tempfile.TemporaryDirectory() as td:
        mp4 = Path(td)/"video.mp4"
        def test(ligne):
            try:
                return temoin(mp4,opts.repo,ligne)
            except (ValueError, OSError, subprocess.SubprocessError) as e:
                return {"tag":ligne.get("tag"), "decision":"non_evaluable", "motif":type(e).__name__}

        for l in controles:
            r = test(l)
            rapport["controles"].append(dict(r, attendu=l["attendu"], concordant=verdict_temoin(r,l)))
        for nom in stock:
            pin = epingles.get(nom)
            rapport["stock"].append(dict(test(pin), fiche=nom) if pin else
                                    {"fiche":nom,"decision":"non_evaluable","motif":"rendu non épinglé"})
    controles_ok = all(l["concordant"] for l in rapport["controles"])
    rapport["controles_ok"] = controles_ok
    opts.sortie.write_text(json.dumps(rapport, indent=2, ensure_ascii=False)+"\n")
    return 0 if controles_ok and all(l["decision"] != "non_evaluable" for l in rapport["controles"]+rapport["stock"]) else 2


if __name__ == "__main__":
    raise SystemExit(main())
