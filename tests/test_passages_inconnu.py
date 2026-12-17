"""17/12 (récidive passage-noir-blanc-uni, réponse de Chat passerelle-chat/29) : un profil illisible ou vide rendait
(début, None), lu par la fabrique comme « passage propre ». Une lecture ratée est INCONNUE, jamais une preuve."""
from squabot import passages


def test_profil_en_erreur_rend_inconnu(monkeypatch):
    appels = []
    def casse(mp4, textes=()):
        appels.append(mp4); raise RuntimeError("décodage impossible")
    monkeypatch.setattr(passages, "profil", casse)
    assert passages.corriger("casse.mp4", 4.0, 2.0) == (4.0, "inconnu")
    assert len(appels) == 2                     # une seconde lecture avant de conclure


def test_profil_vide_rend_inconnu():
    passages._PROFILS["vide.mp4"] = []
    try:
        assert passages.corriger("vide.mp4", 4.0, 2.0) == (4.0, "inconnu")
        assert passages.corriger("vide.mp4", 4.0, 2.0, explicite=True) == (4.0, "inconnu")
    finally:
        passages._PROFILS.pop("vide.mp4", None)


def test_profil_propre_reste_valide():
    passages._PROFILS["net.mp4"] = [(i * 0.5, None) for i in range(40)]
    try:
        assert passages.corriger("net.mp4", 4.0, 2.0) == (4.0, None)
    finally:
        passages._PROFILS.pop("net.mp4", None)
