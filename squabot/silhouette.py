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
MARGE = 10                    # pixels : le trait passe un peu à l'extérieur de la forme
TRAIT = 5                     # pixels : épaisseur du trait
BAISSE = 0.45                 # part de lumière retirée au reste de l'image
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
    if m.any(): m = lisser(m)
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


def _iou(a, b):
    i = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return i / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _detections(image, seuil=0.3):
    """[(x1, y1, x2, y2, score, sorte)] vus par le détecteur d'objets du bot (YOLOX, suivi.py), en fractions."""
    try:
        from . import suivi
        return [tuple(float(v) for v in d[:5]) + (int(d[5]),) for d in suivi.detecter(image[:, :, ::-1], seuil)]
    except Exception: return []


def _detection(image, boite, sorte=None, perdu=0):
    """Variante maison du suivi du foot (créateur, 11/12) : la détection qui est NOTRE sujet. D'abord celle qui recouvre
    l'endroit attendu (`boite`, déjà avancée de sa vitesse) ; si le sujet a été perdu (mouvement de caméra), celle de la même
    sorte et de taille proche, où qu'elle soit. → (boîte, sorte) ou None."""
    dets = _detections(image)
    if not dets: return None
    r, d = max(((_iou(d[:4], boite), d) for d in dets), key=lambda z: z[0])
    if r >= 0.25: return d[:4], d[5]
    if perdu >= 1 and sorte is not None:
        aire = (boite[2] - boite[0]) * (boite[3] - boite[1])
        memes = [d for d in dets if d[5] == sorte and 0.33 <= (d[2] - d[0]) * (d[3] - d[1]) / max(1e-6, aire) <= 3]
        if len(memes) == 1: return memes[0][:4], sorte               # un seul candidat : c'est lui ; plusieurs : on ne devine pas
    return None


SOMBRE_ANALYSE = 55           # luminance médiane (0-255) de la zone du sujet sous laquelle on éclaircit la copie d'analyse


def pour_analyse(image, boite):
    """11/12 (créateur : « quand le sujet passe dans une zone sombre, le bot va le perdre ») : mesuré, dans une ombre dense le
    détecteur perd le sujet 18 images sur 45 ; avec une copie ÉCLAIRCIE (gain + égalisation locale, comme « niveaux » puis
    « tons foncés » en photo) il n'en perd plus que 3. On ne le fait que si la zone du sujet est sombre : sur une image
    normale ou très claire, ça dégrade au contraire. L'image montrée, elle, n'est jamais touchée."""
    import numpy as np, cv2
    h, l = image.shape[:2]
    x1, y1, x2, y2 = (int(max(0, min(1, v)) * n) for v, n in zip(boite, (l, h, l, h)))
    zone = image[y1:max(y1 + 2, y2), x1:max(x1 + 2, x2)]
    med = float(np.median(cv2.cvtColor(np.ascontiguousarray(zone[::4, ::4]), cv2.COLOR_RGB2GRAY)))
    if med >= SOMBRE_ANALYSE: return image
    lab = cv2.cvtColor(image, cv2.COLOR_RGB2LAB)
    lum = lab[..., 0].astype(np.float32) * min(3.0, 115 / max(1.0, med))
    lab[..., 0] = cv2.createCLAHE(3.0, (8, 8)).apply(np.clip(lum, 0, 255).astype(np.uint8))
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


class Suiveur:
    """Suit UN sujet d'image en image à partir de sa boîte de départ (cx, cy, largeur, hauteur en fractions)."""
    def __init__(self, depart):
        cx, cy, l, h = depart
        self.boite = (cx - l * .6, cy - h * .6, cx + l * .6, cy + h * .6); self.m = None; self.n = 0; self.perdu = 0; self.det = None; self.vu_det = False; self.sans_det = 0
        self.sorte = None; self.vitesse = (0.0,) * 4; self.dernier = None

    def suivant(self, image):
        """Masque du sujet sur cette image (le dernier bon si le sujet échappe un instant), ou None."""
        if self.n % PAS == 0 and self.perdu < 6:
            vue = image; image = pour_analyse(image, self.boite)      # copie éclaircie si le sujet est dans l'ombre
            attendu = tuple(v + dv for v, dv in zip(self.boite, self.vitesse))          # où il devrait être : place + vitesse
            r = _detection(image, attendu, self.sorte, self.sans_det)     # QUI on suit : le détecteur, image par image
            self.det = r[0] if r else None
            if r:
                if self.vu_det and self.sans_det == 0:
                    self.vitesse = tuple(0.5 * dv + 0.5 * (n - o) for dv, n, o in zip(self.vitesse, r[0], self.dernier))
                else: self.vitesse = (0.0,) * 4
                self.dernier, self.sorte = r[0], r[1]
                self.boite = _gonfle(r[0], 0.04); self.vu_det, self.sans_det = True, 0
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


def lisser(m, rayon=3):
    """Contour propre : les dents de scie et les petits creux (entre deux pattes, sous un museau) sont comblés, la forme reste."""
    import numpy as np, cv2
    m8 = m.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rayon + 1, 2 * rayon + 1))
    m8 = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, k)
    return cv2.GaussianBlur(m8, (0, 0), rayon * 0.7) > 127


def eclairer(image, m, couleur=(255, 255, 255), force=1.0):
    """Le sujet s'illumine : le reste de l'image baisse, un trait net suit sa forme avec une petite marge, une lueur colorée
    s'en échappe. 11/12 (créateur, ratons : « déchets à la tête, contours en conflit, détourage peu visible ») : la lueur se
    calcule sur la DISTANCE au contour (régulière partout, jamais de paquet clair dans un creux) et le trait est POSÉ sur
    l'image, pas ajouté : il se voit aussi sur un fond clair. Calcul limité à la zone du sujet."""
    import numpy as np, cv2
    f = float(max(0.0, min(1.0, force)))
    if m is None or f <= 0: return image
    m8 = m.astype(np.uint8) * 255
    x0, y0, lw, lh = cv2.boundingRect(m8)
    if lw == 0 or lh == 0: return image
    h, l = m8.shape; pad = MARGE + 60
    a, b, c_, d = max(0, x0 - pad), max(0, y0 - pad), min(l, x0 + lw + pad), min(h, y0 + lh + pad)
    out = cv2.convertScaleAbs(image, alpha=1 - BAISSE * f)
    m8 = m8[b:d, a:c_]
    large = cv2.dilate(m8, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * MARGE + 1, 2 * MARGE + 1)))
    dehors = cv2.distanceTransform(255 - large, cv2.DIST_L2, 5)[..., None]          # pixels jusqu'au bord de la forme élargie
    dedans_d = cv2.distanceTransform(large, cv2.DIST_L2, 5)[..., None]
    dedans = cv2.GaussianBlur(m8, (0, 0), 2.5).astype(np.float32)[..., None] / 255    # le VRAI sujet seul reste clair : la marge baisse comme le fond
    lueur = np.where(dehors > 0, np.exp(-dehors / 12.0), 0).astype(np.float32)       # s'éteint en ~35 px, pareil partout
    trait = np.clip(1 - np.abs(dehors - dedans_d + TRAIT / 2) / (TRAIT / 2 + 1), 0, 1).astype(np.float32)     # ligne de TRAIT px
    x = image[b:d, a:c_].astype(np.float32)
    x = x * (1 - BAISSE * f * (1 - dedans)) * (1 + 0.06 * f * dedans)
    c = np.array(couleur, np.float32)
    x = x + f * lueur * 0.85 * c
    ligne = 0.45 * c + 0.55 * 255
    x = x * (1 - f * trait) + ligne * (f * trait)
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
