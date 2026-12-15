"""Mode « demi » du plan-signature (C2 v2) : chaque image rendue à 50 % est agrandie x2 par le Real-ESRGAN du moteur
(squabot/nettete.py, ONNX sur processeur), en place. Écrit DOSSIER/agrandissement-<etiquette>.json (temps par image).

    python3 habillage/blender/agrandir_images.py DOSSIER ETIQUETTE"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import cv2  # noqa: E402
from squabot import nettete  # noqa: E402

dossier, etiquette = sys.argv[1], sys.argv[2]
temps = []
for f in sorted(glob.glob(os.path.join(dossier, "cycles_*.png"))):
    t = time.perf_counter()
    rgb = cv2.imread(f)[:, :, ::-1]
    grand = nettete.agrandir(rgb, 2.0)
    cv2.imwrite(f, grand[:, :, ::-1].copy())
    temps.append(round(time.perf_counter() - t, 2))
    print(f"AGRANDI {os.path.basename(f)} {rgb.shape[1]}x{rgb.shape[0]} -> {grand.shape[1]}x{grand.shape[0]} {temps[-1]} s",
          flush=True)
json.dump({"etiquette": etiquette, "temps_par_image_s": temps, "temps_total_s": round(sum(temps), 1)},
          open(os.path.join(dossier, f"agrandissement-{etiquette}.json"), "w"), indent=1)
sys.exit(0 if temps else 1)
