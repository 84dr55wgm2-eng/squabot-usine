"""Silhouette du sujet (11/12, créateur : « pas d'ellipse : le contour lumineux, c'est la FORME du raton, et il le suit »).

EdgeTAM (Meta, licence Apache 2.0, ONNX public, 40 Mo) détoure ce qu'on lui montre par une boîte : 0,31 s par image sans carte
graphique, 4,4 fois plus vite que SAM 2.1 « tiny » (Apache aussi, gardé en secours) pour le même contour à 95 %. On détoure
CHAQUE image (créateur, 11/12 : « c'est une vidéo, pas des images » ; mesuré : un masque glissé entre deux détourages perd le
sujet). Le suivi est le nôtre : la boîte de l'image suivante est celle du masque précédent, élargie.
Tout est facultatif : modèle absent ou masque douteux → None, et l'habillage garde son halo simple."""
import os, subprocess
from pathlib import Path

MODELES = (   # (dossier, adresse, tailles minimales) : le plus rapide d'abord
    ("edgetam", "https://huggingface.co/onnx-community/EdgeTAM-ONNX/resolve/main/onnx/",
     {"vision_encoder.onnx": 100_000, "vision_encoder.onnx_data": 15_000_000,
      "prompt_encoder_mask_decoder.onnx": 150_000, "prompt_encoder_mask_decoder.onnx_data": 15_000_000}),
    ("sam21t", "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/main/onnx/",
     {"vision_encoder.onnx": 300_000, "vision_encoder.onnx_data": 100_000_000,
      "prompt_encoder_mask_decoder.onnx": 150_000, "prompt_encoder_mask_decoder.onnx_data": 15_000_000}))
PAS = 1                       # chaque image est détourée : jamais de masque glissé
PART_MIN, PART_MAX = 0.003, 0.6        # un masque plus petit ou plus grand que ça n'est pas un sujet
MARGE = 14                    # pixels : la lueur dépasse un peu la forme
_S = [None]
_E = [None]           # dernière image analysée (l'analyse coûte 0,3 s, le contour 0,04 s)
ACCORD = 0.35         # à 30 images/s, le nouveau masque recouvre au moins 35 % du précédent, sinon ce n'est plus le sujet


def _dossier():
    racine = Path(os.environ.get("SQUABOT_MODELES") or Path.home() / ".cache" / "squabot-modeles")
    for dossier, base, fichiers in MODELES:
        d = racine / dossier; d.mkdir(parents=True, exist_ok=True); ok = True
        for nom, mini in fichiers.items():
            f = d / nom
            for _ in range(4):                  # le serveur limite parfois le débit : on réessaie
                if f.exists() and f.stat().st_size >= mini: break
                subprocess.run(["curl", "-s", "-L", "--max-time", "400", "-o", str(f), base + nom], capture_output=True)
            ok = ok and f.exists() and f.stat().st_size >= mini
        if ok: return d
    return None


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
    cle = (image.shape, image[::61, ::61].tobytes())                 # même image redemandée : on réutilise son analyse
    if _E[0] and _E[0][0] == cle: e = _E[0][1]
    else:
        x = cv2.resize(image, (1024, 1024)).astype(np.float32) / 255
        x = ((x - np.array((.485, .456, .406), np.float32)) / np.array((.229, .224, .225), np.float32)).transpose(2, 0, 1)[None]
        e = s[0].run(None, {"pixel_values": x}); _E[0] = (cle, e)
    b = np.array([[[max(0, min(1, v)) * 1024 for v in boite]]], np.float32)
    r = s[1].run(None, {"input_points": np.zeros((1, 1, 0, 2), np.float32), "input_labels": np.zeros((1, 1, 0), np.int64),
                        "input_boxes": b, "image_embeddings.0": e[0], "image_embeddings.1": e[1], "image_embeddings.2": e[2]})
    m = cv2.resize(r[1][0, 0, int(np.argmax(r[0][0, 0]))], (l, h)) > 0
    n, etiq, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))        # le plus gros morceau : pas de miettes
    if n > 2: m = etiq == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return m if PART_MIN <= float(m.mean()) <= PART_MAX else None


def boite_de(m, marge=0.05):
    """Boîte (fractions) d'un masque, élargie de `marge` de chaque côté : où chercher le sujet à l'image suivante."""
    import numpy as np
    ys, xs = np.where(m); h, l = m.shape
    x1, x2, y1, y2 = xs.min() / l, (xs.max() + 1) / l, ys.min() / h, (ys.max() + 1) / h
    dx, dy = (x2 - x1) * marge, (y2 - y1) * marge
    return (max(0, x1 - dx), max(0, y1 - dy), min(1, x2 + dx), min(1, y2 + dy))


def _gonfle(b, k):
    dx, dy = (b[2] - b[0]) * k, (b[3] - b[1]) * k
    return (max(0, b[0] - dx), max(0, b[1] - dy), min(1, b[2] + dx), min(1, b[3] + dy))


def _detection(image, boite, seuil=0.3):
    """La boîte (fractions) que le détecteur d'objets (YOLOX, suivi.py) voit le mieux superposée à `boite`, ou None."""
    try:
        from . import suivi
        dets = suivi.detecter(image[:, :, ::-1], seuil)
    except Exception: return None
    def iou(a, b):
        i = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
        return i / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)
    meilleur = max(((iou(d[:4], boite), d[:4]) for d in dets), default=(0, None))
    return tuple(float(v) for v in meilleur[1]) if meilleur[0] >= 0.25 else None


class Suiveur:
    """Suit UN sujet d'image en image à partir de sa boîte de départ (cx, cy, largeur, hauteur en fractions)."""
    def __init__(self, depart):
        cx, cy, l, h = depart
        self.boite = (cx - l * .6, cy - h * .6, cx + l * .6, cy + h * .6); self.m = None; self.n = 0; self.perdu = 0; self.det = None; self.vu_det = False; self.sans_det = 0

    def suivant(self, image):
        """Masque du sujet sur cette image (le dernier bon si le sujet échappe un instant), ou None."""
        if self.n % PAS == 0 and self.perdu < 6:
            self.det = _detection(image, self.boite)          # QUI on suit : le détecteur d'objets, image par image
            if self.det: self.boite = _gonfle(self.det, 0.04); self.vu_det, self.sans_det = True, 0
            else: self.sans_det += 1
            m = self._verifie(masque(image, self.boite))
            if m is None and self.m is not None and not self.det:      # 2e chance sur la même analyse : boîte serrée
                m = self._verifie(masque(image, boite_de(self.m, 0.02)))
            if m is None: self.perdu += 1
            else: self.m, self.boite, self.perdu = m, boite_de(m), 0
        self.n += 1
        if self.vu_det and self.sans_det >= 2: return None     # sujet hors de vue (mouvement de caméra, sortie) : la lueur s'éteint
        return self.m

    def _verifie(self, m):
        """11/12 (essai ratons : la lueur a glissé du raton au mur pendant un mouvement de caméra) : un masque qui déborde de la
        boîte du détecteur, change brutalement de taille ou ne recouvre plus le précédent n'est pas le sujet."""
        if m is None: return None
        if self.det:
            h, l = m.shape; x1, y1, x2, y2 = _gonfle(self.det, 0.08)
            dedans = m[int(y1 * h):int(y2 * h) + 1, int(x1 * l):int(x2 * l) + 1].sum()
            if dedans < 0.85 * m.sum(): return None
            return m                                            # le détecteur fait foi : il suit le sujet même si la caméra bouge
        if self.m is None: return m
        r = float(m.mean()) / max(1e-6, float(self.m.mean()))
        if not 0.5 <= r <= 2.0: return None
        return m if (m & self.m).sum() / max(1, (m | self.m).sum()) >= ACCORD else None


def eclairer(image, m, couleur=(255, 255, 255), force=1.0):
    """Le sujet s'illumine : le reste de l'image baisse, sa forme prend une lueur colorée qui dépasse un peu, liseré clair.
    Le calcul fin ne se fait qu'autour du sujet (ailleurs, l'image baisse simplement) : 5 fois moins de calcul, même rendu."""
    import numpy as np, cv2
    f = float(max(0.0, min(1.0, force)))
    if m is None or f <= 0: return image
    m8 = m.astype(np.uint8) * 255
    x0, y0, lw, lh = cv2.boundingRect(m8)
    if lw == 0 or lh == 0: return image
    h, l = m8.shape; pad = MARGE + 45                       # la lueur s'éteint bien avant (flou de 11 px × 3)
    a, b, c_, d = max(0, x0 - pad), max(0, y0 - pad), min(l, x0 + lw + pad), min(h, y0 + lh + pad)
    out = cv2.convertScaleAbs(image, alpha=1 - 0.45 * f)
    m8 = m8[b:d, a:c_]
    large = cv2.dilate(m8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * MARGE + 1, 2 * MARGE + 1)))
    dedans = cv2.GaussianBlur(large, (0, 0), 6).astype(np.float32)[..., None] / 255            # le sujet et sa marge, bord doux
    lueur = cv2.GaussianBlur(cv2.subtract(large, m8), (0, 0), 11).astype(np.float32)[..., None] / 255
    trait = cv2.GaussianBlur(cv2.subtract(large, cv2.erode(large, np.ones((5, 5), np.uint8))), (0, 0), 1.4).astype(np.float32)[..., None] / 255
    x = image[b:d, a:c_].astype(np.float32)
    x = x * (1 - 0.45 * f * (1 - dedans)) * (1 + 0.08 * f * dedans)
    c = np.array(couleur, np.float32)
    x = x + f * (lueur * 1.5 * c + trait * 0.85 * (0.6 * c + 0.4 * 255))
    out[b:d, a:c_] = np.clip(x, 0, 255).astype(np.uint8)
    return out


def couleur_chaine(compte):
    """Couleur (r, v, b) de la chaîne (son accent), blanc à défaut."""
    try:
        from . import appel
        h = str(appel.identite(compte).get("accent") or "").lstrip("#")
        if len(h) == 6: return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception: pass
    return (255, 255, 255)
