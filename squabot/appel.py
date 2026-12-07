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
    dit = action == "commente" or r.random() < .6          # une question n'existe que si on la pose
    return {"action": action, "dit": dit, "ou": "milieu" if r.random() < .45 else "fin"}


def consigne(t):
    verbe, ex = ACTIONS[t["action"]][1].lower(), ACTIONS[t["action"]][3]
    if not t["dit"]:
        return ("Appel à l'action : AUCUN dans le texte (ni abonne-toi, ni like, ni commente, ni partage) ; un bouton s'affiche "
                "seul à l'écran. La dernière phrase est la chute.")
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
    """(début, fin) d'affichage du bouton."""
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
    from .rendu import FPS, H
    with tempfile.TemporaryDirectory() as tmp:
        from . import config
        compte = (v or {}).get("compte") or ""
        nom = (config.comptes().get(compte) or {}).get("nom") or compte
        avatar = config.RACINE / "data" / "avatars" / f"{compte}.jpg"
        carte = calque_carte(t["action"], nom, avatar, b - a, fin, tmp) if nom else None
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
        y = int(H * 0.60) if carte else int(H * 0.66) - CH // 2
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
    print(f"  appel : {t['action']} ({'dit' if t['dit'] else 'affiché'}, animé) de {a:.1f} à {b:.1f} s", flush=True)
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
    "coche": '<path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>',
}


def carte_html(action, nom, avatar, duree, fin, police_rel="Mont.ttf"):
    b, fait, ligne, ic = TEXTES.get(action, TEXTES["abonne"])
    av = (f'<img class="av" src="{avatar}">' if avatar else f'<div class="av ini">{(nom or "?")[:1]}</div>')
    sortie = f'tl.to("#carte",{{y:{CARTE_H},opacity:0,duration:.25,ease:"power3.in"}},{duree - .3:.2f});' if not fin else ""
    return f"""<!doctype html><html><head><meta charset="UTF-8"><script src="gsap.min.js"></script><style>
@font-face{{font-family:T;src:url({police_rel})}}
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{background:transparent;overflow:hidden;width:1080px;height:{CARTE_H}px;font-family:T,sans-serif}}
#carte{{position:absolute;left:50%;top:120px;transform:translateX(-50%);display:flex;align-items:center;gap:34px;background:#fff;
 border-radius:110px;padding:28px 34px 28px 28px;box-shadow:0 10px 40px rgba(0,0,0,.35);white-space:nowrap;opacity:0}}
.av{{width:150px;height:150px;border-radius:50%;object-fit:cover;flex-shrink:0}} .ini{{background:#ff2e4d;color:#fff;font-size:80px;display:flex;align-items:center;justify-content:center}}
.nom{{font-size:54px;color:#0f0f0f;line-height:1.15;letter-spacing:-.01em}} .ligne{{font-size:35px;color:#606060;line-height:1.2}}
#btn{{position:relative;height:110px;min-width:330px;padding:0 40px;border-radius:55px;background:#0f0f0f;display:flex;align-items:center;justify-content:center;margin-left:12px}}
.t{{position:absolute;display:flex;align-items:center;gap:14px;font-size:42px;color:#fff}} .t svg{{width:46px;height:46px;fill:#fff}}
#t2{{opacity:0}} #doigt{{position:absolute;width:96px;height:96px;border-radius:50%;background:rgba(255,255,255,.55);border:5px solid rgba(255,255,255,.9);opacity:0}}
#onde{{position:absolute;width:96px;height:96px;border-radius:50%;border:6px solid #fff;opacity:0}}
</style></head><body><div id="root" data-composition-id="appel" data-width="1080" data-height="{CARTE_H}" data-start="0" data-duration="{duree:.2f}">
<div id="carte" class="clip" data-start="0" data-duration="{duree:.2f}" data-track-index="0">{av}<div><div class="nom">{nom}</div><div class="ligne">{ligne}</div></div>
<div id="btn"><span class="t" id="t1"><svg viewBox="0 0 24 24">{SVG[ic]}</svg>{b}</span><span class="t" id="t2"><svg viewBox="0 0 24 24">{SVG["coche"]}</svg>{fait}</span>
<div id="doigt"></div><div id="onde"></div></div></div></div>
<script>
window.__timelines=window.__timelines||{{}};var tl=gsap.timeline({{paused:true}});
gsap.set("#carte",{{y:{CARTE_H},opacity:0}});gsap.set("#doigt",{{xPercent:-50,yPercent:-50,left:"70%",top:"170%",scale:1.2}});
gsap.set("#onde",{{xPercent:-50,yPercent:-50,left:"60%",top:"50%"}});
tl.to("#carte",{{y:0,opacity:1,duration:.45,ease:"back.out(1.5)"}},.05);
tl.to("#doigt",{{opacity:1,left:"60%",top:"50%",scale:1,duration:.4,ease:"power3.out"}},.5);
tl.to("#btn",{{scale:.9,duration:.12,ease:"power2.out"}},{T_APPUI:.2f});
tl.to("#doigt",{{scale:.8,duration:.12}},{T_APPUI:.2f});
tl.fromTo("#onde",{{opacity:.9,scale:.6}},{{opacity:0,scale:3.2,duration:.55,ease:"power2.out"}},{T_APPUI + .05:.2f});
tl.to("#btn",{{scale:1,backgroundColor:"#{'cc0000' if action == 'abonne' else '065fd4'}",duration:.45,ease:"elastic.out(1,.45)"}},{T_APPUI + .12:.2f});
tl.to("#btn",{{backgroundColor:"#3f3f3f",duration:.3}},{T_APPUI + .5:.2f});
tl.to("#t1",{{opacity:0,duration:.08}},{T_APPUI + .12:.2f});tl.to("#t2",{{opacity:1,duration:.08}},{T_APPUI + .15:.2f});
tl.to("#doigt",{{opacity:0,top:"160%",duration:.35,ease:"power2.in"}},{T_APPUI + .2:.2f});
{sortie}
window.__timelines["appel"]=tl;</script></body></html>"""


def calque_carte(action, nom, avatar, duree, fin, tmp):
    """Rend la carte en calque transparent (.mov ProRes 4444) avec HyperFrames. None si l'outil manque."""
    import shutil
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None or not (outils / "node_modules/.bin/hyperframes").exists(): return None
    projet = Path(tmp).resolve() / "carte"; projet.mkdir(parents=True, exist_ok=True)
    shutil.copy(outils / "node_modules/gsap/dist/gsap.min.js", projet / "gsap.min.js")
    shutil.copy(ICI / "polices/Montserrat-ExtraBold.ttf", projet / "Mont.ttf")
    av = None
    if avatar and Path(avatar).exists(): shutil.copy(avatar, projet / "avatar.jpg"); av = "avatar.jpg"
    (projet / "index.html").write_text(carte_html(action, nom, av, duree, fin))
    sortie = Path(tmp).resolve() / "carte.mov"
    r = subprocess.run([str(outils / "node_modules/.bin/hyperframes"), "render", str(projet), "-o", str(sortie), "--format", "mov",
                        "-f", "30", "--quiet"], capture_output=True, text=True, cwd=outils)
    if r.returncode != 0 or not sortie.exists():
        print("  carte d'appel non rendue :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return sortie
