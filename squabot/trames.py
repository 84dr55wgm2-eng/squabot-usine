"""Trames BGR natives partagées pendant une fiche, sans modifier les capteurs.

Parité visée avec CAP_PROP_POS_MSEC de FFmpeg/OpenCV : H.264 MP4 progressif,
CFR prouvé par les PTS des paquets, démarrage à zéro. Pas de conversion
ni de cache sur disque. Si le contrat ne tient pas, conserver les lecteurs actuels.
"""
from dataclasses import dataclass
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import subprocess


MAX_MEMOIRE = 256 * 1024**2
MAX_PAQUETS = 3600  # borne la longueur du décodage et de la sonde
MAX_FICHIER = 128 * 1024**2


@dataclass(frozen=True)
class Format:
    largeur: int
    hauteur: int
    fps: Fraction
    nombre: int

    @property
    def duree(self):
        return self.nombre / float(self.fps)

    def indice(self, secondes):
        t = float(secondes)
        if not math.isfinite(t) or t < 0 or t >= self.duree:
            return None
        # La multiplication en millisecondes conserve l'ordre de calcul
        # du seek OpenCV ; le seek FFmpeg arrondit au plus proche (+ .5).
        i = math.floor((t * 1000 / 1000) * float(self.fps) + .5)
        return i if 0 <= i < self.nombre else None


def _format(infos):
    stream, = infos["streams"]
    if stream["codec_name"] != "h264" or stream.get("field_order") != "progressive":
        raise ValueError("codec ou entrelacement non couvert")
    fps, base = Fraction(stream["avg_frame_rate"]), Fraction(stream["time_base"])
    if fps != Fraction(stream["r_frame_rate"]) or not 1 <= fps <= 60 or base <= 0:
        raise ValueError("cadence incertaine")
    if any(float(x.get("rotation", 0)) != 0 for x in stream.get("side_data_list", [])):
        raise ValueError("rotation non couverte")
    w, h, n = int(stream["width"]), int(stream["height"]), int(stream["nb_frames"])
    if not (1 <= w <= 3840 and 1 <= h <= 3840 and 1 <= n <= MAX_PAQUETS):
        raise ValueError("format hors plafond")
    pts = sorted(int(p["pts"]) for p in infos["packets"])
    if len(pts) != n or any(pts[i] <= pts[i-1] for i in range(1, n)):
        raise ValueError("PTS absents, surnuméraires ou doublonnés")
    if pts[0] != 0 or any(abs(p*base - i/fps) > base for i, p in enumerate(pts)):
        raise ValueError("VFR ou chronologie non couverte")
    return Format(w, h, fps, n)


def _stat(f):
    s = f.stat()
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def _sonder(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_streams", "-show_packets", "-show_entries",
                        "stream=codec_name,width,height,avg_frame_rate,r_frame_rate,time_base,nb_frames,field_order:"
                        "stream_side_data=rotation:packet=pts", "-of", "json", str(path)],
                       check=True, capture_output=True, text=True, timeout=8)
    return _format(json.loads(r.stdout))


def grille_qualite(duree, pas):
    t = pas / 2
    while t < duree:
        yield t
        t += pas


def grille_suivi(duree, par_seconde):
    return [i / par_seconde for i in range(max(2, int(duree * par_seconde)))]


class Fournisseur:
    def __init__(self, path, format_, signature, images):
        self.path, self.format, self.signature, self._images = path, format_, signature, images

    def convient(self, path):
        try:
            f = Path(path).resolve(strict=True)
            return f == self.path and _stat(f) == self.signature
        except OSError:
            return False

    def image(self, secondes):
        # Les capteurs peuvent annoter leur vue : ne pas modifier la trame
        # conservée ou contaminer les capteurs qui suivent.
        fr = self._images.get(self.format.indice(secondes))
        return None if fr is None else fr.copy()


def preparer(path, planning, *, memoire=MAX_MEMOIRE):
    """Regroupe les instants de la fiche, effectue un seul grab séquentiel BGR.

    Le ffprobe des *paquets* ne demande pas de décoder les pixels. Un échec
    quelconque rend None ; le chemin historique reste l'autorité.
    """
    import cv2
    frs = {}
    cap = None
    try:
        f = Path(path).resolve(strict=True)
        if not f.is_file() or f.suffix.lower() != ".mp4":
            return None
        sig = _stat(f)
        if not 0 < sig[2] <= MAX_FICHIER:
            return None
        fmt = _sonder(f)
        t = planning(fmt)
        idx = sorted({i for x in t if (i := fmt.indice(x)) is not None})
        if not idx or len(idx)*fmt.largeur*fmt.hauteur*3 > memoire:
            return None
        cap = cv2.VideoCapture(str(f))
        if not cap.isOpened() or cap.getBackendName() != "FFMPEG":
            return None
        if (abs(cap.get(cv2.CAP_PROP_FPS) - float(fmt.fps)) > 1e-6
                or int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) != fmt.nombre
                or (int(cap.get(3)),int(cap.get(4))) != (fmt.largeur,fmt.hauteur)):
            return None
        i = 0
        for k in idx:
            while i <= k:
                if not cap.grab():
                    return None
                i += 1
            ok, fr = cap.retrieve()
            if not ok or fr.dtype.name != "uint8" or fr.shape != (fmt.hauteur,fmt.largeur,3):
                return None
            frs[k] = fr
        return Fournisseur(f, fmt, sig, frs) if _stat(f) == sig else None
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError, OverflowError,
            subprocess.SubprocessError, cv2.error):
        return None
    finally:
        if cap is not None:
            cap.release()


def pour_fiche(path, plans, pas, avec_suivi):
    """Même planning que _images et le premier passage de suivi.suivre."""
    if os.getenv("SQUABOT_TRAMES_PARTAGEES") != "1" or not math.isfinite(pas) or pas < 0.1:
        return None

    def planifier(fmt):
        grille = list(grille_qualite(fmt.duree, pas))
        if not avec_suivi or not grille:
            return grille
        p = plans or [(1, 0., round(grille[-1], 2) + pas / 2)]
        reserve = []
        for _, d, f in p:
            if f - d >= 0.8:
                instants = grille_suivi(min(8.0, f-d), 4)
                grille.extend(d+t for t in instants)
                # suivre() affine au plus deux fois, chaque fois au milieu
                # de deux observations voisines. Prévoir ces pixels sans
                # anticiper les détections ni exécuter le modèle dessus.
                enrichis = instants
                for _ in range(2):
                    milieux = [round((a+b)/2, 3) for a,b in zip(enrichis, enrichis[1:])]
                    reserve.extend(d+t for t in milieux)
                    enrichis = sorted(set(enrichis + milieux))
        total = len({fmt.indice(t) for t in grille + reserve} - {None})
        return grille + reserve if total*fmt.largeur*fmt.hauteur*3 <= MAX_MEMOIRE else grille

    return preparer(path, planifier)
