"""Labo : télécharge les originaux d'un manifeste de témoins (temoin.json de Dot), vérifie leurs empreintes, extrait chaque témoin
avec la recette du manifeste, puis sort la version nue (A0) de chacun par l'encodage commun de lot_rendus.
Si une empreinte source diffère : arrêt. Si l'extrait diffère de l'empreinte mesurée par Dot (autre build de ffmpeg) : on garde
l'empreinte RÉELLE et on le dit, sans substituer le témoin (demande de Dot, 16/12).

  python3 outils/lot_temoins.py temoin.json sortie/
"""
import json, subprocess, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lot_rendus as lr


def extraire(source, duree, sortie):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-t", str(duree), "-map", "0:v:0", "-map", "0:a:0?",
                    "-map_metadata", "-1", "-map_chapters", "-1", "-c:v", "libx264", "-threads:v", "1", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", str(sortie)],
                   check=True, timeout=600)
    return Path(sortie)


def telecharger(url, sortie):
    req = urllib.request.Request(url, headers={"User-Agent": "labo-video/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r: Path(sortie).write_bytes(r.read())
    return Path(sortie)


def preparer(manifeste, sortie, originaux=None):
    """originaux = {lettre: fichier local} pour les tests ; sinon téléchargement depuis l'adresse du manifeste."""
    sortie = Path(sortie); sortie.mkdir(parents=True, exist_ok=True)
    bilan = {"id": manifeste.get("id"), "temoins": {}}
    for lettre in ("A", "B"):
        t = manifeste[lettre]
        src = Path((originaux or {}).get(lettre) or telecharger(t["original"], sortie / f"_{lettre}-original"))
        if lr.sha(src) != t["sha256_original"]:
            raise SystemExit(f"original {lettre} différent du manifeste : {lr.sha(src)[:12]} au lieu de {t['sha256_original'][:12]}")
        d = sortie / lettre; d.mkdir(exist_ok=True)
        ext = extraire(src, t["duree_commande_s"], d / t["fichier_extrait"])
        reel = lr.sha(ext)
        nu = lr.rendre({"temoin": ext.name}, d, d)["versions"]["A0"]
        bilan["temoins"][lettre] = {"extrait": ext.name, "sha256_extrait": reel, "identique_au_manifeste": reel == t.get("sha256_extrait_mesure"),
                                    "images": lr.images(ext), "images_attendues": t.get("images"), "version_nue": nu}
        if not originaux: src.unlink()
    (sortie / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    return bilan


if __name__ == "__main__":
    b = preparer(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2])
    print(json.dumps(b, ensure_ascii=False, indent=1))
