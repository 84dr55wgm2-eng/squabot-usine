import json
import math

import pytest

from squabot import atelier_effets as ae, motion, placement

NOMS = ("compteur-argent", "alerte-geante", "chat-live", "avis-public")


@pytest.mark.parametrize("nom", NOMS)
def test_format_et_catalogue(nom):
    g = json.loads((ae.EFFETS / f"{nom}.json").read_text())
    m = g["parametres"]
    assert g["calque"] and g["laboratoire"] and g["cadre_strict"]["hauteur"] <= 700
    assert not motion.manque({"modele": nom, **m})
    for cle in m:
        assert motion.manque({"modele": nom, **{k: v for k, v in m.items() if k != cle}})
    page = ae.remplir(g["html"], {**m, "fond": "#337733", "dy": 250, "echelle": .62}, 2.4, "#ff00ee")
    assert "{{" not in page and "#ff00ee" in page and "#337733" in page
    assert "police.otf" in page and "window.__timelines.motion" in page
    assert "http://" not in page and "https://" not in page
    assert "https:" not in g["html"] and not ae.manque_calque(nom, m)
    assert f"- {nom} :" not in ae.effets_pour_redacteur(10000)


@pytest.mark.parametrize("nom,champ,val", [
    ("compteur-argent", "montant", 0), ("compteur-argent", "montant", 10000),
    ("compteur-argent", "montant", True), ("compteur-argent", "montant", "1.2"),
    ("compteur-argent", "unite", "M"), ("alerte-geante", "texte", "WOUAH"),
    ("alerte-geante", "texte", "TEXTE <script>"), ("chat-live", "message4", "QUEL FINAL !"),
    ("chat-live", "message5", "pas le quatrième"),
    ("avis-public", "choix_a", "JE CHANGE"), ("avis-public", "question", "OK"),
    ("avis-public", "choix_b", "A" * 50),
])
def test_refus_parametres(nom, champ, val):
    g = json.loads((ae.EFFETS / f"{nom}.json").read_text())
    assert ae.manque_calque(nom, dict(g["parametres"], **{champ: val}))


def test_chat_5_et_echappement():
    g = json.loads((ae.EFFETS / "chat-live.json").read_text())
    m = dict(g["parametres"], message4="OUI & NON", message5="MON AVIS")
    assert not ae.manque_calque("chat-live", m)
    p = ae.remplir(g["html"], m, 2.4, "#1100ff", g["reglages"])
    assert "{{" not in p and "OUI &amp; NON" in p


@pytest.mark.parametrize("faces", [[], [(10, 0, 1, 30), (400, 700, 100, 200)],
                                  [(1, 200, 45, 399), (9, 1600, 20, 700)],
                                  [(1, 0, 30, 930), (1, 1000, 20, 900)]])
def test_place_stricte_jamais_sur_le_visage(faces):
    hauteur = 682
    pos = ae.place_hors_visages(faces, hauteur=hauteur, stricte=True)
    if len(faces) == 2 and faces[0][3] == 930:
        assert pos is None
        return
    dy, k = pos
    y = 420 + dy
    assert 0.58 <= k <= .62 and y >= 60 and y+hauteur*k <= 1860
    assert all(y+hauteur*k <= fy-26 or y >= fy+1.15*h+26 for _, fy, _, h in faces)


def test_detecteur_inconnu_ne_signifie_pas_aucun_visage(monkeypatch):
    monkeypatch.setattr(placement, "_VISAGES", False)
    with pytest.raises(RuntimeError):
        placement.visages(None, strict=True)
    assert placement.visages(None) == []


def test_refus_cadre_invalide(monkeypatch, tmp_path):
    import squabot.habillage_html as h
    monkeypatch.setattr(h, "outil", lambda: tmp_path)
    g = json.loads((ae.EFFETS / "avis-public.json").read_text())
    assert ae.rendre(g, g["parametres"], 2.4, tmp_path / "x.mp4") is None
    a = tmp_path / "cadre.png"
    a.touch()
    assert ae.rendre(g, g["parametres"], math.inf, tmp_path / "x.mp4", image=a) is None
    assert ae.rendre(g, g["parametres"], 1.0, tmp_path / "x.mp4", image=a) is None
