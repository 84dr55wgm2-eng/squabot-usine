"""12/12 — identités de chaîne (polices, sous-titres allégés), en essai tant que le créateur n'a pas validé."""
import re
from pathlib import Path

from squabot import habillage_html as h

ICI = Path(h.__file__).parent


def _mots(phrase):
    return [{"w": w, "s": i * .3, "e": i * .3 + .25} for i, w in enumerate(phrase.split())]


def test_identites_en_essai_seulement(monkeypatch):
    """La production garde son style : une identité ne s'applique que si l'essai est demandé."""
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)
    assert h.style_essai("story2fou", "viral") == "viral"
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE", "1")
    assert {h.style_essai(c, "viral") for c in ("story2fou", "glitch2fou", "wtfclub", "frigodrama")} == {"ballon", "glitch", "wtf", "frigo"}
    assert h.style_essai("inconnue", "viral") == "viral"


def test_quatre_identites_distinctes_polices_presentes():
    polices = []
    for s in h.STYLE_CHAINE.values():
        st = h.STYLES[s]
        assert st["polices"], s
        for f, _ in st["polices"].values():
            assert (ICI / "polices" / f).exists(), f
            assert f.split(".")[0] in (ICI / "polices/LICENCES.md").read_text(), f"licence de {f}"
        polices.append(tuple(sorted(st["polices"])))
        m = re.search(r"\.sous \.boite\{[^}]*-webkit-text-stroke:([\d.]+)px", st["css"].split("#root")[-1])
        assert m and float(m.group(1)) <= 3, f"{s} : contour des sous-titres allégé (≤ 3 px)"
        assert "text-transform:none" in st["css"], f"{s} : casse naturelle"
    assert len(set(polices)) == 4, "une police par chaîne"


def test_segments_sans_orphelin_ni_coupe_bete():
    cles = {"arbitre", "trois"}
    for phrase in ("Et l'arbitre ne dit rien. Tout le stade attend, mais le but est validé.",
                   "Il la laisse trois jours au frigo. Et le résultat est incroyable.",
                   "Personne n'avait jamais vu ce passage dans toute l'histoire du jeu vidéo."):
        m = _mots(phrase)
        g = h._segments(m, cles)
        assert [i for x in g for i in x] == list(range(len(m))), "aucun mot perdu"
        assert all(len(x) <= 4 for x in g)
        txt = [" ".join(m[i]["w"] for i in x) for x in g]
        assert not any(len(x) == 1 and not m[x[0]]["w"][-1] in ".,!?" for x in g), txt
        assert not any(t.split()[-1].lower() in ("le", "la", "dans", "de") for t in txt), txt
    assert ["trois" in t for t in txt] is not None
    g = h._segments(_mots("Il la laisse trois jours au frigo."), cles)
    assert g == [[0, 1, 2], [3, 4, 5, 6]], "« trois jours » reste ensemble"


def test_un_seul_mot_fort_elision_comprise():
    mots = _mots("Et l'arbitre ne dit rien.")
    plans = [{"_debut": 0, "_fin": 3, "texte": "Il marque à la 97e", "petit": "Ligue"}]
    html = h.composition({"id": "x", "mots_cles": ["arbitre", "rien"]}, mots, plans, 3, "ballon")
    assert html.count('class="cle"') == 2 and 'class="cle" id="w1"' in html      # un par segment, « l'arbitre » reconnu
    assert "<i>97e</i>" in html, "le nombre du titre est le mot fort"
    assert "font-family:BigS" in html and "BigShouldersDisplay.ttf" in html
    avant = h.composition({"id": "x", "mots_cles": ["arbitre"]}, mots, plans, 3, "viral")
    assert "BigS" not in avant and "<i>" not in avant.split("<body>")[1], "le style de production ne bouge pas"
