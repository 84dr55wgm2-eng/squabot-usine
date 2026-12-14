"""Réglages communs à toute la suite (13/12, mission M1-15 : tests instables et lancements refusés).

1. La mémoire des empreintes de clips (squabot/reprise.py) écrivait dans le VRAI dépôt privé pendant les tests
   (redacteur.sans_compilation → reprise.sans_reprise → retenir) : `outils/lancer.py` refusait ensuite le lancement
   (« données : modifications non commitées ») et l'état laissé d'un test changeait le résultat d'un autre.
   Chaque test a maintenant sa propre mémoire, vide, dans son dossier temporaire.
2. Garde-fou : à la fin de la suite, tout fichier du dépôt privé modifié par les tests est nommé et la suite échoue.
"""
import hashlib
import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _empreintes_isolees(tmp_path, monkeypatch):
    from squabot import reprise
    monkeypatch.setattr(reprise, "_fichier", lambda: tmp_path / "empreintes_clips.json")
    monkeypatch.setattr(reprise, "_MEM", None)
    monkeypatch.setattr(reprise, "_SIG", {})


def _etat_prive():
    d = os.environ.get("SQUABOT_DONNEES")
    if not d or not (Path(d) / ".git").exists():
        return None
    def git(*arguments):
        return subprocess.run(["git", *arguments], cwd=d, capture_output=True,
                              check=True, timeout=60).stdout
    # 14/12 : compteurs écrits par le relais de Chat (autre processus), pas par un test : comme le lanceur, on les ignore.
    hors = [":(exclude)data/analyse/relais.json", ":(exclude)data/analyse/relais_chat_compte.json"]
    statut = frozenset(l for l in git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                                     "--no-renames", "--", ".", *hors).split(b"\x00") if l)
    args = ("--binary", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames")
    # Deux vues distinctes : index → travail et HEAD → index. Le code d'état seul
    # ne voit ni réécriture d'un fichier déjà sale ni modification annulée entre index/travail.
    diff = (hashlib.sha256(git("diff", *args, "--", ".", *hors)).hexdigest(),
            hashlib.sha256(git("diff", "--cached", *args, "--", ".", *hors)).hexdigest())
    return statut, diff


def pytest_sessionstart(session):
    try:
        session.config._prive_avant = _etat_prive()
    except (OSError, subprocess.SubprocessError) as e:
        pytest.exit(f"Impossible de lire l'état initial du dépôt privé ({type(e).__name__})", returncode=1)


def pytest_sessionfinish(session, exitstatus):
    avant = getattr(session.config, "_prive_avant", None)
    if avant is None:
        return
    try:
        apres = _etat_prive()
    except (OSError, subprocess.SubprocessError):
        apres = None
    if apres != avant:
        if apres is None:
            detail = "état final illisible"
        else:
            changements = sorted(apres[0] ^ avant[0]) or sorted(apres[0] | avant[0])
            detail = ", ".join(os.fsdecode(l[3:]) for l in changements[:12]) or "diff du contenu"
        print("\nTESTS QUI ÉCRIVENT DANS LE DÉPÔT PRIVÉ (ou dépôt changé pendant le test) : " + detail)
        session.exitstatus = 1


@pytest.fixture(autouse=True)
def _orphelines_reelles_intouchables(monkeypatch, tmp_path_factory):
    """14/12 : en_boite() appelle purger_boite(), qui efface les orphelines de plus de 24 h. Un test passant par là
    sans isoler la boîte effaçait une vraie demande du dépôt privé (garde M1-15 rouge deux fois). Pendant les
    tests, les orphelines du vrai dépôt sont redirigées vers un dossier temporaire ; un test qui isole ATTENTE garde
    son propre dossier."""
    from squabot import passerelle as P
    reel = P.ATTENTE().resolve()
    faux = tmp_path_factory.mktemp("orphelines")
    origine = P.ORPHELINES
    monkeypatch.setattr(P, "ORPHELINES", lambda: faux if P.ATTENTE().resolve() == reel else origine())


@pytest.fixture(autouse=True)
def _boite_reelle_intouchable(monkeypatch, tmp_path_factory):
    """14/12 (même famille que les orphelines) : purger_boite() et en_boite() effaçaient ou ajoutaient de vraies demandes
    dans data/analyse/passerelle_boite (4 demandes et leurs planches effacées, lancement du banc refusé deux fois).
    Pendant les tests, la vraie boîte est remplacée par un dossier temporaire vide ; un test qui isole BOITE garde la sienne."""
    from squabot import passerelle as P
    reel = P.BOITE().resolve()
    faux = tmp_path_factory.mktemp("boite") / "passerelle_boite"
    faux.mkdir()                                  # vide : copier la vraie boîte échouait quand elle changeait pendant la copie
    origine = P.BOITE
    monkeypatch.setattr(P, "BOITE", lambda: faux if origine().resolve() == reel else origine())
