"""Montage local depuis l'artefact pilote-medias. Les voix déterminent la durée."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import cv2
from PIL import Image, ImageDraw
import soundfile as sf

from squabot import fabrique, voix
from squabot.rendu import FPS, H, W, Rendu, ajuste, police, texte

RACINE = Path(__file__).resolve().parents[1]


def carton(valeur):
    im = Image.new("RGB", (W, H), "#09172b")
    d = ImageDraw.Draw(im)
    for r in range(210, 1100, 60):
        d.ellipse((540-r, 850-r, 540+r, 850+r), outline="#163656", width=3)
    d.arc((120, 430, 960, 1270), 195, 320, "#54ebd1", 12)
    d.arc((120, 430, 960, 1270), 15, 70, "#ffba50", 12)
    texte(d, (540, 850), valeur, ajuste(valeur, "noir", 285, 920), "#ffcf66")
    d.rounded_rectangle((275, 1050, 805, 1140), 45, "#54ebd1")
    texte(d, (540, 1095), "reconstitution", police("noir", 52), "#09172b")
    return im


def caler(wav, phrase, duree):
    if sf.read(wav, dtype="float32")[0].any():
        try:
            mots = voix.calage(str(wav), phrase, modele="base")
            if mots and all(a["s"] < b["s"] for a, b in zip(mots, mots[1:])) and mots[-1]["s"] < duree:
                return mots, "whisper"
        except (ImportError, OSError, RuntimeError, ValueError):
            pass
    mots = phrase.split()
    pas = duree / len(mots)
    return [{"w": m, "s": i*pas, "e": (i+1)*pas} for i, m in enumerate(mots)], "estimé"


def banque():
    for dossier in ("musiques", "musique", "sons/musiques", "sons/musique", "music"):
        for f in sorted((RACINE / dossier).rglob("*")):
            if f.suffix.lower() in {".mp3", ".wav", ".ogg", ".m4a"} and f.is_file():
                return f


def encodeur(wavs, musique, video):
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0"]
    for wav in wavs:
        cmd.extend(["-i", str(wav)])
    pistes = "".join(f"[{i+1}:a]" for i in range(len(wavs)))
    mix = f"{pistes}concat=n={len(wavs)}:v=0:a=1"
    if musique:
        cmd.extend(["-stream_loop", "-1", "-i", str(musique)])
        mix += f"[v];[{len(wavs)+1}:a]volume=0.055[m];[v][m]amix=duration=first:normalize=0"
    return cmd + ["-filter_complex", mix+"[son]", "-map", "0:v", "-map", "[son]",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(video)]


def ouvrir_clip(clips, tmp, duree):
    for clip in clips:
        if not fabrique.duree_media(clip):
            continue
        try:
            # Le moteur écrit son cache OCR à côté du clip.
            copie = tmp / clip.name
            shutil.copyfile(clip, copie)
            fichier = fabrique.vertical(copie, tmp, {"debut": 0, "cadre": "serre"}, duree)
        except (fabrique.PassageInvalide, subprocess.SubprocessError, ValueError, OSError):
            continue
        lecteur = cv2.VideoCapture(fichier)
        if lecteur.isOpened() and lecteur.get(cv2.CAP_PROP_FRAME_COUNT) > 0:
            return clip.name, lecteur
        lecteur.release()
    return None, None


def assembler(medias, sortie):
    if sortie.resolve().is_relative_to(RACINE):
        raise ValueError("Choisir une sortie hors du dépôt")
    source = json.loads((medias / "bilan.json").read_text(encoding="utf8"))
    phrases = {v["id"]: v.get("texte", "").strip() for v in source["voix"]}
    wavs = sorted((medias / "voix").glob("v[0-9][0-9].wav"))
    if not wavs or any(not phrases.get(w.stem) for w in wavs):
        raise ValueError("Voix absentes ou texte manquant dans le bilan")
    sortie.mkdir(parents=True, exist_ok=True)
    clips = iter(sorted((medias / "clips").glob("*.mp4")))
    musique = banque()
    video = sortie / "video.mp4"
    bilan = {"musique": musique.name if musique else None, "plans": [], "cartons": [], "clips": []}
    couleurs = {"fond": "09172b", "papier": "ffffff", "accent": "54ebd1", "or": "ffcf66"}
    theme = {"style_visuel": {"couleurs": couleurs}}
    debut = 0.
    with tempfile.TemporaryDirectory() as tmp, subprocess.Popen(
        encodeur(wavs, musique, video), stdin=subprocess.PIPE
    ) as proc:
        for wav in wavs:
            phrase = phrases[wav.stem]
            duree = sf.info(wav).duration
            fin = debut + duree
            mots, methode = caler(wav, phrase, duree)
            rendu = Rendu({"_plans": [], "gestes": False}, mots, {}, theme, duree)
            rendu.groupes = [[i] for i in range(len(mots))]
            nom, lecteur = ouvrir_clip(clips, Path(tmp), duree)
            plan = dict(id=wav.stem, debut=debut, duree=duree, clip=nom, calage=methode)
            bilan["plans"].append(plan)
            if lecteur:
                bilan["clips"].append(nom)
            else:
                chiffre = re.search(r"\d+(?:[ \u202f]\d{3})*(?:[.,]\d+)?(?:\s*[%€$])?", phrase)
                plan["chiffre"] = chiffre.group() if chiffre else None
                fond = carton(plan["chiffre"] or phrase.split()[0].upper())
                bilan["cartons"].append(wav.stem)
            try:
                for n in range(round(debut*FPS), round(fin*FPS)):
                    if lecteur:
                        ok, frame = lecteur.read()
                        if not ok:
                            lecteur.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            ok, frame = lecteur.read()
                        if not ok or frame.shape[:2] != (H, W):
                            raise ValueError("Image verticale invalide")
                        im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                    else:
                        im = fond.copy()
                    rendu.sous_titre(max(0, n/FPS-debut), ImageDraw.Draw(im))
                    proc.stdin.write(im.tobytes())
            finally:
                if lecteur:
                    lecteur.release()
            debut = fin
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, proc.args)
    bilan.update(duree_voix=debut, duree_video=fabrique.duree_media(video))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", video, "-vf",
                    f"fps={12 / debut},scale=216:384,tile=4x3", "-frames:v", "1",
                    "-q:v", "2", sortie / "planche.jpg"], check=True)
    (sortie / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("medias", type=Path)
    parser.add_argument("sortie", type=Path)
    args = parser.parse_args()
    assembler(args.medias, args.sortie)
