import json
from pathlib import Path
import shutil
import subprocess

import pytest

from squabot import rythme_preuve as r


def e(**k):
    return dict(id="detail",type="detail",preuve=True,origine="relecture-image",
                debut=1.,fin=2.,tous_sujets=True,enveloppe_source=[.30,.35,.70,.65]) | k


def g(**k):
    return e(**({"id":"geste","type":"geste","debut":2.4,"fin":3.4}|k))


def test_punch_seulement_dans_fenetres_resultantes():
    p=r.planifier(5,[e()],0,(0,0,1,1))
    assert p==[{"id":"detail","debut":30,"fin":60,"zoom":1.2}]
    assert "between(on,30,59)" in r.filtre(p,30,180,320)


@pytest.mark.parametrize("box",[[.01,.3,.63,.8],[.04,.3,.94,.9],[.8,.8,.2,.3],None,["0",0,.5,.7]])
def test_refus_des_enveloppes_incompletes_ou_trop_larges(box):
    assert not r.planifier(5,[e(enveloppe_source=box)],0,(0,0,1,1))


def test_pas_de_zoom_sur_geste_ou_frontiere_trop_proche():
    assert not r.planifier(5,[e(fin=2.3),g()],0,(0,0,1,1))
    assert not r.planifier(5,[e(tous_sujets=False)],0,(0,0,1,1))


def test_ne_pas_reutiliser_les_annotations_d_une_autre_source():
    assert r.evenements({"a":[e()]}, "b", 6) == []
    assert r.evenements({"a":[e(origine="ocr"),e(preuve=False)]}, "a", 6) == []
    with pytest.raises(r.MontageInvalide,match="hors de la piste"):
        r.evenements({"a":[e(fin=12.)]}, "a", 6)
    with pytest.raises(r.MontageInvalide,match="dupliqué"):
        r.evenements({"a":[e(),e()]}, "a", 6)


def test_projection_verifie_le_recadrage_reel():
    cadr=r.projection((1920,1080),None,1,.5,.5,1080,1920)
    assert cadr[0] > .34 and cadr[2] < .66
    assert not r.planifier(5,[e()],0,cadr)
    assert r.projection((1920,1080),None,1,"expression-dynamique",.5,1080,1920) is None


def test_mapping_des_ralentis_et_du_gel():
    m=r.mapping(5.,1.,1.,2.,None,30)
    assert r.source_t(3.,m)==7.5
    m=r.mapping(5.,1.,1.,None,[2.,1.],30)
    assert [r.source_t(t,m) for t in (2.,2.5,3.,3.5,4.)]==[7.,7.,7.,7.5,8.]
    assert r.source_t(2.,r.mapping(5.,2.,1.,None,None,30))==9.


@pytest.mark.parametrize("a,b",[(0,2.8),(3.0,4.1),(-.01,2),(0,5.001),(5,5),(0,float("nan"))])
def test_intervalles_invalides_rejetes(a,b):
    with pytest.raises(r.MontageInvalide):
        r.controle_intervalle(a,b,5,30,[g()])


def test_bornes_valides_et_action_entiere():
    for a,b in [(0,5),(2.4,3.4),(3.4,5)]:
        r.controle_intervalle(a,b,5,30,[g()])


def test_timeline_monte_voulue_vers_piste_observee():
    d=dict(mapping=r.mapping(2,1,1,None,None,30), total=8.,evenements=[],rendu=4.6,
           ecrit=1., utile=4., sha="sha", zooms=r.planifier(4,[e(debut=3.,fin=4.)],2,(0,0,1,1)))
    def edl(fin,decal=0.):
        return [{"_id":1,"_sous":[{"debut":0.,"fin":fin,"cle":"c","decalage":decal}]}]
    def check(fin,decal=0., mod={}):
        return r.verifier_montage(edl(fin,decal),{"c":("f","")},{"f":d|mod},30)
    row=check(4.)[0]
    assert row["sous_source"]==[2.,6.] and row["debut_ecrit"]==1. and row["debut_retenu"]==2.
    with pytest.raises(r.MontageInvalide,match="observé"): check(4.,mod={"rendu":3.})
    with pytest.raises(r.MontageInvalide,match="rallonge"): check(4.2)
    with pytest.raises(r.MontageInvalide,match="tronqué"): check(1.6)
    with pytest.raises(r.MontageInvalide,match="geste"): check(2.,mod={"evenements":[g(debut=3.5,fin=4.5)]})


def test_jointure_audio_plus_longue_ne_fausse_pas_piste_image(tmp_path,monkeypatch):
    if not shutil.which("ffmpeg"): pytest.skip("ffmpeg absent")
    from squabot import fabrique as f
    src=tmp_path/"source.mp4"
    lancer=subprocess.run
    lancer(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=180x320:r=30:d=4",
            "-f","lavfi","-i","anullsrc=r=44100","-t","7","-c:v","libx264","-c:a","aac",str(src)],check=True,timeout=20)
    assert abs(r.video(src)[0]-4.) < .04
    def surveiller(cmd,*args,**kwargs):
        if cmd[0]=="ffmpeg": pytest.fail("l'intervalle invalide a lancé un rendu")
        return lancer(cmd,*args,**kwargs)
    monkeypatch.setattr(subprocess,"run",surveiller)
    for i in range(20):
        with pytest.raises(f.PassageInvalide,match="hors de la piste image"):
            f.vertical(src,tmp_path,{"debut":2.+i*.1,"_registre_rythme":{}},3.)


def test_premiere_et_derniere_image_du_zoom(tmp_path):
    if not shutil.which("ffmpeg"): pytest.skip("ffmpeg absent")
    from outils.banc_rythme_preuve import image_a, zoom_observe
    base, rendu=tmp_path/"base.mp4",tmp_path/"zoom.mp4"
    p=r.planifier(4,[e()],0,(0,0,1,1))
    for out, filtre in [(base,"null"),(rendu,r.filtre(p,30,180,320)[1:])]:
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=180x320:rate=30:duration=4",
                        "-vf",filtre,"-c:v","libx264",str(out)],check=True,timeout=20)
    for n, z in [(29,1),(30,1.2),(59,1.2),(60,1)]:
        obs=zoom_observe(image_a(base,n/30),image_a(rendu,n/30))
        assert obs is not None and abs(obs-z) <= .025, (n,z,obs)


def test_registre_prive_echec_en_cas_de_schema_invalide(tmp_path):
    assert r.lire(tmp_path)=={}
    p=Path(tmp_path)/"rythme-preuve.json"
    p.write_text(json.dumps({"version":2,"sources":{}}))
    with pytest.raises(r.MontageInvalide,match="version"):
        r.lire(tmp_path)
