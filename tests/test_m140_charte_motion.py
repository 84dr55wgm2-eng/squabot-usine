import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from squabot import config, habillage_html as h, motion, motion3d as m


@pytest.fixture
def chartes(monkeypatch):
    fiches = {
        "ballon": dict(clair="#eeddcc", accent="#c01234", encre="#111111", bandeau="#ab0011",
                       police_titre="BigShouldersDisplay.ttf", police_texte="Anybody.ttf", taille_sous=82),
        "stream": dict(clair="#fefefe", accent="#3fe0c0", encre="#090911", bandeau="#9146ff",
                       police_titre="Unbounded.ttf", police_texte="Unbounded.ttf", taille_sous=64),
    }
    monkeypatch.setattr(config, "compte", lambda n: {"charte": fiches[n]} if n in fiches else {})
    return {n:h.charte_motion(n) for n in fiches}


@pytest.mark.parametrize("modele", m.MODELES)
def test_charte_passee_a_toutes_les_pages_3d(chartes, modele):
    for palette in chartes.values():
        page = m.page({"modele":modele,"__charte":{"accent":"intrus"}}, 1.8, charte=palette)
        fige = json.loads(re.search(r'const PALETTE=(\{.*\});', page)[1])
        assert fige == palette
        assert f'ACC="{palette["accent"]}", FOND="{palette["encre"]}"' in page
        assert "police-texte.otf" in page and 'PALETTE?"police-volume.ttf":"police.otf"' in page
        assert "PALETTE[role]" in page
        assert "intrus" not in page and "http://" not in page
    sans = m.page({"modele":modele,"__charte":{"accent":"intrus"}}, 1.8)
    assert "const PALETTE=null;" in sans
    assert "intrus" not in sans and 'ACC="#ff375f", FOND="#0b0b10"' in sans


def test_polices_reelles_preparees_dans_la_page_3d(tmp_path, monkeypatch, chartes):
    if not h.outil():
        pytest.skip("habillage npm absent")
    monkeypatch.setattr(m, "objets", lambda *args: [])
    def capturer(args, **kw):
        Path(args[args.index("-o")+1]).touch()
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(m, "subprocess", SimpleNamespace(run=capturer, TimeoutExpired=subprocess.TimeoutExpired))
    c = chartes["ballon"]
    out = tmp_path / "essai.mp4"
    assert m.rendre({"modele":"texte3d","texte":"CLUB"}, 1.8, out, controle=False, charte=c) == out
    dossier = tmp_path / "motion3d_essai"
    assert (dossier/"police.otf").read_bytes() == (h.ICI/"polices"/c["police_titre"]).read_bytes()
    assert (dossier/"police-texte.otf").read_bytes() == (h.ICI/"polices"/c["police_texte"]).read_bytes()
    from fontTools.ttLib import TTFont
    with TTFont(dossier/"police-volume.ttf") as f:
        assert "fvar" not in f
        assert f["OS/2"].usWeightClass == 900
    page = (dossier/"index.html").read_text()
    assert c["accent"] in page and '"volumeCff": 1' not in page
    assert "ch.reversed=PALETTE?P.volumeCff===1:true" in page
    cff = m.page({"modele":"texte3d","texte":"CLUB"}, 1.8, charte=c, volume_cff=True)
    assert '"volumeCff": 1' in cff


@pytest.mark.parametrize("nom", motion.MODELES)
def test_palette_de_secours_2d(chartes, nom):
    p = chartes["stream"]
    corps, js, libs = getattr(motion, nom)({}, 1.8, p["accent"])
    page = motion._page(corps, js, 1.8, libs=libs, charte=p)
    assert 'font-family:X,sans-serif' in page and "police-texte.otf" in page
    for role in ("accent","clair","bandeau","encre"):
        assert f'--{role}:{p[role]}' in page
    assert "Unbounded.ttf" in page
    assert "police-texte.otf" not in motion._page(corps, js, 1.8, libs=libs)


def test_taille_charte_explicitement_non_compressee(chartes):
    pl = [{"_debut":0., "_fin":2., "_echelle":.7, "_y":960}]
    mots = [{"w":"CAPITAINE","s":.2,"e":1.0}]
    v = {}
    h.style_chaine("ballon","net")
    page = h.composition(v,mots,pl,2,"charte-ballon")
    assert "font:800 82px/1.06 ChX" in page
    assert 'scale(0.92)' not in page and 'scale(0.7)' not in page
    assert v["_sous"] == [(.13, 1.6, 960, 56)]
    ancienne = h.composition({},mots,pl,2,"net")
    assert 'scale(0.7)' in ancienne


def test_titre_transparent_essai_prend_aussi_charte(chartes, monkeypatch, tmp_path):
    from squabot import niche
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE","1")
    monkeypatch.setattr(niche, "marque", lambda c: "glitch")
    appels = []
    monkeypatch.setattr(m, "titre", lambda *a, **kw: appels.append(kw))
    assert m.preparer_titres({"compte":"stream"}, [{"texte":"TEST","_debut":0.,"_fin":2.}], tmp_path) == []
    assert len(appels)==1
    assert appels[0]["variante"] == m.variante_charte(chartes["stream"])
    assert appels[0]["police"][:2] == ("Unbounded.ttf",900)
