import json

from squabot import atelier_effets as ae, motion


def test_calques_redacteur():
    catalogue = ae.effets_pour_redacteur()
    for nom in ("loupe-de-preuve", "duel-de-chiffres"):
        assert nom in catalogue
        g = json.loads((ae.EFFETS / f"{nom}.json").read_text())
        m = dict(g["parametres"], modele=nom)
        assert motion.manque(m) == ""
        for cle in g["parametres"]:
            assert motion.manque({k: v for k, v in m.items() if k != cle})
        page = ae.remplir(g["html"], dict(m, fond="#102030"), 2, "#fafafa")
        assert "{{" not in page and "#fafafa" in page and "police.otf" in page


def test_calques_limites():
    loupe = dict(modele="loupe-de-preuve", x=540, y=880, etiquette="La main")
    assert motion.manque(dict(loupe, x=10))
    assert motion.manque(dict(loupe, etiquette="La main gauche"))
    duel = dict(modele="duel-de-chiffres", gauche="A", droite="B", g=0, d=0, unite="Buts")
    assert not motion.manque(duel)
    for g in (None, -1, True, "NaN", "12.1", 1000):
        assert motion.manque(dict(duel, g=g))


def test_rendu_mobile(tmp_path):
    """Rendu local avec les dépendances de l'habillage, sans téléchargement."""
    import os
    import shutil
    import subprocess
    from pathlib import Path
    import pytest
    from PIL import Image, ImageDraw
    from squabot.habillage_html import outil, ICI

    outils = outil()
    if not outils or not (outils / "node_modules/.bin/kinetograph").exists():
        pytest.skip("Kinetograph absent")
    ocr = pytest.importorskip("rapidocr").RapidOCR()
    nm = outils / "node_modules"
    shutil.copy(nm / "gsap/dist/gsap.min.js", tmp_path)
    shutil.copy(ICI / "polices/InterDisplay-Black.otf", tmp_path / "police.otf")
    fond = Image.new("RGB", (1080, 1920))
    dessin = ImageDraw.Draw(fond)
    for y in range(1920):
        dessin.line((0, y, 1080, y), fill=tuple(round(a+(b-a)*y/1919) for a, b in zip((35,81,107), (8,11,28))))
    dessin.ellipse((530, 800, 590, 860), fill="#5394ac", outline="#80bcd2", width=6)
    if source := os.getenv("M110_FOND"):
        fond = Image.open(source).convert("RGB")
    fond.save(tmp_path / "cadre.png")
    for nom, attendus in [("loupe-de-preuve", ["LAMAIN"]), ("duel-de-chiffres", ["PARIS", "LYON", "BUTS", "24", "23"])]:
        g = json.loads((ae.EFFETS / f"{nom}.json").read_text())
        if source and nom == "loupe-de-preuve":
            g["parametres"].update(x=860, y=1360)
        page = tmp_path / "index.html"
        page.write_text(ae.remplir(g["html"], dict(g["parametres"], fond="#091426"), 2, "#57ffcb"))
        png = tmp_path / f"{nom}.png"
        subprocess.run([nm / ".bin/kinetograph", "still", page, "41", "-o", png, "--offline"], check=True, timeout=120)
        calque = Image.open(png)
        assert calque.size == fond.size and calque.mode == "RGBA"
        assert calque.getchannel("A").getextrema()[0] < 255
        mobile = Image.alpha_composite(fond.convert("RGBA"), calque).convert("RGB").resize((270, 480), Image.Resampling.LANCZOS)
        temoin = Path(os.getenv("M110_TEMOINS", tmp_path)) / f"{nom}-v2.png"
        mobile.save(temoin)
        lu = "".join(ocr(str(temoin)).txts or []).replace(" ", "")
        assert all(mot in lu for mot in attendus), lu
