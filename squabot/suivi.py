"""10/12 (créateur : « attaque le suivi » ; liste de pistes : suivi du sujet, mouvement vu sans IA).
Le bot SUIT ce qui bouge à l'image, d'image en image, sans IA payante ni carte graphique :
  - détecteur YOLOX (licence Apache 2.0, modèle ONNX, tourne avec onnxruntime sur processeur) : personnes, ballons, voitures, animaux… ;
  - suivi par recouvrement des boîtes d'une image à l'autre (principe de ByteTrack : on garde aussi les détections faibles
    pour ne pas perdre un sujet flou ou à moitié caché) ;
  - choix du SUJET (grand, présent longtemps, au centre, qui bouge) ;
  - trajectoire lissée du cadre vertical : la caméra suit le sujet sans trembler ni courir derrière lui ;
  - mesures du mouvement sans IA : saccades (images répétées), énergie, part de l'écran occupée.
Trois usages : recadrage 9:16 qui suit l'action (fabrique), yeux du bot sur le mouvement (contrôle), étiquettes et repères
qui suivent un objet sur le vrai clip (incrustations)."""
import os, subprocess
from pathlib import Path

MODELE_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_tiny.onnx"
TAILLE = 416
CLASSES = {0: "personne", 1: "vélo", 2: "voiture", 3: "moto", 5: "bus", 7: "camion", 14: "oiseau", 15: "chat", 16: "chien", 17: "cheval",
           18: "mouton", 19: "vache", 20: "éléphant", 21: "ours", 22: "zèbre", 23: "girafe", 32: "ballon", 36: "skate", 37: "surf", 38: "raquette",
           62: "écran", 63: "ordinateur", 67: "téléphone"}
POIDS = {"personne": 1.0, "ballon": 1.6, "chien": 1.2, "chat": 1.2, "voiture": 0.9, "moto": 1.0}        # ce que l'œil suit d'abord
_SESSION = [None]


def _modele():
    """Le fichier du détecteur, téléchargé une fois (20 Mo). → chemin, ou None si absent et sans réseau."""
    f = Path(os.environ.get("SQUABOT_MODELES") or Path.home() / ".cache" / "squabot-modeles") / "yolox_tiny.onnx"
    if not f.exists() or f.stat().st_size < 5_000_000:
        f.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "-s", "-L", "--max-time", "180", "-o", str(f), MODELE_URL], capture_output=True)
    return f if f.exists() and f.stat().st_size >= 5_000_000 else None


def _session():
    if _SESSION[0] is None:
        try:
            import onnxruntime as ort
            f = _modele()
            if f is None: _SESSION[0] = False
            else:
                o = ort.SessionOptions(); o.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
                _SESSION[0] = ort.InferenceSession(str(f), o, providers=["CPUExecutionProvider"])
        except Exception as e:
            print(f"  suivi : détecteur indisponible ({str(e)[:80]})", flush=True); _SESSION[0] = False
    return _SESSION[0] or None


VISAGE_URL = "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx"      # YuNet, licence MIT, 230 Ko
GROS_PLAN = 0.45                         # une personne plus haute que 45 % de l'image : on est en gros plan, c'est la TÊTE qu'on cadre
_VISAGES = [None]


def visages(image, seuil=0.6):
    """Les visages d'une image BGR → [(cx, cy, largeur, hauteur, score)] en fractions de l'image, du plus grand au plus petit.
    10/12 (vidéo de Mbappé : l'interview de Mourinho cadrée sur le buste, le visage coupé en deux par le bord) : le détecteur
    d'objets donne la boîte de la PERSONNE (tête, épaules, buste), dont le centre n'est pas le visage. YuNet (OpenCV, MIT) tourne
    sans carte graphique en quelques millisecondes."""
    import cv2
    if _VISAGES[0] is None:
        try:
            f = Path(os.environ.get("SQUABOT_MODELES") or Path.home() / ".cache" / "squabot-modeles") / "face_detection_yunet_2023mar.onnx"
            if not f.exists() or f.stat().st_size < 200_000:
                f.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["curl", "-s", "-L", "--max-time", "60", "-o", str(f), VISAGE_URL], capture_output=True)
            _VISAGES[0] = cv2.FaceDetectorYN.create(str(f), "", (320, 320), seuil, 0.3, 50) if f.exists() and f.stat().st_size >= 200_000 else False
        except Exception as e:
            print(f"  suivi : détecteur de visages indisponible ({str(e)[:80]})", flush=True); _VISAGES[0] = False
    d = _VISAGES[0]
    if not d: return []
    h, l = image.shape[:2]; k = min(1.0, 640 / max(h, l))
    r = cv2.resize(image, (int(l * k), int(h * k))) if k < 1 else image
    d.setInputSize((r.shape[1], r.shape[0]))
    _, f = d.detect(r)
    if f is None: return []
    H, L = r.shape[:2]
    out = [(round(float(x + w / 2) / L, 4), round(float(y + hh / 2) / H, 4), round(float(w) / L, 4), round(float(hh) / H, 4), round(float(v[14]), 2))
           for v in f for x, y, w, hh in [v[:4]]]
    return sorted(out, key=lambda v: -v[2] * v[3])


def _iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def detecter(image, seuil=0.25):
    """Une image BGR → [(x1, y1, x2, y2, score, classe)] en fractions de l'image (0 à 1)."""
    import numpy as np, cv2
    s = _session()
    if s is None: return []
    h, l = image.shape[:2]; k = min(TAILLE / h, TAILLE / l)
    toile = np.full((TAILLE, TAILLE, 3), 114, np.uint8)
    r = cv2.resize(image, (int(l * k), int(h * k))); toile[:r.shape[0], :r.shape[1]] = r
    out = s.run(None, {s.get_inputs()[0].name: toile.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
    grilles, pas = [], []
    for p in (8, 16, 32):
        n = TAILLE // p; gx, gy = np.meshgrid(np.arange(n), np.arange(n))
        grilles.append(np.stack((gx, gy), 2).reshape(-1, 2)); pas.append(np.full((n * n, 1), p))
    g, p = np.concatenate(grilles), np.concatenate(pas)
    xy = (out[:, :2] + g) * p; wh = np.exp(out[:, 2:4]) * p
    scores = out[:, 4:5] * out[:, 5:]; cl = scores.argmax(1); sc = scores.max(1)
    garde = [i for i in np.where(sc >= seuil)[0] if int(cl[i]) in CLASSES]
    boites = sorted(((float(xy[i, 0] - wh[i, 0] / 2) / k / l, float(xy[i, 1] - wh[i, 1] / 2) / k / h, float(xy[i, 0] + wh[i, 0] / 2) / k / l,
                      float(xy[i, 1] + wh[i, 1] / 2) / k / h, float(sc[i]), int(cl[i])) for i in garde), key=lambda b: -b[4])
    out2 = []
    for b in boites:                                                   # on retire les doublons d'un même objet
        if all(_iou(b, c) < 0.5 or b[5] != c[5] for c in out2): out2.append(tuple(min(1.0, max(0.0, v)) for v in b[:4]) + b[4:])
    return out2[:40]


def terrain(im):
    """Masque de la pelouse (vert dominant) si elle couvre au moins 30 % de l'image, sinon None. Sur un terrain, un sujet a les
    pieds sur l'herbe : ça écarte les spectateurs des tribunes, que le détecteur prend pour des joueurs (but de Mbappé)."""
    import cv2, numpy as np
    p = cv2.resize(im, (160, int(160 * im.shape[0] / im.shape[1])))
    hsv = cv2.cvtColor(p, cv2.COLOR_BGR2HSV)
    m = ((hsv[..., 0] >= 30) & (hsv[..., 0] <= 90) & (hsv[..., 1] >= 60) & (hsv[..., 2] >= 40)).astype(np.uint8)
    return m if m.mean() >= 0.30 else None


def sur_terrain(m, d):
    """Les pieds du sujet (bas de sa boîte) sont-ils sur la pelouse ? d = (classe, cx, cy, l, h, score)."""
    if m is None: return True
    H, L = m.shape; cx, bas, l = d[1], d[2] + d[4] / 2, d[3]
    y1, y2 = int(max(0, bas - 0.01) * H), int(min(1, bas + 0.035) * H) + 1
    x1, x2 = int(max(0, cx - l / 2) * L), int(min(1, cx + l / 2) * L) + 1
    z = m[y1:y2, x1:x2]
    return bool(z.size) and float(z.mean()) >= 0.45


def sans_tribunes(im, det):
    """Détections (x1, y1, x2, y2, score, classe) sans les spectateurs : sur un terrain où au moins 3 personnes ont les pieds
    sur l'herbe (un match), une « personne » dont les pieds ne touchent pas la pelouse est dans les tribunes. Ailleurs
    (jardin, studio à fond vert, une seule personne), on ne retire rien."""
    herbe = terrain(im)
    if herbe is None: return det
    k = next((c for c, n in CLASSES.items() if n == "personne"), None)
    def pieds(d): return sur_terrain(herbe, (None, (d[0] + d[2]) / 2, (d[1] + d[3]) / 2, d[2] - d[0], d[3] - d[1], d[4]))
    dessus = [d for d in det if d[5] == k and pieds(d)]
    if len(dessus) < 3: return det
    return [d for d in det if d[5] != k or pieds(d)]


TUILE = 480            # côté d'une tuile dans une image de 720 px de haut : le ballon y garde presque sa taille réelle


def plan_large(det):
    """Au moins 4 personnes petites à l'image : un sport d'équipe filmé de loin (même règle que foyer)."""
    k = next((c for c, n in CLASSES.items() if n == "personne"), None)
    pers = [d for d in det if d[5] == k and d[4] >= 0.3]
    return len(pers) >= 4 and sorted(d[3] - d[1] for d in pers)[len(pers) // 2] < 0.45


def ballon_fin(im, det, seuil=0.3):
    """10/12 (leçon ballon-vu-de-loin) : le détecteur regarde l'image réduite à 416 px ; sur un plan large de match (1280 px),
    un ballon de 12 px n'en fait plus que 4 et disparaît, le cadre suit alors le groupe et rate la passe. Ici on relit la
    zone de jeu par tuiles à la taille réelle (chevauchement d'un quart), et on ne garde que ce qui a la forme d'un ballon :
    petit (0,4 à 4 % de la largeur), à peu près carré, près d'un joueur. → détections (x1, y1, x2, y2, score, classe)."""
    kp = next((c for c, n in CLASSES.items() if n == "personne"), None); kb = next((c for c, n in CLASSES.items() if n == "ballon"), None)
    pers = [d for d in det if d[5] == kp and d[4] >= 0.25]
    if not pers or kb is None: return []
    H, L = im.shape[:2]; cote = int(TUILE * H / 720) if H >= 600 else min(H, L)
    haut = max(0.0, min(d[1] for d in pers) - 0.12); bas = min(1.0, max(d[3] for d in pers) + 0.06)      # la bande où l'on joue (ballon en l'air compris)
    y1, y2 = int(haut * H), int(bas * H)
    pas = max(1, int(cote * 0.75))
    ys = list(range(y1, max(y1 + 1, y2 - cote + 1), pas)) or [max(0, min(y1, H - cote))]
    if ys[-1] + cote < y2: ys.append(max(0, y2 - cote))
    xs = list(range(0, max(1, L - cote + 1), pas))
    if xs[-1] + cote < L: xs.append(max(0, L - cote))
    out = []
    for y in ys:
        for x in xs:
            t = im[y:y + cote, x:x + cote]
            if t.shape[0] < 32 or t.shape[1] < 32: continue
            for d in detecter(t, seuil):
                if d[5] != kb: continue
                b = ((x + d[0] * t.shape[1]) / L, (y + d[1] * t.shape[0]) / H, (x + d[2] * t.shape[1]) / L, (y + d[3] * t.shape[0]) / H, d[4], kb)
                l, h = (b[2] - b[0]) * L, (b[3] - b[1]) * H
                if not (0.004 * L <= l <= 0.04 * L) or not (0.6 <= l / max(1.0, h) <= 1.6): continue
                cx = (b[0] + b[2]) / 2
                if not any(abs((q[0] + q[2]) / 2 - cx) < 0.22 for q in pers): continue
                if all(_iou(b, c) < 0.3 for c in out): out.append(b)
    return sorted(out, key=lambda b: -b[4])[:3]


def sur_pelouse(im, ballons, det):
    """Sur un terrain en herbe, un vrai ballon a de l'herbe juste dessous, et au-dessus de l'herbe ou un joueur. Vu sur les
    planches de l'essai du 10/12 : le casque jaune d'un stadier dans la tribune et un objet posé au bord de la touche,
    devant les panneaux, étaient pris pour le ballon. Sans pelouse (salle, parquet), on ne retire rien."""
    herbe = terrain(im)
    if herbe is None or not ballons: return list(ballons)
    H, L = herbe.shape
    kp = next((c for c, n in CLASSES.items() if n == "personne"), None)
    pers = [d for d in det if d[5] == kp]
    def vert(x1, x2, y1, y2):
        z = herbe[max(0, int(y1 * H)):min(H, int(y2 * H) + 1), max(0, int(x1 * L)):min(L, int(x2 * L) + 1)]
        return float(z.mean()) if z.size else 0.0
    out = []
    for b in ballons:
        cx, cy, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[3] - b[1]
        dessous = vert(cx - 0.015, cx + 0.015, cy + h / 2 + 0.004, cy + h / 2 + 0.035)
        dessus = vert(cx - 0.015, cx + 0.015, cy - h / 2 - 0.035, cy - h / 2 - 0.004)
        joueur = any(q[0] - 0.02 <= cx <= q[2] + 0.02 and q[1] - 0.02 <= cy <= q[3] + 0.02 for q in pers)
        if dessous >= 0.5 and (dessus >= 0.5 or joueur): out.append(b)
    return out


def ballons(im, det):
    """Détections d'une image où les ballons sont revus : sur un plan large, ceux de l'image entière, complétés par la
    relecture par tuiles quand aucun n'est sûr, puis filtrés par la pelouse. → (détections, nombre de ballons venus des tuiles)."""
    if not plan_large(det): return det, 0
    kb = next((c for c, n in CLASSES.items() if n == "ballon"), None)
    b = [d for d in det if d[5] == kb]; fins = []
    if not any(d[4] >= 0.3 for d in sur_pelouse(im, b, det)): fins = ballon_fin(im, det)
    gardes = sur_pelouse(im, b + fins, det)
    return [d for d in det if d[5] != kb] + gardes, sum(1 for d in gardes if d in fins)


DENSE, SURCOUT = 15, 1.6        # jusqu'à 15 images analysées par seconde là où ça bouge ; au plus 60 % d'images en plus


def survol(mp4, debut=0.0, duree=None):
    """Mouvement mesuré sur TOUTES les images du passage, sans IA : {"ips", "t": [instants], "d": [différence avec
    l'image d'avant, 0-1]}. Une image 96×54 en gris suffit ; 8 s de vidéo se survolent en moins d'une seconde."""
    import numpy as np
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{debut:g}"] + (["-t", f"{duree:g}"] if duree else []) + \
          ["-i", str(mp4), "-vf", "scale=96:54,format=gray", "-f", "rawvideo", "-"]
    try: r = subprocess.run(cmd, capture_output=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError): return {}
    n = len(r.stdout) // (96 * 54)
    if n < 4: return {}
    im = np.frombuffer(r.stdout[:n * 96 * 54], np.uint8).reshape(n, 54, 96).astype(np.int16)
    d = np.abs(im[1:] - im[:-1]).mean(axis=(1, 2)) / 255
    ips = _ips(mp4) or 30.0
    return {"ips": ips, "t": [round((i + 1) / ips, 4) for i in range(n - 1)], "d": [round(float(v), 5) for v in d]}


def _ips(mp4):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate",
                            "-of", "csv=p=0", str(mp4)], capture_output=True, text=True, timeout=30)
        a, _, b = r.stdout.strip().partition("/"); return float(a) / float(b or 1)
    except (ValueError, ZeroDivisionError, OSError, subprocess.TimeoutExpired): return None


SAUT = 0.06                     # le sujet a bougé de plus de 6 % de la largeur entre deux regards : on regarde entre les deux


def allure(im, d):
    """Signature de couleur d'un sujet (11 nombres, somme 1) : 8 teintes pour ses pixels colorés, 3 gris (sombre, moyen,
    clair) pour les autres, prises au cœur de sa boîte (le maillot, le pelage — pas le fond autour). C'est l'« apparence »
    des suiveurs BoT-SORT, refaite sans réseau : elle dit si la piste qui renaît est le même joueur ou son voisin."""
    import cv2, numpy as np
    h, l = im.shape[:2]; lx, ly = d[2] - d[0], d[3] - d[1]
    x1, x2 = int((d[0] + 0.2 * lx) * l), int((d[2] - 0.2 * lx) * l); y1, y2 = int((d[1] + 0.15 * ly) * h), int((d[1] + 0.7 * ly) * h)
    zone = im[max(0, y1):max(y1 + 1, y2), max(0, x1):max(x1 + 1, x2)]
    if zone.size == 0: return None
    hsv = cv2.cvtColor(cv2.resize(zone, (16, 24), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.int32)
    vif = (hsv[:, 1] > 70) & (hsv[:, 2] > 50); v = np.zeros(11, np.float32)
    np.add.at(v, (hsv[vif, 0] * 8 // 180).clip(0, 7), 1.0)
    np.add.at(v, 8 + (hsv[~vif, 2] > 85).astype(int) + (hsv[~vif, 2] > 170).astype(int), 1.0)
    return tuple(round(float(x), 3) for x in v / max(1.0, float(v.sum())))


def ressemble(a, b):
    """0-1 : part commune de deux signatures (1 = mêmes couleurs). None si l'une manque."""
    if not a or not b: return None
    return round(sum(min(x, y) for x, y in zip(a, b)), 3)


def _histogramme(im):
    import cv2
    mini = cv2.calcHist([cv2.resize(im, (64, 36))], [0, 1, 2], None, [4, 4, 4], [0, 256] * 3).flatten()
    return mini / max(1.0, float(mini.sum()))  # comparaison du plan entier


def _regarder(cap=None, debut=0., t=0., *, image=None, mini=None):
    """Analyse une image déjà décodée, ou cherche l'instant demandé dans le clip."""
    if image is None:
        import cv2
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + t) * 1000)
        ok, im = cap.read()
        if not ok: return None
    else:
        im = image
    det, k = ballons(im, sans_tribunes(im, detecter(im, 0.12)))
    vis = visages(im) if any(d[5] == 0 and d[3] - d[1] >= GROS_PLAN for d in det) else []
    return [tuple(d[:6]) + (allure(im, d),) for d in det], k, vis, _histogramme(im) if mini is None else mini


def _dedans(a, b):
    """Part de la boîte a qui se trouve à l'intérieur de la boîte b."""
    l = min(a[2], b[2]) - max(a[0], b[0]); h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, l) * max(0.0, h) / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))


def _prolonger(p, d, t):
    p["boite"] = d[:4]; p["vu"] = t
    if len(d) > 6 and d[6]: p.setdefault("allures", []).append(d[6])
    p["points"].append((round(t, 3), round((d[0] + d[2]) / 2, 4), round((d[1] + d[3]) / 2, 4), round(d[2] - d[0], 4), round(d[3] - d[1], 4), round(d[4], 2)))


def _moyenne(sigs):
    return tuple(round(sum(x) / len(sigs), 3) for x in zip(*sigs)) if sigs else None


def _allures(sigs):
    """(signature du début, signature de la fin) d'une piste : moyennes de ses 3 premières et 3 dernières observations."""
    return (_moyenne(sigs[:3]), _moyenne(sigs[-3:])) if sigs else (None, None)


def _associer(vus):
    """[(t, détections)] triés par t → pistes. Une piste survit à 0,6 s d'absence (sujet caché, flou de bougé)."""
    pistes, actives, suivant = [], [], 0
    for t, det in vus:
        fortes = [d for d in det if d[4] >= 0.35]; faibles = [d for d in det if d[4] < 0.35]
        libres = list(actives)
        prises = []                                                     # boîtes déjà données à une piste sur cette image
        for lot, mini in ((fortes, 0.25), (faibles, 0.4)):              # d'abord les détections sûres, puis les faibles pour les pistes restées seules
            # le meilleur recouvrement d'abord, toutes paires confondues : quand un sujet est vu deux fois sur la même image
            # (corps entier + moitié basse), c'est la boîte la plus fidèle qui garde la piste, pas la première de la liste
            paires = sorted(((_iou(p["boite"], d), k, n) for k, d in enumerate(lot) for n, p in enumerate(libres)
                             if p["classe"] == d[5]), reverse=True)
            fait_d, fait_p = set(), set()
            for v, k, n in paires:
                if v <= mini: break
                if k in fait_d or n in fait_p: continue
                fait_d.add(k); fait_p.add(n); _prolonger(libres[n], lot[k], t); prises.append(lot[k])
            libres = [p for n, p in enumerate(libres) if n not in fait_p]
            restes = [d for k, d in enumerate(lot) if k not in fait_d]
            for d in restes:
                # second critère : la boîte a changé de forme d'un coup (deux corps collés, flou) mais le centre est resté
                # tout près et la taille est voisine → même sujet. Sans lui, une piste jumelle naissait et s'entrelaçait.
                best, bd = None, 1.0
                for p in libres:
                    if p["classe"] != d[5] or t - p["vu"] > 0.35: continue
                    b = p["boite"]; l = min(b[2] - b[0], d[2] - d[0]); h = min(b[3] - b[1], d[3] - d[1])
                    r = ((d[2] - d[0]) * (d[3] - d[1])) / max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
                    dx = abs((b[0] + b[2]) - (d[0] + d[2])) / 2; dy = abs((b[1] + b[3]) - (d[1] + d[3])) / 2
                    if dx < 0.5 * l and dy < 0.5 * h and 0.5 <= r <= 2.0 and dx / max(1e-6, l) < bd: best, bd = p, dx / max(1e-6, l)
                if best is not None: libres.remove(best); _prolonger(best, d, t); prises.append(d)
                elif lot is fortes and not any(q[5] == d[5] and _dedans(d, q) > 0.6 for q in prises):
                    # une nouvelle piste ne naît que d'une détection sûre, et jamais d'un morceau d'un sujet déjà suivi
                    p = {"id": suivant, "classe": d[5], "boite": d[:4], "vu": t, "points": []}
                    _prolonger(p, d, t); suivant += 1; actives.append(p); pistes.append(p)
        actives = [p for p in actives if t - p["vu"] <= 0.6]
    return _recoller([{"id": p["id"], "classe": CLASSES[p["classe"]], "points": p["points"], "allure": _allures(p.get("allures"))}
                      for p in pistes if len(p["points"]) >= 2])


def _recoller(pistes, attente=0.8, loin=0.12, relais=0.15):
    """Une piste coupée (deux joueurs qui se croisent, flou) puis reprise par une piste NEUVE du même genre, tout près, de
    taille voisine : c'est le même sujet, on recolle (y compris quand la neuve naît 0,15 s avant la fin de l'ancienne : relais). La plus proche d'abord ; une piste
    ne sert qu'une fois. Sans cela, regarder plus souvent multipliait les morceaux (banc du 11/12, duel de foot)."""
    pistes = sorted(pistes, key=lambda p: p["points"][0][0]); pris = set()
    for a in pistes:
        while True:
            der = a["points"][-1]; best, bd = None, loin
            for b in pistes:
                if b is a or id(b) in pris or b["classe"] != a["classe"]: continue
                deb = b["points"][0]; dt = deb[0] - der[0]
                if not -relais <= dt <= attente or len(b["points"]) < 2: continue
                # passage de relais : b naît pendant le dernier souffle de a (même sujet vu deux fois sur une image floue)
                avant = [q for q in a["points"] if q[0] < deb[0]]
                if not avant: continue
                fin = avant[-1]
                d = max(abs(deb[1] - fin[1]), abs(deb[2] - fin[2])); r = (deb[3] * deb[4]) / max(1e-6, fin[3] * fin[4])
                sim = ressemble((a.get("allure") or (None, None))[1], (b.get("allure") or (None, None))[0])
                if sim is not None and sim < 0.4: continue                   # couleurs franchement différentes : un autre sujet
                if d < bd and 0.5 <= r <= 2.0: best, bd = b, d
            if best is None: break
            t0 = best["points"][0][0]
            a["points"] = [q for q in a["points"] if q[0] < t0] + best["points"]; pris.add(id(best))
            if a.get("allure") and best.get("allure"): a["allure"] = (a["allure"][0], best["allure"][1])
    return [p for p in pistes if id(p) not in pris]


def trous(pistes, vus_t, saut=SAUT, ecart_mini=1 / DENSE):
    """Instants à regarder EN PLUS : le milieu de chaque intervalle où une piste importante saute de plus de `saut`
    (en fraction de l'image), tant que les deux regards sont espacés de plus de 1/15 s. Les plus grands sauts d'abord."""
    deja, out = set(round(t, 3) for t in vus_t), []
    for p in pistes:
        pts = p["points"]
        if len(pts) < 3 or max(q[3] * q[4] for q in pts) < 0.004: continue        # piste trop courte ou sujet minuscule
        for a, b in zip(pts, pts[1:]):
            d = max(abs(b[1] - a[1]), abs(b[2] - a[2]))
            if d > saut and b[0] - a[0] > ecart_mini * 1.5:
                m = round((a[0] + b[0]) / 2, 3)
                if m not in deja: out.append((d, m)); deja.add(m)
    return [m for _, m in sorted(out, reverse=True)]


def suivre(mp4, debut=0.0, duree=6.0, par_seconde=5, adaptatif=True, *, fournisseur=None):
    """Suit les objets du passage. → {"pistes": [{"id", "classe", "points": [(t, cx, cy, l, h, score)]}], "largeur", "hauteur", "instants"}.
    t est compté depuis `debut`. Une piste survit à 0,6 s d'absence (sujet caché, flou de bougé).
    11/12 (créateur : « 8 à 17 % des images pour cadrer, c'est pas suffisant ») : après la grille de base, le bot regarde
    ENTRE deux regards chaque fois qu'un sujet a fait un grand saut (deux tours au plus, 60 % d'images en plus au maximum) :
    un passage calme ne coûte rien de plus, un geste rapide est suivi jusqu'à 15 images par seconde."""
    import cv2
    if fournisseur is not None and not fournisseur.convient(mp4):
        fournisseur = None
    cap = cv2.VideoCapture(str(mp4)) if fournisseur is None else None
    if (cap is not None and not cap.isOpened()) or _session() is None:
        if cap is not None: cap.release()
        return None
    L, H = ((int(cap.get(3)), int(cap.get(4))) if cap is not None else
            (fournisseur.format.largeur, fournisseur.format.hauteur))

    def regarder(t):
        nonlocal cap
        image = fournisseur.image(debut + t) if fournisseur is not None else None
        if image is not None:
            return _regarder(debut=debut, t=t, image=image)
        if cap is None:
            cap = cv2.VideoCapture(str(mp4))    # regard adaptatif non planifié
        return _regarder(cap, debut, t)
    vus = {}
    for t in [i / par_seconde for i in range(max(2, int(duree * par_seconde)))]:
        r = regarder(t)
        if r is None: break
        vus[round(t, 3)] = r
    budget = int(len(vus) * (SURCOUT - 1)) if adaptatif else 0
    for _ in range(2):
        if budget <= 0 or not vus: break
        plus = trous(_associer(sorted((t, r[0]) for t, r in vus.items())), vus)[:budget]
        if not plus: break
        for t in plus:
            r = regarder(t)
            if r is not None: vus[t] = r; budget -= 1
    if cap is not None: cap.release()
    instants = sorted(vus)
    brut = [[(CLASSES[d[5]], round((d[0] + d[2]) / 2, 4), round((d[1] + d[3]) / 2, 4), round(d[2] - d[0], 4), round(d[3] - d[1], 4), round(d[4], 2))
             for d in vus[t][0]] for t in instants]
    s = {"pistes": _associer([(t, vus[t][0]) for t in instants]), "largeur": L, "hauteur": H, "instants": instants, "brut": brut,
         "ballons_fins": sum(vus[t][1] for t in instants), "visages": [vus[t][2] for t in instants],
         "regards_en_plus": len(instants) - max(2, int(duree * par_seconde)) if adaptatif else 0}
    # 11/12 : les vrais changements de plan, lus sur l'image elle-même (l'image entière change d'un regard à l'autre) : la
    # caméra virtuelle ne saute qu'à ces instants-là, jamais au milieu d'un plan continu
    s["coupes"] = [t for a, t in zip(instants, instants[1:]) if len(vus[t]) > 3 and len(vus[a]) > 3 and t - a <= 0.45
                   and float(abs(vus[t][3] - vus[a][3]).sum()) / 2 >= ECART_COUPE]
    # mémoire d'objet (memoire.py) : un sujet caché puis revu est le même sujet quand ses couleurs le confirment, et chaque
    # absence a une explication (caché derrière qui, sorti du cadre, incertain, perdu)
    from . import memoire
    s["recolles_memoire"] = memoire.recoller(s); s["memoire"] = memoire.resume(s)
    return s


def sujet(s):
    """La piste que l'œil suit : grande, longtemps à l'image, plutôt au centre, qui bouge, d'une classe qui compte. → piste ou None."""
    if not s or not s["pistes"]: return None
    n = max(1, len(s["instants"]))
    def note(p):
        pts = p["points"]; surf = sum(x[3] * x[4] for x in pts) / len(pts); pres = len(pts) / n
        centre = 1 - min(1.0, abs(sum(x[1] for x in pts) / len(pts) - 0.5) * 1.6)
        bouge = min(0.3, max(x[1] for x in pts) - min(x[1] for x in pts))
        return (surf ** 0.5) * pres * (0.5 + 0.5 * centre) * (1 + 2 * bouge) * POIDS.get(p["classe"], 0.8)
    candidats = [p for p in s["pistes"] if not decor(p)] or s["pistes"]
    p = max(candidats, key=note)
    if len(p["points"]) / n < 0.3: return None
    # 11/12 (banc, pingouins et ratons : le détecteur ne connaît pas ces animaux, il ne voyait qu'un passant au fond et
    # le bot suivait le passant) : une personne petite dont les pieds restent dans la moitié haute de l'image est un
    # figurant d'arrière-plan, pas le sujet. Mieux vaut ne suivre personne (le cadre revient au centre du mouvement).
    return None if figurant(p) else p


FIGURANT = (0.15, 0.6)      # surface maximale, hauteur maximale du bas de la boîte


def figurant(p):
    """Une personne d'arrière-plan : petite, et dont le bas de la boîte ne descend jamais dans la partie basse de l'image."""
    if p["classe"] != "personne": return False
    pts = p["points"]
    surf = sum(x[3] * x[4] for x in pts) / len(pts); bas = sum(x[2] + x[4] / 2 for x in pts) / len(pts)
    return surf < FIGURANT[0] and bas < FIGURANT[1]


ANIMES = {"personne", "oiseau", "chat", "chien", "cheval", "mouton", "vache", "éléphant", "ours", "zèbre", "girafe"}


def decor(p):
    """Une piste qui n'est pas un sujet mais le décor : un « véhicule » ou un objet qui remplit plus de 30 % de l'image et
    touche au moins deux bords (11/12, banc : la façade d'un bâtiment prise pour un bus devenait le sujet des pingouins)."""
    if p["classe"] in ANIMES: return False
    pts = p["points"]; surf = sum(x[3] * x[4] for x in pts) / len(pts)
    if surf < 0.3: return False
    m = pts[len(pts) // 2]; g, d, h, b = m[1] - m[3] / 2, m[1] + m[3] / 2, m[2] - m[4] / 2, m[2] + m[4] / 2
    return sum((g < 0.03, d > 0.97, h < 0.03, b > 0.97)) >= 2


SAUT_BALLON, TIRE_GROUPE = 0.22, 0.05      # déplacement plausible du ballon entre deux regards ; décalage maxi dû aux joueurs
ECART_COUPE = 0.18                        # part des couleurs de l'image qui change d'un regard à l'autre à un changement de plan (mesuré : coupes 0,20-0,29, panoramiques ≤ 0,12)
PLAN_MINI = 0.5                           # un plan dure au moins une demi-seconde : en dessous, c'est une erreur de regard
SAUT_PLAN = 0.30                          # la cible saute de plus d'un tiers de l'image d'un regard à l'autre : changement de plan


def foyer(s):
    """Où regarder à chaque instant quand il n'y a pas UN sujet mais une ACTION (match, course, foule). → ([x ou None], genre) ou (None, "").
    Plan large de sport = au moins 4 personnes petites à l'image la moitié du temps. Le foyer est alors :
      - le ballon quand on le voit (il mène le jeu) ; un ballon isolé loin de tous les joueurs est ignoré (faux ballon : logo, tête, lampe) ;
      - sinon le groupe de joueurs le plus dense (là où ça se joue), pas la moyenne de tout le terrain ;
      - entre deux apparitions du ballon, on garde sa dernière place 0,8 s puis on revient au groupe."""
    if not s or not s.get("brut"): return None, ""
    larges = 0
    for det in s["brut"]:
        pers = [d for d in det if d[0] == "personne" and d[5] >= 0.3]
        if len(pers) >= 4 and sorted(d[4] for d in pers)[len(pers) // 2] < 0.45: larges += 1
    if larges < 0.5 * len(s["brut"]): return None, ""
    xs, vu_ballon, n_ballon = [], None, 0
    for t, det in zip(s["instants"], s["brut"]):
        pers = [d for d in det if d[0] == "personne" and d[5] >= 0.25]
        groupe = None
        if pers:                                                       # le groupe le plus dense : la personne qui a le plus de voisins à moins de 18 % de la largeur
            dens = [(sum(q[3] * q[4] for q in pers if abs(q[1] - d[1]) < 0.18), d) for d in pers]
            m = max(dens, key=lambda z: z[0])[1]; proches = [q for q in pers if abs(q[1] - m[1]) < 0.18]
            groupe = sum(q[1] * q[3] * q[4] for q in proches) / max(1e-6, sum(q[3] * q[4] for q in proches))
        ballons = [d for d in det if d[0] == "ballon" and d[5] >= 0.15 and d[3] < 0.08 and any(abs(q[1] - d[1]) < 0.22 for q in pers)]
        if ballons and vu_ballon is not None and t - vu_ballon[0] <= 0.45:
            # 11/12 (but de Rakan, planche regardée : cadre sur une pelouse vide, ballon hors image) : un ballon ne saute pas
            # d'un bout à l'autre de l'image en un instant. On le suit en x ET en y ; un « ballon » apparu loin du vrai
            # (filet, panneau, tête) est un faux, sauf s'il est seul et très net (changement de plan).
            pres = [d for d in ballons if abs(d[1] - vu_ballon[1]) <= SAUT_BALLON and abs(d[2] - vu_ballon[2]) <= SAUT_BALLON]
            ballons = pres or [d for d in ballons if d[5] >= 0.45 and len(ballons) == 1]
        if ballons:
            b = max(ballons, key=lambda d: d[5]) if vu_ballon is None else min(ballons, key=lambda d: abs(d[1] - vu_ballon[1]) + abs(d[2] - vu_ballon[2]))
            vu_ballon = (t, b[1], b[2]); n_ballon += 1
            # le ballon mène : les joueurs autour décalent le cadre d'au plus TIRE_GROUPE, jamais assez pour sortir le ballon
            xs.append(b[1] if groupe is None else b[1] + max(-TIRE_GROUPE, min(TIRE_GROUPE, 0.3 * (groupe - b[1]))))
        elif vu_ballon and t - vu_ballon[0] <= 0.8:
            xs.append(vu_ballon[1] if groupe is None else vu_ballon[1] + max(-2 * TIRE_GROUPE, min(2 * TIRE_GROUPE, 0.5 * (groupe - vu_ballon[1]))))
        else: xs.append(groupe)
    if all(x is None for x in xs): return None, ""
    return xs, ("ballon" if n_ballon >= 0.25 * len(xs) else "groupe")


def serrage(s, cible=0.24):
    """Plan large de sport : de combien resserrer le cadre et à quelle hauteur le poser pour que les joueurs ne soient plus
    minuscules au-dessus d'une pelouse vide (Mbappé–Arsenal du 10/12, planche regardée). → (zoom, centre vertical) ou (1.0, 0.5).
    Le zoom amène la taille médiane des joueurs du groupe vers `cible` (part de la hauteur), plafonné selon la définition
    de la source (un clip 720p agrandi ×1,6 devient flou) ; la hauteur est fixe sur tout le plan (pas de tangage)."""
    if not s or not s.get("brut"): return 1.0, 0.5
    hs, ys = [], []
    for det in s["brut"]:
        pers = [d for d in det if d[0] == "personne" and d[5] >= 0.25]
        if not pers: continue
        dens = [(sum(q[3] * q[4] for q in pers if abs(q[1] - d[1]) < 0.18), d) for d in pers]
        m = max(dens, key=lambda z: z[0])[1]; proches = [q for q in pers if abs(q[1] - m[1]) < 0.18]
        hs.append(sorted(q[4] for q in proches)[len(proches) // 2])
        ys.append(sum(q[2] * q[3] * q[4] for q in proches) / max(1e-6, sum(q[3] * q[4] for q in proches)))
    if len(hs) < 0.6 * len(s["brut"]): return 1.0, 0.5
    h = sorted(hs)[len(hs) // 2]; y = sorted(ys)[len(ys) // 2]
    plafond = 1.6 if s.get("hauteur", 0) >= 1000 else 1.35
    z = round(max(1.0, min(plafond, cible / max(0.01, h))), 2)
    if z < 1.08: return 1.0, 0.5
    # les joueurs un peu au-dessus du milieu (les sous-titres sont au milieu ou en bas), sans sortir de l'image
    cy = min(1 - 0.5 / z, max(0.5 / z, y + 0.06 / z))
    return z, round(cy, 3)


def cibles(s, piste=None, xs=None):
    """Ce qu'on suit, instant par instant (x en fraction de la largeur), trous comblés par la dernière position connue. → liste ou None."""
    if xs is None:
        piste = piste or sujet(s)
        if piste is None: return None
        pts = {x[0]: x[1] for x in piste["points"]}; xs, dernier = [], None
        for t in s["instants"]:
            if round(t, 2) in pts: dernier = pts[round(t, 2)]
            xs.append(dernier)
    else:
        xs, dernier = list(xs), None
        for i, x in enumerate(xs):
            if x is None: xs[i] = dernier
            else: dernier = x
    premier = next((x for x in xs if x is not None), 0.5)
    return [premier if x is None else x for x in xs]


def _camera(ts, xs, part_cadre, vmax_s, sens=1):
    """Un passage de caméra (zone morte + vitesse limitée), dans le sens du temps (1) ou à rebours (-1)."""
    ordre = list(range(len(xs))) if sens == 1 else list(range(len(xs) - 1, -1, -1))
    morte = part_cadre * 0.17; vmax = vmax_s * (ts[1] - ts[0] if len(ts) > 1 else 0.2)
    out, cam = [0.0] * len(xs), xs[ordre[0]]
    for i in ordre:
        ecart = xs[i] - cam
        if abs(ecart) > morte: cam += max(-vmax, min(vmax, ecart - morte * (1 if ecart > 0 else -1)))
        out[i] = cam
    return out


def tenue(centres, cible, part_cadre, marge=0.08):
    """Part des instants où ce qu'on suit est DANS le cadre vertical, à plus de `marge` (part du cadre) de ses bords.
    C'est la mesure du cadrage : le bot sait, sans regarder la vidéo, si le ballon ou le sujet est sorti de l'image."""
    demi = part_cadre / 2 * (1 - 2 * marge)
    return round(sum(1 for c, x in zip(centres, cible) if abs(x - c) <= demi + 1e-9) / max(1, len(cible)), 3)


SAUTS = [set()]                    # instants (du dernier passage calculé) où le cadre saute : changement de plan
VITESSES = (0.28, 0.42, 0.6)       # part de la largeur par seconde : la plus douce qui garde l'action dans le cadre


def trajectoire(s, piste=None, part_cadre=None, xs=None):
    """Centre horizontal du cadre vertical au fil du temps : [(t, x)] avec x en fraction de la largeur source.
    Le cadre ne bouge pas tant que le sujet reste dans son tiers central (pas de tremblement), se déplace à vitesse limitée
    (pas de coup de fouet) et la courbe est lissée. → liste, ou None s'il n'y a pas de sujet net.
    10/12 (créateur : « il a encore un problème de cadrage » ; idée de la caméra virtuelle d'AutoCam-AI, MIT, refaite sans
    carte graphique) : le montage connaît la suite du clip, donc la caméra ANTICIPE — un passage dans le sens du temps (elle
    court derrière l'action) et un passage à rebours (elle la précède), puis la moyenne des deux : elle part avant la longue
    passe au lieu de la rattraper. Si l'action sort quand même du cadre (`tenue` < 92 %), elle a le droit d'aller plus vite."""
    brut = cibles(s, piste, xs)
    if brut is None: return None
    if part_cadre is None: part_cadre = min(1.0, s["hauteur"] * 9 / 16 / max(1, s["largeur"]))      # largeur du cadre 9:16 dans la source
    if part_cadre >= 0.98: return None                                 # source déjà verticale : rien à suivre
    ts = s["instants"]
    # 11/12 : un changement de plan au milieu du passage (plan large → ralenti serré) : la caméra ne glisse pas d'un plan à
    # l'autre, elle se pose d'un coup sur le nouveau. Chaque plan a sa propre course de caméra.
    vise = list(brut)
    coupes = {round(t, 3) for t in s["coupes"]} if isinstance(s.get("coupes"), list) else None      # None : images non lues (essais, anciens suivis)
    for _ in range(3):                      # un aller-retour éclair (un regard ou deux sur un autre visage, un faux ballon) n'est pas
        bornes = [0] + [i for i in range(1, len(vise)) if abs(vise[i] - vise[i - 1]) >= SAUT_PLAN and ts[i] - ts[i - 1] <= 0.45
                        and (coupes is None or round(ts[i], 3) in coupes)] + [len(vise)]
        courts = [(d, f) for d, f in zip(bornes, bornes[1:]) if d > 0 and ts[min(f, len(ts) - 1)] - ts[d] < PLAN_MINI]
        if not courts: break                # un plan : la caméra reste où elle était (banc du 11/12 : cadre qui sursautait 0,2 s)
        d, f = courts[0]; vise[d:f] = [vise[d - 1]] * (f - d)
    meilleur = None
    for v in VITESSES:
        cam = []
        for d, f in zip(bornes, bornes[1:]):
            tb, bb = ts[d:f], vise[d:f]
            lisse = [sum(bb[max(0, i - 2):i + 3]) / len(bb[max(0, i - 2):i + 3]) for i in range(len(bb))]
            aller, retour = _camera(tb, lisse, part_cadre, v), _camera(tb, lisse, part_cadre, v, -1)
            c = [min(1 - part_cadre / 2, max(part_cadre / 2, (a + b) / 2)) for a, b in zip(aller, retour)]
            cam += [sum(c[max(0, i - 1):i + 2]) / len(c[max(0, i - 1):i + 2]) for i in range(len(c))]
        t = tenue(cam, brut, part_cadre)
        if meilleur is None or t > meilleur[0] + 0.02: meilleur = (t, cam)
        if t >= 0.92: break
    SAUTS[0] = {round(ts[i], 2) for i in bornes[1:-1]}
    return [(round(t, 2), round(x, 4)) for t, x in zip(ts, meilleur[1])]


def expression(traj, maxi=10):
    """La trajectoire en expression ffmpeg de `t` (interpolation entre au plus `maxi` points). Constante → simple nombre."""
    if not traj: return None
    if max(x for _, x in traj) - min(x for _, x in traj) < 0.012: return f"{sum(x for _, x in traj) / len(traj):.4f}"
    sauts = {t for t, _ in traj} & set(SAUTS[0])
    pas = max(1, (len(traj) - 1) // (maxi - 1)); cles = traj[::pas]
    if cles[-1] != traj[-1]: cles.append(traj[-1])
    for i, (t, x) in enumerate(traj):               # un saut de plan garde ses deux bords : l'instant d'avant et celui d'après
        if t in sauts: cles += [traj[i - 1], traj[i]]
    cles = sorted(set(cles))
    e = f"{cles[-1][1]:.4f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(cles, cles[1:]))):
        if t1 in sauts: e = f"if(lt(t,{t1:.2f}),{x0:.4f},{e})"; continue       # pas de glissement à travers la coupe
        e = f"if(lt(t,{t1:.2f}),{x0:.4f}+({x1 - x0:.4f})*(t-{t0:.2f})/{max(0.01, t1 - t0):.2f},{e})"
    return f"({e})"


TENUE_VOULUE = 0.9     # part du temps où l'action doit rester dans le cadre


def hauteurs(s):
    """Ce que l'action occupe en HAUTEUR à chaque instant : (haut, bas) en fractions de l'image — le groupe de joueurs le plus
    dense, de la tête aux pieds, et le ballon quand il est vu près d'eux. None si personne n'est vu à cet instant."""
    out = []
    for det in (s or {}).get("brut") or []:
        pers = [d for d in det if d[0] == "personne" and d[5] >= 0.25]
        if not pers: out.append(None); continue
        dens = [(sum(q[3] * q[4] for q in pers if abs(q[1] - d[1]) < 0.18), d) for d in pers]
        m = max(dens, key=lambda z: z[0])[1]; proches = [q for q in pers if abs(q[1] - m[1]) < 0.18]
        haut, bas = min(q[2] - q[4] / 2 for q in proches), max(q[2] + q[4] / 2 for q in proches)
        for b in (d for d in det if d[0] == "ballon" and d[5] >= 0.15 and d[3] < 0.08 and any(abs(q[1] - d[1]) < 0.22 for q in pers)):
            haut, bas = min(haut, b[2] - 0.02), max(bas, b[2] + 0.02)
        out.append((max(0.0, haut), min(1.0, bas)))
    return out


def tenue_v(ys, cy, z, marge=0.02):
    """Part des instants où l'action tient en hauteur dans le cadre resserré (centre cy, zoom z). Quand l'action est plus
    haute que le cadre, il suffit que son milieu y soit."""
    vus = [y for y in ys if y]
    if not vus: return 1.0
    haut, bas = cy - 0.5 / z, cy + 0.5 / z; ok = 0
    for a, b in vus:
        if b - a > 1 / z: ok += haut <= (a + b) / 2 <= bas
        else: ok += a >= haut - marge and b <= bas + marge
    return round(ok / len(vus), 3)


def hauteurs_possibles(ys, z, cy0):
    """Hauteurs de cadre à essayer : celle du resserrage habituel, le milieu médian de l'action, et entre les deux."""
    vus = sorted((a + b) / 2 for a, b in (y for y in ys if y))
    borne = lambda k: round(min(1 - 0.5 / z, max(0.5 / z, k)), 3)
    if not vus: return [borne(cy0)]
    med = vus[len(vus) // 2]
    return sorted({borne(cy0), borne(med), borne((cy0 + med) / 2), borne(vus[len(vus) // 4]), borne(vus[3 * len(vus) // 4])})


def cadre_qui_tient(s, xs):
    """Le cadre le plus serré qui garde l'action à l'image. Essai du 10/12 sur un vrai contre (1920×1080, longue passe) :
    resserré ×1,6, le cadre vertical ne couvre plus que 20 % de la largeur et le ballon en sort (tenue 77 %). Quand le jeu
    va trop vite pour la caméra, on élargit par paliers jusqu'à tenir ; sinon on garde le plus tenu.
    → (zoom, hauteur, trajectoire, part du cadre, tenue)."""
    z0, cy0 = serrage(s); base = min(1.0, s["hauteur"] * 9 / 16 / max(1, s["largeur"])); c = cibles(s, xs=xs)
    essais, mieux = [z0] + [z for z in (round((z0 + 1) / 2, 2), 1.0) if z < z0 - 0.05], None
    ys = hauteurs(s)
    for z in essais:
        pc = base / z                                                  # cadre resserré = cadre plus étroit dans la source
        tr = trajectoire(s, xs=xs, part_cadre=pc)
        if not tr: continue
        tn = tenue([x for _, x in tr], c, pc)
        cy = 0.5 if z < 1.08 else min(1 - 0.5 / z, max(0.5 / z, cy0))
        if z >= 1.08:
            # 11/12 (banc, plan large : resserré ×1,3, le but et le gardien étaient rognés en haut au-dessus d'une pelouse vide)
            # un cadre resserré doit tenir l'action AUSSI en hauteur : on prend la meilleure hauteur, et la tenue est la pire des deux
            cy, tv = max(((k, tenue_v(ys, k, z)) for k in hauteurs_possibles(ys, z, cy)), key=lambda a: (a[1], -abs(a[0] - cy)))
            tn = min(tn, tv)
        r = (1.0 if z < 1.08 else z, round(cy, 3), tr, pc, tn)
        if tn >= TENUE_VOULUE: return r
        if mieux is None or tn > mieux[4] + 0.02: mieux = r
    return mieux or (1.0, 0.5, None, base, 0.0)


def tete(s, piste):
    """Gros plan sur une personne : la position de son VISAGE à chaque instant (x en fraction de la largeur, None si on ne le voit pas).
    → liste, ou None si ce n'est pas un gros plan ou si le visage est vu moins d'une fois sur deux."""
    if not s or not piste or piste.get("classe") != "personne" or not s.get("visages"): return None
    pts = {p[0]: p for p in piste["points"]}
    if sum(p[4] for p in piste["points"]) / len(piste["points"]) < GROS_PLAN: return None
    xs = []
    for t, faces in zip(s["instants"], s["visages"]):
        p = pts.get(round(t, 2))
        dedans = [f for f in faces if p and abs(f[0] - p[1]) <= p[3] / 2 + 0.02 and abs(f[1] - p[2]) <= p[4] / 2 + 0.02]
        xs.append(dedans[0][0] if dedans else None)
    return xs if sum(1 for x in xs if x is not None) >= 0.5 * len(xs) else None


def cadre(s):
    """Le cadre vertical d'un passage déjà suivi : ([(t, x)] centre du cadre, ce qui est suivi) ou (None, {})."""
    xs, genre = foyer(s)
    if xs is not None:                                                 # plan large de sport : on suit l'action (ballon, groupe), pas une personne
        z, cy, tr, pc, tn = cadre_qui_tient(s, xs)
        if tr: return tr, {"zoom": z, "cy": cy, "classe": "action:" + genre, "presence": round(sum(1 for x in xs if x is not None) / len(xs), 2),
                           "course": round(max(x for _, x in tr) - min(x for _, x in tr), 3), "tenue": tn, "part": round(pc, 3)}
    p = sujet(s)
    if p is None: return None, {}
    z, cy = serrage(s) if p["classe"] == "personne" else (1.0, 0.5)    # duel, joueur seul filmé de loin : même resserrage
    if len(p["points"]) / max(1, len(s["instants"])) < 0.6: z, cy = 1.0, 0.5      # 11/12 : on ne resserre pas sur un sujet vu moins de 60 % du temps
    pc = min(1.0, s["hauteur"] * 9 / 16 / max(1, s["largeur"])) / z
    xt = tete(s, p)                                                    # gros plan : on cadre le visage, pas le milieu du buste
    if xt is not None:
        tr = trajectoire(s, part_cadre=pc, xs=xt)
        if tr: return tr, {"zoom": z, "cy": cy, "classe": "visage", "presence": round(sum(1 for x in xt if x is not None) / len(xt), 2),
                           "course": round(max(x for _, x in tr) - min(x for _, x in tr), 3),
                           "tenue": tenue([x for _, x in tr], cibles(s, xs=xt), pc), "part": round(pc, 3)}
    tr = trajectoire(s, p, part_cadre=pc)
    if not tr: return None, {}
    return tr, {"zoom": z, "cy": cy, "classe": p["classe"], "presence": round(len(p["points"]) / max(1, len(s["instants"])), 2),
                "course": round(max(x for _, x in tr) - min(x for _, x in tr), 3),
                "tenue": tenue([x for _, x in tr], cibles(s, p), pc), "part": round(pc, 3)}


VIVANTS = set(range(0, 9)) | set(range(14, 24))      # personnes, véhicules, animaux (numéros COCO)


def premier_plan(mp4, debut, duree, n=6, seuil=0.35, haut=0.4):
    """11/12 (créateur, Speed et son guide coupés par le bord : « une personne, deux, trois… on cadre comment ? ») : les
    êtres vivants de PREMIER PLAN (au moins `haut` de la hauteur de l'image) sur le passage → (gauche, droite, combien),
    médianes sur les images où il y en a ; None s'il n'y en a pas sur la moitié des images. Une foule ou des joueurs vus
    de loin ne comptent pas : eux, c'est le suivi qui choisit."""
    import cv2, statistics
    cap = cv2.VideoCapture(str(mp4)); gs, ds, ns, lues = [], [], [], 0
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * (k + .5) / n) * 1000); ok, im = cap.read()
        if not ok: continue
        lues += 1
        try: det = [b for b in detecter(im, seuil) if int(b[5]) in VIVANTS and (b[3] - b[1]) >= haut and (b[2] - b[0]) * (b[3] - b[1]) < 0.6]
        except Exception: det = []
        if det: gs.append(min(b[0] for b in det)); ds.append(max(b[2] for b in det)); ns.append(len(det))
    cap.release()
    if not lues or len(gs) * 2 < lues: return None
    return round(statistics.median(gs), 3), round(statistics.median(ds), 3), int(statistics.median(ns))


def etendue(mp4, debut, duree, n=8, seuil=0.3):
    """Ce que les sujets vus (personnes, animaux, véhicules) occupent en largeur sur le passage : (gauche, droite) en
    fractions de l'image, marge comprise, ou None si rien de net n'est vu sur au moins la moitié des images regardées.
    Lit le détecteur directement : un raton pris pour un ours ou un mouton reste « un animal à garder dans le cadre »."""
    import cv2
    cap = cv2.VideoCapture(str(mp4)); gs, ds, lues = [], [], 0
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * (k + .5) / n) * 1000); ok, im = cap.read()
        if not ok: continue
        lues += 1
        try: det = [b for b in detecter(im, seuil) if int(b[5]) in VIVANTS and (b[2] - b[0]) * (b[3] - b[1]) < 0.6]
        except Exception: det = []
        if det: gs.append(min(b[0] for b in det)); ds.append(max(b[2] for b in det))
    cap.release()
    if not lues or len(gs) * 2 < lues: return None
    # une fausse détection isolée (un pot, un reflet) ne doit pas élargir le cadre : on écarte l'image la plus extrême de chaque côté
    gs.sort(); ds.sort(); g, d = gs[1 if len(gs) >= 5 else 0], ds[-2 if len(ds) >= 5 else -1]
    if d <= g: return None
    return max(0.0, g - 0.05), min(1.0, d + 0.05)


OBJETS_DECOR = {"bus", "camion", "écran", "ordinateur", "téléphone"}     # ce qui est rarement le sujet d'un plan
DESIGNES = [0]                  # nombre de plans cadrés par l'œil local dans cette fabrication (2 à 10 s par image depuis le 11/12)
DESIGNES_MAX = 4


def designe(mp4, debut, duree, cible, localiser=None):
    """Le sujet que le détecteur ne connaît pas (pingouin, raton, plat…) situé par l'œil local sur trois instants du passage.
    → ([(t, x)], ce qui est suivi) ou (None, {}) : source verticale, rien de vu sur au moins deux instants, ou budget épuisé."""
    import cv2, tempfile, os
    if not cible or DESIGNES[0] >= int(os.environ.get("SQUABOT_DESIGNES", DESIGNES_MAX)): return None, {}
    cap = cv2.VideoCapture(str(mp4)); w, h = cap.get(3) or 0, cap.get(4) or 0
    if not w or not h or w / h < 0.75: return None, {}                 # déjà vertical : pas de cadre à choisir
    if localiser is None:
        from .vision import localiser_tous as localiser
    DESIGNES[0] += 1; tr = []
    with tempfile.TemporaryDirectory() as d:
        for k in (0.5, 0.15, 0.85):                # 11/12 : le milieu d'abord, par l'œil SÛR — sujet absent, on s'arrête là
            cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * k) * 1000); ok, im = cap.read()
            if not ok: continue
            f = os.path.join(d, "i.jpg"); cv2.imwrite(f, im)
            try:
                try: bs = localiser(f, cible, sur=k == 0.5)
                except TypeError: bs = localiser(f, cible)
            except Exception as e: print(f"    œil local indisponible ({str(e)[:60]})", flush=True); return None, {}
            if k == 0.5 and not bs: return None, {}
            if bs: tr.append((round(duree * k, 2), round((min(b[0] - b[2] / 2 for b in bs) + max(b[0] + b[2] / 2 for b in bs)) / 2, 3)))
    if len(tr) < 2: return None, {}
    tr.sort()
    tr = [(0.0, tr[0][1])] + tr + [(round(duree, 2), tr[-1][1])]
    SAUTS[0] = set()
    return tr, {"zoom": 1.0, "cy": 0.5, "classe": "désigné : " + str(cible)[:40], "presence": round((len(tr) - 2) / 3, 2),
                "course": round(max(x for _, x in tr) - min(x for _, x in tr), 3), "tenue": 1.0, "part": round(min(1.0, h * 9 / 16 / w), 3)}


def axe(mp4, debut, duree, cible=None):
    """Pour la fabrique : l'expression du centre du cadre vertical qui suit le sujet, et ce qui a été suivi.
    → (expression, {"classe", "presence", "course"}) ou (None, {}) : la fabrique garde alors son centre d'action habituel.
    `cible` : ce que le plan doit montrer (texte du rédacteur) ; sert seulement si le détecteur ne trouve aucun sujet."""
    try:
        tr, quoi = cadre(suivre(mp4, debut, duree))
        # rien de suivi, ou seulement un objet du décor (un « bus » qui est une cabane, une chaise) : on demande à l'œil local
        if cible and (not tr or str(quoi.get("classe", "")) in OBJETS_DECOR):
            tr2, quoi2 = designe(mp4, debut, duree, cible)
            if tr2: tr, quoi = tr2, quoi2
        return (expression(tr), quoi) if tr else (None, {})
    except Exception as e:
        print(f"  suivi impossible ({str(e)[:80]}) : centre d'action habituel", flush=True); return None, {}


def mouvement(mp4, debut=0.0, duree=None, par_seconde=12):
    """Ce que le bot voit du MOUVEMENT sans IA : {"energie" (0-1), "saccades" (part d'images répétées au milieu d'un mouvement),
    "fige" (part du temps sans aucun mouvement), "coupes" (par seconde)}. Une vidéo fluide : saccades < 0,08."""
    import numpy as np
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{debut:g}"] + (["-t", f"{duree:g}"] if duree else []) + \
          ["-i", str(mp4), "-vf", f"fps={par_seconde},scale=96:54,format=gray", "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True)
    n = len(r.stdout) // (96 * 54)
    if n < 4: return {}
    im = np.frombuffer(r.stdout[:n * 96 * 54], np.uint8).reshape(n, 54, 96).astype(np.int16)
    d = np.abs(im[1:] - im[:-1]).mean(axis=(1, 2)) / 255                # différence entre images voisines
    bouge = d > 0.004; arret = d < 0.0008
    sacc = sum(1 for i in range(1, len(d) - 1) if arret[i] and bouge[i - 1] and bouge[i + 1])       # image répétée ENTRE deux images qui bougent
    return {"energie": round(float(min(1.0, d.mean() * 12)), 3), "saccades": round(sacc / max(1, int(bouge.sum())), 3),
            "fige": round(float(arret.mean()), 3), "coupes": round(float((d > 0.12).sum()) / max(0.1, n / par_seconde), 2)}
