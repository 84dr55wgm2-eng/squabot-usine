"""Miniature 1280x720 : deux images côte à côte, un titre court en haut, un tampon."""
from PIL import Image, ImageDraw, ImageOps
from .rendu import police, hexa, ajuste


def fabriquer(sortie, gauche, droite, titre, tampon, couleurs):
    W, H = 1280, 720
    fond, accent, orr = hexa(couleurs["fond"]), hexa(couleurs["accent"]), hexa(couleurs["or"])
    im = Image.new("RGB", (W, H), fond)
    imgs = [p for p in (gauche, droite) if p]
    if len(imgs) == 1:
        im.paste(ImageOps.fit(Image.open(imgs[0]).convert("RGB"), (W, H - 112), centering=(0.5, 0.3)), (0, 112))
    else:
        for i, p in enumerate(imgs[:2]):
            im.paste(ImageOps.fit(Image.open(p).convert("RGB"), (640, H - 112), centering=(0.5, 0.3)), (i * 640, 112))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 112), fill=fond)
    if len(imgs) > 1: d.line((640, 112, 640, H), fill=fond, width=10)
    d.text((W / 2, 58), titre.upper(), font=ajuste(titre.upper(), "noir", 82, 1200), fill=orr, anchor="mm")
    if tampon:
        f = ajuste(tampon.upper(), "noir", 140, 520)
        tw = int(f.getlength(tampon.upper())) + 80
        st = Image.new("RGBA", (tw, 190), (0, 0, 0, 0)); s = ImageDraw.Draw(st)
        s.rounded_rectangle((8, 8, tw - 8, 182), 16, outline=accent + (255,), width=12)
        s.text((tw / 2, 98), tampon.upper(), font=f, fill=accent + (255,), anchor="mm")
        st = st.rotate(-12, expand=True, resample=Image.BICUBIC)
        im.paste(st, (W - st.width - 40, H - st.height - 30), st)
    im.save(sortie, quality=92)


def note_image(chemin):
    """Netteté (variance du laplacien) × couleurs vives (indice de Hasler-Süsstrunk), sur une image réduite."""
    import numpy as np
    a = np.asarray(Image.open(chemin).convert("RGB").resize((270, 480)), dtype=np.float32)
    g = a.mean(axis=2)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]).var()
    rg, yb = a[..., 0] - a[..., 1], 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    couleur = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    lum = g.mean()
    sombre = 0.4 if lum < 45 or lum > 225 else 1.0            # image presque noire ou blanche : pénalisée
    return float(min(lap, 2500) ** 0.5 * (1 + couleur / 40) * sombre)


VISAGE = {}             # image → plus grande surface de visage vue (fraction de l'image)
PETIT_SUJET = 0.28      # part de la hauteur sous laquelle un être vivant est « vu de loin »


def detail_fin(image):
    """11/12 (miniature Ronaldo regardée en grand : joueurs filmés de loin, agrandis jusqu'à la bouillie). La netteté RÉELLE
    d'une image déjà agrandie : ce qu'elle perd quand on la réduit de moitié puis qu'on la ré-agrandit. Une image tirée d'un
    petit clip ne perd presque rien (≈ 0,5), un vrai gros plan net perd beaucoup (≥ 2). → nombre, 1 = moyen."""
    import numpy as np
    im = (image if hasattr(image, "convert") else Image.open(image)).convert("L").resize((1080, 1920), Image.BOX)
    g = np.asarray(im, dtype=np.float32)
    p = np.asarray(im.resize((540, 960), Image.BOX).resize((1080, 1920), Image.BILINEAR), dtype=np.float32)
    return float(np.abs(g - p).mean())


def sujet_en_grand(chemin):
    """11/12 (miniatures regardées en grand : un plateau télé entre deux bandes floues, un terrain vide vu de loin) :
    ce qui fait cliquer est un VISAGE ou un sujet en gros plan, plein cadre. → multiplicateur de la note :
    visage (jusqu'à ×2,2), sinon personne ou animal en grand (jusqu'à ×1,5) ; image en bandes floues (clip horizontal
    posé au milieu) ×0,5. Sans détecteur : 1."""
    import numpy as np
    k = 1.0
    try:
        a = np.asarray(Image.open(chemin).convert("L").resize((270, 480)), dtype=np.float32)
        def net(z): return float((-4 * z[1:-1, 1:-1] + z[:-2, 1:-1] + z[2:, 1:-1] + z[1:-1, :-2] + z[1:-1, 2:]).var())
        haut, milieu, bas = net(a[:130]), net(a[170:310]), net(a[350:])
        if milieu > 60 and haut < 0.12 * milieu and bas < 0.12 * milieu: k *= 0.5
    except Exception: pass
    try:
        import cv2
        from . import suivi
        im = cv2.imread(str(chemin))
        vs = suivi.visages(im) or []
        ds = [d for d in suivi.detecter(im, 0.35) if int(d[5]) in suivi.VIVANTS]
        # 11/12 (miniature Ronaldo v4 regardée en grand : encore un plan de loin, joueurs minuscules) : des êtres vivants
        # tous PETITS (aucun ne fait 28 % de la hauteur) et aucun vrai visage = un plan large, jamais une miniature
        grand = max((d[3] - d[1] for d in ds), default=0.0)
        g = max((v[2] * v[3] for v in vs), default=0.0)
        VISAGE[str(chemin)] = g
        if ds and grand < PETIT_SUJET and g < 0.004: return k * 0.3
        # 11/12 (Ronaldo v5, miniature regardée en grand : un joueur de dos, flou, coupé par le bord gauche, de la pelouse) :
        # sans visage, un sujet principal coupé par un bord de côté n'est pas un gros plan, c'est un bout de quelqu'un
        if ds and g < 0.004:
            d = max(ds, key=lambda d: (d[2] - d[0]) * (d[3] - d[1]))
            if d[0] < 0.02 or d[2] > 0.98: return k * 0.4
        if vs:
            # la plus grande surface de visage (fraction de l'image) : 3 % de l'image = déjà un gros plan sur un Short
            return k * (1.2 + min(1.0, g / 0.03))
        if ds: k *= 1 + min(0.5, max((d[2] - d[0]) * (d[3] - d[1]) for d in ds) / 0.5)
    except Exception: pass
    return k


def images_cles(mp4, plans, dossier, n=10):
    """Une image au milieu de chaque plan (hors fin d'appel à l'action), extraite d'une vidéo SANS textes."""
    import subprocess
    from pathlib import Path
    out, d = [], Path(dossier) / "cache" / "mini"
    d.mkdir(parents=True, exist_ok=True)
    ps = [p for p in plans if p.get("_fin") and p.get("_debut") is not None][:-1] or plans
    pas = max(1, len(ps) // n)
    instants = [(p["_debut"] + (p["_fin"] - p["_debut"]) * q) for p in ps[::pas][:n] for q in (0.25, 0.5, 0.75)]
    for k, t in enumerate(instants):
        f = d / f"c{k:02d}.jpg"
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(mp4),
                            "-frames:v", "1", "-q:v", "2", str(f)])
        if r.returncode == 0 and f.exists():
            g = d / f"c{k:02d}b.jpg"                          # 0,3 s plus tard : une transition ou un flou bouge beaucoup
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t + 0.3:.2f}", "-i", str(mp4),
                            "-frames:v", "1", "-q:v", "4", str(g)])
            STABLE[str(f)] = _stabilite(f, g) if g.exists() else 1.0
            out.append(f)
    return out


STABLE = {}


def _stabilite(a, b):
    import numpy as np
    x = np.asarray(Image.open(a).convert("L").resize((90, 160)), dtype=np.float32)
    y = np.asarray(Image.open(b).convert("L").resize((90, 160)), dtype=np.float32)
    return float(max(0.0, 1 - np.abs(x - y).mean() / 40))


def meilleure_image(images):
    """L'image qui fera la miniature : nette, colorée, stable, sujet en grand ; celles du début (l'accroche) favorisées."""
    return classer(images)[0]


def classer(images):
    """Les images candidates, de la meilleure à la moins bonne (même note que `meilleure_image`)."""
    n = len(images)
    grand = {str(f): sujet_en_grand(f) for f in images}
    # dès qu'une image candidate montre un vrai visage, celles qui n'en montrent pas passent derrière (×0,4)
    avec = any(VISAGE.get(str(f), 0) >= 0.004 for f in images)
    return sorted(images, reverse=True, key=lambda f: note_image(f) * STABLE.get(str(f), 1.0) ** 2 * grand[str(f)] * min(1.3, max(0.3, detail_fin(f)))
                  * (0.4 if avec and VISAGE.get(str(f), 0) < 0.004 else 1.0)
                  * (1.3 if images.index(f) < max(1, n * 0.4) else 1.0))


def verticale(sortie, images, titre, couleurs):
    """Miniature d'un Short (1080×1920) : la meilleure image plein cadre, 3 mots énormes en haut, contour noir.
    Choix de l'image : netteté × couleurs (note_image). Renvoie le chemin de l'image choisie."""
    W, H = 1080, 1920
    n = len(images)                                           # les images du début (l'accroche) sont favorisées
    meilleure = max(images, key=lambda f: note_image(f) * STABLE.get(str(f), 1.0) ** 2 * sujet_en_grand(f)
                    * (1.3 if images.index(f) < max(1, n * 0.4) else 1.0))
    im = ImageOps.fit(Image.open(meilleure).convert("RGB"), (W, H), centering=(0.5, 0.45))
    d = ImageDraw.Draw(im)
    mots = []
    for m in (titre or "").upper().split():                   # « ? », « ! » restent collés au mot d'avant
        if mots and not any(c.isalnum() for c in m): mots[-1] += " " + m
        else: mots.append(m)
    lignes = [" ".join(mots[i:i + 2]) for i in range(0, len(mots), 2)][:3] if len(mots) > 2 else [" ".join(mots)]
    y = 300
    for l in lignes:
        f = ajuste(l, "noir", 190 if len(lignes) < 3 else 150, 980)
        d.text((W / 2, y), l, font=f, fill=hexa(couleurs.get("or", "#FFD23F")), anchor="mm",
               stroke_width=14, stroke_fill=(0, 0, 0))
        y += int(f.size * 1.08)
    im.save(sortie, quality=92)
    return meilleure
