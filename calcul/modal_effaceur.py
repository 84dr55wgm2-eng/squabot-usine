"""Remplissage LaMa sur une carte Modal (13/12) : l'effaceur de sous-titres (squabot/effaceur.py) retombait presque toujours
sur le flou en fabrication (3,5 s par image sur les 4 cœurs du serveur GitHub : « calcul trop long »). Ici seul le
remplissage passe sur la carte (~0,05 s par image) ; la lecture du texte, le masque, la plaque propre et l'encodage
restent sur le serveur, inchangés.

Même modèle que sur le processeur (opencv/inpainting_lama, Apache-2.0, empreinte vérifiée à la construction de l'image).
Appelé par squabot/effaceur_gpu.py dans une application éphémère (une par fabrication), jamais déployée en continu.
"""
import os
import sys
import modal

# 13/12 : le LaMa d'OpenCV utilisé sur le processeur (inpainting_lama_2025jan.onnx, empreinte 7df918ac…fdf2) est
# quantifié en int8 ; sur la carte, onnxruntime-gpu refuse ses nœuds DequantizeLinear (« Unsupported quantization type »).
# La carte prend donc le même big-lama exporté en fp32 (Carve/LaMa-ONNX, Apache-2.0, 512×512, opset 17).
MODELE_URL = "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx"
MODELE_SHA = "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"
MODELE_PROCESSEUR_SHA = "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2"   # squabot/effaceur.py
CARTE = os.environ.get("SQUABOT_EFFACEUR_CARTE") or "T4"

app = modal.App("squabot-effaceur")
# 13/12 : la fonction est envoyée sérialisée (module chargé par importlib) : l'image doit avoir le même Python que les
# ateliers GitHub (3.13), sinon « defined with Python 3.13, but its Image has 3.11 ». Base NVIDIA CUDA 12.4 + cuDNN 9
# (bibliothèques système trouvées par onnxruntime-gpu 1.20, sans torch).
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"      # celui de l'atelier qui envoie la fonction
image = (modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python=PYTHON)
         .apt_install("libgl1", "libglib2.0-0", "curl")
         .pip_install("onnxruntime-gpu==1.20.2", "numpy<2.3", "opencv-python-headless")
         .run_commands(f"mkdir -p /modeles && curl -sSL -o /modeles/lama.onnx {MODELE_URL} "
                       f"&& echo '{MODELE_SHA}  /modeles/lama.onnx' | sha256sum -c -"))


@app.cls(image=image, gpu=CARTE, scaledown_window=60, timeout=1800)
class Remplisseur:
    @modal.enter()
    def charger(self):
        import onnxruntime as ort
        ort.set_default_logger_severity(3)
        # 13/12 : 1er remplissage mesuré à 2,8 s (comme le processeur) = démarrage à froid (choix des algorithmes cuDNN,
        # mémoire de la carte). Recherche « heuristique » + un remplissage à vide au chargement : la mesure suivante est la vraie.
        cuda = ("CUDAExecutionProvider", {"cudnn_conv_algo_search": "HEURISTIC"})
        self.s = ort.InferenceSession("/modeles/lama.onnx", providers=[cuda, "CPUExecutionProvider"])
        if self.s.get_providers()[0] != "CUDAExecutionProvider":
            raise RuntimeError("carte sans CUDA")
        import numpy as np
        noms = [i.name for i in self.s.get_inputs()]
        self.nm = next((n for n in noms if "mask" in n.lower()), noms[-1]); self.ni = next(n for n in noms if n != self.nm)
        for _ in range(2):
            self.s.run(None, {self.ni: np.zeros((1, 3, 512, 512), np.float32), self.nm: np.zeros((1, 1, 512, 512), np.float32)})

    @modal.method()
    def fournisseur(self) -> str:
        return self.s.get_providers()[0]

    @modal.method()
    def remplir(self, img_png: bytes, trou_png: bytes) -> bytes:
        """image 512×512 BGR (PNG) + trou 512×512 (PNG, 255 = à remplir) → image 512×512 BGR (PNG)."""
        import cv2, numpy as np
        img = cv2.imdecode(np.frombuffer(img_png, np.uint8), cv2.IMREAD_COLOR)
        trou = cv2.imdecode(np.frombuffer(trou_png, np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None or trou is None or img.shape != (512, 512, 3) or trou.shape != (512, 512):
            raise ValueError("images d'effacement invalides")
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        im = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        m = (trou > 127).astype(np.float32)[None, None]
        o = self.s.run(None, {self.ni: im, self.nm: m})[0][0].transpose(1, 2, 0)
        if o.shape != (512, 512, 3) or not np.isfinite(o).all():
            raise ValueError("prédiction d'effacement invalide")
        if float(o.max()) <= 1.5: o = o * 255.0            # selon l'export, sortie 0–1 ou 0–255
        out = cv2.cvtColor(np.clip(o, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        return cv2.imencode(".png", out)[1].tobytes()
