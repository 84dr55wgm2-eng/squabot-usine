"""Replay the Cœur guard and concurrent writes without GitHub or private data."""

import importlib.util
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pytest import raises

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "outils" / "pousser.sh"


def charger(nom):
    spec = importlib.util.spec_from_file_location(nom, ROOT / "outils" / f"{nom}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


reveil = charger("reveiller_coeur")
fusion = charger("fusion_ecriture")


def test_rejeu_reveils_sur_24h():
    appels = []
    courant = {"runs": []}
    origine = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def gh(*args):
        if args[:2] == ("workflow", "run"):
            appels.append(heure)
            courant["runs"].insert(0, {"id": len(appels), "created_at": heure.isoformat(), "status": "queued"})
            return ""
        champs = dict(arg.split("=", 1) for arg in args if "=" in arg)
        return json.dumps({"workflow_runs": [
            run for run in courant["runs"] if run["status"] == champs.get("status", run["status"])
        ][:int(champs["per_page"])]})

    for i in range(48):
        heure = origine + timedelta(minutes=30 * i)
        for run in courant["runs"]:
            run["status"] = "completed"
        assert reveil.demander("exemple/depot", "publier.yml", "main", 120, gh=gh, maintenant=heure) == "lancement demandé"
        assert reveil.demander("exemple/depot", "publier.yml", "main", 120, gh=gh, maintenant=heure) == "atelier actif ou en file"
        courant["runs"][0]["status"] = "completed"
        assert reveil.demander("exemple/depot", "publier.yml", "main", 120, gh=gh, maintenant=heure) == "réveil récent"
    assert len(appels) == len(set(appels)) == 48


def test_rearmement_ne_confond_pas_soi_et_la_file():
    def gh(*args):
        if args[:2] == ("workflow", "run"):
            raise AssertionError("la relève est déjà en file")
        actifs = [{"id": 42}] if "status=in_progress" in args else []
        attente = [{"id": 43}] if "status=queued" in args else []
        return json.dumps({"workflow_runs": actifs + attente})

    assert reveil.demander("exemple/depot", "coeur.yml", "main", 0, "42", gh=gh) == "atelier actif ou en file"


def test_dispatch_incertain_ne_reessaie_pas():
    appels = []

    def gh(*args):
        if args[:2] == ("workflow", "run"):
            appels.append(args)
            raise subprocess.TimeoutExpired(args, 1)
        return '{"workflow_runs": []}'

    assert reveil.demander("exemple/depot", "publier.yml", "main", 0, gh=gh).startswith("dispatch incertain")
    assert len(appels) == 1

    def indisponible(*args):
        raise subprocess.CalledProcessError(1, args)

    assert reveil.demander("exemple/depot", "publier.yml", "main", 0, gh=indisponible).startswith("lecture indisponible")


def git(cwd, *args, check=True):
    env = dict(os.environ, GIT_AUTHOR_NAME="Banc", GIT_AUTHOR_EMAIL="banc@example.invalid",
               GIT_COMMITTER_NAME="Banc", GIT_COMMITTER_EMAIL="banc@example.invalid")
    return subprocess.run(["git", *args], cwd=cwd, env=env, text=True, capture_output=True, check=check, timeout=20).stdout


def ecrire(racine, chemin, valeur):
    fichier = racine / chemin
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(valeur) + "\n", encoding="utf-8")


def test_sauvegardes_concurrentes_et_refus_explicite(tmp_path, monkeypatch):
    for role in ("GIT_AUTHOR", "GIT_COMMITTER"):
        monkeypatch.setenv(f"{role}_NAME", "Banc")
        monkeypatch.setenv(f"{role}_EMAIL", "banc@example.invalid")
    bare = tmp_path / "distant.git"
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(bare))
    git(tmp_path, "clone", str(bare), "base")
    base = tmp_path / "base"
    fiche = "data/videos/fixture/video.json"
    etat = "data/etat.json"
    ecrire(base, fiche, {"statut": "prete", "controle": {"note": 0, "duree": 0}})
    ecrire(base, etat, {"maj": "2026-01-01 00:00:00", "nombre": 0})
    git(base, "add", ".")
    git(base, "commit", "-m", "base")
    git(base, "push", "origin", "HEAD:main")
    git(tmp_path, "clone", str(bare), "a")
    git(tmp_path, "clone", str(bare), "b")
    a, b = tmp_path / "a", tmp_path / "b"

    ecrire(a, fiche, {"statut": "publiee", "controle": {"note": 0, "duree": 0}})
    ecrire(b, fiche, {"statut": "prete", "controle": {"note": 8, "duree": 0}})
    ecrire(a, etat, {"maj": "2026-01-01 00:02:00", "nombre": 2})
    ecrire(b, etat, {"maj": "2026-01-01 00:01:00", "nombre": 1})
    for clone in (a, b):
        git(clone, "commit", "-am", "écriture indépendante")

    def pousser(clone):
        return subprocess.run(["bash", str(SCRIPT), "3"], cwd=clone, capture_output=True, text=True, timeout=25)

    with ThreadPoolExecutor(max_workers=2) as travailleurs:
        resultats = list(travailleurs.map(pousser, (a, b)))
    assert all(r.returncode == 0 for r in resultats), [r.stderr for r in resultats]
    assert json.loads(git(bare, "show", f"main:{fiche}")) == {"statut": "publiee", "controle": {"note": 8, "duree": 0}}
    assert json.loads(git(bare, "show", f"main:{etat}"))["nombre"] == 2

    for clone in (a, b):
        git(clone, "pull", "--ff-only")
    for clone, statut in ((a, "rejete"), (b, "a_fabriquer")):
        ecrire(clone, fiche, {"statut": statut, "controle": {"note": 8, "duree": 0}})
        git(clone, "commit", "-am", "état incompatible")
    assert pousser(a).returncode == 0
    conflit = pousser(b)
    assert conflit.returncode != 0 and "commit local conservé" in conflit.stdout
    assert json.loads(git(bare, "show", f"main:{fiche}"))["statut"] == "rejete"
    assert json.loads(git(b, "show", f"HEAD:{fiche}"))["statut"] == "a_fabriquer"


def test_instantane_meme_seconde_refuse_le_melange():
    with raises(ValueError):
        fusion.fusionner("etat", "", '{"maj":"2026-01-01 00:00:00","count":1}',
                         '{"maj":"2026-01-01 00:00:00","count":2}')
