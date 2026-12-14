import cv2
import numpy as np
import pytest
from squabot import flou_final as m


def signal():
    return {"zone": (.0,.0,1.,.6), "part": .6, "ratio":.1}


def suite(n=7, i=0):
    return [(j*m.PAS,i,[signal()]) for j in range(n)]


def textures():
    r = np.random.default_rng(4)
    a = r.integers(0, 255, (320,180), dtype=np.uint8)
    b = cv2.resize(r.integers(20,230,(10,6),dtype=np.uint8), (180,320), interpolation=cv2.INTER_CUBIC)
    return cv2.addWeighted(a,.40,b,.60,0), b


def test_grand_masque_rectangulaire():
    g,b = textures()
    g[70:260,:] = cv2.GaussianBlur(b,(0,0),3)[70:260,:]
    z = m.zones(g)
    assert z and .50 <= z[0]["part"] <= .68


def test_detail_uniforme_sans_fausse_alerte():
    assert not m.zones(textures()[0])


def test_image_uni_et_flou_global_non_confondus_avec_masque():
    g,b = textures()
    assert not m.zones(np.zeros_like(g))
    assert not m.zones(cv2.GaussianBlur(b,(0,0),3))


def test_une_demi_seconde_effectivement_vue():
    r, = m.grouper(suite(5))
    assert r["debut"] == 0 and r["fin"] == .5 and r["images"] == 5


@pytest.mark.parametrize("ech,exclus", [
    (suite(4), ()),
    (suite(4)+[(.5,.0,[])]+[(.625+j*m.PAS,0,[signal()]) for j in range(4)], ()),
    (suite(4)+[(.5+j*m.PAS,1,[signal()]) for j in range(4)], ()),
    (suite(7), ((.25,.625),)),
])
def test_ne_relie_pas_les_trous_coupes_ou_fonds_voulus(ech,exclus):
    assert not m.grouper(ech,exclus)


def test_pas_de_preuve_sur_entree_absente(tmp_path):
    assert m.analyser(tmp_path/"inexistant.mp4")["etat"] == "non_evaluable"


def test_decodage_reel_sur_clip_de_banc(tmp_path):
    g,b = textures()
    g[70:260,:] = cv2.GaussianBlur(b,(0,0),3)[70:260,:]
    f = tmp_path/"clip.avi"
    w = cv2.VideoWriter(str(f),cv2.VideoWriter_fourcc(*"MJPG"), 24,(180,320))
    assert w.isOpened()
    for _ in range(24):
        w.write(cv2.cvtColor(g,cv2.COLOR_GRAY2BGR))
    w.release()
    res = m.analyser(f)
    assert res["etat"] == "observe" and res["alertes"][0]["fin"] >= .5


def test_calibration_positive_refuse_le_mauvais_passage_ou_zone():
    from outils.banc_flou_final import verdict_temoin
    a, = m.grouper(suite(5))
    r = {"decision":"a_revoir", "alertes":[a]}
    l = {"attendu":"flou", "preuve":dict(a)}
    assert verdict_temoin(r,l)
    assert not verdict_temoin(r,dict(l,preuve=dict(a,debut=2,fin=3)))
    assert not verdict_temoin(r,dict(l,preuve=dict(a,zone=(0,.7,1,1))))
    assert not verdict_temoin(dict(r,decision="non_evaluable"), l)
