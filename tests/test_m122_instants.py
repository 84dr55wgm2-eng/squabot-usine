import cv2
import numpy as np
import pytest

from squabot import interet
from squabot.regard_instants import choisir, indices_pistes, signal_visuel


def test_budget_et_saut_bref():
    ts = np.arange(48)/8
    notes = np.zeros(48)
    notes[5] = 4
    out = choisir(ts, notes)
    assert [len(out[k]) for k in "ABC"] == [6, 6, 6]
    assert .625 in out["B"] and .625 not in out["A"]
    assert set(out["C"]) <= set(ts)


def test_pas_de_cut_ni_audio_seul():
    notes = np.zeros(48)
    notes[5] = 5
    out = choisir(np.arange(48)/8, notes, coupes=[.625], sons=[(.625,1)])
    assert all(.625 not in out[k] for k in "ABC")
    calme = choisir(np.arange(48)/8, np.zeros(48), sons=[(.625,1)])
    assert calme["C"] == calme["A"]


def test_camera_translation_pas_sujet():
    a = np.random.default_rng(55).integers(0,256,(108,192),np.uint8)
    b = cv2.warpAffine(a,np.float32([[1,0,3],[0,1,2]]),(192,108))
    mouvement, coupe = signal_visuel(a,b)
    assert mouvement < .25 and not coupe


def test_transitoire_n_est_pas_une_classe():
    son = np.zeros(16000)
    son[8000:8320] = .85
    retour = interet.transitoires_fins(son)
    assert len(retour) == 1 and retour[0][0] == .5
    assert interet.transitoires_fins(np.zeros(1024)) == []


def test_saut_pistes_et_coupe_ignores():
    s = {"pistes":[{"classe":"ballon","points":[(0,.2,.2,.2,.2,.9),(.1,.3,.4,.2,.2,.9),
                                                (.2,.4,.4,.2,.2,.9),(.8,.9,.9,.2,.2,.9)]}],
         "coupes":[.15]}
    assert indices_pistes(s) == [(.1,1.)]


@pytest.mark.parametrize("t,s", [([],[]),([0,0],[0,1]),([0,1],[0,float("nan")])])
def test_grille_invalide(t,s):
    with pytest.raises(ValueError):
        choisir(t,s)
