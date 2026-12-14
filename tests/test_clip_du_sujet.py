import json
import subprocess
from pathlib import Path

import pytest

from squabot import qualite, redacteur

RACINE = Path("/home/user/squabot")


@pytest.fixture(scope="module")
def posts():
    x = RACINE / "data/x"
    return {str(p["id"]): p for f in sorted(x.glob("2026-12-*.json")) for p in json.loads(f.read_text())}


@pytest.mark.parametrize("dossier,sujet,n", [
    ("2026-12-14-il-touche-un-million-a-seize-ans", "Cristiano Ronaldo Junior", 4),
    ("2026-12-13-kane-revele-qui-l-a-transforme-en-ballon", "Kane", 1),
    ("2026-12-13-le-nouveau-casting-d-harry-potter-par-hb", "casting Harry Potter", 2),
    ("2026-12-14-speed-piege-par-une-simple-pomme-verte", "Speed", 1),
    ("2026-12-13-mastu-catapulte-et-record-fou-au-zevent", "Mastu", 2),
])
def test_archives(posts, dossier, sujet, n):
    fichier = Path("data/videos") / dossier / "video.json"
    if sujet == "Kane":  # avant la réécriture en photos
        contenu = subprocess.check_output(["git", "show", f"1f2752b3f^:{fichier}"], cwd=RACINE)
    else:
        contenu = (RACINE / fichier).read_text()
    v = json.loads(contenu)
    urls = {w["x"] for p in v["plans"] for w in p.get("visuels", []) if w.get("x")}
    assert len(urls) == n
    clips = []
    for url in urls:
        ident = url.split("/")[-1]
        vu = json.loads((RACINE / "data/x/vus" / ident / "vu.json").read_text())
        clips.append({**posts.get(ident, {}), "url": url, "vu": vu})
    m = {"clips": clips, "articles": []}
    if sujet == "Cristiano Ronaldo Junior":  # le dossier du rédacteur nomme la personne
        m["dossier"] = {"personnes": [{"nom": "Cristiano Ronaldo Junior"}]}
    sources = (RACINE / fichier).with_name("sources.json")
    if sources.exists():
        m["sujet"] = json.loads(sources.read_text())["texte"].splitlines()[0]
    v = redacteur.completer(v, v["compte"], {}, "actu", m, dossier[:10] + " 12:00")
    assert v["statut"] == "refuse"
    assert qualite.controler(v)[0] == [f"clip sans rapport avec {sujet}"]
    assert not any(w.get("x") for p in v["plans"] for w in p.get("visuels", []))


def test_garde_seulement_le_clip_de_kane():
    v = {"titre": "Harry Kane remercie Mourinho", "script": "À Tottenham, tout change.",
         "plans": [{"a": "À Tottenham", "visuels": [{"x": "a"}, {"x": "b"}]}]}
    m = {"articles": [], "clips": [{"url": "a", "texte": "Mourinho applaudit Bellingham", "vu": {}},
                                    {"url": "b", "vu": {"medias": [{"paroles": [{"texte": "Kane à Tottenham"}]}]}}]}
    v = redacteur.completer(v, "", {}, "actu", m, "2026-12-13 12:00")
    assert v["statut"] == "a_fabriquer"
    assert v["sources"] == ["b"]
    assert [w["x"] for w in v["plans"][0]["visuels"]] == ["b"]


@pytest.mark.parametrize("sujet,clip", [
    ("Speed", {"compte": "@IShowSpeed"}),
    ("Kylian Mbappé", {"vu": {"medias": [{"textes_ecran": [{"texte": "MBAPPE"}]}]}}),
    ("Cristiano Ronaldo Junior", {"texte": "Cristiano Ronaldo Junior à l'entraînement"}),
    ("casting Harry Potter", {"texte": "Harry Potter cast revealed"}),
])
def test_mentions(sujet, clip):
    assert redacteur._clip_du_sujet({"url": "u", **clip}, sujet)


def test_pere_ne_vaut_pas_le_fils():
    # « Junior » n'est pas un nom de famille : un clip du père ne passe pas pour le fils.
    assert not redacteur._clip_du_sujet({"url": "u", "texte": "Cristiano Ronaldo SIU celebration"}, "Cristiano Ronaldo Junior")
    assert redacteur._clip_du_sujet({"url": "u", "texte": "CR7 Jr signe"}, "Cristiano Ronaldo Junior", ["CR7 Jr"])


def test_aucun_nom_de_personne_en_dur():
    import inspect
    src = "".join(inspect.getsource(f) for f in (redacteur._clip_du_sujet, redacteur._sujet_principal,
                                                   redacteur._filtrer_clips)).lower()
    for nom in ("ronaldo", "ishowspeed", "mbapp"):
        assert nom not in src, nom
