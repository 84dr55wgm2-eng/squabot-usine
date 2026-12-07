"""Compilation longue pour YouTube (format qui rapporte le plus) : les meilleures vidéos d'un compte bout à bout,
en 16:9, avec un fond flou, un carton d'ouverture et un numéro par histoire."""
import json, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
from . import config
from .rendu import police, hexa, ajuste

LW, LH = 1920, 1080


def carton(texte, sous, couleurs, sortie, duree=3.0):
    fond, orr, pap = hexa(couleurs["fond"]), hexa(couleurs["or"]), hexa(couleurs["papier"])
    im = Image.new("RGB", (LW, LH), fond); d = ImageDraw.Draw(im)
    d.text((LW / 2, LH / 2 - 40), texte.upper(), font=ajuste(texte.upper(), "noir", 120, 1700), fill=orr, anchor="mm")
    if sous: d.text((LW / 2, LH / 2 + 70), sous, font=ajuste(sous, "mono", 44, 1600), fill=pap, anchor="mm")
    png = str(sortie) + ".png"; im.save(png)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-loop", "1", "-i", png, "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=stereo", "-t", str(duree), "-vf", "fade=in:0:12,fade=out:st=%.2f:d=0.4" % (duree - 0.4),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-shortest", str(sortie)], check=True)


def en_paysage(src, sortie):
    """9:16 -> 16:9 : la vidéo au centre, la même vidéo floutée et agrandie derrière."""
    vf = ("[0:v]scale=1920:1080:force_original_aspect_ratio=decrease:flags=lanczos,"     # vidéo d'origine, sans flou ni filtre
          "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p")
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src), "-filter_complex", vf,
                    "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-c:a", "aac", "-ar", "48000", "-ac", "2", str(sortie)], check=True)


def duree(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def compiler(compte_id, titre, videos, sortie, travail, sous=None):
    c = config.compte(compte_id); coul = c["theme_detail"]["style_visuel"]["couleurs"]
    travail = Path(travail); travail.mkdir(parents=True, exist_ok=True)
    morceaux = [travail / "00-ouverture.mp4"]
    carton(titre, sous or c["nom"], coul, morceaux[0], 3.5)
    for i, (t, f) in enumerate(videos, 1):
        cart = travail / f"{i:02d}a.mp4"; carton(f"N°{i}", t, coul, cart, 2.0)
        corps = travail / f"{i:02d}b.mp4"; en_paysage(f, corps)
        morceaux += [cart, corps]
    liste = travail / "liste.txt"
    liste.write_text("".join(f"file '{m.resolve()}'\n" for m in morceaux))
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste),
                    "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", str(sortie)], check=True)
    return sortie


def image_de(f, sortie, pos=0.4):
    """Une image prise à 40 % du Short (le moment fort plutôt que le carton du début)."""
    t = max(0.5, duree(f) * pos)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(f), "-frames:v", "1",
                    str(sortie)], check=False)
    return Path(sortie) if Path(sortie).exists() else None


def miniature(compte_id, gros, petit, videos, sortie):
    """06/12 (leçon compilation-controlee) : la compilation longue sortait sans miniature. 1280×720 : le titre en
    très gros à gauche, trois images des meilleurs Shorts à droite, aux couleurs de la chaîne."""
    c = config.compte(compte_id); coul = c["theme_detail"]["style_visuel"]["couleurs"]
    W, H = 1280, 720
    im = Image.new("RGB", (W, H), hexa(coul["fond"])); d = ImageDraw.Draw(im)
    sortie = Path(sortie); tmp = sortie.parent / "travail"; tmp.mkdir(parents=True, exist_ok=True)
    def meilleure(f, i):          # l'image la moins noire parmi 5 moments (évite les bandes noires et les fondus)
        cands = [x for x in (image_de(f, tmp / f"mini{i}_{k}.jpg", pos) for k, pos in enumerate((.25, .35, .45, .55, .65))) if x]
        def noir(x):
            g = Image.open(x).convert("L").resize((90, 160)); return sum(1 for q in g.getdata() if q < 25) / (90 * 160)
        return min(cands, key=noir) if cands else None
    imgs = [x for x in (meilleure(f, i) for i, f in enumerate(videos[:3])) if x]
    lw, lh, x0 = 230, 409, W - 3 * 230 - 2 * 14 - 30
    for i, f in enumerate(imgs):
        v = Image.open(f).convert("RGB"); r = max(lw / v.width, lh / v.height)
        v = v.resize((round(v.width * r), round(v.height * r)), Image.LANCZOS)
        v = v.crop(((v.width - lw) // 2, (v.height - lh) // 2, (v.width - lw) // 2 + lw, (v.height - lh) // 2 + lh))
        x, y = x0 + i * (lw + 14), (H - lh) // 2 + (-24, 24, -24)[i]
        d.rectangle((x - 6, y - 6, x + lw + 5, y + lh + 5), fill=hexa(coul["or"]))
        im.paste(v, (x, y))
    zone = x0 - 70
    lignes = gros.upper().split(" ", 1)
    y = 200
    for l in lignes:
        fo = ajuste(l, "noir", 150, zone); d.text((50, y), l, font=fo, fill=hexa(coul["or"]), anchor="lm", stroke_width=4,
                                                  stroke_fill=(0, 0, 0)); y += 150
    if petit:
        d.text((50, y + 10), petit, font=ajuste(petit, "noir", 52, zone), fill=hexa(coul["papier"]), anchor="lm",
               stroke_width=3, stroke_fill=(0, 0, 0))
    im.save(sortie, quality=90)
    return sortie
