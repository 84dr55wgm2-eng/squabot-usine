"""19/12 (Chef, après « quotaExceeded » à 05:39 UTC) : chaque appel à l'API YouTube est compté en unités, la liste des
envois n'est lue qu'une fois par passage, les commentaires ne sont relus que s'il y en a de nouveaux, et les lectures
non essentielles s'arrêtent à 50 % du quota du jour ; les écritures (retrait de dates) restent toujours permises."""
import datetime, json, time, urllib.request
import pytest


class _Rep:
    def __init__(self, d): self.d = json.dumps(d).encode()
    def read(self, *a): return self.d
    def __enter__(self): return self
    def __exit__(self, *a): return False


@pytest.fixture
def faux_reseau(monkeypatch):
    from squabot import conso
    appels = []
    def orig(req, *a, **k):
        u = req.full_url if hasattr(req, "full_url") else str(req); appels.append(u)
        if "channels" in u: return _Rep({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "PL"}}}]})
        if "playlistItems" in u: return _Rep({"items": [{"snippet": {"title": "t", "resourceId": {"videoId": "Y1"}}}]})
        return _Rep({"items": [{"id": "Y1", "statistics": {"viewCount": "3"}, "status": {"privacyStatus": "private"}}]})
    monkeypatch.setattr(conso, "_ORIG", orig)
    monkeypatch.setattr(conso, "_C", {})
    return appels


def test_chaque_appel_compte_en_unites(faux_reseau):
    from squabot import conso
    urllib.request.urlopen("https://www.googleapis.com/youtube/v3/videos?part=status&id=a")
    urllib.request.urlopen(urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=status", b"{}", method="PUT"))
    urllib.request.urlopen("https://www.googleapis.com/youtube/v3/search?part=id&q=x")
    urllib.request.urlopen(urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos?part=snippet", b"{}", method="POST"))
    urllib.request.urlopen("https://example.com/pas-youtube")
    assert conso.depense_youtube(None) == 1 + 50 + 100 + 1600
    assert conso._C["quota-youtube:GET videos"]["ok"] == 1 and conso._C["quota-youtube:PUT videos"]["ok"] == 50


def test_liste_des_envois_lue_une_fois_par_passage(faux_reseau, monkeypatch):
    from squabot import publier
    monkeypatch.setattr(publier, "_jeton", lambda c: "j")
    publier._ENVOIS.clear()
    a = publier.envois_recents("c1"); b = publier.envois_recents("c1")
    assert a == b and len(faux_reseau) == 3                       # channels + playlistItems + videos, une seule fois
    publier.retirer_youtube("c1", "Y1")                            # une écriture invalide la liste de la chaîne
    publier.envois_recents("c1")
    assert len(faux_reseau) == 3 + 1 + 3


def test_lectures_non_essentielles_reservees_sous_50_pour_cent(faux_reseau, monkeypatch, tmp_path):
    from squabot import conso
    assert conso.lecture_youtube_permise(None)
    conso.evenement("quota-youtube:unites", 5000)
    assert not conso.lecture_youtube_permise(None)
    # la dépense d'un autre passage du même jour Pacifique compte aussi, celle d'avant la remise à zéro non
    monkeypatch.setattr(conso, "_C", {})
    reset = conso.remise_youtube()
    d = tmp_path / "data" / "analyse" / "conso" / "j"; d.mkdir(parents=True)
    (d / "a.json").write_text(json.dumps({"quota-youtube:unites": {"ok": 0, "refus": 0, "ev": [[reset.timestamp() + 60, 4000], [reset.timestamp() - 60, 9000]]}}))
    assert conso.depense_youtube(tmp_path) == 4000 and conso.lecture_youtube_permise(tmp_path)


def test_commentaires_relus_seulement_si_nouveaux():
    from squabot import analyste
    assert analyste.commentaires_a_relire({}, 2) and analyste.commentaires_a_relire({"commentaires": 1}, 2)
    assert not analyste.commentaires_a_relire({"commentaires": 2}, 2) and not analyste.commentaires_a_relire({}, 0)


def test_compteur_installe_des_l_import_du_paquet():
    """Le compteur doit tenir pour TOUTE commande (python -m squabot publier, etat, analyser…), même si le module qui
    appelle YouTube n'importe jamais conso lui-même."""
    import subprocess, sys
    r = subprocess.run([sys.executable, "-c", "import squabot, urllib.request; print(urllib.request.urlopen.__module__)"],
                       capture_output=True, text=True)
    assert r.stdout.strip() == "squabot.conso", r.stdout + r.stderr
