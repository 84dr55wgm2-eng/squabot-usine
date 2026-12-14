from pathlib import Path

import pytest

from squabot import cache_segments as c


def plan(x=2, globale="police-1", version="v", marge=0):
    return c.planifier([(0,4,{"sha":1}),(4,8,{"sha":x}),(8,12,{"sha":3})],
                       globale=globale, version_moteur=version, format_rgb=[1,1,24],
                       taille=2, marge=marge)


def test_invalidation_locale_et_transition():
    base = plan()
    assert [a.cle != b.cle for a,b in zip(base,plan(5))] == [False,False,True,True,False,False]
    assert [a.cle != b.cle for a,b in zip(plan(marge=1),plan(5,marge=1))] == [False,True,True,True,True,False]


@pytest.mark.parametrize("kw",[{"version":"v2"},{"globale":"police-2"}])
def test_version_et_global_invalident_tout(kw):
    assert all(a.cle != b.cle for a,b in zip(plan(),plan(**kw)))


def test_seuls_blocs_modifies_et_images_exactes(tmp_path):
    def rendu(a,b,x):
        return b"".join(bytes((i, x if 4 <= i < 8 else 0, i)) for i in range(a,b))
    def go(p, x, cache=tmp_path):
        s={}
        z=b"".join(c.iterer(cache, p,3,lambda a,b:rendu(a,b,x),s))
        return z,s
    a,_=go(plan(),2)
    warm,s=go(plan(9),9)
    fresh,_=go(plan(9),9,tmp_path/"froid")
    assert warm==fresh and warm[:12]==a[:12] and warm[24:]==a[24:]
    assert (s["hit"],s["miss"],s["images_refaites"])==(4,2,4)


def test_cache_corrompu_et_rendu_incomplet(tmp_path):
    b=plan()[0]
    p=tmp_path/(b.cle+".rgbz")
    p.write_bytes(b"malforme")
    st={}
    assert b"".join(c.iterer(tmp_path,[b],3,lambda a,z:b"012345",st))==b"012345"
    assert st["miss"]==1
    p.write_bytes(p.read_bytes()+b"autre flux")
    with pytest.raises(ValueError,match="incomplet"):
        list(c.iterer(tmp_path,[b],3,lambda a,z:b"x",{}))


def test_source_modifiee_meme_nom_meme_taille(tmp_path):
    p=tmp_path/"a"
    p.write_bytes(b"AB")
    a=c.source(p)
    p.write_bytes(b"AC")
    assert c.source(p)!=a


def test_absence_dependance_refuse():
    with pytest.raises(ValueError):
        c.planifier([(0,4,{})],globale={},version_moteur="x",format_rgb=[1,1,24])
