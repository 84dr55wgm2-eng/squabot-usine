import subprocess
from pathlib import Path

import pytest

from squabot import controle, lecons, llm

LECON = {"id": "alerte-contre-verifiee", "motif": r"\(IA\)", "statut": "reglee"}


def test_ia_generique_ne_prouve_pas_recidive():
    autres = {"id": "illustration-hors-sujet", "motif": "hors sujet"}
    assert lecons.classer("contrôle IA : (IA) défaut [contre-vérifié de près : confirmé]", [LECON]) is None
    assert lecons.classer("contrôle IA : (IA) hors sujet", [LECON, autres]) == autres["id"]
    assert lecons.classer("fausse alerte (leçon alerte-contre-verifiee)", [LECON]) == LECON["id"]


def pb(quoi="(IA) fond flou", ou="2 s", nature="autre"):
    return {"quoi": quoi, "gravite": "grave", "ou": ou, "nature": nature}


@pytest.fixture
def faux_zoom(monkeypatch):
    def lancer(args, **kw):
        Path(args[-1]).write_bytes(b"image")
        return subprocess.CompletedProcess(args, 0)
    monkeypatch.setattr(subprocess, "run", lancer)
    monte = []
    monkeypatch.setattr(llm, "demander", lambda *a, **k: (monte.append(a[0]) or "réponse", None))
    return monte


@pytest.mark.parametrize(("reponse", "etat", "gravite"), [
    ({"confirme": "true", "vu": "image"}, "reponse_invalide", "grave"),
    ({"vu": "preuve sans décision"}, "reponse_invalide", "grave"),
    ({"confirme": True, "vu": "image"}, "confirmee", "grave"),
    ({"confirme": False, "vu": "image"}, "infirmee", "moyen"),
])
def test_reponse_stricte(faux_zoom, monkeypatch, reponse, etat, gravite):
    monkeypatch.setattr(llm, "extraire_json", lambda _: reponse)
    r = controle.contre_verifier({}, "clip.mp4", [pb()])[0]
    assert (r["contre_verification"], r["gravite"]) == (etat, gravite)
    assert ("près : confirmé" in r["quoi"]) == (etat == "confirmee")


@pytest.mark.parametrize(("probleme", "etat"), [
    (pb("(IA) fait inventé", nature="fait-invente"), "hors_modalite"),
    (pb("(IA) violation des droits d’auteur"), "hors_modalite"),
    (pb("(IA) discours de haine"), "hors_modalite"),
    (pb("(IA) la voix ne dit pas ce que montre le sous-titre"), "hors_modalite"),
    (pb(ou="début de la vidéo"), "sans_intervalle"),
])
def test_une_planche_ne_leve_pas_une_autre_modalite(faux_zoom, probleme, etat):
    r = controle.contre_verifier({}, "clip.mp4", [probleme])[0]
    assert r["gravite"] == "grave" and r["contre_verification"] == etat
    assert not faux_zoom


def test_cap_et_saut_n_etouffent_pas_les_suivantes(monkeypatch, faux_zoom):
    monkeypatch.setattr(llm, "extraire_json", lambda _: {"confirme": True, "vu": "preuve visuelle"})
    r = controle.contre_verifier({}, "clip.mp4", [pb(ou="?"), pb(ou="5-8 s"), pb(ou="9 s")], maxi=1)
    assert [x["contre_verification"] for x in r] == ["sans_intervalle", "confirmee", "budget"]
    assert len(faux_zoom) == 1 and "3.5 s" in faux_zoom[0][0]["content"][0]["text"]


def test_erreur_tracee(faux_zoom, monkeypatch):
    def indispo(*args, **kwargs):
        raise TimeoutError
    monkeypatch.setattr(llm, "demander", indispo)
    r = controle.contre_verifier({}, "clip.mp4", [pb()])[0]
    assert r["contre_verification"] == "indisponible" and r["gravite"] == "grave"


@pytest.mark.parametrize(("confirme", "gravite"), [(True, "grave"), (False, "moyen")])
def test_nudite_revue_de_pres(faux_zoom, monkeypatch, confirme, gravite):
    """14/12 (Claude, intégration de M1-34) : la nudité se juge à l'image, donc la vue rapprochée s'applique ; une fausse
    alerte de nudité sur la petite planche (maillot, torse de sportif, règle 5) n'est plus jetée sans revue de près."""
    monkeypatch.setattr(llm, "extraire_json", lambda _: {"confirme": confirme, "vu": "image revue"})
    r = controle.contre_verifier({}, "clip.mp4", [pb("(IA) nudité signalée", nature="nudite")])[0]
    assert (r["contre_verification"], r["gravite"]) == ("confirmee" if confirme else "infirmee", gravite)
    assert len(faux_zoom) == 1
