"""Voix en lot sur la carte graphique gratuite de Kaggle (2× T4, 30 h/semaine) : 4 à 7× plus rapide que le
processeur de GitHub. Une seule attente de file Kaggle pour toutes les voix en attente.

    python -m squabot kaggle-voix preparer <dossier>   → écrit le calcul Kaggle (textes inclus), affiche le nombre de voix
    python -m squabot kaggle-voix recolter <dossier>   → range les voix produites dans data/voix-pretes/

La fabrication (voix.synthese_auto) prend la voix prête si elle existe, sinon la fait elle-même comme avant."""
import json, subprocess
from pathlib import Path
from . import config
from .oral import a_dire
from .voix import voix_pretes

UTILISATEUR = "squajv"


def travaux():
    out = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        v = json.loads(f.read_text())
        if v.get("statut") != "a_fabriquer" or not v.get("script"): continue
        c = config.compte(v["compte"]) or {}
        reglage = c.get("voix") or {}
        if reglage.get("modele") != "voxcpm": continue
        texte = a_dire(v["script"], c.get("langue", "fr"), c.get("registre", "jeune"), c.get("accent"), v.get("prononciation"))
        pret = voix_pretes(texte, reglage)
        if not pret.exists(): out.append({"cle": pret.stem, "texte": texte, "profil": reglage.get("profil"), "video": v["id"]})
    return out


def preparer(dossier):
    t = travaux()
    d = Path(dossier); d.mkdir(parents=True, exist_ok=True)
    (d / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{UTILISATEUR}/squabot-voix", "title": "squabot-voix", "code_file": "voix.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": []}))
    (d / "voix.py").write_text(f"""import os, subprocess, sys, time, json
TRAVAUX = {json.dumps(t, ensure_ascii=False)}
subprocess.run("pip install -q 'voxcpm @ git+https://github.com/OpenBMB/VoxCPM' faster-whisper==1.2.1 soundfile pyyaml", shell=True, check=True)
subprocess.run("git clone -q --depth 1 https://github.com/84dr55wgm2-eng/squabot-usine /kaggle/working/u", shell=True, check=True)
sys.path.insert(0, "/kaggle/working/u"); os.environ["SQUABOT_VOX_DEVICE"] = "cuda"
from squabot import vox
for t in TRAVAUX:
    d = time.time()
    try:
        vox.generer(t["texte"], "/kaggle/working/" + t["cle"] + ".wav", t["profil"])
        print("FAIT", t["video"], round(time.time() - d), "s", flush=True)
    except Exception as e:
        print("RATE", t["video"], e, flush=True)
subprocess.run("rm -rf /kaggle/working/u", shell=True)
""")
    print(len(t))
    return len(t)


def recolter(dossier):
    dest = config.RACINE / "data" / "voix-pretes"; dest.mkdir(parents=True, exist_ok=True)
    n = 0
    for w in Path(dossier).glob("*.wav"):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(w), str(dest / (w.stem + ".flac"))], check=True)
        n += 1
    print(f"{n} voix rangées dans data/voix-pretes", flush=True)
