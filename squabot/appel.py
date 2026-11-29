"""Appel à l'action en fin de vidéo : « S'abonner · Like · Commente · Partage », animé, posé par ffmpeg sur la vidéo finie.
Le texte parlé le dit aussi (voir docs/consignes-claude.md) ; l'image le rend impossible à rater."""
import subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw
from .rendu import police, W

ROUGE = (255, 32, 64)


def _icone_cloche(d, x, y, s, c):
    d.pieslice((x, y, x + s, y + s * 1.25), 180, 360, fill=c)
    d.rectangle((x, y + s * .6, x + s, y + s * .95), fill=c)
    d.rectangle((x - s * .12, y + s * .92, x + s * 1.12, y + s * 1.04), fill=c)
    d.ellipse((x + s * .38, y + s * 1.04, x + s * .62, y + s * 1.24), fill=c)


def image_appel(chemin, accent=ROUGE):
    """PNG transparent : bouton rouge « S'ABONNER » + rangée like / commente / partage."""
    lw, lh = int(W * .82), 330
    im = Image.new("RGBA", (lw, lh), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    # bouton principal
    bw, bh = int(lw * .9), 128; bx = (lw - bw) // 2
    d.rounded_rectangle((bx + 8, 14, bx + bw + 8, 14 + bh), 64, fill=(0, 0, 0, 110))
    d.rounded_rectangle((bx, 6, bx + bw, 6 + bh), 64, fill=accent + (255,))
    f = police("noir", 66); t = "S'ABONNER"
    tw = d.textlength(t, font=f); ix = bx + (bw - tw - 76) // 2
    _icone_cloche(d, ix, 6 + bh // 2 - 34, 54, (255, 255, 255, 255))
    d.text((ix + 76, 6 + bh // 2), t, font=f, fill="white", anchor="lm")
    # rangée secondaire
    f2 = police("noir", 44); y2 = 6 + bh + 40
    items = ["♥ LIKE", "COMMENTE", "PARTAGE"]
    larg = [d.textlength(s, font=f2) + 56 for s in items]; x = (lw - sum(larg) - 24 * 2) // 2
    for s, w in zip(items, larg):
        d.rounded_rectangle((x, y2, x + w, y2 + 92), 46, fill=(255, 255, 255, 235))
        d.text((x + w / 2, y2 + 46), s, font=f2, fill=(20, 20, 24), anchor="mm"); x += w + 24
    im.save(chemin)
    return lw, lh


def ajouter(mp4, duree_fin=3.6, accent=ROUGE):
    """Pose l'appel sur les dernières secondes de la vidéo (entrée en rebond, puis léger battement)."""
    mp4 = Path(mp4)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                             capture_output=True, text=True).stdout or 0)
    if d < duree_fin + 2: return mp4
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "appel.png"; lw, lh = image_appel(png, accent)
        t0 = d - duree_fin
        x = f"({W}-w)/2"
        # monte du bas avec dépassement (rebond), puis reste ; y final vers 40 % (au-dessus des sous-titres) de la hauteur
        y = (f"if(lt(t,{t0}),H,if(lt(t,{t0}+0.45),H*0.40+(H*0.60)*pow(1-(t-{t0})/0.45,3)-60*sin(PI*(t-{t0})/0.45),"
             f"H*0.40+8*sin(2*PI*(t-{t0}-0.45)*1.6)))")
        sortie = mp4.with_name(mp4.stem + "-appel.mp4")
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-loop", "1", "-i", str(png),
                            "-filter_complex", f"[0:v][1:v]overlay=x='{x}':y='{y}':enable='gte(t,{t0})':shortest=1[v]",
                            "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-crf", "19", "-preset", "medium", "-pix_fmt", "yuv420p",
                            "-c:a", "copy", "-movflags", "+faststart", str(sortie)], capture_output=True, text=True)
        if r.returncode != 0 or not sortie.exists():
            print("  appel à l'action non posé :", r.stderr[-300:], flush=True); return mp4
        sortie.replace(mp4)
    return mp4
