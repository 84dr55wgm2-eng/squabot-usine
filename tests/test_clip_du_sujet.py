import json
import subprocess
from pathlib import Path

import pytest

from squabot import qualite, redacteur

RACINE = Path("/home/user/squabot")


def _clips(v):
    posts = {}
    for f in sorted((RACINE / "data/x").glob("2026-12-*.json")):
        try:
            posts.update({str(p["id"]): p for p in json.loads(f.read_text())})
        except Exception:
            pass
    out = []
    for url in {w["x"] for p in v["plans"] for w in p.get("visuels", []) if w.get("x")}:
        ident = url.split("/")[-1]
        vu = RACINE / "data/x/vus" / ident / "vu.json"
        out.append({**posts.get(ident, {}), "url": url, "vu": json.loads(vu.read_text()) if vu.exists() else {}})
    return out


def test_archive_mastu_refusee():
    """Vidéo jetée pour hors-sujet le 13/12 : ses deux clips ne citent aucun nom de la vidéo."""
    v = json.loads((RACINE / "data/videos/2026-12-13-mastu-catapulte-et-record-fou-au-zevent/video.json").read_text())
    v = redacteur.completer(v, v["compte"], {}, "actu", {"clips": _clips(v), "articles": []}, "2026-12-13 12:00")
    assert v["statut"] == "refuse"
    assert qualite.controler(v)[0] == ["clip sans rapport avec le sujet"]
    assert not any(w.get("x") for p in v["plans"] for w in p.get("visuels", []))


@pytest.mark.parametrize("dossier", ["2026-12-14-speed-piege-par-une-simple-pomme-verte",
                                     "2026-12-13-le-nouveau-casting-d-harry-potter-par-hb"])
def test_clip_qui_cite_un_nom_garde(dossier):
    v = json.loads((RACINE / "data/videos" / dossier / "video.json").read_text())
    noms = redacteur._noms_de_la_video(v, {})
    assert not any(redacteur._clip_hors_sujet(c, noms) for c in _clips(v))


def test_clip_inconnu_jamais_remplace_par_le_premier():
    v = {"titre": "Harry Kane remercie son coach", "script": "À Tottenham, Harry Kane change tout.",
         "plans": [{"a": "À Tottenham", "visuels": [{"x": "inconnu"}, {"x": "b"}]}]}
    m = {"articles": [], "clips": [{"url": "a", "texte": "Bellingham marque encore ce soir", "vu": {}},
                                    {"url": "b", "vu": {"medias": [{"paroles": [{"texte": "Kane à Tottenham ce soir"}]}]}}]}
    v = redacteur.completer(v, "", {}, "actu", m, "2026-12-13 12:00")
    assert v["statut"] == "a_fabriquer"
    assert [w["x"] for w in v["plans"][0]["visuels"]] == ["b"]


@pytest.mark.parametrize("clip,hors", [
    ({"compte": "@JeanDupontHQ", "texte": "watch this crazy moment now"}, False),   # pseudo qui contient le nom
    ({"vu": {"medias": [{"textes_ecran": [{"texte": "DUPONT INCROYABLE ICI"}]}]}}, False),
    ({"texte": "Le sous-marin plonge en mer"}, True),
    ({"texte": "le chat danse sur la table du salon"}, True),
    ({"texte": ""}, False),                                                          # pas de texte : pas de preuve
])
def test_hors_sujet(clip, hors):
    v = {"titre": "Le pari fou de Jean Dupont", "script": "Hier, Jean Dupont a tout misé."}
    assert redacteur._clip_hors_sujet({"url": "u", **clip}, set(redacteur._noms_de_la_video(v, {})) | {"mari"}) is hors


def test_sigle_en_tete_de_titre():
    assert "ufc" in redacteur._noms_de_la_video({"titre": "UFC : la nuit folle", "script": "Une nuit folle."}, {})


def test_aucun_nom_de_personne_en_dur():
    import inspect
    src = "".join(inspect.getsource(f) for f in (redacteur._noms_de_la_video, redacteur._clip_hors_sujet,
                                                   redacteur._filtrer_clips, redacteur._texte_du_clip)).lower()
    for nom in ("ronaldo", "ishowspeed", "mbapp", "kane"):
        assert nom not in src, nom
