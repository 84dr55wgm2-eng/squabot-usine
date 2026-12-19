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


def test_vue_etat_recalculee_sur_les_intrants_fusionnes(tmp_path, monkeypatch):
    """19/12 (Vigie) : express calculait l'état sur d'anciens relevés, la publication poussait les nouveaux ; la
    fusion gardait l'état le plus récent, donc dérivé des anciens relevés (Bernal 110 vues au lieu de 485)."""
    bare = tmp_path / "distant.git"
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(bare))
    git(tmp_path, "clone", str(bare), "base")
    base = tmp_path / "base"
    stats, etat = "data/stats/chaine.json", "data/etat.json"
    ecrire(base, stats, {"maj": "2026-12-19 11:36", "vues": 110})
    ecrire(base, etat, {"maj": "2026-12-19 11:36:00", "entrees": {"chaine": "2026-12-19 11:36"}, "vues": 110})
    git(base, "add", ".")
    git(base, "commit", "-m", "base")
    git(base, "push", "origin", "HEAD:main")
    git(tmp_path, "clone", str(bare), "pub")
    git(tmp_path, "clone", str(bare), "express")
    pub, express = tmp_path / "pub", tmp_path / "express"
    # publication : nouveau relevé et état calculé dessus
    ecrire(pub, stats, {"maj": "2026-12-19 12:05", "vues": 485})
    ecrire(pub, etat, {"maj": "2026-12-19 12:06:00", "entrees": {"chaine": "2026-12-19 12:05"}, "vues": 485})
    git(pub, "commit", "-am", "Publication")
    # express : état plus récent mais calculé sur l'ancien relevé, plus une fiche nouvelle
    ecrire(express, etat, {"maj": "2026-12-19 12:10:53", "entrees": {"chaine": "2026-12-19 11:36"}, "vues": 110,
                           "fiche": "nouvelle"})
    ecrire(express, "data/videos/nouvelle/video.json", {"statut": "a_fabriquer"})
    git(express, "add", ".")
    git(express, "commit", "-m", "Actu express")
    recalcul = tmp_path / "recalcul.py"
    recalcul.write_text(
        "import json, os, pathlib\n"
        "r = pathlib.Path(os.environ['SQUABOT_DONNEES'])\n"
        "s = json.loads((r / 'data/stats/chaine.json').read_text())\n"
        "f = (r / 'data/videos/nouvelle/video.json').exists()\n"
        "(r / 'data/etat.json').write_text(json.dumps({'maj': '2026-12-19 12:11:00', 'entrees': {'chaine': s['maj']},"
        " 'vues': s['vues'], 'fiche': 'nouvelle' if f else None}) + '\\n')\n", encoding="utf-8")
    monkeypatch.setenv("POUSSER_RECALCUL_ETAT", f"python3 {recalcul}")

    def pousser(clone):
        return subprocess.run(["bash", str(SCRIPT), "3"], cwd=clone, capture_output=True, text=True, timeout=25)

    assert pousser(pub).returncode == 0
    r = pousser(express)
    assert r.returncode == 0, r.stdout + r.stderr
    final = json.loads(git(bare, "show", f"main:{etat}"))
    assert final["vues"] == 485 and final["entrees"]["chaine"] == "2026-12-19 12:05"
    assert final["fiche"] == "nouvelle"
    assert json.loads(git(bare, "show", f"main:{stats}"))["vues"] == 485
    assert git(bare, "show", "main:data/videos/nouvelle/video.json")


def test_fusion_etat_prefere_les_intrants_frais():
    vieux = '{"maj":"2026-12-19 12:10:53","entrees":{"c":"2026-12-19 11:36"},"vues":110}'
    frais = '{"maj":"2026-12-19 12:06:00","entrees":{"c":"2026-12-19 12:05"},"vues":485}'
    assert json.loads(fusion.fusionner("etat", "", frais, vieux))["vues"] == 485
    assert json.loads(fusion.fusionner("etat", "", vieux, frais))["vues"] == 485


def test_releve_concurrent_garde_le_plus_frais():
    """Deux ateliers relèvent les vues : on garde le relevé le plus récent en entier, jamais un mélange ligne à ligne."""
    vieux = '{"reseaux":{"youtube":{"maj":"2026-12-19 12:05","videos":{"b":{"vues":485}}}}}'
    frais = '{"reseaux":{"youtube":{"maj":"2026-12-19 12:19","videos":{"b":{"vues":643}}}}}'
    assert fusion.fusionner("releve", "", vieux, frais) == frais
    assert fusion.fusionner("releve", "", frais, vieux) == frais


def test_redaction_enregistre_ses_releves():
    """Le rédacteur relève les vues (etat avec GOOGLE_CLIENT_ID) : sans data/stats, sa vue ne colle plus aux relevés."""
    assert "data/stats" in (ROOT / "outils" / "enregistrer_redaction.sh").read_text(encoding="utf-8")


def test_recalcul_ne_recule_pas_sur_des_releves_plus_vieux(tmp_path, monkeypatch):
    from squabot import config, etat
    monkeypatch.setattr(config, "RACINE", tmp_path)
    f = tmp_path / "data" / "etat.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"entrees": {"c": "2026-12-19 12:19"}, "vues": 643}\n', encoding="utf-8")
    monkeypatch.setattr(etat, "ecrire", lambda: f.write_text('{"entrees": {"c": "2026-12-19 12:05"}, "vues": 485}\n'))
    assert etat.recalculer() is False and json.loads(f.read_text())["vues"] == 643
    f.write_text('{"entrees": {"c": "2026-12-19 11:36"}, "vues": 110}\n', encoding="utf-8")
    assert etat.recalculer() is True and json.loads(f.read_text())["vues"] == 485
