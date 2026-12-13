"""Régressions de repérage et de repli de l'effaceur, hors réseau et hors carte."""
import contextlib
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from squabot import effaceur, effaceur_gpu as g, passages as p


def lu(t, texte, boite, conf=0.95):
    x0, y0, x1, y1 = boite
    return dict(t=t, texte=texte, boite=boite, pos=[(x0+x1)/2, (y0+y1)/2], conf=conf)


def test_une_phrase_compacte_fait_une_bande_pas_un_logo(monkeypatch):
    f = "fixture-compacte.mp4"
    # Géométrie analogue à un cartouche central mais aucun contenu de production.
    ligne = [.13, .685, .86, .715]
    retours = [lu(t, 'YOUWEREMYFRIEND!"', ligne) for t in (.5, 1., 13.5, 14.)]
    retours += [lu(t, "CHAMPIONSLEAGUE", [.21,.44,.79,.49]) for t in (.5, 4., 8., 14.)]
    retours += [lu(t, "@THETEAM", [.01,.61,.22,.65]) for t in (1., 14.)]
    retours += [lu(t, "MPLUNITEDSCORE", [.21,.82,.79,.86], .69) for t in (1., 14.)]
    for nom in ("BANDES", "LEGENDES", "TEXTES_EFFACES", "_SOUS", "_TAILLES"):
        monkeypatch.setattr(p, nom, {})
    monkeypatch.setattr(p, "_assurer", lambda *a: None)
    p._reperer(f, retours, 9/16)
    assert len(p.BANDES[f]) == 4
    assert all(.68 < bb[1] < .70 for _, bb in p.BANDES[f])
    assert len(p.zones_effacees(f, 13.5, fenetre=1)) == 1
    assert p.bande_en_sortie(f, 13.5, 1, 1920)[0] == 1344
    assert "CHAMPIONSLEAGUE" not in " ".join(p.TEXTES_EFFACES[f])


class Requete:
    def __init__(self, issue):
        self.issue = issue
        self.cancelled = False
        self.delai = None

    def get(self, timeout):
        self.delai = timeout
        if isinstance(self.issue, Exception):
            raise self.issue
        return self.issue

    def cancel(self):
        self.cancelled = True


def module(pret, image):
    class Appel:
        def __init__(self, requete):
            self.requete = requete
        def spawn(self, *_):
            return self.requete
    class Remplisseur:
        fournisseur = Appel(pret)
        remplir = Appel(image)
    return SimpleNamespace(app=SimpleNamespace(run=contextlib.nullcontext), Remplisseur=Remplisseur)


@pytest.mark.parametrize("issue,motif", [
    (TimeoutError(), "image_delai"),
    (RuntimeError("Unsupported quantization type"), "quantification_incompatible"),
    (b"x", "sortie_invalide"),
])
def test_un_appel_defaillant_arrete_la_carte_et_ne_compte_pas_de_rendu(monkeypatch, issue, motif):
    bilan = []
    monkeypatch.setattr(g, "noter", lambda s, ok, **kw: bilan.append((ok, kw.get("motif"))))
    pret = Requete("CUDAExecutionProvider")
    rempl = Requete(issue)
    d = g.Distant(module(pret, rempl))
    im, masque = np.zeros((512,512,3), np.uint8), np.zeros((512,512), np.uint8)
    with pytest.raises(g.ErreurCarte, match=motif):
        d(im, masque)
    assert pret.delai == g.DELAI_DEMARRAGE
    assert rempl.delai == g.DELAI_IMAGE
    if isinstance(issue, Exception):
        assert rempl.cancelled
    assert d.ferme and d.appels == 0 and bilan == [(False, motif)]
    d.fermer()
    assert len(bilan) == 1


def test_la_sonde_chaude_ne_vaut_pas_un_rendu(monkeypatch):
    bilan = []
    monkeypatch.setattr(g, "noter", lambda s, ok, **kw: bilan.append((ok, kw.get("motif"))))
    im, masque = np.zeros((512,512,3), np.uint8), np.zeros((512,512), np.uint8)
    d = g.Distant(module(Requete("CUDAExecutionProvider"), Requete(cv2.imencode(".png", im)[1].tobytes())))
    assert d(im, masque, test=True).shape == im.shape and d.appels == 0
    d.fermer()
    assert bilan == [(False, "sans_rendu")]


def test_rendu_partiel_jete_sur_erreur_carte(tmp_path, monkeypatch):
    f = tmp_path / "source.mp4"
    f.touch()
    monkeypatch.setattr(effaceur, "ACTIF", [True])
    monkeypatch.setattr(effaceur, "JOURNAL", [])
    monkeypatch.setattr(effaceur, "BUDGET", [600])
    monkeypatch.setattr(effaceur, "taille", lambda _: (64, 64))
    monkeypatch.setattr(effaceur, "lectures", lambda *a: [(0, [[1,1,3,4]])])
    monkeypatch.setattr(effaceur, "pistes", lambda _: [])
    def echoue(src, debut, longueur, ps, dst, *a):
        dst.write_bytes(b"partiel")
        raise g.ErreurCarte("image_delai")
    monkeypatch.setattr(effaceur, "effacer", echoue)
    assert effaceur.nettoyer(f, 0, 1, [(0,1,.2,.7,.6,.05)], tmp_path, remplir=lambda a,b: None) is None
    assert list(tmp_path.glob("efface*.mp4")) == []
    assert effaceur.JOURNAL[-1]["motif"] == "image_delai"

def test_une_sonde_vide_ne_masque_pas_le_dernier_vrai_passage(tmp_path, monkeypatch):
    f = tmp_path / "gpu.json"
    monkeypatch.setattr(g, "disponible", lambda: True)
    monkeypatch.setattr(g.oeil_gpu, "_journal", lambda: f)
    h = [{"modele": g.NOM, "ok": True}, {"modele": g.NOM, "ok": False, "motif": "sans_rendu"}]
    f.write_text(json.dumps(h))
    assert g.pret()
    h.append({"modele": g.NOM, "ok": False, "motif": "image_delai"})
    f.write_text(json.dumps(h))
    assert not g.pret()
