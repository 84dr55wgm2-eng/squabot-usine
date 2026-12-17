"""Opaque handles for the public factory matrix. No private filenames in job outputs."""
from hashlib import sha256
import hmac
from pathlib import Path
import re

_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}")
_HANDLE = re.compile(r"[0-9a-f]{64}")
_DOMAIN = b"squabot-factory-matrix-v1\0"


def _key(secret):
    if not isinstance(secret, str) or not secret:
        raise ValueError("Clé du sélecteur de fabrication absente")
    return secret.encode("utf-8")


def handle(slug, secret):
    if not isinstance(slug, str) or not _SLUG.fullmatch(slug):
        raise ValueError("Identifiant de fabrication hors format")
    return hmac.new(_key(secret), _DOMAIN + slug.encode("ascii"), sha256).hexdigest()


def publier_lot(slugs, secret):
    """Only HMACs leave the private checkout; the selection order stays unchanged."""
    _key(secret)
    refs = [handle(slug, secret) for slug in slugs]
    if len(refs) != len(set(refs)):
        raise ValueError("Sélection de fabrication non unique")
    return refs


def resoudre_lot(root, ref, secret):
    """Stable under changes in repository order; missing, ambiguous or unsafe => stop."""
    _key(secret)
    if not isinstance(ref, str) or not _HANDLE.fullmatch(ref):
        raise ValueError("Référence opaque hors format")
    root = Path(root)
    if not root.is_dir():
        raise ValueError("Données de fabrication inaccessibles")
    matches = []
    for folder in root.iterdir():
        manifest = folder / "video.json"
        if (not _SLUG.fullmatch(folder.name) or folder.is_symlink()
                or manifest.is_symlink() or not manifest.is_file()):
            continue
        if hmac.compare_digest(handle(folder.name, secret), ref):
            matches.append(folder.name)
    if len(matches) != 1:
        raise ValueError("Référence de fabrication introuvable ou ambiguë")
    return matches[0]


# 17/12 : même principe pour la liste des comptes du rédacteur (sortie de job publique, journaux masqués).
_DOMAIN_COMPTE = b"squabot-redaction-compte-v1\0"


def _handle_compte(nom, secret):
    if not isinstance(nom, str) or not _SLUG.fullmatch(nom):
        raise ValueError("Identifiant de compte hors format")
    return hmac.new(_key(secret), _DOMAIN_COMPTE + nom.encode("ascii"), sha256).hexdigest()


def publier_comptes(noms, secret):
    refs = [_handle_compte(n, secret) for n in noms]
    if len(refs) != len(set(refs)):
        raise ValueError("Sélection de comptes non unique")
    return refs


def resoudre_compte(dossier, ref, secret):
    """Dossier `comptes/` du privé ; absente, ambiguë ou hors format => arrêt (jamais un autre compte)."""
    _key(secret)
    if not isinstance(ref, str) or not _HANDLE.fullmatch(ref):
        raise ValueError("Référence de compte hors format")
    trouves = [f.stem for f in Path(dossier).glob("*.yaml")
               if not f.is_symlink() and _SLUG.fullmatch(f.stem) and hmac.compare_digest(_handle_compte(f.stem, secret), ref)]
    if len(trouves) != 1:
        raise ValueError("Référence de compte introuvable ou ambiguë")
    return trouves[0]
