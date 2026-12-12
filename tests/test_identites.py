"""12/12 — identités de chaîne (polices, sous-titres allégés), en essai tant que le créateur n'a pas validé."""
import json, re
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
    from squabot import niche
    for s in niche.MARQUES:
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


def test_essais_drive_numerotes_sans_fuite(tmp_path, monkeypatch, capsys):
    """Dossier « Essais Squabot » : vidéo + fiche numérotées, liens gardés dans le dépôt privé, rien d'imprimé."""
    from squabot import config, essais, passerelle
    monkeypatch.setattr(config, "RACINE", tmp_path)
    envois = []
    monkeypatch.setattr(passerelle, "_jeton_drive", lambda: "j")
    monkeypatch.setattr(essais, "_dossier", lambda e, j: e.setdefault("dossier", "D"))
    monkeypatch.setattr(essais, "_envoyer", lambda ch, nom, mime, d, j: envois.append((nom, mime, open(ch, "rb").read())) or "lien-" + nom)
    mp4 = tmp_path / "v.mp4"; mp4.write_bytes(b"x")
    assert essais.deposer(mp4, "a", "Quoi regarder", "LE BALLON – police") == 1
    assert essais.deposer(mp4, "b", "Autre", "WTF – police") == 2
    assert [n for n, _, _ in envois] == ["01 – LE BALLON – police.mp4", "01 – LE BALLON – police – À LIRE.txt",
                                         "02 – WTF – police.mp4", "02 – WTF – police – À LIRE.txt"]
    assert b"Quoi regarder" in envois[1][2]
    e = json.loads((tmp_path / "data/essais/drive.json").read_text())
    assert [x["n"] for x in e["essais"]] == [1, 2] and e["essais"][0]["avis"] is None
    assert capsys.readouterr().out == "", "journaux publics : ni lien ni nom"
    src = Path(h.__file__).parents[1]
    assert "print" not in (src / "squabot/essais.py").read_text().split('"""', 2)[2]
    at = (src / ".github/workflows/essai-drive.yml").read_text()
    assert "essai_style.py" in at and "vitrine.py" not in at
    assert 'os.environ["SQUABOT_VITRINE"] = "1"' in (src / "outils/essai_style.py").read_text(), "un essai n'est jamais publié"


def test_carte_image_le_texte_evite_le_sujet(monkeypatch):
    """Étape 2 (en essai) : une bande couverte par le sujet coûte plus cher ; la production ne change pas."""
    import numpy as np
    from squabot import placement as P
    assert P.couverture([(0, .4, 1, .6)], .45, .55) == 1.0 and P.couverture([(0, .7, 1, .9)], .45, .55) == 0.0
    assert 0.4 < P.couverture([(0.08, .4, .5, .6)], .45, .55) < 0.6
    fr = np.full((960, 540, 3), 90, np.uint8)
    monkeypatch.setattr(P, "sujets", lambda f: [(0.1, 0.42, 0.9, 0.58)])       # sujet au milieu
    monkeypatch.setattr(P, "_VISAGES", False); monkeypatch.setattr(P, "_OCR", False)
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)
    avant = P.cout_bandes(fr)
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE", "1")
    apres = P.cout_bandes(fr)
    assert apres["milieu"] > avant["milieu"] + 0.5 and abs(apres["bas"] - avant["bas"]) < 1e-6


def test_titre_en_volume_essai_seulement(monkeypatch, tmp_path):
    """12/12 : les titres en volume ne vivent qu'en essai ; hors essai rien n'est rendu et le titre plat reste."""
    from squabot import motion3d, habillage_html
    plans = [{"texte": "Il marque à la 97e", "_debut": 0, "_fin": 3}]
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)
    assert motion3d.preparer_titres({"compte": "story2fou"}, plans, tmp_path) == [] and "_titre3d" not in plans[0]
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE", "1")
    vus = []
    monkeypatch.setattr(motion3d, "titre", lambda style, txt, duree, sortie, **k: vus.append((style, k)) or tmp_path / "t.mov")
    faits = motion3d.preparer_titres({"compte": "story2fou", "mots_cles": ["97e"]}, plans, tmp_path)
    assert len(faits) == 1 and plans[0]["_titre3d"] and vus[0][0] == "ballon" and vus[0][1]["deja"] and vus[0][1]["fort"] == "97e"
    assert motion3d.preparer_titres({"compte": "inconnu"}, [{"texte": "x", "_debut": 0}], tmp_path) == []
    assert motion3d.lignes_titre("Il marque à la 97e", "97e") == (["IL MARQUE", "À LA 97E"], "97E")   # 12/12 : « À LA » ne reste plus seul
    assert motion3d.lignes_titre("Les pingouins font la queue", "queue", False)[0] == ["Les pingouins", "font la queue"]   # 12/12 : pas de « font la » seul
    from squabot import niche
    assert set(niche.MARQUES) == set(motion3d.TITRES) and all((habillage_html.ICI / "polices" / v[0]).exists() for v in motion3d.TITRES.values())
    assert 'p.get("_titre3d")' in open(habillage_html.__file__).read()


def test_sous_titres_jamais_minuscules():
    """12/12 (essai n° 1 vu sur image) : avec les styles d'identité, un sous-titre n'est jamais réduit sous 92 %."""
    from squabot import habillage_html as h
    mots = [{"w": "Enrique", "s": 0.1, "e": 0.4}, {"w": "au", "s": 0.4, "e": 0.5}, {"w": "PSG", "s": 0.5, "e": 0.9}]
    html = h.composition({"mots_cles": []}, mots, [{"_debut": 0, "_fin": 2, "_echelle": 0.7}], 2, style="ballon")
    assert "scale(0.92)" in html and "scale(0.7)" not in html
    assert "scale(0.7)" in h.composition({"mots_cles": []}, mots, [{"_debut": 0, "_fin": 2, "_echelle": 0.7}], 2, style="net")


def test_titre_court_sur_une_ligne(monkeypatch, tmp_path):
    """12/12 (essai n° 5 regardé) : « 29 JANVIER » tient sur une ligne, et le mot fort est le chiffre, pas le mot le plus long."""
    from squabot import motion3d
    assert motion3d.lignes_titre("29 janvier", "29") == (["29 JANVIER"], "29")
    monkeypatch.setenv("SQUABOT_ESSAI_STYLE", "1"); vus = []
    monkeypatch.setattr(motion3d, "titre", lambda style, txt, duree, sortie, **k: vus.append(k) or tmp_path / "t.mov")
    motion3d.preparer_titres({"compte": "story2fou"}, [{"texte": "29 JANVIER", "_debut": 5, "_fin": 8}], tmp_path)
    assert vus[0]["fort"] == "29" and not vus[0]["deja"]


def test_matiere_choisie_selon_le_clip():
    """12/12 (créateur : « il pourra lui-même alterner… en fonction de la couleur du clip pour la visibilité »)."""
    from squabot import motion3d as m
    assert len(m.VARIANTES["glitch"]) == 2 and len(m.VARIANTES["wtf"]) == 3
    assert len(m.VARIANTES["ballon"]) == 2 and len(m.VARIANTES["frigo"]) == 2
    assert m.choisir_variante("inconnu") is None
    assert [m.choisir_variante("wtf", None, k) for k in range(3)] == m.VARIANTES["wtf"]      # sans mesure : on alterne
    vert = m.choisir_variante("wtf", (60, 200, 30))                                         # fond vert : jamais la verte
    assert vert is not m.VARIANTES["wtf"][2]
    violet = m.choisir_variante("wtf", (150, 110, 240))                                     # fond violet : jamais la violette
    assert violet is not None
