"""Créateur 14/12 : le duel de chiffres prend les couleurs (et le logo quand on le trouve) des équipes, plus de carte fade."""
import json
from squabot import outils, atelier_effets as A


def _faux(monkeypatch, tmp_path, equipes):
    monkeypatch.setenv("SQUABOT_DONNEES", str(tmp_path))
    vus = []
    def get(url, timeout=20):
        vus.append(url)
        if "searchteams" in url:
            for k, t in equipes.items():
                if k in url.lower(): return json.dumps({"teams": [t]}).encode()
            return b'{"teams": null}'
        return b"\x89PNG\r\n\x1a\nFAUX"
    monkeypatch.setattr(outils, "_get", get)
    return vus


def test_alias_et_couleurs(monkeypatch, tmp_path):
    _faux(monkeypatch, tmp_path, {"paris%20saint%20germain": {"strTeam": "Paris SG", "strColour1": "#004170",
                                  "strColour2": "#DA291C", "strBadge": "https://r2.example/b.png"}})
    e = outils.equipe("PSG")                       # alias du calendrier → nom complet
    assert e["c1"] == "#004170" and e["c2"] == "#da291c" and e["logo"].startswith("data:image/png;base64,")
    assert outils.equipe("PSG") == e               # second appel : cache, aucun réseau


def test_equipe_inconnue(monkeypatch, tmp_path):
    _faux(monkeypatch, tmp_path, {})
    assert outils.equipe("Zzz Inconnu FC") is None


def test_fond_lisible_meme_si_couleur_claire():
    # OM : blanc et bleu ciel → le fond est foncé pour que le texte blanc se lise
    fond = A.fond_equipe({"c1": "#ffffff", "c2": "#2faee0"})
    r, g, b = (int(fond[i:i + 2], 16) / 255 for i in (1, 3, 5))
    assert 0.2126 * r + 0.7152 * g + 0.0722 * b <= 0.2
    assert fond != "#000000"


def test_duel_aux_couleurs(monkeypatch):
    monkeypatch.setattr(outils, "equipe", lambda n: {"c1": "#004170", "c2": "#da291c", "logo": ""} if n == "PSG" else None)
    p = A.params_equipes({"gauche": "PSG", "droite": "Inconnu"})
    assert p["cg"] == A.fond_equipe({"c1": "#004170", "c2": "#da291c"}) and p["cg2"] == "#da291c"
    assert "cd" not in p                            # équipe inconnue : couleurs par défaut du gabarit


def test_couleur_vive_pas_le_blanc():
    # OM blanc + bleu ciel : fond bleu foncé et chiffre gagnant bleu ciel (pas blanc) ; PSG : fond marine, chiffre rouge
    om = A.params_equipes.__globals__["outils"] if False else None
    from squabot import outils as O
    import pytest
    mp = pytest.MonkeyPatch()
    mp.setattr(O, "equipe", lambda n: {"OM": {"c1": "#ffffff", "c2": "#2faee0"}, "PSG": {"c1": "#004170", "c2": "#da291c"}}[n])
    p = A.params_equipes({"gauche": "PSG", "droite": "OM"})
    mp.undo()
    assert p["td"] == "#2faee0" and p["tg"] == "#da291c"
    assert int(p["cd"][5:7], 16) > int(p["cd"][1:3], 16)          # fond OM : bleu, pas gris
