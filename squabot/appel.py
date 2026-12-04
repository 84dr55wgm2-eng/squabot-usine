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


def ajouter(mp4, v=None, mots=None):
    """Pose le bouton tiré pour la vidéo (v["appel"]), sinon un tirage sans voix, figé par l'identifiant."""
    mp4 = Path(mp4)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                             capture_output=True, text=True).stdout or 0)
    if d < 6: return mp4
    t = (v or {}).get("appel") or _deja_dit(v) or {**tirer(random.Random(str((v or {}).get("id", mp4)))), "dit": False}
    a, b = _moment(t, mots, d)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "appel.png"; image_appel(png, t["action"])
        x = f"({W}-w)/2"
        # monte du bas avec rebond, flotte, puis redescend (sauf en toute fin)
        y = (f"if(lt(t,{a}+0.4),H*0.66+(H*0.34)*pow(1-(t-{a})/0.4,3)-40*sin(PI*(t-{a})/0.4),"
             f"if(gt(t,{b}-0.25)*lt({b},{d - .05}),H*0.66+(H*0.34)*pow((t-{b}+0.25)/0.25,2),H*0.66+6*sin(2*PI*(t-{a})*1.4)))")
        sortie = mp4.with_name(mp4.stem + "-appel.mp4")
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-loop", "1", "-i", str(png),
                            "-filter_complex", f"[0:v][1:v]overlay=x='{x}':y='{y}':enable='between(t,{a},{b})':shortest=1[v]",
                            "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True)
        if r.returncode != 0 or not sortie.exists():
            print("  appel à l'action non posé :", r.stderr[-300:], flush=True); return mp4
        sortie.replace(mp4)
    print(f"  appel : {t['action']} ({'dit' if t['dit'] else 'affiché'}) de {a:.1f} à {b:.1f} s", flush=True)
    return mp4
