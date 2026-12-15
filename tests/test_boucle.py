import json
import random

import pytest
from PIL import Image, ImageDraw

from squabot import boucle as b


def test_mutation():
    rng = random.Random(7)
    p = b.parametres({})
    lot = b.generer([], {"parametres": p, "note": 8}, [], 30, rng)
    assert lot[0] == p == b.parametres({})
    assert len({json.dumps(x) for x in lot}) == 20
    for enfant in lot:
        assert b.parametres(enfant) == enfant
        assert b.variante(enfant)["plaque"]["reflet"] == enfant["reflet"]


@pytest.mark.parametrize("entree", [[{}]*21, {}, [{"lmax": .9}], [{"police": "../"}],
                                      [{"texte": "secret"}], [{"reflet": float("nan")}]])
def test_refus(entree):
    with pytest.raises(ValueError):
        b.generer(entree, None, [], 1)


def test_selection(tmp_path):
    lignes = [dict(note=n, parametres={"hmax": 400+n}) for n in (4, 7, 8, 5, 8)]
    assert b.selection(lignes) == [{"hmax": 408}, {"hmax": 407}, {"hmax": 405}]
    assert b.enregistrer(tmp_path, 1, lignes) == 8
    assert b.enregistrer(tmp_path, 2, lignes[:1]) == 8
    assert b.lire(tmp_path/"meilleure.json")["tour"] == 1
    assert b.lire(tmp_path/"tours/2.json") == lignes[:1]
    with pytest.raises(FileExistsError):
        b.enregistrer(tmp_path, 1, lignes)


def test_jury():
    def vision(images):
        assert images == ["ref", "test"]
        return {"note": 8, "raison": "clair"}

    def panne(images):
        raise OSError()

    masque = Image.new("L", (100, 100))
    ImageDraw.Draw(masque).rectangle((20, 20, 80, 80), fill=255)
    m = b.mesures(masque, masque)
    rendu = {"image": "test", "mesures": m}
    assert b.jury([{}], [rendu], ["ref"], vision, panne)[0]["note"] == 8.4
    masque.putpixel((0, 0), 255)
    rendu["mesures"] = b.mesures(masque, masque)
    ligne, = b.jury([{}], [rendu], ["ref"], vision, lambda _: dict(note=6, raison="a"))
    assert ligne["note"] == 4.6 and len(ligne["avis"]) == 2


def test_tour(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for k, v in dict(CLE="ab"*32, GITHUB_RUN_ID="123", GITHUB_OUTPUT="out",
                     GITHUB_EVENT_PATH="event", CHANTIER="titres", TOUR="1",
                     OBJECTIF="9", MAXIMUM="30", SQUABOT_DONNEES=".").items():
        monkeypatch.setenv(k, v)
    refs = tmp_path/"data/boucles/titres/references"
    refs.mkdir(parents=True)
    Image.new("RGB", (10, 10)).save(refs/"prive.jpg")
    (tmp_path/"event").write_text(json.dumps({"inputs": {"variantes": '[{"hmax":340}]'}}))
    b.main("preparer")
    assert b.fichier("plan")["lot"][0]["hmax"] == 340
    assert b"hmax" not in (tmp_path/"plan.bin").read_bytes()
    b.fichier(0, {"image": "x"})
    monkeypatch.setattr(b, "jury", lambda lot, *_: [dict(note=7, parametres=lot[0])])
    b.main("jury")
    assert (tmp_path/"out").read_text() == "indices=[0]\nsuite=true\nnote=7\n"
    monkeypatch.setenv("GITHUB_RUN_ID", "124")
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag):
        b.fichier("plan")


def test_amorce_privee_et_quota(tmp_path):
    chemin = tmp_path / "meilleure.json"
    chemin.write_text('{"reflet": 0.35}')
    lot = b.generer([], b.champion_prive(chemin), [], 1, random.Random(18))
    assert lot[0]["reflet"] == .35
    votes = iter([{"note": 10, "raison": "ok"}, {}])
    rendu = {"image": "x", "mesures": dict(contraste=5, lisibilite=1, debordement=False)}
    lignes = b.jury(lot[:2], [rendu]*2, ["ref"], lambda _: dict(note=5, raison="ok"),
                    lambda _: next(votes))
    assert [l["note"] for l in lignes] == [6, 6]
