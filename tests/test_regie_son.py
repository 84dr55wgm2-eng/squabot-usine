from dataclasses import replace
import json

import numpy as np
import pytest

from squabot import regie_son as r


def dispositif(tmp_path):
    src = tmp_path / "exemple.mp4"
    src.write_bytes(b"exemple hors production")
    cle = "1.0"
    clip = "vertical.mp4"
    p = [{"_sous": [{"cle": cle, "debut": 2., "fin": 4., "decalage": .5}],
          "_bruits": [(2.80, "boom", .5), (3.7, "transition", .4)]}]
    montages = {clip: {"source": str(src), "debut": 5., "lineaire": True}}
    preuve = {"cle": cle, "pts_source": 6.068, "effet": "boom", "origine": "annotation_image",
              "confiance": .95, "sha256_source": r.empreinte(src)}
    return p, {cle:(clip, "")}, montages, preuve


def test_decalage_source_vers_timeline_et_bruit_vocal_inchange(tmp_path):
    p, c, m, e = dispositif(tmp_path)
    ops = r.caler(p, c, m, [e], 30, lambda _: True)
    assert len(ops) == 1
    assert p[0]["_bruits"][0][0] == pytest.approx(77/30)
    assert p[0]["_bruits"][1] == (3.7, "transition", .4)


@pytest.mark.parametrize("changement", ["sha", "hors_champ", "ralenti", "deux_ancres", "pas_sfx", "origine"])
def test_abstention_sans_preuve_univoque(tmp_path, changement):
    p, c, m, e = dispositif(tmp_path)
    if changement == "sha":
        e["sha256_source"] = "1"*64
    if changement == "hors_champ":
        e["pts_source"] = 8.2
    if changement == "ralenti":
        next(iter(m.values()))["lineaire"] = False
    if changement == "deux_ancres":
        p[0]["_bruits"].insert(1, (2.83, "boom", .5))
    if changement == "origine":
        e["origine"] = "mot"
    assert r.caler(p, c, m, [e], 30, lambda _: changement != "pas_sfx") == []
    assert p[0]["_bruits"][0] == (2.80, "boom", .5)


def test_un_bruit_n_est_recale_qu_une_fois_et_l_oreille_n_ecrase_pas_l_image(tmp_path):
    p, c, m, e = dispositif(tmp_path)
    bench = r.caler(p, c, m, [e, e], 30, lambda _: True, lambda fichier, pts: pts+.02, {"1.0"})
    assert len(bench) == 1 and bench[0]["attaque_source_ms"] == 20
    assert p[0]["_bruits"][0][2] == pytest.approx(.325)


def test_detecteur_transitoire_refuse_ambiguite_et_silence():
    sr = 16000
    rng = np.random.default_rng(21)
    x = .002*rng.standard_normal(4800)
    assert r.attaque(x, sr) is None
    x[1600:1760] += .4*rng.standard_normal(160)
    assert r.attaque(x, sr) == pytest.approx(.10, abs=.011)
    x[2560:2720] += .4*rng.standard_normal(160)
    assert r.attaque(x, sr) is None


@pytest.mark.parametrize("mode", ["J", "L"])
def test_raccord_empiète_seulement_sur_l_audio(tmp_path, mode):
    A, B = tmp_path / "a.wav", tmp_path / "b.wav"
    A.write_bytes(b"a")
    B.write_bytes(b"b")
    a = r.Piste(str(A), .5, 0, 2, .6, False, "a", True, 5)
    b = r.Piste(str(B), .5, 2, 2, .6, False, "b", True, 5)
    c = dict(coupe=2., type=mode, secondes=.18, sortant="a", entrant="b",
             sha256_sortant=r.empreinte(A), sha256_entrant=r.empreinte(B))
    [na, nb], rapp = r.raccorder([a,b], [c])
    assert len(rapp) == 1 and rapp[0]["coupe"] == 2
    assert na.fin - nb.debut == pytest.approx(.18)
    assert na.courbe_out == nb.courbe_in == "qsin"
    assert nb.debut == pytest.approx(1.82 if mode == "J" else 2)
    assert na.fin == pytest.approx(2 if mode == "J" else 2.18)
    assert r.raccorder([a,replace(b, voix_seules=True)], [c])[1] == []
    assert r.raccorder([a,b], [dict(c, sha256_entrant="a"*64)])[1] == []
    if mode == "J":
        assert r.raccorder([a,replace(b, source_debut=.03)], [c])[1] == []
    else:
        assert r.raccorder([replace(a,duree_source=2.55),b], [c])[1] == []


def test_regie_ne_lit_pas_les_donnees_du_script(tmp_path):
    assert r.lire(tmp_path) == {}
    f = tmp_path / "regie-son.json"
    f.write_text(json.dumps({"version": 2, "contacts": [{"pts_source": 0}]}))
    assert r.lire(tmp_path) == {}
