"""Effaceur de sous-titres incrustés : le texte d'une source (sous-titres, légendes) est remplacé par le décor reconstruit,
au lieu d'être flouté (créateur, 12/12 : « même notre outil pour flouter les sous-titres pas à nous n'est pas au point »).

Remplissage LaMa (Apache-2.0, ONNX opencv/inpainting_lama), processeur seul ; avant d'appeler le modèle, on remet le vrai
décor quand il a été vu sans texte (plaque propre) ou on reprend une image clé quand le décor n'a pas bougé. Mesuré le
12/12 sur trois clips : écart au vrai décor 23 contre 38 pour le flou, texte relu 0 fois sur 2 clips sur 3.

Seulement là où la fabrique floutait (passages.zones_effacees : ce sont les sous-titres et légendes, pas le décor) :
le texte y est relu toutes les 0,25 s pour un masque serré dans le temps et l'espace. Le flou reste le repli : modèle
absent, budget de calcul dépassé, rien relu, ou texte encore lisible à la relecture (à mi-chemin entre deux lectures)
→ None, la fabrique garde son flou."""
import hashlib, json, math, os, subprocess, time, urllib.request
from collections import deque
from pathlib import Path

import numpy as np
import cv2

MODELE_URL = "https://huggingface.co/opencv/inpainting_lama/resolve/main/inpainting_lama_2025jan.onnx"
MODELE_SHA = "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2"
VERSION = 1
PAS = 0.25                     # s entre deux lectures du texte
MARGE_Y, MARGE_X = 0.30, 0.45  # marge autour des lettres, en hauteurs de ligne (contour, bandeau de couleur)
CONF = 0.5                     # lecture retenue dans une zone à effacer
ACTIF = [os.environ.get("SQUABOT_EFFACEUR", "1") != "0"]
BUDGET = [float(os.environ.get("SQUABOT_EFFACEUR_BUDGET", "600"))]   # s de calcul pour toute la fabrication
PAR_PLAN = float(os.environ.get("SQUABOT_EFFACEUR_PAR_PLAN", "240"))  # s de calcul au plus pour un plan
APPEL = [3.5]                  # s par remplissage du modèle (processeur 4 cœurs), recalé après chaque plan
JOURNAL = []                   # [{"clip", "debut", "issue", ...}] : le compte rendu de la fabrication
_MODELE = []


def _dossier_modeles():
    return Path(os.environ.get("SQUABOT_MODELES") or Path.home() / ".cache" / "squabot-modeles")


def chemin_modele():
    """Le modèle LaMa en cache (téléchargé une fois, empreinte vérifiée), ou None."""
    f = _dossier_modeles() / "inpainting_lama_2025jan.onnx"
    if f.exists() and f.stat().st_size > 50_000_000: return f
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".part")
        print("  effaceur : téléchargement du modèle LaMa (93 Mo)…", flush=True)
        urllib.request.urlretrieve(MODELE_URL, tmp)
        h = hashlib.sha256()
        with open(tmp, "rb") as fh:
            for bloc in iter(lambda: fh.read(1 << 20), b""): h.update(bloc)
        if h.hexdigest() != MODELE_SHA:
            tmp.unlink(missing_ok=True); print("  effaceur : empreinte du modèle inattendue, ignoré", flush=True); return None
        tmp.rename(f); return f
    except Exception as e:
        print(f"  effaceur : modèle indisponible ({type(e).__name__})", flush=True); return None


class Lama:
    """LaMa ONNX : image 512×512 BGR + trou 512×512 (255 = à remplir) → image 512×512 BGR."""
    def __init__(self, chemin):
        import onnxruntime as ort
        ort.set_default_logger_severity(3)
        so = ort.SessionOptions(); so.intra_op_num_threads = os.cpu_count() or 4
        fournisseurs = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider") if p in ort.get_available_providers()]
        self.s = ort.InferenceSession(str(chemin), so, providers=fournisseurs or ["CPUExecutionProvider"])

    def __call__(self, img_bgr, trou):
        rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        im = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        m = (trou > 127).astype(np.float32)[None, None]
        o = self.s.run(None, {"image": im, "mask": m})[0][0].transpose(1, 2, 0)
        return cv2.cvtColor(np.clip(o, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


def modele():
    if _MODELE and getattr(_MODELE[0], "ferme", False):
        _MODELE.clear()
        APPEL[0] = 3.5
    if not _MODELE:
        # 13/12 (leçon effaceur-sur-carte) : la carte Modal d'abord (~0,05 s par remplissage au lieu de 3,5 s), sinon le processeur
        try:
            from . import effaceur_gpu
            d = effaceur_gpu.remplisseur()
        except Exception: d = None
        if d is not None:
            APPEL[0] = max(0.05, float(getattr(d, "latence", 0.3))); _MODELE.append(d); return d
        f = chemin_modele()
        try: _MODELE.append(Lama(f) if f else None)
        except Exception as e:
            print(f"  effaceur : modèle illisible ({type(e).__name__})", flush=True); _MODELE.append(None)
    return _MODELE[0]


# ---------------------------------------------------------------- lecture
def taille(src):
    """(largeur, hauteur) de l'image affichée (rotation des vidéos de téléphone comprise)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_tags=rotate:stream_side_data=rotation", "-of", "json", str(src)],
                       capture_output=True, text=True, timeout=60)
    s = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    rot = s.get("tags", {}).get("rotate") or next((d.get("rotation") for d in s.get("side_data_list") or [] if "rotation" in d), 0)
    try: rot = int(float(rot))
    except (TypeError, ValueError): rot = 0
    return (h, w) if abs(rot) % 180 == 90 else (w, h)


def images(src, debut, longueur, fps, wh):
    """Images BGR de src entre debut et debut + longueur, à la cadence fps (décodage ffmpeg, comme la fabrique)."""
    W, H = wh
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, debut):.3f}", "-i", str(src), "-t",
                          f"{longueur:.3f}", "-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = W * H * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n: break
            yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    finally:
        p.stdout.close(); p.kill(); p.wait()


def _ocr():
    from . import passages
    return passages._ocr()


def lire(ocr, img, conf=CONF):
    """[(texte, confiance, [x0, y0, x1, y1])] lus dans img (pixels de img)."""
    try: res = ocr(img)
    except Exception: return []
    if res is None or getattr(res, "boxes", None) is None: return []
    out = []
    for txt, sc, b in zip(res.txts or [], res.scores or [], list(res.boxes)):
        b = np.array(b); txt = str(txt).strip()
        if float(sc) >= conf and len(txt) >= 2 and sum(c.isalnum() for c in txt) >= 1:
            out.append((txt, float(sc), [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())]))
    return out


def _cadres(zones, W, H):
    """Zones (fractions, avec leurs instants) → rectangles en pixels un peu élargis, fusionnés s'ils se chevauchent."""
    rects = []
    for de, a, x0, y0, w, h in zones:
        mx, my = 0.02 * W, 0.02 * H
        rects.append([de, a, max(0, int(x0 * W - mx)), max(0, int(y0 * H - my)), min(W, int((x0 + w) * W + mx)),
                      min(H, int((y0 + h) * H + my))])
    fus = []
    for r in sorted(rects, key=lambda r: (r[3], r[2])):
        for f in fus:
            if min(f[4], r[4]) > max(f[2], r[2]) and min(f[5], r[5]) > max(f[3], r[3]):
                f[0], f[1] = min(f[0], r[0]), max(f[1], r[1])
                f[2], f[3], f[4], f[5] = min(f[2], r[2]), min(f[3], r[3]), max(f[4], r[4]), max(f[5], r[5]); break
        else: fus.append(list(r))
    return fus


def _actifs(cadres, t, marge=0.6):
    return [c for c in cadres if c[0] - marge <= t <= c[1] + marge]


def lectures(src, debut, longueur, cadres, wh, decal=0.0):
    """Lit le texte dans les cadres actifs toutes les PAS secondes (décalées de `decal`). → [(t, [boîtes px])]."""
    ocr = _ocr()
    if ocr is None: return None
    out = []
    for k, fr in enumerate(images(src, debut + decal, max(0.05, longueur - decal), 1.0 / PAS, wh)):
        t = decal + k * PAS
        boites = []
        for c in _actifs(cadres, t):
            X0, Y0, X1, Y1 = c[2:]
            for _txt, _sc, (a, b, x, y) in lire(ocr, np.ascontiguousarray(fr[Y0:Y1, X0:X1])):
                cx, cy = X0 + (a + x) / 2, Y0 + (b + y) / 2
                if X0 <= cx <= X1 and Y0 <= cy <= Y1: boites.append([X0 + a, Y0 + b, X0 + x, Y0 + y])
        out.append((round(t, 3), boites))
    return out


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy; u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def pistes(lus):
    """Lectures → pistes (un emplacement de texte tenu de son apparition à sa disparition, trous d'une ou deux
    lectures comblés par la boîte d'avant)."""
    ps = []
    for t, boites in lus:
        for bx in boites:
            pris = None
            for p in ps:
                d = p[-1]
                if t - d[0] > 2.2 * PAS + 1e-6 or d[0] == t: continue
                h = bx[3] - bx[1]
                meme_ligne = abs((d[1][1] + d[1][3]) / 2 - (bx[1] + bx[3]) / 2) < 0.5 * h and min(d[1][2], bx[2]) > max(d[1][0], bx[0])
                if iou(d[1], bx) > 0.15 or meme_ligne: pris = p; break
            if pris is None: ps.append([(t, bx)])
            else: pris.append((t, bx))
    for p in ps:
        tenues = []
        for (ta, ba), (tb, _bb) in zip(p, p[1:]):
            k = 1
            while ta + k * PAS < tb - PAS / 2: tenues.append((round(ta + k * PAS, 3), ba)); k += 1
        p[:] = sorted(p + tenues, key=lambda x: x[0])
    return ps


def boites_a(ps, t, fps, W, H):
    """Cadres (pixels, marges comprises) actifs à l'instant t. Chaque lecture couvre une lecture entière avant et
    après elle (un texte qui grandit mot à mot est couvert dès son premier mot)."""
    d = PAS + 1.0 / fps; out = []
    for p in ps:
        for tk, (x0, y0, x1, y1) in p:
            if tk - d <= t <= tk + d:
                h = y1 - y0
                out.append((max(0, int(x0 - MARGE_X * h)), max(0, int(y0 - MARGE_Y * h)),
                            min(W, int(math.ceil(x1 + MARGE_X * h))), min(H, int(math.ceil(y1 + MARGE_Y * h)))))
    return out


# ---------------------------------------------------------------- remplissage
def _masque(boites, W, H):
    m = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in boites: m[y0:y1, x0:x1] = 255
    return m


def _contexte(bx, W, H):
    x0, y0, x1, y1 = bx; c = max(48, int(1.5 * (y1 - y0)))
    return max(0, x0 - c), max(0, y0 - c), min(W, x1 + c), min(H, y1 + c)


def remplir_zone(remplir, fr, trou, zone):
    """Remplit le trou dans le rectangle zone : recadré, mis à l'échelle sans déformer, complété en carré par effet
    miroir, rempli, remis à la taille d'origine. → morceau BGR de la taille de zone."""
    X0, Y0, X1, Y1 = zone; w, h = X1 - X0, Y1 - Y0
    s = 512.0 / max(w, h); ws, hs = max(8, int(round(w * s))), max(8, int(round(h * s)))
    crop = cv2.resize(fr[Y0:Y1, X0:X1], (ws, hs), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    mc = cv2.resize(trou[Y0:Y1, X0:X1].astype(np.uint8) * 255, (ws, hs), interpolation=cv2.INTER_NEAREST)
    mc = cv2.dilate(mc, np.ones((3, 3), np.uint8))
    img = cv2.copyMakeBorder(crop, 0, 512 - hs, 0, 512 - ws, cv2.BORDER_REFLECT)
    tr = cv2.copyMakeBorder(mc, 0, 512 - hs, 0, 512 - ws, cv2.BORDER_CONSTANT, value=0)
    o = remplir(img, tr)[:hs, :ws]
    return cv2.resize(o, (w, h), interpolation=cv2.INTER_CUBIC if s < 1 else cv2.INTER_AREA)


def _composantes(m):
    n, lab, st, _ = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
    return [(lab == k, (st[k, 0], st[k, 1], st[k, 0] + st[k, 2], st[k, 1] + st[k, 3])) for k in range(1, n)]


def _anneau(comp, r_in=4, r_out=16):
    c = comp.astype(np.uint8)
    return (cv2.dilate(c, np.ones((2 * r_out + 1,) * 2, np.uint8)) > 0) & ~(cv2.dilate(c, np.ones((2 * r_in + 1,) * 2, np.uint8)) > 0)


class Depasse(Exception):
    pass


def effacer(src, debut, longueur, ps, dst, fps, wh, remplir, limite):
    """Écrit dst : l'extrait [debut, debut + longueur] de src à fps images/s, sans son, texte des pistes remplacé.
    1. plaque propre : chaque pixel garde sa dernière valeur vue sans texte ; décor autour inchangé → vrai décor ;
    2. sinon une image clé du modèle est reprise tant que le décor autour ne bouge pas (correction de couleur) ;
    3. sinon le modèle remplit ; lissage avec l'image précédente ; bord adouci sur 3 px.
    Lève Depasse si le calcul dépasse `limite` secondes. → statistiques."""
    W, H = wh
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
                          "-pix_fmt", "yuv420p", str(dst)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    plaque = None; vu = np.full((H, W), -1e9, np.float32)
    k_s = 4; hist = deque(maxlen=int(fps * 6)); cles = []; prec = None
    st = {"images": 0, "avec_texte": 0, "plaque": 0, "cle_reprise": 0, "ia": 0, "s_modele": 0.0}
    t0 = time.time()
    try:
        for i, fr in enumerate(images(src, debut, longueur, fps, wh)):
            t = i / fps; st["images"] += 1
            gris = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
            petit = cv2.resize(gris, (W // k_s, H // k_s), interpolation=cv2.INTER_AREA).astype(np.float32)
            bx = boites_a(ps, t, fps, W, H)
            m = _masque(bx, W, H); md = cv2.dilate(m, np.ones((9, 9), np.uint8)); libre = md == 0
            if plaque is None: plaque = fr.copy()
            plaque[libre] = fr[libre]; vu[libre] = t; hist.append((t, petit))
            if not bx:
                p.stdin.write(fr.tobytes()); prec = None; continue
            st["avec_texte"] += 1
            out = fr.copy(); toile_img = fr.copy(); trou_img = np.zeros((H, W), bool)
            for comp, (cx0, cy0, cx1, cy1) in _composantes(md):
                zone = _contexte((cx0, cy0, cx1, cy1), W, H); X0, Y0, X1, Y1 = zone
                trou = (m > 0) & comp
                if not trou.any(): continue
                an = _anneau(comp)
                an_s = cv2.resize(an.astype(np.uint8), (W // k_s, H // k_s), interpolation=cv2.INTER_NEAREST) > 0
                def ecart(ref): return float(np.abs(petit[an_s] - ref[an_s]).mean()) if an_s.any() else 99.0
                rempli = source = None
                tv = vu[trou]
                if tv.min() > t - 8.0:
                    h_ref = min(hist, key=lambda h: abs(h[0] - float(np.median(tv))))[1]
                    if ecart(h_ref) < 6.0: rempli = plaque[Y0:Y1, X0:X1].copy(); source = "plaque"
                if rempli is None:
                    for c in reversed(cles):
                        if t - c["t"] > 6.0 or (trou & ~c["trou"]).any(): continue
                        if ecart(c["petit"]) < 6.0:
                            dc = fr[an].reshape(-1, 3).astype(np.float32).mean(0) - c["img"][an].reshape(-1, 3).astype(np.float32).mean(0)
                            rempli = np.clip(c["toile"][Y0:Y1, X0:X1].astype(np.float32) + dc, 0, 255).astype(np.uint8)
                            source = "cle_reprise"
                        break
                if rempli is None:
                    if time.time() - t0 > limite: raise Depasse(f"{time.time() - t0:.0f} s")
                    ta = time.time(); rempli = remplir_zone(remplir, fr, trou, zone); st["s_modele"] += time.time() - ta
                    source = "ia"
                    toile = fr.copy(); toile[Y0:Y1, X0:X1] = rempli
                    cles.append({"toile": toile, "trou": cv2.dilate(trou.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0,
                                 "img": fr.copy(), "petit": petit.copy(), "t": t})
                    del cles[:-6]
                st[source] += 1
                if prec is not None and source != "plaque" and (trou & ~prec["trou"]).sum() < 0.05 * trou.sum():
                    w_prev = max(0.0, min(0.6, 0.6 * (1 - ecart(prec["petit"]) / 8.0)))
                    if w_prev > 0: rempli = cv2.addWeighted(prec["toile"][Y0:Y1, X0:X1], w_prev, rempli, 1 - w_prev, 0)
                sel = trou[Y0:Y1, X0:X1]
                toile_img[Y0:Y1, X0:X1][sel] = rempli[sel]; trou_img |= trou
                a = cv2.GaussianBlur(cv2.dilate(trou.astype(np.uint8) * 255, np.ones((5, 5), np.uint8)), (0, 0), 2.0)[Y0:Y1, X0:X1].astype(np.float32)[..., None] / 255.0
                out[Y0:Y1, X0:X1] = (out[Y0:Y1, X0:X1].astype(np.float32) * (1 - a) + rempli.astype(np.float32) * a).astype(np.uint8)
            prec = {"toile": toile_img, "trou": trou_img, "petit": petit}
            p.stdin.write(out.tobytes())
    except BrokenPipeError:
        raise Depasse("encodage interrompu")
    finally:
        try: p.stdin.close()
        except Exception: pass
        p.wait()
    st["secondes"] = round(time.time() - t0, 1); st["s_modele"] = round(st["s_modele"], 1)
    return st


# ---------------------------------------------------------------- relecture
def restes(dst, longueur, cadres, wh):
    """Texte encore lisible dans les zones effacées, relu à mi-chemin entre deux lectures du repérage (0,125 s, 0,375 s…) :
    c'est là qu'un texte manqué ou mal couvert se verrait. → [(t, texte)]."""
    ocr = _ocr(); vus = []
    if ocr is None: return vus
    for k, fr in enumerate(images(dst, PAS / 2, max(0.05, longueur - PAS / 2), 1.0 / PAS, wh)):
        t = PAS / 2 + k * PAS
        for c in _actifs(cadres, t, marge=0.3):
            X0, Y0, X1, Y1 = c[2:]
            for txt, sc, _b in lire(ocr, np.ascontiguousarray(fr[Y0:Y1, X0:X1]), conf=0.6):
                if sum(ch.isalnum() for ch in txt) >= 2: vus.append((round(t, 2), txt))
    return vus


# ---------------------------------------------------------------- entrée de la fabrique
def nettoyer(src, debut, longueur, zones, dossier, fps=30, remplir=None):
    """Copie de src[debut : debut + longueur] (même taille d'image, `fps` images/s, sans son) où le texte lu dans les
    zones (passages.zones_effacees : [(de, à, x0, y0, l, h)], secondes de l'extrait, fractions de l'image) est remplacé
    par le décor reconstruit. → chemin, ou None (la fabrique garde alors son flou). `remplir` : remplisseur de test."""
    if not ACTIF[0] or not zones: return None
    src = str(src); fs = Path(src)
    try: cle = f"{fs.resolve()}|{fs.stat().st_size}|{int(fs.stat().st_mtime)}|{debut:.2f}|{longueur:.2f}|{fps}|{sorted(zones)}|{VERSION}"
    except OSError: return None
    h = hashlib.sha1(cle.encode()).hexdigest()[:12]
    dst = Path(dossier) / f"efface{VERSION}_{fs.stem[:40]}_{h}.mp4"; fiche = dst.with_suffix(".json")
    if fiche.exists():
        try: r = json.loads(fiche.read_text())
        except ValueError: r = {}
        if r.get("issue") == "efface" and dst.exists(): return str(dst)
        if r.get("issue"): return None
    def fin(issue, **plus):
        r = {"clip": fs.name, "debut": round(float(debut), 2), "issue": issue, **plus}
        JOURNAL.append(r)
        try: fiche.write_text(json.dumps(r, ensure_ascii=False))
        except OSError: pass
        return str(dst) if issue == "efface" else None
    remplir = remplir or modele()
    if remplir is None: return fin("sans modele")
    reste = min(PAR_PLAN, BUDGET[0])
    if reste < 20: return fin("budget epuise")
    W, H = wh = taille(src)
    if W < 16 or H < 16: return fin("taille illisible")
    cadres = _cadres(zones, W, H)
    t0 = time.time()
    lus = lectures(src, debut, longueur, cadres, wh)
    if lus is None: return fin("sans lecteur de texte")
    n_lus = sum(1 for _, b in lus if b)
    if not n_lus: BUDGET[0] -= time.time() - t0; return fin("rien relu")
    ps = pistes(lus)
    avec = sum(1 for i in range(int(longueur * fps)) if boites_a(ps, i / fps, fps, W, H))
    estime = max(3, 0.3 * avec) * APPEL[0] + 0.03 * longueur * fps + 2 * (time.time() - t0)
    if estime > reste:
        BUDGET[0] -= time.time() - t0
        print(f"  effaceur : {avec} images à effacer, ~{estime:.0f} s de calcul estimées > {reste:.0f} s → flou", flush=True)
        return fin("trop long", estime=round(estime), images_texte=avec)
    from .effaceur_gpu import ErreurCarte
    try:
        st = effacer(src, debut, longueur, ps, dst, fps, wh, remplir, max(10.0, reste - (time.time() - t0)))
    except ErreurCarte as e:
        # Aucun fichier partiel n'est éligible. Repli flou sur ce plan, processeur sur les suivants.
        BUDGET[0] -= time.time() - t0
        dst.unlink(missing_ok=True)
        print(f"  effaceur : carte indisponible ({e.motif}) → flou", flush=True)
        return fin("carte indisponible", motif=e.motif)
    except Depasse as e:
        BUDGET[0] -= time.time() - t0; dst.unlink(missing_ok=True)
        print(f"  effaceur : calcul trop long ({e}) → flou", flush=True)
        return fin("trop long")
    if st["ia"]: APPEL[0] = 0.5 * APPEL[0] + 0.5 * st["s_modele"] / st["ia"]
    lu = restes(dst, longueur, cadres, wh)
    BUDGET[0] -= time.time() - t0
    if lu:
        dst.unlink(missing_ok=True)
        print(f"  effaceur : texte encore lisible ({lu[0][1]!r} à {lu[0][0]:g} s) → flou", flush=True)
        return fin("restes", restes=lu[:5], **st)
    print(f"  effaceur : {st['avec_texte']} images nettoyées ({st['plaque']} vrai décor, {st['cle_reprise']} reprises, "
          f"{st['ia']} remplissages IA) en {time.time() - t0:.0f} s ; relecture propre", flush=True)
    return fin("efface", lectures_avec_texte=n_lus, **st)
