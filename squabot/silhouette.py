"""Silhouette du sujet (11/12, créateur : « pas d'ellipse : le contour lumineux, c'est la FORME du raton, et il le suit »).

EdgeTAM (Meta, licence Apache 2.0, ONNX public, 40 Mo) détoure ce qu'on lui montre par une boîte : 0,31 s par image sans carte
graphique, 4,4 fois plus vite que SAM 2.1 « tiny » (Apache aussi, gardé en secours) pour le même contour à 95 %. On détoure
CHAQUE image (créateur, 11/12 : « c'est une vidéo, pas des images » ; mesuré : un masque glissé entre deux détourages perd le
sujet). Le suivi est le nôtre : un JURY (12/12) note les propositions du détoureur — recouvrement avec le masque précédent
déplacé du mouvement mesuré, taille, boîte du détecteur, couleurs du sujet — et chaque juge a un droit de veto.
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
_S = [None]              # [détoureur, flot optique]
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


def _propositions(image, boite):
    """Les formes que le détoureur propose pour cette boîte : [(masque, note du modèle)], nettoyées, ou []."""
    import numpy as np, cv2
    s = _sessions()
    if s is None: return []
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
    out = []
    for k in np.argsort(-r[0][0, 0]):
        m = cv2.resize(r[1][0, 0, int(k)], (l, h)) > 0
        n, etiq, stats, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))        # le plus gros morceau : pas de miettes
        if n > 2: m = etiq == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        if m.any(): m = lisser(m)
        if PART_MIN <= float(m.mean()) <= PART_MAX: out.append((m, float(r[0][0, 0, int(k)])))
    return out


def masque(image, boite):
    """Image (h, l, 3) RVB + boîte (x1, y1, x2, y2) en fractions → masque booléen du sujet (la proposition préférée du
    détoureur), ou None."""
    import numpy as np
    s = _sessions()
    if s is None: return None
    r = _propositions(image, boite)
    return r[0][0] if r else None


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


def _detection(image, boite, sorte=None, perdu=0, dets=None, place=None):
    """Variante maison du suivi du foot (créateur, 11/12) : la détection qui est NOTRE sujet. D'abord celle qui recouvre
    l'endroit attendu (`boite`, déjà avancée de sa vitesse) ; si le sujet a été perdu (mouvement de caméra), celle de la même
    sorte et de taille proche, où qu'elle soit. → (boîte, sorte) ou None."""
    dets = _detections(image) if dets is None else dets
    if not dets: return None
    r, d = max(((_iou(d[:4], boite), d) for d in dets), key=lambda z: z[0])
    if r >= 0.25: return d[:4], d[5]
    if perdu >= 1 and sorte is not None:
        aire = (boite[2] - boite[0]) * (boite[3] - boite[1])
        memes = [d for d in dets if d[5] == sorte and 0.33 <= (d[2] - d[0]) * (d[3] - d[1]) / max(1e-6, aire) <= 3]
        # `place` : où était notre sujet il y a un instant. Un candidat qui n'y touche pas est un AUTRE (banc : la lueur sautait
        # du gros éléphant sorti du champ à l'éléphanteau). Mieux vaut une lueur éteinte qu'une lueur sur le mauvais sujet.
        if place is not None: memes = [d for d in memes if _iou(d[:4], place) >= 0.2]
        if len(memes) == 1: return memes[0][:4], sorte               # un seul candidat : c'est lui ; plusieurs : on ne devine pas
    return None


VOISIN_MIN = 0.25             # un voisin plus petit que le quart du sujet (ballon, sac) n'est pas un autre sujet
VOISIN_TOUCHE = 0.15          # part de la boîte du voisin recouverte par notre forme à partir de laquelle on vérifie
TENUE_EXCLUSION = 0.85        # à chaque image sans le voisin, son retrait garde 85 % de sa force (il tient ~4 images)
MEMOIRE = 12                  # images pendant lesquelles la dernière forme acceptée dit encore ce qui est à nous (après une extinction)
DEJA_NOUS = 0.3               # un voisin dont plus de 30 % était déjà dans notre forme n'est pas retiré
RESTE_MIN = 0.5               # après retrait du voisin, il doit rester au moins la moitié de la forme : sinon on ne retire rien


def _dans(a, b):
    """Part de la boîte a qui est dans la boîte b."""
    i = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return i / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))


def exclure(image, m, nous, dets, acquis=None):
    """Masque d'exclusion (11/12, banc : la forme de l'éléphant avalait l'éléphanteau, celle d'un joueur avalait son voisin).
    Chaque AUTRE sujet vu par le détecteur, assez gros et touché par notre forme, est détouré à son tour (l'analyse de l'image
    est déjà faite, il ne reste que le contour : 0,04 s) et retiré de notre forme. Garde-fous : un voisin presque entièrement
    dans notre boîte et de même sorte est un morceau de nous (double détection) ; on ne retire jamais plus de la moitié.
    Et surtout : l'exclusion empêche d'ANNEXER un voisin, elle ne retire jamais ce qui était déjà dans la forme à l'image
    précédente (`acquis`) — vu sur le banc : sans cette règle, la tête du sujet était retirée au profit d'un passant.
    → (masque, nombre de voisins retirés)."""
    import numpy as np
    if m is None or nous is None or not dets or acquis is None: return m, 0
    h, l = m.shape; aire = (nous[0][2] - nous[0][0]) * (nous[0][3] - nous[0][1]); total = float(m.sum()); voisins = []
    avant = boite_de(acquis, 0.0) if acquis.any() else nous[0]      # NOTRE place d'avant (la boîte du jour peut déjà englober le voisin)
    for d in dets:
        b = d[:4]
        if _iou(b, nous[0]) >= 0.5: continue                                        # c'est nous
        if (b[2] - b[0]) * (b[3] - b[1]) < VOISIN_MIN * aire: continue
        if d[5] == nous[1] and _dans(b, avant) >= 0.7: continue                      # un morceau de nous vu deux fois
        x1, y1, x2, y2 = int(b[0] * l), int(b[1] * h), max(int(b[0] * l) + 1, int(b[2] * l)), max(int(b[1] * h) + 1, int(b[3] * h))
        if float(m[y1:y2, x1:x2].sum()) < VOISIN_TOUCHE * (y2 - y1) * (x2 - x1): continue
        voisins.append(b)
    if len(voisins) != 1: return m, 0            # mêlée (plusieurs voisins qui se chevauchent) : leurs formes ne sont pas fiables,
    retires = 0                                  # mesuré sur le banc (foot, groupe) — on ne retire que le voisin unique
    for b in voisins:
        props = _propositions(image, _gonfle(b, 0.04))
        if not props: continue
        v = props[0][0]; reste = m & ~v
        if float((v & acquis).sum()) > DEJA_NOUS * float(v.sum()): continue          # ce terrain était déjà à nous : on n'y touche pas
        if float(reste.sum()) < RESTE_MIN * total: continue
        n, etiq, stats, _ = __import__("cv2").connectedComponentsWithStats(reste.astype(np.uint8))
        if n > 2: reste = etiq == 1 + int(np.argmax(stats[1:, 4]))                  # le retrait ne laisse pas de miettes
        m = reste; retires += 1
    return m, retires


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


# --- Le jury (12/12, créateur : « la forme change alors que rien ne bouge ; il faut PLUSIEURS règles qui décident ensemble,
# pas une seule prioritaire ») : chaque proposition du détoureur est notée par des juges indépendants, et CHACUN a un droit
# de veto. Le masque de l'image précédente, déplacé du mouvement mesuré entre les deux images, sert de prévision.
CALME = 0.5            # pixels (image d'analyse de 270 de large) : en dessous, le sujet n'a pas bougé entre deux images
COUPE = 6.0            # au-dessus, sur toute l'image : changement de plan ou coup de caméra, la prévision ne vaut plus rien
VETO = {"temps": (0.80, 0.62), "taille": (0.85, 0.7), "cadre": (0.8, 0.8), "aspect": (0.8, 0.8)}    # seuils (calme, en mouvement)
POIDS = {"temps": 3.0, "taille": 1.0, "cadre": 1.5, "aspect": 2.0, "modele": 1.0}
TENUE = 8              # images pendant lesquelles la prévision remplace un détourage refusé, avant d'éteindre
CONFIRME = 2           # la lueur ne s'allume qu'après ce nombre d'images d'accord entre elles


def _gris(image):
    import cv2
    return cv2.cvtColor(cv2.resize(image, (270, 480)), cv2.COLOR_RGB2GRAY)


def _recul(g_prec, g):
    """Pour chaque point de l'image actuelle, d'où il vient dans la précédente (flot optique DIS d'OpenCV, 5 ms)."""
    import cv2
    if not _S or len(_S) < 2: _S.append(cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST))
    return _S[1].calc(g, g_prec, None)


def _deplace(m, recul):
    """Le masque précédent amené sur l'image actuelle : la prévision."""
    import numpy as np, cv2
    h, l = m.shape; hf, lf = recul.shape[:2]
    f = cv2.resize(recul, (l, h))
    gx, gy = np.meshgrid(np.arange(l, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(m.astype(np.float32), gx + f[..., 0] * (l / lf), gy + f[..., 1] * (h / hf), cv2.INTER_LINEAR)


def _accord(a, b):
    return float((a & b).sum()) / max(1.0, float((a | b).sum()))


class Aspect:
    """Les couleurs du sujet et celles de son entourage, apprises au fil des images : un buisson vert avalé par le masque
    d'un raton gris fait chuter la note."""
    def __init__(self): self.s = None; self.f = None; self.ref = None        # ref : note habituelle du sujet lui-même

    @staticmethod
    def _cases(image):
        import cv2
        p = cv2.cvtColor(cv2.resize(image, (270, 480), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2LAB)
        return (p[..., 0] >> 5).astype("int32") * 256 + (p[..., 1] >> 4).astype("int32") * 16 + (p[..., 2] >> 4)

    @staticmethod
    def _petit(m):
        import cv2
        return cv2.resize(m.astype("uint8"), (270, 480), interpolation=cv2.INTER_NEAREST) > 0

    def apprend(self, image, m):
        import numpy as np, cv2
        c, pm = self._cases(image), self._petit(m)
        tour = cv2.dilate(pm.astype(np.uint8), np.ones((41, 41), np.uint8)) > 0
        hs = np.bincount(c[pm], minlength=2048).astype(np.float32); hf = np.bincount(c[tour & ~pm], minlength=2048).astype(np.float32)
        hs /= max(1.0, hs.sum()); hf /= max(1.0, hf.sum())
        self.s = hs if self.s is None else 0.9 * self.s + 0.1 * hs
        self.f = hf if self.f is None else 0.7 * self.f + 0.3 * hf           # l'entourage change vite (le sujet avance)

    def carte(self, image):
        """Par point de l'image d'analyse : 1 = couleur du sujet, 0 = couleur de l'entourage. None tant qu'on n'a rien appris."""
        if self.s is None: return None
        c = self._cases(image)
        return (self.s / (self.s + self.f + 1e-6))[c]

    def note(self, carte, m):
        """1 = aussi « couleur du sujet » que d'habitude ; plus bas = le masque a avalé autre chose. La note est RELATIVE à
        celle du sujet lui-même : un chat gris sur du béton gris ne se fait pas refuser pour autant."""
        pm = self._petit(m)
        if carte is None or not pm.any() or not self.ref: return None
        return min(1.0, float(carte[pm].mean()) / self.ref)

    def retient(self, carte, m):
        pm = self._petit(m)
        if carte is None or not pm.any(): return
        v = float(carte[pm].mean()); self.ref = v if not self.ref else 0.8 * self.ref + 0.2 * v


def juger(m, modele, prevision=None, cadre=None, aspect=None, calme=False):
    """Les notes d'une proposition (0 à 1 chacune) et le nom du premier juge qui la refuse (None si tous l'acceptent).
    temps : recouvre la prévision ; taille : même surface que la prévision ; cadre : reste dans la boîte du détecteur ;
    aspect : a les couleurs du sujet ; modele : confiance du détoureur (jamais de veto : il se trompe en étant sûr de lui)."""
    notes = {"modele": max(0.0, min(1.0, modele))}
    if prevision is not None and prevision.any():
        notes["temps"] = _accord(m, prevision)
        r = float(m.sum()) / max(1.0, float(prevision.sum())); notes["taille"] = min(r, 1 / r) if r > 0 else 0.0
    if cadre is not None:
        h, l = m.shape; x1, y1, x2, y2 = _gonfle(cadre, 0.08)
        notes["cadre"] = float(m[int(y1 * h):int(y2 * h) + 1, int(x1 * l):int(x2 * l) + 1].sum()) / max(1.0, float(m.sum()))
    if aspect is not None: notes["aspect"] = aspect
    veto = next((k for k in ("cadre", "temps", "taille", "aspect") if k in notes and notes[k] < VETO[k][0 if calme else 1]), None)
    return notes, veto


def note_globale(notes):
    return sum(POIDS[k] * v for k, v in notes.items()) / sum(POIDS[k] for k in notes)


class Suiveur:
    """Suit UN sujet d'image en image à partir de sa boîte de départ (cx, cy, largeur, hauteur en fractions)."""
    def __init__(self, depart):
        cx, cy, l, h = depart
        self.boite = (cx - l * .6, cy - h * .6, cx + l * .6, cy + h * .6); self.m = None; self.n = 0; self.perdu = 0; self.det = None; self.vu_det = False; self.sans_det = 0
        self.sorte = None; self.vitesse = (0.0,) * 4; self.dernier = None
        self.gris = None; self.aspect = Aspect(); self.suite = 0; self.tenu = 0; self.doux = None; self.journal = []; self.exclus = 0; self.excl = None; self.gris_ok = False; self.memoire = None

    def suivant(self, image):
        """Masque du sujet sur cette image, ou None (pas encore sûr, sujet sorti, détourage refusé trop longtemps)."""
        import numpy as np
        vue = image; image = pour_analyse(image, self.boite)          # copie éclaircie si le sujet est dans l'ombre
        g = _gris(vue); prevision, calme, coupe = None, False, False
        if self.gris is not None:
            recul = _recul(self.gris, g); pas = np.hypot(recul[..., 0], recul[..., 1])
            coupe = float(np.median(pas)) > COUPE
            if self.m is not None and not coupe:
                zone = Aspect._petit(self.m)
                calme = float(np.median(pas[zone])) < CALME if zone.any() else False
                prevision = _deplace(self.m, recul) > 0.5
                if not prevision.any(): prevision = None
        self.gris_ok = self.gris is not None and not coupe
        self.gris = g
        if coupe: self.excl = None
        if coupe: self.m, self.doux, self.suite, self.tenu = None, None, 0, 0          # nouveau plan : on repart de zéro
        attendu = boite_de(prevision, 0.0) if prevision is not None else tuple(v + dv for v, dv in zip(self.boite, self.vitesse))
        dets = _detections(image)
        place = boite_de(self.memoire[0], 0.0) if self.memoire and not coupe and self.n - self.memoire[1] <= MEMOIRE else None
        r = _detection(image, attendu, self.sorte, self.sans_det, dets, place)     # QUI on suit : le détecteur, image par image
        self.det = r[0] if r else None
        if r:
            if self.vu_det and self.sans_det == 0:
                self.vitesse = tuple(0.5 * dv + 0.5 * (n - o) for dv, n, o in zip(self.vitesse, r[0], self.dernier))
            else: self.vitesse = (0.0,) * 4
            self.dernier, self.sorte = r[0], r[1]; self.vu_det, self.sans_det = True, 0
        else: self.sans_det += 1
        boites = []
        if self.det: boites.append(_gonfle(self.det, 0.04))
        if prevision is not None: boites.append(boite_de(prevision, 0.04))
        if not boites and not self.vu_det: boites.append(self.boite)        # tout premier essai : la boîte de départ
        carte = self.aspect.carte(image); choix = None; refus = []
        for b in boites:
            for m, modele in _propositions(image, b):
                notes, veto = juger(m, modele, prevision, self.det, self.aspect.note(carte, m), calme)
                if veto: refus.append(veto); continue
                n = note_globale(notes)
                if choix is None or n > choix[0]: choix = (n, m, notes)
        self.n += 1
        if choix is not None:
            m = choix[1]; self.tenu = 0; self.suite += 1
            if r:
                acquis = prevision if prevision is not None else (self.memoire[0] if self.memoire and self.n - self.memoire[1] <= MEMOIRE else None)
                brut = m; m, k = exclure(image, m, r, dets, acquis); self.exclus += k        # les voisins ne font pas partie du sujet
                # le retrait TIENT quelques images (transporté par le mouvement) : un voisin que le détecteur rate une image
                # sur deux ne fait pas clignoter la forme (vu sur le banc, groupe de personnes sous la neige)
                vieux = _deplace(self.excl, recul) * TENUE_EXCLUSION if self.excl is not None and self.gris_ok else None
                neuf = (brut & ~m).astype(np.float32)
                self.excl = neuf if vieux is None else np.maximum(neuf, vieux)
                garde = m & ~(self.excl > 0.5)
                if float(garde.sum()) >= RESTE_MIN * float(brut.sum()): m = garde
        elif prevision is not None and self.tenu < TENUE and (self.det or not self.vu_det or self.sans_det < 2):
            m = prevision; self.tenu += 1                              # détourage refusé : la prévision tient la forme un instant
        else:
            self.m, self.doux, self.suite = None, None, 0; self.perdu += 1
            self.journal.append((self.n, "éteint", calme, coupe, sorted(set(refus)))); return None
        if self.doux is not None and prevision is not None:            # la forme ne tremble pas : moyenne avec la prévision
            k = 0.5 if calme else 0.25
            self.doux = k * _deplace(self.doux, recul) + (1 - k) * m.astype(np.float32)
        else: self.doux = m.astype(np.float32)
        sortie = lisser(self.doux > 0.5)
        if not sortie.any():
            self.m, self.doux, self.suite = None, None, 0; return None
        self.m, self.boite, self.perdu = sortie, boite_de(sortie), 0
        self.memoire = (sortie, self.n)              # la dernière forme acceptée : ce qui est « déjà à nous », même après une extinction
        if choix is not None:
            self.aspect.apprend(image, sortie); self.aspect.retient(self.aspect.carte(image), sortie)
        self.journal.append((self.n, "jury" if choix else "prévision", calme, coupe, choix and {k: round(v, 2) for k, v in choix[2].items()}, sorted(set(refus))))
        if self.vu_det and self.sans_det >= 2: return None             # sujet hors de vue du détecteur : la lueur s'éteint
        return sortie if self.suite >= CONFIRME else None


def lisser(m, rayon=3):
    """Contour propre : les dents de scie et les petits creux (entre deux pattes, sous un museau) sont comblés, la forme reste."""
    import numpy as np, cv2
    m8 = m.astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rayon + 1, 2 * rayon + 1))
    m8 = cv2.morphologyEx(m8, cv2.MORPH_CLOSE, k)
    return cv2.GaussianBlur(m8, (0, 0), rayon * 0.7) > 127


def affiner(rgb, m, eps=2e-3):
    """Bords fins (11/12, banc : le contour colle 5 à 10 % mieux aux vrais bords, ~40 ms par image). Filtre guidé écrit
    par nous d'après la méthode publiée (He, Sun, Tang) : le masque se recale sur les bords de l'image elle-même.
    `rgb` uint8, `m` booléen → masque booléen de la même taille. En cas de doute (forme qui fond ou gonfle), on rend `m`."""
    import numpy as np, cv2
    if m is None or not m.any(): return m
    h, l = m.shape; k = 480 / max(h, l)
    g = cv2.resize(rgb, (max(2, int(l * k)), max(2, int(h * k))), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    p = cv2.resize(m.astype(np.float32), (g.shape[1], g.shape[0]), interpolation=cv2.INTER_AREA)
    r = max(3, int(0.012 * max(g.shape[:2]))); b = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mi = b(g); mp = b(p); cov = b(g * p[..., None]) - mi * mp[..., None]
    var = np.empty(g.shape[:2] + (3, 3), np.float32)
    for i in range(3):
        for j in range(i, 3):
            v = b(g[..., i] * g[..., j]) - mi[..., i] * mi[..., j]; var[..., i, j] = v; var[..., j, i] = v
    var += eps * np.eye(3, dtype=np.float32)
    a = np.linalg.solve(var, cov[..., None])[..., 0]
    q = (b(a) * g).sum(-1) + b(mp - (a * mi).sum(-1))
    fin = cv2.resize(np.clip(q, 0, 1), (l, h), interpolation=cv2.INTER_LINEAR) > 0.5
    avant, apres = int(m.sum()), int(fin.sum())
    return boucher(fin if avant and 0.8 <= apres / avant <= 1.2 else m)


TROU_MAX = 0.08     # un vide intérieur plus petit que cette part de la forme est rebouché


def boucher(m):
    """11/12 (banc, combat : la main de l'adversaire posée sur le dos faisait un trou, et ce trou s'allumait au milieu
    du corps) : un petit vide À L'INTÉRIEUR de la forme est rebouché ; un grand vide (anse, espace sous une trompe)
    reste une vraie ouverture."""
    import numpy as np, cv2
    if m is None or not m.any(): return m
    m8 = m.astype(np.uint8); total = int(m8.sum())
    cs, hi = cv2.findContours(m8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hi is None: return m
    for c, h in zip(cs, hi[0]):
        if h[3] >= 0 and cv2.contourArea(c) < TROU_MAX * total: cv2.drawContours(m8, [c], -1, 1, -1)
    return m8.astype(bool)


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
