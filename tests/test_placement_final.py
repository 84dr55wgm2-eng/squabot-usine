import re
import numpy as np
from squabot import appel, habillage_html, placement


def test_placement_gros_plan(monkeypatch):
    fr = np.zeros((192, 108, 3), np.uint8)
    monkeypatch.setattr(placement, "_image", lambda *_: fr)
    monkeypatch.setattr(placement, "textes", lambda _: [])
    monkeypatch.setattr(placement, "visages_et_tetes", lambda _: [(20, 10, 60, 70)])
    monkeypatch.setattr(placement, "visages", lambda _: [])
    p = dict(_debut=0, _fin=2, texte="Record")
    placement.mesurer("", [p], 2)
    assert p.get("_y_titre", 210) >= 800


def test_placement_carte_bandes_saturees():
    sous = [(i, i+1, y, 60) for i, y in enumerate((1345, 1203, 1493, 1053, 813))]
    y = appel.hauteur_carte([], 0, 5, sous=sous)
    haut, bas = appel.CARTE_VUE
    assert all(y + bas + 75 <= c - d or y + haut >= c + d + 75 for _, _, c, d in sous)


def test_placement_doublon():
    mots = [dict(w="Tout", s=0, e=.3), dict(w="seuls !", s=.4, e=.9)]
    html = habillage_html.composition({}, mots, [dict(_debut=0, _fin=2, texte="TOUT SEULS")], 2)
    assert 'id="t0"' not in html and 'id="w1"' in html


def test_placement_appel_hors_univers(monkeypatch):
    from squabot import config
    monkeypatch.setattr(config, "comptes", lambda: {"test": {"theme": "gaming"}})
    carte = {"lignes": {"commente": "Dans le chat"}, "icones": {"commente": "tchat"}}
    monkeypatch.setattr(config, "themes", lambda: {"gaming": {"style_visuel": {"carte": carte}}})
    ident = appel.identite("test", {"univers": "mode"})
    assert "Dans le chat" not in appel.carte_html("commente", "Test", None, 3, False, ident=ident)
    assert appel.identite("test", {"univers": "gaming"})["lignes"] == carte["lignes"]


def test_placement_controle_html(tmp_path):
    import pytest
    import shutil
    pw = pytest.importorskip("playwright.sync_api")
    outils = habillage_html.outil()
    if not outils:
        pytest.skip("GSAP absent")
    shutil.copy(outils / "node_modules/gsap/dist/gsap.min.js", tmp_path)
    v = {}
    p = dict(_debut=0, _fin=2, texte="Victoire", _visages=[(100, 160, 980, 530)])
    index = tmp_path / "index.html"
    mots = [dict(s=0, e=1, w="Bravo")]
    index.write_text(habillage_html.composition(v, mots, [p], 2, style="net"))
    try:
        corrections = habillage_html.controle_final(v, [p], index, 2)
    except pw.Error as exc:
        if "BrowserType.launch" in str(exc):
            pytest.skip("Chromium indisponible dans cet environnement")
        raise
    assert corrections["t0"] > 0
    assert len(v["_sous"]) == 1
    assert all(h >= 550 for _, _, _, h, _, _ in v["_rectangles"][1:])
    assert re.search(r'id="t0" style="top:5[5-9]\d+px', index.read_text())   # top inline : Kinetograph double « translate »


def test_placement_rectangles_reels():
    from squabot.qualite import corriger_rectangles
    fixes = [(0, 2, 200, 100, 700, 770)]
    boites = {"t0": (0, 2, 100, 200, 800, 490),
              "g0": (0, 1, 0, 850, 1000, 1070),
              "g1": (1, 2, 0, 850, 1000, 1070),
              "t1": (2, 4, 100, 200, 800, 490)}
    delta, poses = corriger_rectangles(boites, fixes)
    assert delta == {"t0": 890}
    assert (0, 2, 100, 1090, 800, 1380) in poses
    assert appel.hauteur_carte([], 0, 2, zones=[(d, f, h, b) for d, f, _, h, _, b in poses],
                               vue=(0, 400)) is None


def test_placement_alpha(tmp_path):
    from PIL import Image
    import subprocess
    fichier = tmp_path / "carte.mov"
    for i in range(2):
        im = Image.new("RGBA", (320, 240))
        im.paste("red", (80, 60+i*20, 120, 120+i*20))
        im.save(tmp_path / f"{i}.png")
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "%d.png"), "-c:v", "qtrle", str(fichier)], check=True)
    from squabot.qualite import rectangle_calque
    assert rectangle_calque(fichier, 320, 240) == (80, 60, 120, 140)


def test_placement_carte_contexte_video(monkeypatch, tmp_path):
    """La vidéo mode appartient au même thème que les vidéos de jeu."""
    from types import SimpleNamespace
    from squabot import config

    monkeypatch.setattr(config, "comptes", lambda: {"test": {"theme": "mixte"}})
    carte = {"lignes": {"commente": "Dans le chat"}, "icones": {"commente": "tchat"}}
    monkeypatch.setattr(config, "themes", lambda: {"mixte": {"style_visuel": {"carte": carte}}})
    monkeypatch.setattr(appel, "_couleur_eclat", lambda *_: None)
    monkeypatch.setattr(appel.subprocess, "run", lambda *_a, **_k: SimpleNamespace(stdout="10"))
    class CalqueVerifie(Exception):
        pass

    def verifier(*args, ident):
        assert "Dans le chat" not in appel.carte_html("commente", "Test", None, 3, False, ident=ident)
        raise CalqueVerifie

    import pytest
    monkeypatch.setattr(appel, "calque_carte", verifier)
    v = dict(compte="test", theme="mixte", titre="Sa nouvelle collection de vêtements",
             appel=dict(action="commente", ou="fin", dit=False))
    with pytest.raises(CalqueVerifie):
        appel.ajouter(tmp_path / "test.mp4", v)


def test_placement_sous_titre_a_cheval_sur_deux_plans():
    v = {}
    plans = [dict(_debut=0, _fin=1, _y=1320), dict(_debut=1, _fin=3, type="fiche", lignes=["a", "b"])]
    habillage_html.composition(v, [dict(w="Encore", s=.8, e=1.4)], plans, 3, style="net")
    _, fin, centre, demi = v["_sous"][0]
    assert fin > 1 and centre + demi <= 1140


def test_placement_titre_volume_collision(monkeypatch, tmp_path):
    from squabot import motion3d, niche, qualite
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE", "1")
    monkeypatch.setattr(niche, "marque", lambda _: next(iter(motion3d.TITRES)))
    monkeypatch.setattr(motion3d, "titre", lambda *a, **k: tmp_path / "titre.mov")
    monkeypatch.setattr(qualite, "rectangle_calque", lambda *_: (150, 150, 930, 540))
    p = dict(texte="Record", _debut=0, _fin=3, _y_titre=650, _visages=[(200, 310, 740, 600)])
    assert motion3d.preparer_titres({}, [p], tmp_path) == []
    assert 'style="top:650px"' in habillage_html.composition({}, [], [p], 3)
    p["_visages"] = [(200, 700, 740, 990)]
    assert motion3d.preparer_titres({}, [p], tmp_path)
    assert p["_titre3d_bande"][2:] == (150, 540)


def test_placement_appel_garde_identite_sans_univers(monkeypatch):
    """Une fiche sans « theme » ni sujet de mode garde la carte de sa chaîne (« mode survie » n'est pas la mode)."""
    from squabot import config
    monkeypatch.setattr(config, "comptes", lambda: {"test": {"theme": "jeu"}})
    carte = {"lignes": {"commente": "Dans le chat"}, "icones": {"commente": "tchat"}}
    monkeypatch.setattr(config, "themes", lambda: {"jeu": {"style_visuel": {"carte": carte}}})
    assert appel.identite("test", {"titre": "Il finit le mode survie sans dégâts"})["lignes"] == carte["lignes"]
    assert appel.identite("test", {})["lignes"] == carte["lignes"]


def test_placement_doublon_plan_sans_temps():
    plans = [dict(texte="Record"), dict(_debut=0, _fin=1, texte="Tout seuls")]
    habillage_html.reperer_doublons(plans, [dict(w="Tout", s=0, e=.3), dict(w="seuls", s=.4, e=.9)])
    assert plans[1]["_doublon"] and not plans[0].get("_doublon")
