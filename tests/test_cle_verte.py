"""15/12 — Éléments dessinés par Gemini sur fond vert uni #00FF00 : détourés en PNG transparent, bords propres, recadrés."""
from PIL import Image, ImageDraw

from squabot import cle_verte


def test_fond_vert_transparent_objet_garde(tmp_path):
    im = Image.new("RGB", (400, 300), (0, 255, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((100, 80, 300, 220), 30, fill=(225, 6, 0))          # bouton rouge
    d.rectangle((140, 130, 260, 170), fill=(239, 230, 214))                  # texte crème
    src = tmp_path / "bouton.png"; im.save(src)
    out = cle_verte.detourer(src, tmp_path / "bouton-net.png")
    r = Image.open(out).convert("RGBA")
    assert r.size == (201 + 12, 141 + 12), f"recadré sur l'objet avec 6 px de marge : {r.size}"
    px = r.load()
    assert px[r.size[0] // 2, r.size[1] // 2][3] == 255 and px[r.size[0] // 2, r.size[1] // 2][:3] == (239, 230, 214)
    assert px[0, 0][3] == 0, "coin hors du bouton arrondi : transparent"
    vert = [p for p in r.getdata() if p[3] > 0 and p[1] > p[0] + 60 and p[1] > p[2] + 60]
    assert not vert, "aucun liseré vert visible"


def test_image_sans_fond_vert_refusee(tmp_path):
    im = Image.new("RGB", (200, 200), (30, 30, 30)); src = tmp_path / "photo.png"; im.save(src)
    try:
        cle_verte.detourer(src, tmp_path / "x.png")
    except ValueError as e:
        assert "fond vert" in str(e)
    else:
        raise AssertionError("une image sans fond vert ne doit pas être détourée")
