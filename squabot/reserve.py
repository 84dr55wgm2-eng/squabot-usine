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


def _id_post(url):
    """Numéro du post 𝕏 d'un lien (« …/status/123 ») ou None."""
    import re
    m = re.search(r"/status/(\d+)", url or "")
    return m.group(1) if m else None


_NOMS = [None]


def noms(frais=False):
    """Noms des fichiers en réserve (une seule lecture par passage) ; [] sans jeton ou sans réserve."""
    if _NOMS[0] is None or frais:
        r = _gh("api", f"repos/{_depot()}/releases/tags/{ETIQUETTE}", "--paginate", "--jq", ".assets[].name", delai=60)
        _NOMS[0] = (r.stdout.split() if r and not r.returncode else [])
    return _NOMS[0]


def contient(url):
    """Le clip de ce lien est-il en réserve ? (12/12 : la fabrique n'attend plus 𝕏 pour un clip qu'elle a déjà.)"""
    k, i = cle(url), _id_post(url)
    return any(n.startswith(k + "__") or (i and n.startswith(i + "_")) for n in noms())


def reprendre(url, dossier):
    """Copie dans <dossier> les fichiers du clip déjà en réserve → liste des fichiers (vide si absent).
    12/12 (leçon reserve-jamais-servie) : « gh release upload fichier#texte » ne renomme PAS le fichier (le texte après #
    n'est qu'un libellé) : les 79 clips rangés depuis le 11/12 portaient leur nom d'origine « <numéro du post>_1.mp4 »
    et la recherche « <clé>__* » ne trouvait jamais rien. On cherche les deux noms."""
    dossier = Path(dossier); dossier.mkdir(parents=True, exist_ok=True)
    k, i = cle(url), _id_post(url)
    sortie = []
    for motif in (f"{k}__*",) + ((f"{i}_*",) if i else ()):
        r = _gh("release", "download", ETIQUETTE, "-R", _depot(), "-p", motif, "-D", str(dossier), "--clobber")
        if not r or r.returncode: continue
        for f in dossier.glob(motif):
            cible = dossier / (f.name.split("__", 1)[1] if "__" in f.name else f.name)
            if cible != f: f.replace(cible)
            sortie.append(str(cible))
        if sortie: break
    return sorted(set(sortie))


def ranger(url, fichiers):
    """Dépose les fichiers du clip dans la réserve sous le nom « <clé>__<nom> » (copie renommée : le nom de l'asset est
    celui du fichier envoyé)."""
    import shutil, tempfile
    fichiers = [Path(f) for f in fichiers if Path(f).is_file() and Path(f).stat().st_size < 1_900_000_000]
    if not fichiers: return False
    k = cle(url); tmp = Path(tempfile.mkdtemp())
    try:
        noms_ = []
        for f in fichiers:
            c = tmp / f"{k}__{f.name}"; shutil.copy(f, c); noms_.append(str(c))
        r = _gh("release", "upload", ETIQUETTE, *noms_, "-R", _depot(), "--clobber")
        if r and r.returncode:                                    # première fois : la release n'existe pas encore
            _gh("release", "create", ETIQUETTE, "-R", _depot(), "--title", "Réserve de clips", "--notes",
                f"Clips gardés {JOURS} jours pour ne les télécharger qu'une fois.", "--prerelease")
            r = _gh("release", "upload", ETIQUETTE, *noms_, "-R", _depot(), "--clobber")
        return bool(r and not r.returncode)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
