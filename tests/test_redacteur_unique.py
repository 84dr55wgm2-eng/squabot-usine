"""18/12 (leçon redacteur-un-seul-passage) : 12 passages du rédacteur en 2 h 30 (11 relancés par fabriquer, publier, coeur,
ia-tpu), chacun avec 4 rédacteurs en parallèle : toutes les clés IA saturées (Gemini 429, Kilo hors budget), scripts vides,
« écrites : [] » partout, et des jobs en attente remplacés par le passage suivant (passages « cancelled »).
Garde-fou : pas de relance du rédacteur (fabriquer, publier, ia-tpu) tant qu'un passage tourne ou attend ; le cron de
l'heure reste seul maître, une file par chaîne (leçon redaction-parallele : pas de file unique pour tout l'atelier)."""
import os, stat, subprocess
from pathlib import Path
import yaml

USINE = Path(__file__).resolve().parents[1]


def test_les_ateliers_relancent_le_redacteur_par_relancer():
    """Toute relance du rédacteur par un autre atelier passe par outils/relancer.sh (qui saute si un passage est actif)."""
    for p in (USINE / ".github/workflows").glob("*.yml"):
        if p.name == "redacteur.yml": continue
        for l in p.read_text().splitlines():
            if "redacteur.yml" in l and "workflow run" in l:
                assert False, f"{p.name} relance le rédacteur sans outils/relancer.sh"


def _relancer(tmp_path, actifs):
    faux = tmp_path / "bin"; faux.mkdir()
    journal = tmp_path / "appels.txt"
    (faux / "gh").write_text(f"""#!/usr/bin/env bash
echo "$@" >> {journal}
if [ "$1" = api ]; then echo {actifs}; exit 0; fi
exit 0
""")
    (faux / "gh").chmod(0o755)
    env = {**os.environ, "PATH": f"{faux}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "a/b"}
    r = subprocess.run(["bash", str(USINE / "outils/relancer.sh"), "redacteur.yml", "--repo", "a/b", "-f", "max=1"],
                       env=env, capture_output=True, text=True, timeout=30)
    return r, journal.read_text() if journal.exists() else ""


def test_pas_de_relance_du_redacteur_s_il_tourne_deja(tmp_path):
    r, appels = _relancer(tmp_path, 1)
    assert r.returncode == 0 and "workflow run" not in appels and "déjà" in r.stdout + r.stderr


def test_relance_du_redacteur_s_il_ne_tourne_pas(tmp_path):
    r, appels = _relancer(tmp_path, 0)
    assert r.returncode == 0 and "workflow run redacteur.yml" in appels


def test_lanceur_refuse_un_second_redacteur():
    """18/12 13:30 UTC : outils/lancer.py a lancé un passage du rédacteur alors qu'un autre tournait (lancé par un atelier) :
    le garde-fou ne couvrait que relancer.sh. Le lanceur refuse lui aussi un second passage du rédacteur."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("lancer_u", Path(__file__).resolve().parent.parent / "outils" / "lancer.py")
    L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
    appels = []
    def gh(chemin, *opts):
        appels.append(chemin)
        return "1" if "/runs?" in chemin else ""
    L._gh, L.DONNEES, L.USINE = gh, Path("/nulle-part"), Path("/nulle-part")
    L.tests_verts = lambda *a, **k: ""
    assert any("tourne déjà" in p for p in L.verifier_reseau("redacteur.yml"))
    assert not any("tourne déjà" in p for p in L.verifier_reseau("publier.yml"))
