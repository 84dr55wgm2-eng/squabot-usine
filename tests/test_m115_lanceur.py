import importlib.util
import json

from pathlib import Path

import subprocess
import sys
from types import SimpleNamespace

import pytest

from outils import lancer


@pytest.fixture
def gate(monkeypatch, tmp_path):
    monkeypatch.setattr(lancer, "TESTS_VERTS", tmp_path/"verts.json")
    monkeypatch.setattr(lancer, "_version_code", lambda: {"usine":"fixe"})
    return lancer.TESTS_VERTS


@pytest.mark.parametrize("code,stderr", [(-11,"Fatal Python error"), (1,"TESTS QUI ÉCRIVENT"), (2,"KeyboardInterrupt")])
def test_resume_vert_ne_cache_pas_retour_rouge(gate, monkeypatch, code, stderr):
    monkeypatch.setattr(lancer.subprocess,"run",lambda *a,**k:SimpleNamespace(
        returncode=code,stdout="4 passed in 0.04s",stderr=stderr))
    r=lancer.tests_verts()
    assert r and str(code) in r and stderr in r
    assert not gate.exists()


def test_ancien_cache_invalide_et_cache_actuel(gate,monkeypatch):
    from datetime import datetime,timezone
    gate.write_text(json.dumps({"version":{"usine":"fixe"},"le":datetime.now(timezone.utc).isoformat()}))
    appels=[]
    def passer(*a,**k):
        appels.append(a)
        return SimpleNamespace(returncode=0,stdout="4 passed in 0.04s",stderr="")
    monkeypatch.setattr(lancer.subprocess,"run",passer)
    assert lancer.tests_verts() is None
    assert json.loads(gate.read_text())["schema"]==2
    assert lancer.tests_verts() is None and len(appels)==1


def test_temps_limite_sans_cache(gate, monkeypatch):
    def bloqué(*a,**k):
        raise subprocess.TimeoutExpired(a[0],k["timeout"])
    monkeypatch.setattr(lancer.subprocess,"run",bloqué)
    assert "délai" in lancer.tests_verts().lower()
    assert not gate.exists()


def _git(d,*a):
    subprocess.run(["git", "-C", str(d), *a], check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def test_garde_vue_porcelain_identique_mais_contenu_change(tmp_path, monkeypatch):
    f=tmp_path/"suivi.txt";f.write_text("base")
    _git(tmp_path,"init","-q")
    _git(tmp_path,"add","suivi.txt")
    _git(tmp_path,"-c","user.name=Test","-c","user.email=test@example.invalid","commit","-qm","base")
    f.write_text("deja sale")
    monkeypatch.setenv("SQUABOT_DONNEES",str(tmp_path))
    spec=importlib.util.spec_from_file_location("garde_m115", Path(__file__).with_name("conftest.py"))
    g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
    session=SimpleNamespace(config=SimpleNamespace(),exitstatus=0)
    g.pytest_sessionstart(session)
    f.write_text("modifie encore")
    g.pytest_sessionfinish(session,0)
    assert session.exitstatus==1


def test_relecture_version_avant_cache(gate, monkeypatch):
    versions=iter([{"usine":"a"},{"usine":"b"}])
    monkeypatch.setattr(lancer,"_version_code",lambda:next(versions))
    monkeypatch.setattr(lancer.subprocess,"run",lambda *a,**k:SimpleNamespace(
        returncode=0,stdout="4 passed in 0.04s",stderr=""))
    assert "changé pendant" in lancer.tests_verts()
    assert not gate.exists()


def test_vrai_processus_interrompu_apres_resume(gate, monkeypatch):
    lancer_vraiment = subprocess.run
    code = ("import os,signal,resource;"
            "resource.setrlimit(resource.RLIMIT_CORE,(0,0));"
            "print('1 passed in 0.10s',flush=True);os.kill(os.getpid(),signal.SIGTERM)")
    def sortir(*a, **k):
        return lancer_vraiment([sys.executable,"-c",code],capture_output=True,text=True,timeout=5)
    monkeypatch.setattr(lancer.subprocess,"run",sortir)
    assert "SIGTERM" in lancer.tests_verts()
    assert not gate.exists()


def test_garde_prive_ignore_les_compteurs_du_relais(tmp_path, monkeypatch):
    """14/12 : le relais de Chat écrit ses compteurs pendant la suite ; ce n'est pas un test qui fuit."""
    import subprocess
    import conftest
    d = tmp_path / "prive"; (d / "data/analyse").mkdir(parents=True)
    for n in ("relais.json", "relais_chat_compte.json", "autre.json"):
        (d / "data/analyse" / n).write_text("{}")
    git = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)
    git("init", "-q"); git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    monkeypatch.setenv("SQUABOT_DONNEES", str(d))
    avant = conftest._etat_prive()
    (d / "data/analyse/relais.json").write_text('{"n": 1}')
    (d / "data/analyse/relais_chat_compte.json").write_text('{"n": 2}')
    assert conftest._etat_prive() == avant
    (d / "data/analyse/autre.json").write_text('{"n": 3}')
    assert conftest._etat_prive() != avant


def test_purge_ne_touche_jamais_les_vraies_orphelines():
    """14/12 : une purge lancée pendant les tests (via en_boite) effaçait une vraie demande orpheline du dépôt privé."""
    from squabot import passerelle as P
    vraies = P.ATTENTE() / "_orphelines"
    avant = sorted(f.name for f in vraies.glob("*.json")) if vraies.is_dir() else []
    P.purger_boite([])
    apres = sorted(f.name for f in vraies.glob("*.json")) if vraies.is_dir() else []
    assert apres == avant
