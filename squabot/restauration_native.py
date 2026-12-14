"""Lot de cadrages natifs d'une fabrication. Le cache Lanczos reste toujours utilisable."""
import hashlib
import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import restauration_gpu as gpu


def mesurer(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                        "-show_entries", "stream=width,height,duration,nb_read_frames", "-of", "json", str(f)],
                       capture_output=True, text=True, check=True, timeout=90)
    if r.stderr: raise ValueError("décodage")
    s = json.loads(r.stdout)["streams"][0]
    return (s["width"], s["height"]), int(s["nb_read_frames"]), float(s["duration"])


def verifier(source, rendu, agrandir=False):
    if not rendu.is_file(): return "absent"
    (w, h), n, duree = mesurer(source)
    taille, images, temps = mesurer(rendu)
    k = 1440 / min(w, h) if agrandir else 1
    if taille != tuple(2 * round(x * k / 2) for x in (w, h)): return "dimensions"
    if not n or images != n: return "images"
    if not duree > 0 or not abs(temps - duree) < .01: return "durée"


def encoder(src, deb, duree, filtre, sortie):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{deb:g}", "-i", str(src),
                    "-t", f"{duree:.2f}", "-filter_complex", filtre, "-an", "-c:v", "libx264", "-crf", "10",
                    "-preset", "fast", "-pix_fmt", "yuv420p", str(sortie)], capture_output=True, check=True, timeout=420)


@dataclass
class Passage:
    source: str
    debut: float
    duree: float
    vitesse: float
    avant: str
    apres: str

    def cache(self, clip, dossier):
        cle = hashlib.sha256(repr((self, Path(self.source).stat().st_mtime_ns, clip)).encode()).hexdigest()[:24]
        return dossier / f"compact_v1_{cle}.mp4"


class Lot:
    def __init__(self, actif=True):
        """`actif` : la fabrication ne demande la carte que si la vidéo ou l'atelier l'a voulu (mise en service pas à pas)."""
        self.passages = {}
        self.rendus = {}
        self.raisons = {}
        self.secondes = 0
        self.refus = "indisponible"
        try:
            self.permis = bool(actif) and gpu.disponible()
            if not self.permis and gpu.restant() <= 0: self.refus = "plafond"
        except Exception: self.permis = False

    def preparer(self, ent):
        attente = {}
        for i, (clip, p) in enumerate(self.passages.items()):
            src = ent / f"p{i:04}.mp4"
            try:
                cible = p.cache(clip, ent.parent.parent)
                if cible.exists() and not verifier(clip, cible):
                    self.rendus[clip] = str(cible)
                    continue
                brut = ent.parent / src.name
                encoder(p.source, p.debut, p.duree * p.vitesse + .5, p.avant, brut)
                brut.replace(src)
                attente[clip] = (src, cible)
            except Exception: self.raisons[clip] = "préparation"
        return attente

    def calculer(self, ent, res):
        ent.mkdir()
        attente = self.preparer(ent)
        if not attente: return
        images = sum(int((p.duree * p.vitesse + .5) * 30) for c, p in self.passages.items() if c in attente)
        # délai : démarrage de la carte (~3 min) + 4 images par seconde au pire ; au-delà, lanczos reste en place
        _, self.secondes, mesures, _, code, _ = gpu.lancer(ent, res, plafond=min(900, 240 + images // 4))
        for clip, (src, cible) in attente.items():
            if code:
                self.raisons[clip] = {-4: "journal", -3: "plafond", -2: "délai"}.get(code, "carte")
                continue
            try:
                grand = res / f"{src.stem}__compact.mp4"
                raison = verifier(src, grand, True)
                if raison == "absent" and any(e.get("erreur") == "budget de carte atteint" and
                        e.get("clip", src.name) == src.name for e in mesures.get("essais", [])):
                    raison = "plafond"
                if not raison:
                    p = self.passages[clip]
                    fini = res / src.name
                    encoder(grand, 0, p.duree, p.apres, fini)
                    raison = verifier(clip, fini)
                if raison: self.raisons[clip] = raison
                else:
                    fini.replace(cible)
                    self.rendus[clip] = str(cible)
            except Exception: self.raisons[clip] = "invalide"

    def terminer(self, cache, clips, apercu):
        utiles = {c for c, _ in clips.values()}
        self.passages = {c: p for c, p in self.passages.items() if c in utiles}
        if self.permis and self.passages:
            try:
                with tempfile.TemporaryDirectory(dir=cache) as d:
                    self.calculer(Path(d) / "entrees", Path(d) / "sortie")
            except Exception: pass
        self.apercus = {}
        for clip, rendu in list(self.rendus.items()):
            try: self.apercus[clip] = apercu(rendu)
            except Exception:
                del self.rendus[clip]
                self.raisons[clip] = "aperçu"
        bilan = {"passages": 0, "secondes_carte": self.secondes, "replis": {}}
        for clip, _ in clips.values():
            if clip not in self.passages: continue
            if clip in self.rendus: bilan["passages"] += 1
            else:
                raison = self.raisons.get(clip, "carte" if self.permis else self.refus)
                r = bilan["replis"]
                r[raison] = r.get(raison, 0) + 1
        return bilan
