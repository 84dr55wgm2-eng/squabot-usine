"""M1-08 (Dot) : 18 voix dessinées Qwen3-TTS VoiceDesign, hors production. Entrées : jobs.json + rendre_voix_design.py.
Le modèle officiel est téléchargé à sa révision épinglée, puis le rendu tourne hors ligne (BF16, carte L4)."""
import os, shutil, subprocess, sys
from pathlib import Path

E, W = Path("/kaggle/input/entrees"), Path("/kaggle/working")
MODELE, REVISION = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", "5ecdb67327fd37bb2e042aab12ff7391903235d3"
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "qwen-tts", "huggingface_hub"], check=True)
from huggingface_hub import snapshot_download
snap = Path("/tmp/snap") / REVISION
snapshot_download(MODELE, revision=REVISION, local_dir=str(snap))
r = subprocess.run([sys.executable, str(E / "rendre_voix_design.py"), str(E / "jobs.json"), str(snap), "/tmp/candidats"])
if Path("/tmp/candidats").exists(): shutil.copytree("/tmp/candidats", W / "candidats")
print("code", r.returncode)
