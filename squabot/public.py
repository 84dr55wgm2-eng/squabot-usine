"""État de l'usine pour les applis, publié CHIFFRÉ à une adresse publique (branche « etat » de squabot-usine).
L'appli le lit sans compte GitHub : il suffit du code de l'appli (cerveau.yaml → appli.code), à coller une fois.
Chiffrement : AES-256-GCM, clé = PBKDF2-SHA256(code, sel fixe, 120 000 tours). Fichier = base64(nonce 12 o + chiffré)."""
import base64, json, os
import yaml
from . import config

SEL = b"squabot-etat-v1"
TOURS = 120_000


def code():
    c = yaml.safe_load((config.RACINE / "cerveau.yaml").read_text()) or {}
    return str((c.get("appli") or {}).get("code") or "").strip()


def chiffrer(donnees: bytes, mot: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    cle = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=SEL, iterations=TOURS).derive(mot.encode())
    nonce = os.urandom(12)
    return base64.b64encode(nonce + AESGCM(cle).encrypt(nonce, donnees, None)).decode()


def ecrire(sortie="etat.chiffre"):
    mot = code()
    if not mot: print("pas de code d'appli : état public non écrit", flush=True); return False
    etat = (config.RACINE / "data" / "etat.json").read_bytes()
    open(sortie, "w").write(chiffrer(etat, mot))
    print(f"état chiffré écrit ({len(etat)} octets) → {sortie}", flush=True)
    return True
