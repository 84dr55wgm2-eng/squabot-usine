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


_CLES = {}


def cle(mot: str) -> bytes:
    """Clé AES dérivée du code (calculée une fois : 120 000 tours par fichier serait trop lent pour ~250 médias)."""
    if mot not in _CLES:
        from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
        from cryptography.hazmat.primitives import hashes
        _CLES[mot] = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=SEL, iterations=TOURS).derive(mot.encode())
    return _CLES[mot]


def chiffrer_octets(donnees: bytes, mot: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = os.urandom(12)
    return nonce + AESGCM(cle(mot)).encrypt(nonce, donnees, None)


def dechiffrer_octets(brut: bytes, mot: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(cle(mot)).decrypt(brut[:12], brut[12:], None)


def chiffrer(donnees: bytes, mot: str) -> str:
    return base64.b64encode(chiffrer_octets(donnees, mot)).decode()


def nom_opaque(chemin: str, mot: str) -> str:
    """17/12 : nom public d'un média (stable, impossible à deviner sans le code). La table voyage dans l'état chiffré."""
    import hashlib, hmac
    return "x/" + hmac.new(mot.encode(), b"squabot-media-v1\0" + chemin.encode(), hashlib.sha256).hexdigest()[:40] + ".bin"


def publier(sortie="etat.chiffre"):
    """17/12 : la branche publique ne porte plus que l'état chiffré et des médias chiffrés aux noms opaques
    (avant : vidéos non publiées, miniatures, planches et photos de profil des chaînes en clair)."""
    import tempfile
    from pathlib import Path
    mot = code()
    if not mot: print("pas de code d'appli : état public non écrit", flush=True); return False
    final = Path(sortie).parent / "medias"
    table = {}
    with tempfile.TemporaryDirectory() as clair:
        medias(clair)
        for f in sorted(Path(clair).rglob("*")):
            if not f.is_file(): continue
            chemin = f.relative_to(clair).as_posix()
            nom = nom_opaque(chemin, mot)
            (final / nom).parent.mkdir(parents=True, exist_ok=True)
            (final / nom).write_bytes(chiffrer_octets(f.read_bytes(), mot))
            table[chemin] = nom
    print(f"  médias chiffrés : {len(table)}", flush=True)
    return ecrire(sortie, {"medias": table})


def ecrire(sortie="etat.chiffre", ajout=None):
    mot = code()
    if not mot: print("pas de code d'appli : état public non écrit", flush=True); return False
    etat = (config.RACINE / "data" / "etat.json").read_bytes()
    if ajout:
        etat = json.dumps({**json.loads(etat), **ajout}, ensure_ascii=False).encode()
    open(sortie, "w").write(chiffrer(etat, mot))
    print(f"état chiffré écrit ({len(etat)} octets) → {sortie}", flush=True)
    return True


def essai(mp4, titre, chaine="", note="", garder=10):
    """07/12 (créateur) : range une vidéo d'essai pour l'appli (aperçu 640 px dans data/essais/appli + essais.json)."""
    import datetime, json, subprocess
    from pathlib import Path
    d = config.RACINE / "data" / "essais" / "appli"; d.mkdir(parents=True, exist_ok=True)
    vid = "essai-" + datetime.datetime.utcnow().strftime("%m%d-%H%M%S") + "-" + "".join(c for c in Path(mp4).stem if c.isalnum())[:20]
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf", "scale=-2:1080", "-c:v", "libx264", "-preset", "veryfast",
                        "-crf", "24", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(d / f"{vid}.mp4")])
    if r.returncode: return None
    f = d / "essais.json"
    liste = json.loads(f.read_text()) if f.exists() else []
    quand = (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).strftime("%d/%m %H:%M") + " (Ottawa)"
    liste.insert(0, {"id": vid, "titre": titre, "chaine": chaine, "note": note, "quand": quand})
    for x in liste[garder:]: (d / f"{x['id']}.mp4").unlink(missing_ok=True)
    f.write_text(json.dumps(liste[:garder], ensure_ascii=False, indent=1))
    return vid


def medias(dossier):
    """Miniatures (m/), vignettes des sujets (s/), photos de profil (a/), planches (p/), aperçus (v/), écrits EN CLAIR dans
    un dossier temporaire : `publier` les chiffre ensuite (17/12 : ils révélaient des vidéos pas encore sorties et nos chaînes)."""
    import json
    from pathlib import Path
    from PIL import Image
    dossier = Path(dossier)
    etat = json.loads((config.RACINE / "data" / "etat.json").read_text())
    def petit(src, dst, largeur=480):
        if not src.exists(): return
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            im = Image.open(src).convert("RGB"); im.thumbnail((largeur, largeur)); im.save(dst, "JPEG", quality=78)
        except Exception as e: print("  image", src, e)
    vids = config.RACINE / "data" / "videos"
    for liste in ("a_venir", "dernieres", "a_poster", "a_traiter"):
        for x in etat.get(liste) or []:
            petit(vids / x["id"] / "miniature.jpg", dossier / "m" / f"{x['id']}.jpg")
            if x.get("planche"): petit(vids / x["id"] / "planche.jpg", dossier / "p" / f"{x['id']}.jpg", 1400)
    for su in etat.get("sujets") or []:
        if su.get("id"): petit(config.RACINE / "data" / "x" / "vus" / su["id"] / "vignette.jpg", dossier / "s" / f"{su['id']}.jpg")
    for c in etat.get("chaines") or []:
        petit(config.RACINE / "data" / "avatars" / f"{c['id']}.jpg", dossier / "a" / f"{c['id']}.jpg", 240)
    for x in etat.get("essais") or []:             # 07/12 : aperçus des essais, déjà réduits, copiés tels quels
        src = config.RACINE / "data" / "essais" / "appli" / f"{x['id']}.mp4"
        if src.exists(): (dossier / "v").mkdir(parents=True, exist_ok=True); (dossier / "v" / f"{x['id']}.mp4").write_bytes(src.read_bytes())
    apercus(etat, dossier)


ETAT_PUBLIC = "https://raw.githubusercontent.com/84dr55wgm2-eng/squabot-usine/etat/"


def apercus(etat, dossier, hauteur=1080):   # 07/12 : le créateur voit la vraie qualité
    """05/12 (créateur : « je n'arrive même pas à voir la vidéo » dans À régler) : aperçu léger (360×640, ~2 Mo) de chaque
    vidéo à régler ou à venir, servi par le réveil Cloudflare (/v/<id>.mp4). Un aperçu déjà publié est repris tel quel."""
    import shutil, subprocess, tempfile, urllib.request
    from pathlib import Path
    ids = [x["id"] for l in ("a_traiter", "a_venir") for x in etat.get(l) or [] if x.get("apercu")]
    if not ids: return
    if not shutil.which("ffmpeg"): print("  aperçus : ffmpeg absent", flush=True); return
    (Path(dossier) / "v").mkdir(parents=True, exist_ok=True)
    depot = os.environ.get("SQUABOT_DEPOT_DONNEES", "84dr55wgm2-eng/squabot")
    for vid in dict.fromkeys(ids):
        dst = Path(dossier) / "v" / f"{vid}.mp4"
        try:   # 17/12 : l'aperçu déjà publié est chiffré sous un nom opaque ; on le reprend déchiffré
            mot = code()
            brut = urllib.request.urlopen(ETAT_PUBLIC + nom_opaque(f"v/{vid}.mp4", mot), timeout=30).read()
            dst.write_bytes(dechiffrer_octets(brut, mot)); continue
        except Exception: pass
        try:   # premier passage après le 17/12 : l'ancien aperçu en clair, repris une dernière fois (pas de réencodage)
            dst.write_bytes(urllib.request.urlopen(ETAT_PUBLIC + f"v/{vid}.mp4", timeout=30).read()); continue
        except Exception: pass
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GH_TOKEN": os.environ.get("JETON_VIDEOS") or os.environ.get("GH_TOKEN", "")}   # 05/12 : jeton qui voit le dépôt privé
            r = subprocess.run(["gh", "release", "download", vid, "-R", depot, "-p", "video.mp4", "-D", tmp], capture_output=True, text=True, env=env)
            src = Path(tmp) / "video.mp4"
            if r.returncode or not src.exists(): print("  aperçu", vid, ": vidéo introuvable", r.stderr[-120:], flush=True); continue
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"scale=-2:{hauteur}", "-c:v", "libx264", "-preset", "veryfast",
                                "-crf", "30", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(dst)], capture_output=True, text=True)
            print("  aperçu", vid, "ok" if r.returncode == 0 else r.stderr[-200:], flush=True)

