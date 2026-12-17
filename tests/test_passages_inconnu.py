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


def test_noir_bref_entre_deux_sondes(tmp_path):
    """Réponse de Chat n° 29, point 3 : 0,2 s de noir ENTRE deux sondes de 0,5 s passait sans être vu."""
    import subprocess
    mp4 = str(tmp_path / "noir_bref.mp4")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x568:r=30:d=4",
                    "-vf", "drawbox=t=fill:c=black:enable='between(t,1.1,1.3)'", "-pix_fmt", "yuv420p", mp4], check=True)
    passages._PROFILS[mp4] = [(i * 0.5, None) for i in range(8)]      # les sondes ne voient rien
    assert passages.noir_bref(mp4, 0.5, 1.5) and not passages.noir_bref(mp4, 2.0, 1.5)
    t, evite = passages.corriger(mp4, 0.5, 1.5)
    assert evite == "noir bref" and (t >= 1.3 or t + 1.5 <= 1.1), (t, evite)
    t, evite = passages.corriger(mp4, 0.5, 1.5, explicite=True)
    assert t != 0.5 or evite == "aucun"                  # un début choisi sur la planche ne garde jamais le noir
    assert passages.corriger(mp4, 2.0, 1.5) == (2.0, None)          # le reste du clip reste utilisable
