"""Appel à l'action : UNE seule action par vidéo, tirée au hasard (créateur, 04/12).
abonne-toi | like | commente | partage ; au milieu (dans un creux du récit) ou à la fin ; dit par la voix ou seulement
affiché. Le rédacteur reçoit le tirage (consigne) ; le moteur pose un seul bouton au bon moment (ffmpeg)."""
import random, re, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from .rendu import police, W

ROUGE = (255, 32, 64)
# action : (poids, libellé du bouton, motif qui la repère dans la voix, exemple pour le rédacteur)
ACTIONS = {
    "abonne": (.40, "S'ABONNER", r"abonne", "« Abonne-toi, la suite arrive. »"),
    "like": (.25, "LIKE", r"\blike|pouce", "« Lâche un like si t'aurais fait pareil. »"),
    "commente": (.20, "COMMENTE", r"comment", "« Dis-moi en commentaire : toi, t'aurais fait quoi ? »"),
    "partage": (.15, "PARTAGE", r"partage|envoie", "« Envoie ça à quelqu'un qui doit le voir. »"),
}


def tirer(rng=None):
    r = rng or random
    action = r.choices(list(ACTIONS), weights=[a[0] for a in ACTIONS.values()])[0]
    # 14/12 (créateur, option de Gemini) : jamais dit à voix haute ; le bouton s'anime seul, la fin pose une question
    return {"action": action, "dit": False, "ou": "milieu" if r.random() < .45 else "fin"}


def consigne(t):
    verbe, ex = ACTIONS[t["action"]][1].lower(), ACTIONS[t["action"]][3]
    if not t["dit"]:
        return ("Appel à l'action : AUCUN dans le texte (ni abonne-toi, ni like, ni commente, ni partage) ; un bouton s'anime "
                "seul à l'écran, en silence. La dernière phrase est une question directe au spectateur qui lance le débat, liée "
                "au sujet (un choix tranché : « Mbappé ou Haaland, tu prends qui ? »), jamais une formule d'abonnement.")
    ou = ("au MILIEU du script (entre 40 et 70 %), dans un creux du récit, puis l'histoire reprend ; la fin reste la chute"
          if t["ou"] == "milieu" else "à la FIN, juste après la chute")
    return (f"Appel à l'action : UNE seule phrase courte {ou}, avec UNE seule action : « {verbe} », liée au sujet (ex. {ex}). "
            "Jamais d'autre action dans la vidéo (pas d'« abonne-toi, like et commente » enchaînés), jamais dans le premier quart.")


def _icone(d, action, x, y, s, c):
    if action == "abonne":                       # cloche
        d.pieslice((x, y, x + s, y + s * 1.25), 180, 360, fill=c)
        d.rectangle((x, y + s * .6, x + s, y + s * .95), fill=c)
        d.rectangle((x - s * .12, y + s * .92, x + s * 1.12, y + s * 1.04), fill=c)
        d.ellipse((x + s * .38, y + s * 1.04, x + s * .62, y + s * 1.24), fill=c)
    elif action == "like":                       # cœur
        r = s * .29
        d.ellipse((x, y + s * .08, x + 2 * r, y + s * .08 + 2 * r), fill=c)
        d.ellipse((x + s - 2 * r, y + s * .08, x + s, y + s * .08 + 2 * r), fill=c)
        d.polygon([(x + s * .02, y + s * .45), (x + s * .98, y + s * .45), (x + s / 2, y + s * 1.05)], fill=c)
    elif action == "commente":                   # bulle
        d.rounded_rectangle((x, y + s * .05, x + s, y + s * .8), s * .22, fill=c)
        d.polygon([(x + s * .22, y + s * .7), (x + s * .5, y + s * .7), (x + s * .18, y + s * 1.05)], fill=c)
    else:                                        # flèche de partage
        d.polygon([(x + s * .55, y), (x + s, y + s * .45), (x + s * .55, y + s * .9), (x + s * .55, y + s * .65),
                   (x, y + s * .8), (x + s * .12, y + s * .3), (x + s * .55, y + s * .25)], fill=c)


def image_appel(chemin, action="abonne"):
    """PNG transparent : UN bouton (pilule) pour l'action tirée."""
    texte = ACTIONS[action][1]; f = police("noir", 64)
    tw = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(texte, font=f))
    bw, bh, ic = tw + 64 + 96, 128, 58
    im = Image.new("RGBA", (bw + 24, bh + 30), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    fond, encre = (ROUGE, (255, 255, 255)) if action == "abonne" else ((255, 255, 255), (16, 16, 20))
    icone = (255, 255, 255) if action == "abonne" else (ROUGE if action == "like" else (16, 16, 20))
    d.rounded_rectangle((12, 20, 12 + bw, 20 + bh), bh // 2, fill=(0, 0, 0, 90))          # ombre nette
    d.rounded_rectangle((12, 8, 12 + bw, 8 + bh), bh // 2, fill=fond + (255,))
    _icone(d, action, 12 + 44, 8 + bh // 2 - ic // 2 - 2, ic, icone + (255,))
    d.text((12 + 44 + ic + 26, 8 + bh // 2), texte, font=f, fill=encre, anchor="lm")
    im.save(chemin)
    return im.size


# ---------------------------------------------------------------- bouton animé (04/12, créateur : « des boutons plus animés »)
# Inspiré de Sakuga VFX (finktheartist/sakuga-vfx, MIT) : écrasement à l'appui, image inversée d'un instant, éclat d'impact
# derrière, rebond sur ressort. Dessiné image par image (PIL), posé par ffmpeg avec un « clic ».
import math

APRES = {"abonne": "ABONNÉ", "like": "LIKÉ", "commente": "COMMENTE", "partage": "PARTAGÉ"}
CW, CH = 1000, 560                       # toile du calque (le bouton au centre, l'éclat autour)
T_APPUI = 0.95                            # instant de l'appui (s après l'apparition)


def _ressort(t, f=7.0, amort=5.5):
    """0 → 1 avec dépassement (ressort amorti)."""
    return 1 - math.exp(-amort * t) * math.cos(f * t) if t > 0 else 0.0


def _bouton(action, etat, inverse=False):
    """Image RGBA du bouton seul. etat 0 = avant l'appui, 1 = après."""
    texte = (APRES if etat else ACTIONS)[action] if etat else ACTIONS[action][1]
    if etat and action == "abonne": texte = "ABONNÉ"
    f = police("noir", 64)
    tw = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(texte, font=f))
    ic = 58; bw, bh = tw + 64 + 96 + (60 if etat else 0), 128
    im = Image.new("RGBA", (bw + 24, bh + 30), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if action == "abonne": fond, encre = ((70, 70, 78) if etat else ROUGE), (255, 255, 255)
    elif action == "like" and etat: fond, encre = ROUGE, (255, 255, 255)
    else: fond, encre = (255, 255, 255), (16, 16, 20)
    if inverse: fond, encre = encre, fond
    icone = (255, 255, 255) if fond != (255, 255, 255) else (ROUGE if action == "like" else (16, 16, 20))
    d.rounded_rectangle((12, 20, 12 + bw, 20 + bh), bh // 2, fill=(0, 0, 0, 110))
    d.rounded_rectangle((12, 8, 12 + bw, 8 + bh), bh // 2, fill=fond + (255,))
    _icone(d, action, 12 + 44, 8 + bh // 2 - ic // 2 - 2, ic, icone + (255,))
    d.text((12 + 44 + ic + 26, 8 + bh // 2), texte, font=f, fill=encre, anchor="lm")
    if etat:                                     # coche « c'est fait »
        x = 12 + 44 + ic + 26 + tw + 22; y = 8 + bh // 2
        d.line([(x, y), (x + 14, y + 14), (x + 40, y - 18)], fill=encre + (255,), width=9, joint="curve")
    return im


def _eclat(d, cx, cy, k, couleur=(255, 229, 0)):
    """Éclat d'impact : étoile à pointes + traits de vitesse, k = 0..1 depuis l'appui."""
    if k <= 0 or k >= 1: return
    a = 255 if k < 0.35 else int(255 * (1 - (k - .35) / .65) ** 1.5)
    r1, r2 = 150 + 330 * _ressort(k * 1.2, 4, 6), 90 + 170 * k
    pts = []
    for i in range(24):
        ang = i * math.pi / 12 + 0.1
        r = r1 if i % 2 == 0 else r2
        pts.append((cx + r * math.cos(ang), cy + 0.55 * r * math.sin(ang)))
    d.polygon(pts, fill=couleur + (a,), outline=(255, 255, 255, a), width=6)
    if k < 0.25:                                 # éclair blanc au cœur de l'impact
        rr = 120 + 200 * k; d.ellipse((cx - rr, cy - .55 * rr, cx + rr, cy + .55 * rr), fill=(255, 255, 255, int(255 * (1 - k / .25))))
    for i in range(16):                          # traits de vitesse
        ang = i * math.pi / 8 + 0.3
        ra, rb = 220 + 260 * k, 300 + 300 * k
        d.line([(cx + ra * math.cos(ang), cy + .6 * ra * math.sin(ang)), (cx + rb * math.cos(ang), cy + .6 * rb * math.sin(ang))],
               fill=(255, 255, 255, a), width=7)


def _particules(d, action, cx, cy, k, graine=3):
    """Ce qui jaillit du bouton : cœurs (like), notes de cloche (abonne), points (commente), flèches (partage)."""
    if k <= 0 or k >= 1: return
    import random
    r = random.Random(graine); a = int(255 * (1 - k))
    for i in range(10):
        ang = -math.pi / 2 + r.uniform(-1.3, 1.3); v = r.uniform(260, 520)
        x, y = cx + math.cos(ang) * v * k, cy + math.sin(ang) * v * k + 380 * k * k
        s = r.uniform(26, 44) * (1 - .4 * k)
        c = {"like": ROUGE, "abonne": (255, 229, 0), "commente": (60, 200, 255), "partage": (120, 255, 140)}[action]
        if action == "like": _icone(d, "like", x - s / 2, y - s / 2, s, c + (a,))
        elif action == "partage": _icone(d, "partage", x - s / 2, y - s / 2, s, c + (a,))
        else: d.ellipse((x - s / 3, y - s / 3, x + s / 3, y + s / 3), fill=c + (a,))


def _main(d, x, y, a=255, onde=-1.0):
    """Doigt stylisé (gros rond + ombre) qui vient appuyer ; `onde` 0..1 : cercle qui s'élargit à l'appui."""
    if 0 <= onde < 1:
        r = 50 + 120 * onde; d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 255, 255, int(255 * (1 - onde))), width=8)
    d.ellipse((x - 44, y - 34, x + 52, y + 56), fill=(0, 0, 0, a // 3))
    d.ellipse((x - 48, y - 48, x + 48, y + 48), fill=(255, 255, 255, a), outline=(20, 20, 24, a), width=7)


def image_anim(action, t, duree, fin_video=False, eclat=(255, 229, 0)):
    """Image RGBA (CW x CH) du calque animé à l'instant t (s depuis l'apparition). `eclat` : couleur de l'impact."""
    im = Image.new("RGBA", (CW, CH), (0, 0, 0, 0)); d = ImageDraw.Draw(im, "RGBA")
    cx, cy = CW // 2, CH // 2 + 40
    k = t - T_APPUI
    etat = 1 if k >= 0.03 else 0
    _eclat(d, cx, cy, k / 0.55 if k >= 0 else -1, eclat)
    b = _bouton(action, etat, inverse=0 <= k < 0.05)
    # échelle : arrivée sur ressort, écrasement à l'appui, rebond après, sortie (sauf en fin de vidéo)
    s = _ressort(t * 1.6, 9, 6) if t < T_APPUI else 1.0
    sx = sy = s
    if -0.12 <= k < 0: sx, sy = 1 + 0.1 * (k + .12) / .12, 1 - 0.16 * (k + .12) / .12
    elif k >= 0: rb = 1 + 0.18 * math.exp(-6 * k) * math.cos(14 * k); sx, sy = rb, 2 - rb
    sortie = duree - t
    if not fin_video and sortie < 0.3: sx = sy = max(0.01, sx * sortie / 0.3)
    if action == "abonne" and etat:              # la cloche sonne : le bouton oscille un peu
        ang = 9 * math.exp(-3 * k) * math.sin(22 * k)
    else: ang = 0
    w, h = max(1, int(b.width * sx)), max(1, int(b.height * sy))
    bb = b.resize((w, h), Image.LANCZOS)
    if ang: bb = bb.rotate(ang, resample=Image.BICUBIC, expand=True)
    im.alpha_composite(bb, (cx - bb.width // 2, cy - bb.height // 2))
    _particules(d, action, cx, cy - 40, k / 0.9 if k >= 0 else -1)
    if 0.45 <= t < T_APPUI + 0.35:              # le doigt arrive en bas à droite, appuie, repart
        if t < T_APPUI: u = min(1, (t - .45) / (T_APPUI - .45)); u = 1 - (1 - u) ** 3
        else: u = max(0, 1 - (t - T_APPUI) / .35)
        x = cx + 90 + (1 - u) * 260; y = cy + 30 + (1 - u) * 240
        if -0.12 <= k < 0.05: y += 10
        _main(d, x, y, int(255 * min(1, u * 1.5)), k / .3 if k >= 0 else -1)
    return im


def _moment(t, mots, d):
    """(début, fin) d'affichage du bouton. PORTES-VISIBLES-1912@1 (Squa, 19/12) : jamais avant les 3 dernières secondes."""
    return max(0.0, d - 3.0), d


def _moment_ancien(t, mots, d):
    """Avant le 19/12 : au milieu ou quand la voix le disait (gardé pour mémoire, plus appelé)."""
    mots = [m for m in (mots or []) if m.get("w")]
    if t["dit"]:                                 # au moment où la voix le dit
        motif = re.compile(ACTIONS[t["action"]][2], re.I)
        dits = [m for m in mots if motif.search(m["w"]) and m["s"] > d * .25]
        if dits: a = max(0, dits[-1]["s"] - .15); return a, min(d, a + 2.6)
    if t["ou"] == "milieu":                      # creux de la voix entre 35 et 75 % de la vidéo
        creux = [(mots[k + 1]["s"] - m["e"], m["e"]) for k, m in enumerate(mots[:-1]) if d * .35 < m["e"] < d * .75]
        if creux:
            _, a = max(creux); return a, min(d - 3, a + 2.4)
    return d - 3.0, d


def _deja_dit(v):
    """Vidéo écrite avant le tirage : le bouton suit la première action que la voix dit déjà."""
    s = (v or {}).get("script") or ""
    trouves = [(m.start(), a) for a, x in ACTIONS.items() for m in [re.search(x[2], s, re.I)] if m and m.start() > len(s) * .25]
    return {"action": min(trouves)[1], "dit": True, "ou": "fin"} if trouves else None


ECLATS = ["#FFE500", "#FFFFFF", "#2EE6FF", "#FF3DAE"]      # jaune, blanc, cyan, rose : couleurs d'impact franches


def _couleur_eclat(mp4, t):
    """Couleur de l'impact qui tranche avec le fond sous le bouton (jamais jaune sur un maillot jaune)."""
    try:
        import numpy as np
        from .habillage_html import _ecart, _rgb
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1",
                            "-vf", f"crop={W}:500:0:{int(1920 * .66) - 250},scale=54:25", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True)
        moy = np.frombuffer(r.stdout, np.uint8).reshape(-1, 3).mean(0)
        fond = tuple(int(x) for x in moy)
        c = max(ECLATS, key=lambda h: _ecart(_rgb(h), fond)).lstrip("#")       # la PLUS contrastée, pas la première
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (255, 229, 0)


CARTE_VUE = (97, 289)                    # ce que la carte occupe vraiment dans son calque de 400 px (mesuré sur l'image)
CARTE_Y = (1152, 1010, 1300, 860, 620, 360, 120)   # hauteurs possibles du calque, de la préférée (sous l'action) à la dernière


DEMI_SOUS = 60                           # demi-hauteur d'un sous-titre d'une ligne quand sa vraie boîte n'est pas connue


def hauteur_carte(plans, a, b, marge=75, sous=None, zones=None, vue=CARTE_VUE, hauteur=400):
    """Y du calque ou None si aucune position ne respecte les marges.
    Les sous-titres (début, fin, centre, demi-hauteur) priment sur la bande du plan.
    Les autres zones (début, fin, haut, bas) gardent 20 px de marge.
    Les bornes de la partie visible du calque sont relatives à son origine.
    """
    if sous is not None: boites = [(y - d, y + d) for s, e, y, d in sous if s < b and e > a]
    else: boites = [((q.get("_y") or 960) - DEMI_SOUS, (q.get("_y") or 960) + DEMI_SOUS) for q in plans or []
                    if q.get("_debut") is not None and q.get("_fin") is not None
                    and q["_debut"] < b and q["_fin"] > a and q.get("type") not in ("titre", "fiche")]
    nos = [(h, bb) for d, f, h, bb in zones or [] if d < b and f > a]
    def ecart(y, bs):                    # px entre la partie visible de la carte et la boîte la plus proche (< 0 : dessus)
        haut, bas = y + vue[0], y + vue[1]
        return min((max(h - bas, haut - bb) for h, bb in bs), default=10 ** 6)
    def possible(y):
        return 0 <= y <= 1920 - hauteur and 80 <= y + vue[0] and y + vue[1] <= 1700 and ecart(y, boites) >= marge and ecart(y, nos) >= 20
    for y in CARTE_Y:
        if possible(y): return y
    # Les positions intermédiaires restent possibles, y compris entre deux bandes.
    return next((y for y in range(1920 - hauteur, -1, -2) if possible(y)), None)


def ajouter(mp4, v=None, mots=None):
    """Pose le bouton tiré pour la vidéo (v["appel"]), ANIMÉ (arrivée, doigt, écrasement, éclat, changement d'état)
    avec un « clic », sinon un tirage sans voix, figé par l'identifiant."""
    mp4 = Path(mp4)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                             capture_output=True, text=True).stdout or 0)
    if d < 6: return mp4
    t = (v or {}).get("appel") or _deja_dit(v) or {**tirer(random.Random(str((v or {}).get("id", mp4)))), "dit": False}
    a, b = _moment(t, mots, d)
    b = max(b, min(d, a + 2.2))                  # le temps de voir l'appui et le changement d'état
    fin = b >= d - 0.1
    eclat = _couleur_eclat(mp4, a + T_APPUI)
    from .rendu import FPS
    with tempfile.TemporaryDirectory() as tmp:
        from . import config
        compte = (v or {}).get("compte") or ""
        nom = (config.comptes().get(compte) or {}).get("nom") or compte
        avatar = config.RACINE / "data" / "avatars" / f"{compte}.jpg"
        carte = calque_carte(t["action"], nom, avatar, b - a, fin, tmp, ident=identite(compte, v)) if nom else None
        mov = carte or Path(tmp) / "appel.mov"
        cw, ch = (1080, CARTE_H) if carte else (CW, CH)
        if not carte:                            # secours : l'ancien bouton dessiné
            enc = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                                    "-s", f"{CW}x{CH}", "-r", str(FPS), "-i", "-", "-c:v", "qtrle", str(mov)], stdin=subprocess.PIPE)
            for i in range(int((b - a) * FPS) + 1):
                enc.stdin.write(image_anim(t["action"], i / FPS, b - a, fin, eclat).tobytes())
            enc.stdin.close(); enc.wait()
        clic = Path(__file__).resolve().parent.parent / "sons" / "sfx" / "click.mp3"
        ms = int((a + T_APPUI) * 1000)
        # la carte se pose SOUS l'action, au-dessus des sous-titres (avant : en plein milieu de l'image, sur l'action)
        from .qualite import rectangle_calque
        from .habillage_html import zones_prises, obstacles_fixes
        plans = (v or {}).get("_plans") or []
        gauche, haut, droite, bas = rectangle_calque(mov, cw, ch)
        gauche += (W - cw) // 2
        droite += (W - cw) // 2
        rects = (v or {}).get("_rectangles")
        if rects is None: rects = obstacles_fixes(plans)
        zones = [(d, f, h, z) for d, f, x, h, r, z in rects if gauche < r and droite > x]
        if "_rectangles" not in (v or {}): zones.extend(zones_prises(plans))
        y = hauteur_carte(plans, a, b, sous=(v or {}).get("_sous"), zones=zones, vue=(haut, bas), hauteur=ch)
        if v is not None: v.pop("appel_pose", None)
        if y is None:
            print("  appel facultatif omis : aucune place libre", flush=True)
            return mp4
        pose = {"debut": round(a, 2), "fin": round(b, 2), "haut": y + haut, "bas": y + bas,
                "gauche": gauche, "droite": droite,
                "sous": [list(s) for s in ((v or {}).get("_sous") or []) if s[0] < b and s[1] > a]}
        filtre = (f"[1:v]setpts=PTS+{a:.3f}/TB[b];[0:v][b]overlay=x=({W}-{cw})/2:y={y}:eof_action=pass:"
                  f"enable='between(t,{a:.3f},{b:.3f})'[v]")
        entrees = ["-i", str(mp4), "-i", str(mov)]
        cartes = ["-map", "[v]"]
        if clic.exists():
            entrees += ["-i", str(clic)]
            filtre += f";[2:a]adelay={ms}|{ms},volume=0.55[c];[0:a][c]amix=inputs=2:duration=first:normalize=0[a]"
            cartes += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
        else: cartes += ["-map", "0:a?", "-c:a", "copy"]
        sortie = mp4.with_name(mp4.stem + "-appel.mp4")
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *entrees, "-filter_complex", filtre, *cartes,
                            "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                            str(sortie)], capture_output=True, text=True)
        if r.returncode != 0 or not sortie.exists():
            print("  appel à l'action non posé :", r.stderr[-300:], flush=True); return mp4
        sortie.replace(mp4)
        if v is not None: v["appel_pose"] = pose
    print(f"  appel : {t['action']} ({'dit' if t['dit'] else 'affiché'}, animé) de {a:.1f} à {b:.1f} s", flush=True)
    # 13/12 (#113) : la position calculée plus haut (haut, bas, sous-titres croisés) n'est plus écrasée par [de, à]
    if v is not None and not isinstance(v.get("appel_pose"), dict): v["appel_pose"] = [round(a, 2), round(b, 2)]
    return mp4


# 07/12 (créateur : « les icônes s'abonner et leurs animations, on n'a pas mieux ? ») : carte au style YouTube actuel
# (bloc « yt-lower-third » du catalogue HyperFrames, licence du registre) : avatar de la chaîne, nom, ligne d'appel,
# bouton noir qui passe à l'état fait sous l'appui d'un doigt. Rendue en calque transparent (ProRes 4444) par HyperFrames.
CARTE_H = 400
TEXTES = {   # action : (bouton, bouton fait, ligne sous le nom, icône du bouton)
    "abonne": ("S'abonner", "Abonné", "Une vidéo chaque jour", "cloche"),
    "like": ("J'aime", "Aimé", "Si t'as halluciné", "pouce"),
    "commente": ("Commenter", "Envoyé", "Dis-nous ce que t'en penses", "bulle"),
    "partage": ("Partager", "Partagé", "Envoie-la à un pote", "partage"),
}
SVG = {
    "cloche": '<path d="M12 3a6 6 0 0 0-6 6v4l-2 3h16l-2-3V9a6 6 0 0 0-6-6zm-2 15a2 2 0 0 0 4 0" />',
    "pouce": '<path d="M7 21H4V10h3zm2 0h8.5a2 2 0 0 0 2-1.6l1.3-6.4A2 2 0 0 0 18.8 10H14l1-4.5A1.8 1.8 0 0 0 11.8 4L9 10z" />',
    "bulle": '<path d="M4 5h16v11H9l-5 4z" />',
    "partage": '<path d="M14 5l7 7-7 7v-4c-6 0-9 2-11 6 1-7 4-11 11-12z" />',
    "toque": '<path d="M7 18h10v3H7z M6 16v-3.500A4 4 0 0 1 7.500 5a4.500 4.500 0 0 1 9 0A4 4 0 0 1 18 12.500V16z" />',
    "coeur": '<path d="M12 21s-7.500-4.600-9.300-9.200C1.400 8.300 3.300 5 6.600 5c2 0 3.400 1 5.400 3 2-2 3.400-3 5.400-3 3.300 0 5.200 3.300 3.900 6.800C19.500 16.400 12 21 12 21z" />',
    "couverts": '<path d="M6 2v7a2 2 0 0 0 1.500 1.900V22h2V10.900A2 2 0 0 0 11 9V2H9.800v5.500H9V2H8v5.500h-.8V2z M15 2c2.200 1 3.500 3.500 3.500 7v4H17v9h-2z" />',
    "part": '<path d="M3 6.500c6-3 12-3 18 0L12 22z" />',
    "stylo": '<path d="M4 19l1-4L16.500 3.500l3 3L8 18z M3 22h18v-1.800H3z" />',
    "flamme": '<path d="M12 2c1 4 5 5.500 5 10.500a5 5 0 0 1-10 0c0-2 1-3 2-4 .3 1.500 1 2.300 2 2.500C10.500 8 11 5 12 2z" />',
    "megaphone": '<path d="M3 10v4h3l6 4V6L6 10z M15 8.500a4 4 0 0 1 0 7z M17.500 5.500a8 8 0 0 1 0 13l-1-1.200a6.400 6.400 0 0 0 0-10.600z" />',
    "passe": '<path d="M4 5l8 7-8 7z M12 5l8 7-8 7z" />',
    "etoile": '<path d="M12 2l2.900 6.300 6.900.8-5.100 4.700 1.400 6.800L12 17.200l-6.100 3.400 1.400-6.800L2.200 9.100l6.900-.8z" />',
    "eclair": '<path d="M13 2L4 14h6l-1 8 9-12h-6z" />',
    "bulle_ronde": '<path d="M12 3c5 0 9 3.400 9 7.500S17 18 12 18c-1 0-2-.1-2.900-.4L4 21l1.300-4.600C3.900 15 3 13.300 3 10.500 3 6.400 7 3 12 3z" />',
    "fusee": '<path d="M12 2c3 2 5 6 5 10l2 3v3h-4l-1 2h-4l-1-2H5v-3l2-3c0-4 2-8 5-10z" />',
    "manette": '<path d="M6 8h12a4 4 0 0 1 4 4v3a3 3 0 0 1-5.500 1.700L15.500 15h-7l-1 1.700A3 3 0 0 1 2 15v-3a4 4 0 0 1 4-4z" />',
    "coupe": '<path d="M7 3h10v2h3v3a4 4 0 0 1-4 4h-.5A5 5 0 0 1 13 14.900V18h3v3H8v-3h3v-3.100A5 5 0 0 1 8.500 12H8a4 4 0 0 1-4-4V5h3z" />',
    "tchat": '<path d="M3 4h18v12h-8v4H9v-4H3z" />',
    "plus": '<path d="M10 3h4v7h7v4h-7v7h-4v-7H3v-4h7z" />',
    # 12/12 (niches : streamers sur Glitch2fou, people sur Frigo Drama) : icônes propres aux deux nouvelles identités
    "clap": '<path d="M3 10h18v10H3z M2.6 5.2l16.8-3 .7 3.9-16.8 3z M7 3.7l3 3.5 M12 2.8l3 3.5" />',
    "diamant": '<path d="M6.5 3h11L22 9 12 21 2 9z" />',
    "enveloppe": '<path d="M2 7.5l10 6.5 10-6.5V19H2z M2 5h20l-10 6.5z" />',
    "coche": '<path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
}


# 11/12 (créateur : « chacun son truc à lui ») : la carte prend l'identité de la chaîne (`style_visuel.carte` du thème).
FORMES = {   # forme : (rayon carte, rayon bouton, rayon avatar, inclinaison en degrés, ombre)
    "pilule": (110, 55, "50%", 0, "0 10px 40px rgba(0,0,0,.35)"),
    "score": (10, 8, "10px", 0, "0 10px 40px rgba(0,0,0,.45)"),
    "pixel": (0, 0, "0", 0, "14px 14px 0 {accent}"),
    "ticket": (38, 26, "30px", 0, "0 12px 0 rgba(0,0,0,.28)"),
    "autocollant": (44, 40, "50%", -2.5, "0 14px 34px rgba(0,0,0,.4)"),
}
POINTEURS = {   # 11/12 (créateur : « le même curseur blanc à chaque fois ») : un pointeur par chaîne
    "ballon": '<svg viewBox="0 0 24 24"><defs><radialGradient id="bg" cx="34%" cy="28%" r="80%"><stop offset="0" stop-color="#ffffff"/><stop offset=".55" stop-color="#ececf2"/><stop offset="1" stop-color="#9a9aa8"/></radialGradient><radialGradient id="bo" cx="36%" cy="30%" r="78%"><stop offset=".55" stop-color="rgba(0,0,0,0)"/><stop offset="1" stop-color="rgba(0,0,0,.5)"/></radialGradient><clipPath id="bc"><circle cx="12" cy="12" r="10.6"/></clipPath></defs><circle cx="12" cy="12" r="10.6" fill="url(#bg)"/><g clip-path="url(#bc)"><polygon points="11.20,7.70 14.34,9.98 13.14,13.67 9.26,13.67 8.06,9.98" fill="#17171f"/><polygon points="11.20,4.70 8.35,2.63 9.44,-0.73 12.96,-0.73 14.05,2.63" fill="#17171f"/><polygon points="17.19,9.05 18.28,5.70 21.81,5.70 22.90,9.05 20.04,11.13" fill="#17171f"/><polygon points="14.90,16.10 18.43,16.10 19.52,19.45 16.67,21.52 13.81,19.45" fill="#17171f"/><polygon points="7.50,16.10 8.59,19.45 5.73,21.52 2.88,19.45 3.97,16.10" fill="#17171f"/><polygon points="5.21,9.05 2.36,11.13 -0.50,9.05 0.59,5.70 4.12,5.70" fill="#17171f"/><path d="M11.20 7.70L11.20 4.60M14.34 9.98L17.29 9.02M13.14 13.67L14.96 16.18M9.26 13.67L7.44 16.18M8.06 9.98L5.11 9.02" stroke="#17171f" stroke-width=".7" fill="none"/></g><circle cx="12" cy="12" r="10.6" fill="url(#bo)"/><ellipse cx="8.3" cy="6.6" rx="3.4" ry="1.9" transform="rotate(-32 8.3 6.6)" fill="rgba(255,255,255,.75)"/><circle cx="12" cy="12" r="10.6" fill="none" stroke="rgba(0,0,0,.35)" stroke-width=".5"/></svg>',
    "curseur": '<svg viewBox="0 0 24 24"><path d="M5 2v17.5l4.6-4.4 3.3 7.3 3.2-1.5-3.3-7.2h6.6z" fill="#fff" stroke="#0a0614" stroke-width="1.6" stroke-linejoin="round"/></svg>',
    "fourchette": '<svg viewBox="0 0 24 24"><g transform="rotate(-35 12 12)"><path d="M7.5 1.5v6.8a3.2 3.2 0 0 0 2.6 3.1V22.5h3.8V11.4a3.2 3.2 0 0 0 2.6-3.1V1.5h-1.7v6h-1.3v-6h-1.7v6h-1.3v-6z" fill="#fff" stroke="#2a1405" stroke-width="1.2" stroke-linejoin="round"/></g></svg>',
    "micro": '<svg viewBox="0 0 24 24"><g transform="rotate(-28 12 12)"><rect x="8.2" y="1.5" width="7.6" height="11.5" rx="3.8" fill="#ffd166" stroke="#24160a" stroke-width="1.3"/><path d="M9 5h6M9 7.4h6M9 9.8h6" stroke="#8a5a0a" stroke-width=".9"/><path d="M6 10.5a6 6 0 0 0 12 0" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/><path d="M12 16.5v5M8.5 22h7" stroke="#fff" stroke-width="2" stroke-linecap="round"/></g></svg>',
    "main": '<svg viewBox="0 0 24 24"><path d="M9 11.5V4.3a1.6 1.6 0 0 1 3.2 0v5.5l5.3 1.2a2.6 2.6 0 0 1 2 3l-.9 5a3.2 3.2 0 0 1-3.1 2.6h-4.300a3.200 3.200 0 0 1-2.600-1.300L4.800 15.200l.9-.9a1.700 1.700 0 0 1 2.400 0l.9.9z" fill="#fff" stroke="#1a0b26" stroke-width="1.4" stroke-linejoin="round"/></svg>',
}
IDENT = {"fait": "#3f3f3f", "texte_fait": "#ffffff", "pointeur": "", "effet": "", "lueur": "", "anneau": "", "penche": 0, "italique": False, "forme": "pilule", "fond": "#ffffff", "encre": "#0f0f0f", "sous": "#606060", "bouton": "#0f0f0f", "texte_bouton": "#ffffff",
         "accent": "#cc0000", "bord": "", "police": "Montserrat-ExtraBold.ttf"}


def identite(compte, video=None):
    """Identité de la carte pour une chaîne : valeurs du thème par-dessus le style neutre."""
    theme = ""
    try:
        from . import config
        theme = (config.comptes().get(compte) or {}).get("theme") or ""
        th = config.themes().get(theme) or {}
        c = (th.get("style_visuel") or {}).get("carte") or {}
    except Exception: c = {}
    i = {**IDENT, **{k: v for k, v in c.items() if v}}
    try:                                         # 15/12 (habillage v2) : la charte de la chaîne prime sur le thème
        from . import config
        ch = (config.comptes().get(compte) or {}).get("charte") or {}
        if ch.get("accent"): i.update(accent=ch["accent"], fait=ch["accent"], texte_fait=ch.get("encre", i["texte_fait"]))
        if ch.get("police_texte"): i["police"] = ch["police_texte"]
    except Exception: pass
    if video is not None:
        univers = str(video.get("univers") or video.get("theme") or "").casefold()
        theme = str(theme).casefold()
        sujet = " ".join(str(video.get(k) or "") for k in ("titre", "script", "sujet")).casefold()
        tchat = "tchat" in (i.get("icones") or {}).values() or re.search(
            r"\b(t?chat|gaming)\b", f"{i.get('lignes')} {i.get('boutons')}", re.I)
        # « mode survie », « collection de skins » restent du jeu : seuls les mots propres à l'habillement comptent
        mode = re.search(r"\b(la mode|mode vestimentaire|vêtements?|textile|streetwear|défilés?|hoodies?|t-shirts?)\b", sujet)
        if (univers and univers != theme) or (tchat and mode):
            i = {**IDENT, "accent": i["accent"], "police": i["police"],
                 "boutons": {"commente": ["Commenter", "À toi !"]}}
    if i["forme"] not in FORMES: i["forme"] = "pilule"
    return i


def carte_html(action, nom, avatar, duree, fin, police_rel="Mont.ttf", ident=None):
    b, fait, ligne, ic = TEXTES.get(action, TEXTES["abonne"])
    I = {**IDENT, **(ident or {})}
    ligne = (I.get("lignes") or {}).get(action) or ligne
    bf = (I.get("boutons") or {}).get(action)      # 11/12 (créateur : « je veux rien de commun ») : texte et icône du bouton par chaîne
    if isinstance(bf, (list, tuple)) and len(bf) == 2: b, fait = bf
    ic = (I.get("icones") or {}).get(action) if (I.get("icones") or {}).get(action) in SVG else ic
    larg = max(330, 150 + 27 * max(len(b), len(fait)))      # le bouton s'élargit pour le texte le plus long des deux états
    rc, rb, ra, angle, ombre = FORMES.get(I["forme"], FORMES["pilule"])
    ombre = ombre.format(accent=I["accent"])
    bord = f"border:{I['bord']};" if I.get("bord") else ""
    if I.get("lueur"): ombre = I["lueur"]
    anneau = f"border:{I['anneau']};" if I.get("anneau") else ""
    penche = float(I.get("penche") or 0)
    ital = "font-style:italic;transform:skewX(-8deg);" if I.get("italique") else ""
    ptr = POINTEURS.get(I.get("pointeur") or "")
    css_ptr = ("width:118px;height:118px;filter:drop-shadow(0 6px 10px rgba(0,0,0,.45));" if ptr
               else "width:96px;height:96px;border-radius:50%;background:rgba(255,255,255,.55);border:5px solid rgba(255,255,255,.9);")
    ef = I.get("effet") or ""
    # 11/12 (créateur : « un peu transparent, plus de 3D, plus de modernité ») : carte en verre (fond translucide, reflet,
    # liseré clair), bouton en relief qui s'enfonce, entrée en bascule 3D, texte qui se retourne, reflet qui balaie.
    relief = I.get("relief") or "rgba(0,0,0,.38)"
    if ident:
        verre_css = (f'#carte::before{{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;'
                     f'background:linear-gradient(180deg,rgba(255,255,255,.34) 0%,rgba(255,255,255,.08) 42%,rgba(255,255,255,0) 60%);'
                     f'box-shadow:inset 0 0 0 2px rgba(255,255,255,.38)}}'
                     f'#masque{{position:absolute;inset:0;border-radius:inherit;overflow:hidden;pointer-events:none}}'
                     f'#reflet{{position:absolute;top:-30%;left:-40%;width:26%;height:160%;transform:skewX(-22deg);opacity:0;'
                     f'background:linear-gradient(90deg,rgba(255,255,255,0),rgba(255,255,255,.75),rgba(255,255,255,0))}}'
                     f'#btn{{box-shadow:0 12px 0 {relief},0 18px 26px rgba(0,0,0,.3)}} .nom,.ligne{{text-shadow:0 2px 8px {I.get("ombre_texte") or "rgba(0,0,0,.35)"}}}')
        verre_html = '<div id="masque"><div id="reflet"></div></div>'
        verre_js = (f'gsap.set("#carte",{{transformPerspective:900,rotationX:-75,transformOrigin:"50% 100%"}});'
                    f'tl.to("#carte",{{rotationX:0,duration:.55,ease:"back.out(1.7)"}},.05);'
                    f'tl.to("#carte",{{rotationY:5,duration:.45,ease:"sine.inOut"}},.5);tl.to("#carte",{{rotationY:-4,duration:.5,ease:"sine.inOut"}},{T_APPUI + .1:.2f});'
                    f'tl.to("#carte",{{rotationY:0,duration:.5,ease:"sine.out"}},{T_APPUI + .6:.2f});'
                    f'tl.to("#btn",{{y:10,boxShadow:"0 2px 0 {relief},0 4px 8px rgba(0,0,0,.3)",duration:.1,ease:"power2.out"}},{T_APPUI:.2f});'
                    f'tl.to("#btn",{{y:0,boxShadow:"0 12px 0 {relief},0 18px 26px rgba(0,0,0,.3)",duration:.4,ease:"elastic.out(1,.5)"}},{T_APPUI + .14:.2f});'
                    f'gsap.set("#t2",{{rotationX:-90,transformPerspective:400}});'
                    f'tl.to("#t1",{{rotationX:90,transformPerspective:400,duration:.14,ease:"power2.in"}},{T_APPUI + .04:.2f});'
                    f'tl.to("#t2",{{rotationX:0,duration:.3,ease:"back.out(2)"}},{T_APPUI + .16:.2f});'
                    f'tl.fromTo("#reflet",{{left:"-40%",opacity:1}},{{left:"120%",opacity:1,duration:.6,ease:"power2.inOut"}},{T_APPUI + .25:.2f});'
                    f'tl.set("#reflet",{{opacity:0}},{T_APPUI + .86:.2f});')
    else: verre_css = verre_html = verre_js = ""
    effet = {
        "filet": f'tl.to("#doigt",{{rotation:540,duration:.4,ease:"power3.out"}},.5);tl.to("#carte",{{x:"+=12",duration:.045,yoyo:true,repeat:7,ease:"sine.inOut"}},{T_APPUI:.2f});'
                 f'tl.to("#doigt",{{left:"118%",top:"-90%",rotation:900,duration:.5,ease:"power2.out"}},{T_APPUI + .1:.2f});',
        "glitch": f'tl.to("#carte",{{skewX:9,x:"+=16",duration:.04,yoyo:true,repeat:5}},{T_APPUI:.2f});'
                  f'tl.fromTo("#carte",{{filter:"drop-shadow(10px 0 0 #39f5ff) drop-shadow(-10px 0 0 #ff2e88)"}},{{filter:"drop-shadow(0px 0 0 #39f5ff) drop-shadow(0px 0 0 #ff2e88)",duration:.4}},{T_APPUI:.2f});',
        "rebond": f'tl.to("#carte",{{rotation:{angle} + 4,duration:.09,yoyo:true,repeat:3,ease:"sine.inOut"}},{T_APPUI:.2f});',
        # 12/12 (people) : flash de photographe à l'appui, deux éclairs comme sur un tapis rouge
        "flash": f'tl.fromTo("#carte",{{filter:"brightness(2.4) drop-shadow(0 0 30px #fff)"}},{{filter:"brightness(1) drop-shadow(0 0 0px #fff)",duration:.18,ease:"power2.out"}},{T_APPUI:.2f});'
                 f'tl.fromTo("#carte",{{filter:"brightness(2.0) drop-shadow(0 0 24px #ffd166)"}},{{filter:"brightness(1) drop-shadow(0 0 0px #ffd166)",duration:.22,ease:"power2.out"}},{T_APPUI + .22:.2f});',
        "croque": f'tl.to("#doigt",{{rotation:-18,duration:.1,yoyo:true,repeat:1}},{T_APPUI:.2f});tl.to("#btn",{{scaleY:.8,duration:.08,yoyo:true,repeat:1}},{T_APPUI + .1:.2f});',
    }.get(ef, "")
    av = (f'<img class="av" src="{avatar}">' if avatar else f'<div class="av ini">{(nom or "?")[:1]}</div>')
    sortie = f'tl.to("#carte",{{y:{CARTE_H},opacity:0,duration:.25,ease:"power3.in"}},{duree - .3:.2f});' if not fin else ""
    return f"""<!doctype html><html><head><meta charset="UTF-8"><script src="gsap.min.js"></script><style>
@font-face{{font-family:T;src:url({police_rel})}}
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{background:transparent;overflow:hidden;width:1080px;height:{CARTE_H}px;font-family:T,sans-serif}}
#carte{{position:absolute;left:50%;top:120px;display:flex;align-items:center;gap:34px;background:{I["fond"]};{bord}
 border-radius:{rc}px;padding:28px 34px 28px 28px;box-shadow:{ombre};white-space:nowrap;opacity:0}}
.av{{width:150px;height:150px;border-radius:{ra};object-fit:cover;flex-shrink:0;{anneau}}} .ini{{background:{I["accent"]};color:#fff;font-size:80px;display:flex;align-items:center;justify-content:center}}
.nom{{font-size:54px;color:{I["encre"]};line-height:1.15;letter-spacing:-.01em;{ital}transform-origin:left}} .ligne{{font-size:35px;color:{I["sous"]};line-height:1.2}}
#btn{{position:relative;height:110px;min-width:{larg}px;padding:0 40px;border-radius:{rb}px;background:{I["bouton"]};display:flex;align-items:center;justify-content:center;margin-left:12px}}
.t{{position:absolute;transform:skewX({-penche}deg);display:flex;align-items:center;gap:14px;font-size:42px;color:{I["texte_bouton"]}}} .t svg{{width:46px;height:46px;fill:{I["texte_bouton"]}}}
#t2{{opacity:0;color:{I["texte_fait"]}}} #t2 svg path{{stroke:{I["texte_fait"]}}} #doigt{{position:absolute;{css_ptr}opacity:0}} #doigt svg{{width:100%;height:100%}}
#onde{{position:absolute;width:96px;height:96px;border-radius:50%;border:6px solid #fff;opacity:0}}
{verre_css}
</style></head><body><div id="root" data-composition-id="appel" data-width="1080" data-height="{CARTE_H}" data-start="0" data-duration="{duree:.2f}">
<div id="carte" class="clip" data-start="0" data-duration="{duree:.2f}" data-track-index="0">{verre_html}{av}<div><div class="nom">{nom}</div><div class="ligne">{ligne}</div></div>
<div id="btn"><span class="t" id="t1"><svg viewBox="0 0 24 24">{SVG[ic]}</svg>{b}</span><span class="t" id="t2"><svg viewBox="0 0 24 24">{SVG["coche"]}</svg>{fait}</span>
<div id="doigt">{ptr or ""}</div><div id="onde"></div></div></div></div>
<script>
window.__timelines=window.__timelines||{{}};var tl=gsap.timeline({{paused:true}});
function kc_(){{return Math.min(1,980/document.getElementById("carte").offsetWidth)}}var kc=kc_();if(document.fonts&&document.fonts.ready)document.fonts.ready.then(function(){{gsap.set("#carte",{{scale:kc_()}})}});gsap.set("#carte",{{xPercent:-50,rotation:{angle},scale:kc,y:{CARTE_H},opacity:0}});gsap.set("#doigt",{{xPercent:-50,yPercent:-50,left:"70%",top:"170%",scale:1.2}});
gsap.set("#btn",{{skewX:{penche}}});gsap.set("#onde",{{xPercent:-50,yPercent:-50,left:"60%",top:"50%"}});
tl.to("#carte",{{y:0,opacity:1,duration:.45,ease:"back.out(1.5)"}},.05);
tl.to("#doigt",{{opacity:1,left:"60%",top:"50%",scale:1,duration:.4,ease:"power3.out"}},.5);
tl.to("#btn",{{scale:.9,duration:.12,ease:"power2.out"}},{T_APPUI:.2f});tl.set("#btn",{{backgroundImage:"none",backgroundColor:"{I["accent"] if ident else "#0f0f0f"}"}},{T_APPUI + .1:.2f});
tl.to("#doigt",{{scale:.8,duration:.12}},{T_APPUI:.2f});
tl.fromTo("#onde",{{opacity:.9,scale:.6}},{{opacity:0,scale:3.2,duration:.55,ease:"power2.out"}},{T_APPUI + .05:.2f});
tl.to("#btn",{{scale:1,backgroundColor:"{I["accent"] if ident else ('#cc0000' if action == 'abonne' else '#065fd4')}",duration:.45,ease:"elastic.out(1,.45)"}},{T_APPUI + .12:.2f});
tl.to("#btn",{{backgroundColor:"{I["fait"]}",duration:.3}},{T_APPUI + .5:.2f});
tl.to("#t1",{{opacity:0,duration:.08}},{T_APPUI + .12:.2f});tl.to("#t2",{{opacity:1,duration:.08}},{T_APPUI + .15:.2f});
tl.to("#doigt",{{opacity:0,top:"160%",duration:.35,ease:"power2.in"}},{T_APPUI + .2:.2f});
{verre_js}
{effet}
{sortie}
window.__timelines["appel"]=tl;</script></body></html>"""


def calque_carte(action, nom, avatar, duree, fin, tmp, ident=None):
    """Rend la carte en calque transparent (.mov ProRes 4444) avec HyperFrames. None si l'outil manque."""
    import shutil
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None or not (outils / "node_modules/.bin/hyperframes").exists(): return None
    projet = Path(tmp).resolve() / "carte"; projet.mkdir(parents=True, exist_ok=True)
    shutil.copy(outils / "node_modules/gsap/dist/gsap.min.js", projet / "gsap.min.js")
    pol = ICI / "polices" / ((ident or {}).get("police") or "Montserrat-ExtraBold.ttf")
    if not pol.exists(): pol = ICI / "polices/Montserrat-ExtraBold.ttf"
    shutil.copy(pol, projet / "Mont.ttf")
    av = None
    if avatar and Path(avatar).exists(): shutil.copy(avatar, projet / "avatar.jpg"); av = "avatar.jpg"
    (projet / "index.html").write_text(carte_html(action, nom, av, duree, fin, ident=ident))
    sortie = Path(tmp).resolve() / "carte.mov"
    r = subprocess.run([str(outils / "node_modules/.bin/hyperframes"), "render", str(projet), "-o", str(sortie), "--format", "mov",
                        "-f", "30", "--quiet"], capture_output=True, text=True, cwd=outils)
    if r.returncode != 0 or not sortie.exists():
        print("  carte d'appel non rendue :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return sortie
