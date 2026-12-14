import json
from pathlib import Path

import pytest

from squabot import atelier_effets as ae, effets_temps as et


@pytest.mark.parametrize("nom",et.NOMS)
def test_calque_local_seul(nom):
    g=json.loads((ae.EFFETS/f"{nom}.json").read_text())
    assert g["nom"]==nom and g["laboratoire"] and g["calque"] and g["temporel"]
    assert all(k in g for k in ("description","parametres","reglages","html","quand","eviter"))
    p=ae.remplir(g["html"],{"donnees":json.dumps({"é":"A&B",'trame':[]})},1.4,"#55aa90")
    assert "A&amp;B" in p and "#55aa90" in p and "window.__timelines.motion" in p
    assert "https://" not in p and "{{" not in p and 'src="gsap.min.js"' in p
    assert nom not in ae.effets_pour_redacteur(10000)


def test_viseur_suit_deux_positions_et_ne_tire_pas_un_trait_au_centre():
    x={"points":[(0,.32,.51,.12,.19,.8),(.1,.43,.55,.12,.19,.9),(.2,.46,.55,.12,.19,.8)]}
    v=et.viseur(x,[],[[] for _ in range(12)])
    assert len(v)==12 and v[0][0]<v[2][0]<v[5][0] and v[5][1]>v[0][1]
    assert all(152<=p[2]<=302 for p in v if p)
    assert v[0][5]+86<v[0][1]
    assert all(p is None for p in v[6:])


def test_viseur_coupe_occlusion_largeur_et_visage():
    bons=[(0,.45,.5,.12,.17,.9),(.1,.48,.5,.12,.17,.9)]
    assert not any(et.viseur({"points":bons},[.09],[[],[],[]]))
    assert not any(et.viseur({"points":[bons[0],(.35,*bons[1][1:])]},[],[[],[],[]]))
    assert not any(et.viseur({"points":[(p[0],p[1],p[2],.35,p[4],p[5]) for p in bons]},[],[[],[],[]]))
    assert not any(et.viseur({"points":bons},[],[[(350,700,400,420)]]*3))


def test_mots_reprennent_les_instants_de_voix_et_sortent_net():
    m=[dict(w=w,s=a,e=b) for w,a,b in [("vite",.2,.36),("très",.37,.53),("loin",.54,.74)]]
    f=[[(340,790,360,390)] for _ in range(30)]
    r=et.mots_chocs(m,1.,f)
    assert [l["mot"] for l in r["mots"]]==["VITE","TRÈS","LOIN"]
    assert [l["t"] for l in r["mots"]]==[6,11,16] and r["mots"][-1]["fin"]==22
    assert r["y"]+124<790 or r["y"]-124>1180
    assert et.mots_chocs(m,1.,[[(10,140,1040,1600)]]*30) is None
    with pytest.raises(ValueError,match="cadence"):
        et.mots_chocs([m[0],m[1],dict(m[2],s=.64,e=.8)],1.,f)
    with pytest.raises(ValueError,match="mot"):
        et.mots_chocs([dict(m[0],w="<script>"),*m[1:]],1.,f)


@pytest.mark.parametrize("nom",et.NOMS)
def test_entree_atelier_lit_le_modele_et_le_clip(monkeypatch, tmp_path, nom):
    g=json.loads((ae.EFFETS/f"{nom}.json").read_text())
    v=tmp_path/"v.mp4";v.touch()
    p={"etiquette":"SUIVI"} if nom==et.NOMS[0] else {"mots":[{"w":"vite","s":0,"e":.18}]}
    out=tmp_path/"out.mp4"
    def revele(*args,**kw):
        assert args[:5]==(g,p,v,out,"#777aaa")
        return out
    monkeypatch.setattr(et,"rendre",revele)
    assert ae.rendre(g,p,1.2,out,"#777aaa",video=v)==out


def test_aucun_litteral_long_dans_nouveau_module():
    import ast
    f=Path(et.__file__)
    assert max(len(x.value) for x in ast.walk(ast.parse(f.read_text()))
               if isinstance(x,ast.Constant) and isinstance(x.value,str))<701
