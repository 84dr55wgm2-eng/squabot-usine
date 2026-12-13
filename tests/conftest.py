"""Réglages communs à toute la suite (13/12, mission M1-15 : tests instables et lancements refusés).

1. La mémoire des empreintes de clips (squabot/reprise.py) écrivait dans le VRAI dépôt privé pendant les tests
   (redacteur.sans_compilation → reprise.sans_reprise → retenir) : `outils/lancer.py` refusait ensuite le lancement
   (« données : modifications non commitées ») et l'état laissé d'un test changeait le résultat d'un autre.
   Chaque test a maintenant sa propre mémoire, vide, dans son dossier temporaire.
2. Garde-fou : à la fin de la suite, tout fichier du dépôt privé modifié par les tests est nommé et la suite échoue.
"""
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
    if not d or not (Path(d) / ".git").exists(): return None
    try:
        r = subprocess.run(["git", "status", "--porcelain"], cwd=d, capture_output=True, text=True, timeout=60)
        return set(r.stdout.splitlines())
    except Exception:
        return None


def pytest_sessionstart(session):
    session.config._prive_avant = _etat_prive()


def pytest_sessionfinish(session, exitstatus):
    avant = getattr(session.config, "_prive_avant", None)
    apres = _etat_prive()
    if avant is None or apres is None: return
    salis = sorted(apres - avant)
    if salis:
        print("\nTESTS QUI ÉCRIVENT DANS LE DÉPÔT PRIVÉ (à isoler dans tmp_path) :", ", ".join(l[3:] for l in salis[:12]))
        session.exitstatus = 1
