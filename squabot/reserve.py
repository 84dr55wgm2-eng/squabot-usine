"""Réserve de clips (11/12, créateur : « un clip téléchargé, il peut pas le mémoriser ? ») : le fichier d'un clip 𝕏 est
rangé dans une release du dépôt PRIVÉ après son premier téléchargement ; les étapes suivantes (fabrique, remontage) le
reprennent là au lieu de le redemander à 𝕏. Chaque fichier est retiré au bout de JOURS jours : rien ne s'accumule.
Sans jeton (SQUABOT_JETON_RESERVE) la réserve est simplement ignorée."""
import datetime, hashlib, json, os, subprocess
from pathlib import Path

ETIQUETTE, JOURS = "reserve-clips", 7


def _depot(): return os.environ.get("SQUABOT_DEPOT_DONNEES") or "84dr55wgm2-eng/squabot"
def cle(url): return hashlib.sha1(url.split("?")[0].rstrip("/").encode()).hexdigest()[:16]


def _gh(*args, delai=300):
    jeton = os.environ.get("SQUABOT_JETON_RESERVE")
    if not jeton or "PYTEST_CURRENT_TEST" in os.environ and not os.environ.get("SQUABOT_RESERVE_ESSAI"): return None
    try: return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=delai, env={**os.environ, "GH_TOKEN": jeton})
    except (OSError, subprocess.TimeoutExpired): return None


def reprendre(url, dossier):
    """Copie dans <dossier> les fichiers du clip déjà en réserve → liste des fichiers (vide si absent)."""
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    k = cle(url)
    r = _gh("release", "download", ETIQUETTE, "-R", _depot(), "-p", f"{k}__*", "-D", str(dossier), "--clobber")
    if not r or r.returncode: return []
    sortie = []
    for f in dossier.glob(f"{k}__*"):
        cible = dossier / f.name.split("__", 1)[1]; f.replace(cible); sortie.append(str(cible))
    return sorted(sortie)


def ranger(url, fichiers):
    """Dépose les fichiers du clip dans la réserve (une seule fois : --clobber remplace)."""
    fichiers = [Path(f) for f in fichiers if Path(f).is_file() and Path(f).stat().st_size < 1_900_000_000]
    if not fichiers: return False
    k = cle(url)
    noms = [f"{f}#{k}__{f.name}" for f in fichiers]          # « fichier#nom » : nom de l'asset
    r = _gh("release", "upload", ETIQUETTE, *noms, "-R", _depot(), "--clobber")
    if r and r.returncode:                                    # première fois : la release n'existe pas encore
        _gh("release", "create", ETIQUETTE, "-R", _depot(), "--title", "Réserve de clips", "--notes",
            f"Clips gardés {JOURS} jours pour ne les télécharger qu'une fois.", "--prerelease")
        r = _gh("release", "upload", ETIQUETTE, *noms, "-R", _depot(), "--clobber")
    return bool(r and not r.returncode)


def menage(jours=JOURS):
    """Retire de la réserve les fichiers de plus de <jours> jours → nombre retiré."""
    r = _gh("api", f"repos/{_depot()}/releases/tags/{ETIQUETTE}")
    if not r or r.returncode: return 0
    limite = (datetime.datetime.utcnow() - datetime.timedelta(days=jours)).isoformat()
    n = 0
    for a in json.loads(r.stdout or "{}").get("assets", []):
        if a.get("created_at", "9") < limite:
            d = _gh("api", "-X", "DELETE", f"repos/{_depot()}/releases/assets/{a['id']}")
            n += bool(d and not d.returncode)
    return n
