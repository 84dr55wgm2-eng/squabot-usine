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
        trouve, ecartes, hommes = [], 0, 0
        for f in sorted(Path(tmp).glob("i_*.jpg")):
            t = (int(f.stem[2:]) - 1) * pas
            vus = d.detect(str(f))
            for r in vus:
                if r.get("class") in EXPOSE and r.get("score", 0) >= seuil:
                    if r["score"] < SUR and not plausible(str(f), r, vus):
                        ecartes += 1; continue
                    if r["class"] == "FEMALE_BREAST_EXPOSED" and r["score"] < SUR and torse_d_homme(str(f)):
                        hommes += 1; continue
                    trouve.append((round(t, 1), r["class"], round(r["score"], 2)))
    if ecartes: print(f"  contrôle nudité : {ecartes} détection(s) écartée(s) (objet rond ou coloré, aucun corps autour)", flush=True)
    if hommes: print(f"  contrôle nudité : {hommes} détection(s) écartée(s) (torse nu d'homme, second avis CLIP)", flush=True)
    return trouve


SUR = 0.92        # au-dessus, l'alerte reste toujours


# 13/12 (WTF Club, « Le nouveau roi du BMF » jeté pour « nudité possible à 12 s ») : NudeNet lisait le torse nu d'un
# combattant moustachu comme FEMALE_BREAST_EXPOSED 0,81 (et son visage comme FACE_FEMALE 0,66) : son avis sur le genre
# ne vaut rien. Second avis CLIP (déjà utilisé pour GTA) sur l'image entière : homme torse nu contre femme dénudée.
# Étalonné le 13/12 : combattant 0,93 à 0,99 « homme » ; Miss France 0,07 à 0,18 ; chanteur et footballeurs 0,65 à 0,99.
HOMME = ["a photo of a shirtless man", "a shirtless male athlete", "a bare-chested male fighter", "a man without a shirt"]
FEMME = ["a photo of a topless woman", "a naked woman", "a woman showing her bare breasts", "a nude woman"]
SEUIL_HOMME = 0.85
_AVIS = {}


def torse_d_homme(image):
    """Vrai si CLIP voit nettement un homme torse nu (≥ SEUIL_HOMME) : la détection « sein féminin » est alors un torse
    d'homme (règle 5 du créateur : un torse de sportif n'est pas de la nudité). Faux si CLIP manque ou hésite."""
    if image in _AVIS: return _AVIS[image]
    try:
        import numpy as np
        from . import pertinence
        s = pertinence.scores([image], HOMME + FEMME) * 100
        pr = np.exp(s - s.max(1, keepdims=True)); pr /= pr.sum(1, keepdims=True)
        _AVIS[image] = bool(pr[0, :len(HOMME)].sum() >= SEUIL_HOMME)
    except Exception:
        _AVIS[image] = False                         # pas de second avis : l'alerte reste
    return _AVIS[image]


def couleur_de_peau(bgr):
    """La zone peut-elle être de la peau ? Faux si elle est surtout d'une couleur vive qu'aucune peau n'a (bleu, vert,
    violet, jaune citron). Toutes les carnations restent possibles : on n'écarte que l'impossible."""
    import cv2, numpy as np
    if bgr is None or bgr.size == 0: return True
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV); h, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    vif = (sat > 110) & (val > 60) & (h > 24) & (h < 165)          # du jaune-vert au violet, bien saturé
    return float(vif.mean()) < 0.45


def plausible(image, r, vus):
    """11/12 (bol en chocolat : le dôme d'un ballon bleu pris pour un sein, 0,74 à 0,80 pendant 2 s — monter le seuil ne
    suffisait pas). Une détection sous 0,92 n'est gardée que si la zone a une couleur de peau possible ET qu'il y a un corps
    autour : une autre partie du corps vue par NudeNet, ou une personne (détecteur du suivi) qui contient la zone."""
    import cv2
    im = cv2.imread(image)
    if im is None: return True
    H, W = im.shape[:2]; x, y, l, h = [int(v) for v in r["box"]]
    coeur = im[max(0, y + h // 4):y + 3 * h // 4, max(0, x + l // 4):x + 3 * l // 4]
    if not couleur_de_peau(coeur): return False
    if any(o is not r and o.get("score", 0) >= 0.4 for o in vus): return True       # visage, ventre, aisselle, autre partie…
    try:
        from . import suivi
        cx, cy = (x + l / 2) / W, (y + h / 2) / H
        for q in suivi.detecter(im, 0.25):
            if suivi.CLASSES.get(q[5]) == "personne" and q[0] <= cx <= q[2] and q[1] <= cy <= q[3] and (q[3] - q[1]) * H >= 1.3 * h:
                return True
    except Exception: return True                   # pas de second avis possible : on garde l'alerte
    return False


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
