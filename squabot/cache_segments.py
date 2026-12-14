"""M1-25, cache local d'images RGB. Opt-in : aucune écriture dans la fabrique."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zlib

VERSION = "rgb24-bloc-zlib-v1"
MAX_BRUT = 64 * 1024 * 1024


@dataclass(frozen=True)
class Bloc:
    debut: int
    fin: int
    cle: str


def empreinte(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def source(p):
    """SHA du contenu, pas du nom, du mtime ou de la taille."""
    def sig(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns
    p = Path(p)
    with p.open("rb") as f:
        avant = sig(os.fstat(f.fileno()))
        sha = hashlib.file_digest(f, "sha256").hexdigest()
        if avant != sig(os.fstat(f.fileno())) or avant != sig(p.stat()):
            raise RuntimeError("source modifiée pendant son empreinte")
    return sha


def planifier(regions, *, globale, version_moteur, format_rgb, taille=12, marge=0):
    """Rend la fermeture temporelle explicite. Régions contiguës [debut,fin),
    leurs dépendances sont documentées par l'appelant (SHA, réglages, assets).
    Un effet à portée inconnue, un état caché ou un RNG non figé → rendu complet.
    """
    if (not isinstance(version_moteur, str) or not version_moteur or type(taille) is not int
            or taille < 1 or type(marge) is not int or marge < 0 or not regions):
        raise ValueError("Contrat de cache incomplet")
    pos = 0
    for d, f, dep in regions:
        if type(d) is not int or type(f) is not int or d != pos or f <= d or not isinstance(dep, dict) or not dep:
            raise ValueError("Régions non contiguës ou sans dépendances")
        pos = f
    commun = empreinte([VERSION, version_moteur, format_rgb, globale, marge])
    b = []
    for d, f, _ in regions:
        for a in range(d, f, taille):
            z = min(f, a+taille)
            deps = [(i, j, v) for i,j,v in regions if i < z+marge and a-marge < j]
            b.append(Bloc(a, z, empreinte([commun, a, z, deps])))
    return b


def _lire(p, attendu):
    try:
        with p.open("rb") as f:
            ent = f.read(32)
            # Les lectures et la décompression sont bornées même si le fichier est corrompu.
            comp = f.read(attendu+262145)
        if len(ent) != 32 or len(comp) > attendu+262144:
            return None
        d = zlib.decompressobj()
        brut = d.decompress(comp, attendu+1)
        if len(brut) != attendu or not d.eof or d.unused_data or d.unconsumed_tail:
            return None
        return brut if hashlib.sha256(brut).digest() == ent else None
    except (OSError, zlib.error):
        return None


def _ecrire(p, brut):
    fd, temp = tempfile.mkstemp(prefix=".bloc-", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(hashlib.sha256(brut).digest())
            f.write(zlib.compress(brut, level=1))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, p)
    finally:
        Path(temp).unlink(missing_ok=True)


def iterer(cache, blocs, octets_image, rendre, stats):
    """Retourne les images exactes. rendre(debut,fin) retourne des bytes RGB
    déjà et entièrement résolus. Cache local de confiance (pas partagé publiquement)."""
    if type(octets_image) is not int or octets_image < 1:
        raise ValueError("Format d'image invalide")
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    stats.setdefault("hit", 0)
    stats.setdefault("miss", 0)
    stats.setdefault("images_refaites", 0)
    stats.setdefault("ecritures_cache_ratees", 0)
    for b in blocs:
        attendu = (b.fin-b.debut)*octets_image
        if not 0 < attendu <= MAX_BRUT or len(b.cle) != 64 or any(c not in "0123456789abcdef" for c in b.cle):
            raise ValueError("Bloc hors limite")
        p = cache / (b.cle + ".rgbz")
        brut = _lire(p, attendu)
        if brut is None:
            brut = rendre(b.debut, b.fin)
            if not isinstance(brut, bytes) or len(brut) != attendu:
                raise ValueError("Rendu incomplet ou format incompatible")
            try:
                _ecrire(p, brut)
            except OSError:
                stats["ecritures_cache_ratees"] += 1
            stats["miss"] += 1
            stats["images_refaites"] += b.fin-b.debut
        else:
            stats["hit"] += 1
        for j in range(0, attendu, octets_image):
            yield memoryview(brut)[j:j+octets_image]
