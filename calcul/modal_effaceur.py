"""Remplissage LaMa sur une carte Modal (13/12) : l'effaceur de sous-titres (squabot/effaceur.py) retombait presque toujours
sur le flou en fabrication (3,5 s par image sur les 4 cœurs du serveur GitHub : « calcul trop long »). Ici seul le
remplissage passe sur la carte (~0,05 s par image) ; la lecture du texte, le masque, la plaque propre et l'encodage
restent sur le serveur, inchangés.

Même modèle que sur le processeur (opencv/inpainting_lama, Apache-2.0, empreinte vérifiée à la construction de l'image).
Appelé par squabot/effaceur_gpu.py dans une application éphémère (une par fabrication), jamais déployée en continu.
"""
import os
import modal

MODELE_URL = "https://huggingface.co/opencv/inpainting_lama/resolve/main/inpainting_lama_2025jan.onnx"
MODELE_SHA = "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2"
CARTE = os.environ.get("SQUABOT_EFFACEUR_CARTE") or "T4"

app = modal.App("squabot-effaceur")
# même base CUDA 12 + cuDNN 9 que calcul/modal_job.py ; torch chargé d'abord fournit les bibliothèques CUDA à onnxruntime
image = (modal.Image.from_registry("pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime")
         .apt_install("libgl1", "libglib2.0-0", "curl")
         .pip_install("onnxruntime-gpu==1.20.2", "numpy<2.3", "opencv-python-headless")
         .run_commands(f"mkdir -p /modeles && curl -sSL -o /modeles/lama.onnx {MODELE_URL} "
                       f"&& echo '{MODELE_SHA}  /modeles/lama.onnx' | sha256sum -c -"))


@app.cls(image=image, gpu=CARTE, scaledown_window=60, timeout=1800)
class Remplisseur:
    @modal.enter()
    def charger(self):
        import torch  # noqa: F401 — charge libcudnn / libcublas avant onnxruntime
        import onnxruntime as ort
        ort.set_default_logger_severity(3)
        self.s = ort.InferenceSession("/modeles/lama.onnx", providers=["CUDAExecutionProvider", "CPUExecutionProvider"])

    @modal.method()
    def fournisseur(self) -> str:
        return self.s.get_providers()[0]

    @modal.method()
    def remplir(self, img_png: bytes, trou_png: bytes) -> bytes:
        """image 512×512 BGR (PNG) + trou 512×512 (PNG, 255 = à remplir) → image 512×512 BGR (PNG)."""
        import cv2, numpy as np
        img = cv2.imdecode(np.frombuffer(img_png, np.uint8), cv2.IMREAD_COLOR)
        trou = cv2.imdecode(np.frombuffer(trou_png, np.uint8), cv2.IMREAD_GRAYSCALE)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        im = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        m = (trou > 127).astype(np.float32)[None, None]
        o = self.s.run(None, {"image": im, "mask": m})[0][0].transpose(1, 2, 0)
        out = cv2.cvtColor(np.clip(o, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        return cv2.imencode(".png", out)[1].tobytes()
