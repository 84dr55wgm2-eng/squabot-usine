"""Filets de sécurité avant publication (outils libres trouvés sur GitHub) :
- NudeNet (notAI-tech/NudeNet) : nudité détectée image par image dans la vidéo finale → la vidéo ne part pas seule ;
- Demucs (facebookresearch/demucs) : garde les voix et les cris du son d'origine d'un clip, enlève la musique protégée."""
import os, subprocess, tempfile
from pathlib import Path

EXPOSE = {"FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED", "FEMALE_BREAST_EXPOSED", "BUTTOCKS_EXPOSED", "ANUS_EXPOSED"}


def nudite(mp4, pas=1.0, seuil=0.75):
    # 03/12 : 0,55 voyait de la nudité sur des nageurs et des sprinteurs (0,52-0,63) ; la vraie nudité dépasse 0,8
    """[(seconde, classe, score)] des images où NudeNet voit de la nudité. Liste vide si rien (ou outil absent)."""
    try:
        from nudenet import NudeDetector
    except ImportError:
        print("  contrôle nudité : NudeNet absent", flush=True); return []
    d = NudeDetector()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(mp4), "-vf", f"fps={1 / pas},scale=640:-2",
                        f"{tmp}/i_%04d.jpg"], check=False)
        trouve = []
        for f in sorted(Path(tmp).glob("i_*.jpg")):
            t = (int(f.stem[2:]) - 1) * pas
            for r in d.detect(str(f)):
                if r.get("class") in EXPOSE and r.get("score", 0) >= seuil:
                    trouve.append((round(t, 1), r["class"], round(r["score"], 2)))
    return trouve


def voix_seules(src, debut, duree, dossier):
    """Extrait [debut, debut+duree] de src et n'en garde que les voix (Demucs). Renvoie le chemin, ou None."""
    py = os.environ.get("SQUABOT_VOX_PYTHON") or "python3"
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    brut = dossier / f"extrait_{abs(hash((str(src), debut))) % 10**8}.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{debut:.2f}", "-t", f"{duree + 0.5:.2f}",
                    "-i", str(src), "-vn", "-ac", "2", "-ar", "44100", str(brut)], check=False)
    if not brut.exists() or brut.stat().st_size < 2000: return None
    r = subprocess.run([py, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(dossier / "demucs"), str(brut)],
                       capture_output=True, text=True, timeout=900)
    sortie = dossier / "demucs" / "htdemucs" / brut.stem / "vocals.wav"
    if r.returncode != 0 or not sortie.exists():
        print("  séparation voix/musique impossible :", (r.stderr or "")[-200:], flush=True); return None
    return sortie
