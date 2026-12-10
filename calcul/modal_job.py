"""Relais GPU de Kaggle (refonte du 04/12) : fait tourner un script Kaggle TEL QUEL sur un GPU Modal.

Les scripts kaggle/*/ ne connaissent que /kaggle/input (entrées) et /kaggle/working (sorties) : on recrée ces deux
dossiers dans le conteneur Modal, on lance le script, on rapatrie /kaggle/working. Rien à réécrire par calcul.
Gratuit : crédits mensuels offerts par Modal (offre Starter) ; inactif tant que les secrets MODAL_TOKEN_ID /
MODAL_TOKEN_SECRET ne sont pas posés dans GitHub. Appelé par squabot/calcul.py (choix du fournisseur).

  modal run calcul/modal_job.py --script kaggle/drama-h3/drama.py --entrees /tmp/w/entrees --sortie /tmp/w/sortie
"""
import io, os, tarfile
import modal

app = modal.App("squabot-calcul")
# même base que les notebooks Kaggle GPU : torch + CUDA déjà installés (les scripts figent torch sur la version trouvée)
image = (modal.Image.from_registry("pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime")
         .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0")
         .pip_install("opencv-python-headless", "numpy", "pillow", "soundfile"))

# 10/12 : image du gros œil (kaggle/oeil) — bibliothèques accordées entre elles et modèle de vision déjà téléchargé dans l'image
# (construite une fois, gardée par Modal) : le calcul démarre sans rien installer ni télécharger.
if os.environ.get("SQUABOT_IMAGE") == "oeil":
    _m = os.environ.get("SQUABOT_OEIL_GPU") or "Qwen/Qwen3-VL-8B-Instruct"
    image = (modal.Image.debian_slim(python_version="3.12").apt_install("ffmpeg", "libgl1", "libglib2.0-0")
             .pip_install("torch", "torchvision", "transformers", "accelerate", "opencv-python-headless", "pillow", "numpy", "huggingface_hub")
             .run_commands(f"hf download {_m} || huggingface-cli download {_m}"))


@app.function(image=image, gpu=os.environ.get("SQUABOT_GPU", "T4"), timeout=5 * 3600)
def lancer(script: str, entrees: bytes) -> bytes:
    import subprocess
    os.makedirs("/kaggle/input/entrees", exist_ok=True); os.makedirs("/kaggle/working", exist_ok=True)
    tarfile.open(fileobj=io.BytesIO(entrees)).extractall("/kaggle/input/entrees")
    open("/tmp/job.py", "w").write(script)
    with open("/kaggle/working/job.log", "w") as log:
        r = subprocess.run(["python", "-u", "/tmp/job.py"], stdout=log, stderr=subprocess.STDOUT)
    print("fin du script, code", r.returncode)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t: t.add("/kaggle/working", arcname=".")
    return buf.getvalue()


@app.local_entrypoint()
def main(script: str, entrees: str, sortie: str):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t: t.add(entrees, arcname=".")
    res = lancer.remote(open(script).read(), buf.getvalue())
    os.makedirs(sortie, exist_ok=True)
    tarfile.open(fileobj=io.BytesIO(res)).extractall(sortie)
    print("sorties :", sorted(os.listdir(sortie)))
