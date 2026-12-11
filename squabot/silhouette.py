"""Silhouette du sujet (11/12, créateur : « pas d'ellipse : le contour lumineux, c'est la FORME du raton, et il le suit »).

SAM 2.1 « tiny » (Meta, licence Apache 2.0, fichiers ONNX publics, ~155 Mo, sans carte graphique : ~1,2 s par image) détoure
ce qu'on lui montre par une boîte. Le suivi est le nôtre : la boîte de l'image suivante est celle du masque précédent, élargie.
Tout est facultatif : modèle absent ou masque douteux → None, et l'habillage garde son halo simple."""
import os, subprocess
from pathlib import Path

BASE = "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/main/onnx/"
FICHIERS = {"vision_encoder.onnx": 300_000, "vision_encoder.onnx_data": 100_000_000,
            "prompt_encoder_mask_decoder.onnx": 150_000, "prompt_encoder_mask_decoder.onnx_data": 15_000_000}
PAS = 3                       # une image détourée sur 3 (10 par seconde) : la lueur est douce, l'œil ne voit pas l'écart
PART_MIN, PART_MAX = 0.003, 0.6        # un masque plus petit ou plus grand que ça n'est pas un sujet
MARGE = 14                    # pixels : la lueur dépasse un peu la forme
_S = [None]


def _dossier():
    d = Path(os.environ.get("SQUABOT_MODELES") or Path.home() / ".cache" / "squabot-modeles") / "sam21t"
    d.mkdir(parents=True, exist_ok=True)
    for nom, mini in FICHIERS.items():
        f = d / nom
        for _ in range(3):                      # le serveur limite parfois le débit : on réessaie
            if f.exists() and f.stat().st_size >= mini: break
            subprocess.run(["curl", "-s", "-L", "--max-time", "400", "-o", str(f), BASE + nom], capture_output=True)
        if not f.exists() or f.stat().st_size < mini: return None
    return d


def _sessions():
    if _S[0] is None:
        try:
            import onnxruntime as ort
            d = _dossier() if os.environ.get("SQUABOT_SILHOUETTE", "1") != "0" else None
            if d is None: _S[0] = False
            else:
                o = ort.SessionOptions(); o.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
                _S[0] = tuple(ort.InferenceSession(str(d / n), o, providers=["CPUExecutionProvider"])
                              for n in ("vision_encoder.onnx", "prompt_encoder_mask_decoder.onnx"))
        except Exception as e:
            print(f"  silhouette : détourage indisponible ({str(e)[:90]})", flush=True); _S[0] = False
    return _S[0] or None


def masque(image, boite):
    """Image (h, l, 3) RVB + boîte (x1, y1, x2, y2) en fractions → masque booléen du sujet, ou None."""
    import numpy as np, cv2
    s = _sessions()
    if s is None: return None
    h, l = image.shape[:2]
    x = cv2.resize(image, (1024, 1024)).astype(np.float32) / 255
    x = ((x - np.array((.485, .456, .406), np.float32)) / np.array((.229, .224, .225), np.float32)).transpose(2, 0, 1)[None]
    e = s[0].run(None, {"pixel_values": x})
    b = np.array([[[max(0, min(1, v)) * 1024 for v in boite]]], np.float32)
    r = s[1].run(None, {"input_points": np.zeros((1, 1, 0, 2), np.float32), "input_labels": np.zeros((1, 1, 0), np.int64),
                        "input_boxes": b, "image_embeddings.0": e[0], "image_embeddings.1": e[1], "image_embeddings.2": e[2]})
    m = cv2.resize(r[1][0, 0, int(np.argmax(r[0][0, 0]))], (l, h)) > 0
    n, etiq, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))        # le plus gros morceau : pas de miettes
    if n > 2: m = etiq == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return m if PART_MIN <= float(m.mean()) <= PART_MAX else None


def boite_de(m, marge=0.12):
    """Boîte (fractions) d'un masque, élargie de `marge` de chaque côté : où chercher le sujet à l'image suivante."""
    import numpy as np
    ys, xs = np.where(m); h, l = m.shape
    x1, x2, y1, y2 = xs.min() / l, (xs.max() + 1) / l, ys.min() / h, (ys.max() + 1) / h
    dx, dy = (x2 - x1) * marge, (y2 - y1) * marge
    return (max(0, x1 - dx), max(0, y1 - dy), min(1, x2 + dx), min(1, y2 + dy))


class Suiveur:
    """Suit UN sujet d'image en image à partir de sa boîte de départ (cx, cy, largeur, hauteur en fractions)."""
    def __init__(self, depart):
        cx, cy, l, h = depart
        self.boite = (cx - l * .6, cy - h * .6, cx + l * .6, cy + h * .6); self.m = None; self.n = 0; self.perdu = 0

    def suivant(self, image):
        """Masque du sujet sur cette image (le dernier bon si le sujet échappe un instant), ou None."""
        if self.n % PAS == 0 and self.perdu < 4:
            m = masque(image, self.boite)
            if m is not None and self.m is not None:           # un masque qui triple ou fond d'un coup n'est plus le sujet
                r = float(m.mean()) / max(1e-6, float(self.m.mean()))
                if not 0.4 <= r <= 2.5: m = None
            if m is None: self.perdu += 1
            else: self.m, self.boite, self.perdu = m, boite_de(m), 0
        self.n += 1
        return self.m


def eclairer(image, m, couleur=(255, 255, 255), force=1.0):
    """Le sujet s'illumine : le reste de l'image baisse, sa forme prend une lueur colorée qui dépasse un peu, liseré clair."""
    import numpy as np, cv2
    f = float(max(0.0, min(1.0, force)))
    if m is None or f <= 0: return image
    m8 = m.astype(np.uint8) * 255
    large = cv2.dilate(m8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * MARGE + 1, 2 * MARGE + 1)))
    dedans = cv2.GaussianBlur(large, (0, 0), 6).astype(np.float32)[..., None] / 255            # le sujet et sa marge, bord doux
    lueur = cv2.GaussianBlur(cv2.subtract(large, m8), (0, 0), 11).astype(np.float32)[..., None] / 255
    trait = cv2.GaussianBlur(cv2.subtract(large, cv2.erode(large, np.ones((5, 5), np.uint8))), (0, 0), 1.4).astype(np.float32)[..., None] / 255
    x = image.astype(np.float32)
    x = x * (1 - 0.45 * f * (1 - dedans)) * (1 + 0.08 * f * dedans)
    c = np.array(couleur, np.float32)
    x = x + f * (lueur * 1.5 * c + trait * 0.85 * (0.6 * c + 0.4 * 255))
    return np.clip(x, 0, 255).astype(np.uint8)


def couleur_chaine(compte):
    """Couleur (r, v, b) de la chaîne (son accent), blanc à défaut."""
    try:
        from . import appel
        h = str(appel.identite(compte).get("accent") or "").lstrip("#")
        if len(h) == 6: return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception: pass
    return (255, 255, 255)
