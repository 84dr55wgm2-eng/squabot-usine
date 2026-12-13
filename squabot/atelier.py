"""13/12 (référentiel § 5, mission M1-13) : chaque nouvelle version d'une branche chat/<id> de l'usine (livraison de Dot ou
de ChatGPT) est testée dans le dépôt PRIVÉ (atelier « Atelier des branches »), journaux privés. La passerelle appelle
lancer() à chaque tour : sans horaire de plus, sans minutes perdues quand rien n'a changé."""
import json, os, subprocess
from . import config

USINE = "https://github.com/84dr55wgm2-eng/squabot-usine"
PRIVE = "84dr55wgm2-eng/squabot"
LANCES = lambda: config.RACINE / "feuille-de-route" / "atelier" / "lances.json"
PAR_TOUR = 2                      # au plus 2 lancements par tour : une rafale de pushs ne vide pas les minutes privées


def branches(sortie=None):
    """{branche: sha} des branches chat/* de l'usine (git ls-remote, sans jeton : le dépôt est public)."""
    if sortie is None:
        sortie = subprocess.run(["git", "ls-remote", USINE, "refs/heads/chat/*"], capture_output=True, text=True,
                                timeout=60).stdout
    out = {}
    for l in sortie.splitlines():
        sha, _, ref = l.partition("\t")
        if ref.startswith("refs/heads/chat/") and len(sha) == 40: out[ref[len("refs/heads/"):]] = sha
    return out


def a_tester(actuelles, deja):
    """Branches dont la version n'a pas encore été lancée, la plus ancienne demande d'abord (ordre alphabétique stable)."""
    return [(b, s) for b, s in sorted(actuelles.items()) if deja.get(b) != s]


def lancer(lanceur=None):
    f = LANCES()
    try: deja = json.loads(f.read_text())
    except Exception: deja = {}
    try: nouv = a_tester(branches(), deja)
    except Exception as e:
        print(f"atelier : branches illisibles ({type(e).__name__})", flush=True); return []
    faits = []
    for b, sha in nouv[:PAR_TOUR]:
        cmd = ["gh", "workflow", "run", "atelier-branches.yml", "--repo", PRIVE, "-f", f"branche={b}", "-f", f"sha={sha}"]
        ok = (lanceur or (lambda c: subprocess.run(c, capture_output=True, timeout=60).returncode == 0))(cmd)
        print(f"atelier : {b} @ {sha[:7]} → {'lancé' if ok else 'lancement raté (réessai au prochain tour)'}", flush=True)
        if ok: deja[b] = sha; faits.append(b)
    if faits:
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(deja, indent=1, sort_keys=True) + "\n")
    return faits
