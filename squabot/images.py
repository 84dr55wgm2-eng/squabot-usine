"""Images : illustrations générées (Pollinations, sans clé), photos libres (Wikimedia Commons),
profondeur (Depth Anything) pour l'effet 2.5D, et ambiance (poussière, vacillement)."""
import hashlib, json, time, urllib.parse, urllib.request
from pathlib import Path
import numpy as np, cv2
from . import modeles

W, H = 1080, 1920
UA = {"User-Agent": "squabot/0.1 (video bot)"}
_dernier_appel = [0.0]
ATTENTE = 47            # offre gratuite Pollinations : 1 image toutes les 45 s par adresse IP


def _get(url, sortie, essais=4):
    for k in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                data = r.read()
                if r.headers.get_content_type().startswith("image/"):
                    Path(sortie).write_bytes(data); return True
        except urllib.error.HTTPError as e:
            if e.code == 404: return False
        except Exception as e:
            print("  réseau :", e, flush=True)
        time.sleep(20 * (k + 1))
    return False


def illustration(prompt, style, cache, graine=1):
    """Image verticale générée. Mise en cache par prompt."""
    texte = f"{prompt}, {style}"
    f = Path(cache) / f"ill-{hashlib.md5(f'{texte}{graine}'.encode()).hexdigest()[:12]}.jpg"
    if f.exists(): return str(f)
    attente = _dernier_appel[0] + ATTENTE - time.time()
    if attente > 0: time.sleep(attente)
    url = (f"https://image.pollinations.ai/prompt/{urllib.parse.quote(texte[:900])}"
           f"?width=768&height=1365&nologo=true&seed={graine}&model=flux")
    print(f"  illustration : {prompt[:70]}…", flush=True)
    ok = _get(url, f)
    _dernier_appel[0] = time.time()
    return str(f) if ok else None


def photo_commons(nom_fichier, cache):
    """Photo libre de Wikimedia Commons par nom exact de fichier (miniature 960 px)."""
    n = nom_fichier.removeprefix("File:").replace(" ", "_")
    f = Path(cache) / f"ph-{hashlib.md5(n.encode()).hexdigest()[:12]}.jpg"
    if f.exists(): return str(f)
    h = hashlib.md5(n.encode()).hexdigest(); q = urllib.parse.quote(n)
    for largeur in (960, 1280):
        url = f"https://upload.wikimedia.org/wikipedia/commons/thumb/{h[0]}/{h[:2]}/{q}/{largeur}px-{q}"
        if _get(url, f, 3): return str(f)
        time.sleep(5)
    return None


def photo_kg(nom, cache):
    """Photo officielle d'une personne, d'un club, d'un lieu connu via le Knowledge Graph de Google (gratuit, clé
    YOUTUBE_API_KEY). Ne renvoie une photo que si l'entité trouvée porte bien ce nom : jamais un inconnu."""
    import os, json, re
    cle = (os.environ.get("YOUTUBE_API_KEY") or "").strip()
    if not cle or not nom: return None, None
    url = "https://kgsearch.googleapis.com/v1/entities:search?" + urllib.parse.urlencode(
        {"query": nom, "key": cle, "limit": 3, "languages": "fr,en"})
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            items = json.load(r).get("itemListElement", [])
    except Exception as e:
        print("  knowledge graph :", e, flush=True); return None, None
    mots = [m for m in re.findall(r"\w{3,}", nom.lower()) if not m.isdigit()]
    for it in items:
        res = it.get("result", {}); img = (res.get("image") or {}).get("contentUrl")
        nom_kg = (res.get("name") or "").lower()
        if not img or not mots or not all(m in nom_kg for m in mots[:2]): continue
        f = Path(cache) / f"kg-{hashlib.md5(img.encode()).hexdigest()[:12]}.jpg"
        if f.exists() or _get(img, f, 2):
            return str(f), f"{res.get('name')} (Knowledge Graph : {img})"
    return None, None


def chercher_photos(requete, n=6):
    """Noms de fichiers Wikimedia Commons pour une recherche (photos et peintures, assez grandes)."""
    p = dict(action="query", format="json", generator="search", gsrnamespace=6, gsrsearch=f"{requete} filetype:bitmap",
             gsrlimit=n * 2, prop="imageinfo", iiprop="size|mime")
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(p)
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                pages = json.load(r).get("query", {}).get("pages", {})
            out = []
            for pg in sorted(pages.values(), key=lambda x: x.get("index", 0)):
                ii = (pg.get("imageinfo") or [{}])[0]
                if ii.get("mime") in ("image/jpeg", "image/png") and ii.get("width", 0) >= 700:
                    out.append(pg["title"].removeprefix("File:"))
            return out[:n]
        except Exception as e:
            print("  recherche photos :", e, flush=True); time.sleep(10 * (k + 1))
    return []


# ---------- banques libres (vraies photos et vidéos) ----------
def _json(url, entetes=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(entetes or {})}), timeout=60) as r:
        return json.load(r)


def _telecharger(url, sortie):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
        Path(sortie).write_bytes(r.read())
    return str(sortie)


def stock_video(requete, cache, deja=(), duree_min=4):
    """Vidéo libre Pexels (licence Pexels : usage commercial, sans attribution obligatoire), verticale si possible.
    Clé gratuite dans PEXELS_KEY. Renvoie (mp4, crédit) ou (None, None)."""
    import os
    cle = os.environ.get("PEXELS_KEY")
    if not cle: return None, None
    try:
        d = _json("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
            {"query": requete, "per_page": 12, "orientation": "portrait", "size": "medium"}), {"Authorization": cle})
        vids = d.get("videos") or _json("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
            {"query": requete, "per_page": 12}), {"Authorization": cle}).get("videos", [])
    except Exception as e:
        print("  pexels :", e, flush=True); return None, None
    for v in vids:
        if v["id"] in deja or v.get("duration", 0) < duree_min: continue
        fichiers = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and (f.get("height") or 0) >= 720]
        if not fichiers: continue
        f = min(fichiers, key=lambda f: abs((f.get("height") or 0) - 1920) + abs((f.get("width") or 0) - 1080))
        sortie = Path(cache) / f"pexels-{v['id']}.mp4"
        try:
            if not sortie.exists(): _telecharger(f["link"], sortie)
        except Exception as e:
            print("  pexels :", e, flush=True); continue
        return str(sortie), (v["id"], f"Pexels · {v.get('user', {}).get('name', '')}".strip(" ·"))
    return None, None


def stock_photo(requete, cache, deja=()):
    """Photo libre : Pexels si une clé existe, sinon Openverse (licences CC commerciales, sans clé).
    Renvoie (fichier, (identifiant, crédit)) ou (None, None)."""
    import os
    cle = os.environ.get("PEXELS_KEY")
    if cle:
        try:
            d = _json("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
                {"query": requete, "per_page": 10, "orientation": "portrait"}), {"Authorization": cle})
            for ph in d.get("photos", []):
                if ph["id"] in deja: continue
                f = Path(cache) / f"pexels-ph-{ph['id']}.jpg"
                if not f.exists(): _telecharger(ph["src"]["large2x"], f)
                return str(f), (ph["id"], f"Pexels · {ph.get('photographer', '')}".strip(" ·"))
        except Exception as e:
            print("  pexels photos :", e, flush=True)
    try:
        d = _json("https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
            {"q": requete, "page_size": 20, "license_type": "commercial,modification", "mature": "false"}))
        for r in sorted(d.get("results", []), key=lambda r: -(r.get("height") or 0) / max(1, r.get("width") or 1)):
            if r["id"] in deja or min(r.get("width") or 0, r.get("height") or 0) < 700: continue
            f = Path(cache) / f"ov-{r['id'][:12]}.jpg"
            if not f.exists() and not _get(r["url"], f, 2): continue
            return str(f), (r["id"], f"{r.get('creator') or 'Openverse'} · CC {r.get('license', '').upper()}")
    except Exception as e:
        print("  openverse :", e, flush=True)
    return None, None


# ---------- traitement ----------
_sess = []


def profondeur(img):
    if not _sess:
        import onnxruntime as ort
        _sess.append(ort.InferenceSession(modeles.chemin("depth.onnx"), providers=["CPUExecutionProvider"]))
    s = _sess[0]
    x = cv2.resize(img, (518, 924)).astype(np.float32) / 255
    x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    d = s.run(None, {s.get_inputs()[0].name: x})[0][0]
    d = (d - d.min()) / (d.max() - d.min() + 1e-6)
    return cv2.GaussianBlur(cv2.resize(d, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_CUBIC), (0, 0), 6)


TEINTES = {  # (ombres, lumières, force)
    "sepia": ((20, 14, 8), (240, 225, 195), 0.30),
    "noir": ((6, 8, 12), (225, 232, 240), 0.55),
    "neon": ((10, 4, 30), (200, 240, 255), 0.15),
    "chaud": ((24, 10, 6), (255, 230, 200), 0.20),
    "froid": ((4, 10, 14), (200, 225, 230), 0.45),
}


def preparer(chemin, teinte="sepia", generee=True, recadrage=None):
    """Rogne (logo Pollinations en bas), remplit 1080x1920, unifie les couleurs, calcule la profondeur."""
    im = cv2.cvtColor(cv2.imread(chemin), cv2.COLOR_BGR2RGB)
    # 01/12 (créateur) : l'image telle quelle. Plus d'agrandissement par IA (artefacts), plus d'accentuation ni de teinte.
    h, w = im.shape[:2]
    l, t, r, b = recadrage or ((0.0, 0.0, 0.0, 0.045) if generee else (0, 0, 0, 0))
    im = im[int(h * t):int(h * (1 - b)), int(w * l):int(w * (1 - r))]
    if generee or im.shape[0] / im.shape[1] >= 1.35:      # image déjà verticale : plein cadre
        s = max(W / im.shape[1], H / im.shape[0])
        im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)), interpolation=cv2.INTER_LANCZOS4)
        y0, x0 = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
        im = im[y0:y0 + H, x0:x0 + W]
    else:                                                 # photo horizontale : entière, bandes noires (comme les clips)
        s = min(W / im.shape[1], H / im.shape[0])
        im = cv2.resize(im, (round(im.shape[1] * s), round(im.shape[0] * s)),
                        interpolation=cv2.INTER_LANCZOS4 if s > 1 else cv2.INTER_AREA)
        fond = np.zeros((H, W, 3), np.uint8); y0, x0 = (H - im.shape[0]) // 2, (W - im.shape[1]) // 2
        fond[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im; im = fond
    return im, profondeur(im)


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
CAMERAS = {  # zoom (début, fin), glissement x, glissement y
    "avance": ((1.04, 1.20), (0, 0), (0, 0)),
    "recule": ((1.22, 1.04), (0, 0), (0, 0)),
    "gauche": ((1.10, 1.14), (50, -50), (0, 0)),
    "droite": ((1.10, 1.14), (-50, 50), (0, 0)),
    "monte": ((1.08, 1.16), (0, 0), (40, -40)),
    "fixe": ((1.06, 1.08), (0, 0), (0, 0)),
}


def camera(img, dep, p, mouvement="avance", focus=0.5, focus_x=0.5, zoom=1.0):
    """p : avancement 0..1. Les zones proches bougent plus que le fond (parallaxe).
    zoom > 1 : gros plan centré sur (focus_x, focus)."""
    p = min(1.0, max(0.0, float(p)))
    dep = 0.5            # 01/12 : plus de parallaxe (les zones « proches » se déchiraient) : l'image bouge d'un bloc
    (z0, z1), (x0, x1), (y0, y1) = CAMERAS.get(mouvement, CAMERAS["avance"])
    e = p * p * (3 - 2 * p)
    z = (z0 + (z1 - z0) * e) * zoom; dx = x0 + (x1 - x0) * e; dy = y0 + (y1 - y0) * e
    s = 1 + (z - 1) * (0.55 + 0.9 * dep) if zoom == 1.0 else z * (1 + (z1 - z0) * e * 0.6 * dep)
    zm = max(1.0, float(np.max(z)))
    cx = float(np.clip(W * focus_x, W / (2 * zm), W - W / (2 * zm)))
    cy = float(np.clip(H * focus, H / (2 * zm), H - H / (2 * zm)))
    mx = cx + (xx - W / 2) / s - dx * dep
    my = cy + (yy - H / 2) / s - dy * dep
    if zoom == 1.0:
        mx = W / 2 + (xx - W / 2) / s - dx * dep
        my = H * focus + (yy - H * focus) / s - dy * dep
    return cv2.remap(img, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def point_fort(dep):
    """Centre de la zone la plus proche (souvent le sujet), en fractions (x, y), gardé loin des bords."""
    seuil = np.quantile(dep, 0.92)
    ys, xs = np.nonzero(dep >= seuil)
    if len(xs) == 0: return 0.5, 0.45
    return float(np.clip(xs.mean() / W, 0.3, 0.7)), float(np.clip(ys.mean() / H, 0.3, 0.65))


_rng = np.random.default_rng(3)
POUSSIERE = _rng.random((140, 4))


def ambiance(frame, t, poussiere=1.0, vacillement=0.04):
    return frame         # 01/12 (créateur) : ni poussière ni scintillement, l'image reste nette
    f = frame.astype(np.float32) * (1 + vacillement * (np.sin(t * 7.3) * 0.5 + np.sin(t * 17.1) * 0.3))
    if poussiere:
        lay = np.zeros((H, W), np.float32)
        lum = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        for x, y, sz, sp in POUSSIERE:
            cv2.circle(lay, (int((x * W + 40 * np.sin(t * 0.4 + y * 9)) % W), int((y * H - t * (20 + 50 * sp)) % H)),
                       1 + int(sz * 3), 1.0, -1, cv2.LINE_AA)
        f += (cv2.GaussianBlur(lay, (0, 0), 1.6) * (0.25 + 1.2 * lum) * 90 * poussiere)[..., None] * [1.0, 0.92, 0.75]
    return np.clip(f, 0, 255).astype(np.uint8)
