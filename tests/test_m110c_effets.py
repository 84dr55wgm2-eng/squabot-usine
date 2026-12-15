import json

import cv2
import numpy as np

from squabot import atelier_effets as ae, config, effets_2027 as fx, habillage_html as h


def _video(tmp_path, pos=None, n=72):
    p = tmp_path / "action.avi"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"MJPG"), 30, (180, 320))
    assert w.isOpened()
    for i in range(n):
        im = np.full((320, 180, 3), 28, np.uint8)
        if pos is not None:
            x = 25 if i % 2 else 86
            im[pos:pos+55, x:x+45] = 235
        w.write(im)
    w.release()
    return p


def test_action_change_la_bande_et_sous_titres_explicites(tmp_path, monkeypatch):
    monkeypatch.setattr(fx.placement, "visages", lambda *a, **kw: [])
    monkeypatch.setattr(fx.placement, "sujets", lambda *a: [])
    p = _video(tmp_path, 17)
    assert fx.bande(p, 2.4, 368, []) == 1332
    assert fx.bande(p, 2.4, 368, [(1440, 1520)]) is None
    assert fx.bande(p, 2.4, 368, None) is None
    assert fx.bande(p, 2.4, 368, [(float("nan"), 900)]) is None


def test_visage_tardif_et_fichier_trop_court(tmp_path, monkeypatch):
    monkeypatch.setattr(fx.placement, "sujets", lambda *a: [])
    i = iter([[]] * 10 + [[(100, 110, 40, 80)]] * 10)
    monkeypatch.setattr(fx.placement, "visages", lambda *a, **kw: next(i))
    p = _video(tmp_path)
    assert fx.bande(p, 2.4, 368, []) == 1332
    monkeypatch.setattr(fx.placement, "visages", lambda *a, **kw: [])
    assert fx.bande(p, 2.4, 368, [(1450, 1500)]) == 80
    court = _video(tmp_path, n=30)
    assert fx.bande(court, 2.4, 368, [], visible_jusqua=.8) is None


def test_charte_effective_et_gabarits_inactifs(monkeypatch):
    def c(n):
        return {"charte": {"clair":"#ffffff", "encre":"#001122", "accent":n,
                           "police_titre":"BigShouldersDisplay.ttf", "police_texte":"Anybody.ttf"}}
    a, b = "#E10600", "#3FE0C0"
    monkeypatch.setattr(config, "compte", c)
    for nom in ("alerte-geante", "compteur-argent", "chat-live", "avis-public"):
        g = json.loads((ae.EFFETS / f"{nom}.json").read_text())
        assert g["laboratoire"] and g["placement_action"]
        pages = []
        for k in (a, b):
            p = h.STYLES[h.style_chaine(k, "net")]["calque_2027"]
            assert fx.contraste(k, fx.texte_sur(k, p)) >= 4.5
            pages.append(ae.remplir(g["html"], {**g["parametres"], "fond":p["encre"], "dy":80}, 2.4, p["accent"]))
            assert f"--a:{k}" in pages[-1] and "https:" not in pages[-1]
        assert pages[0] != pages[1]
    assert "ANIMATION" not in (ae.EFFETS / "alerte-geante.json").read_text()
