"""14/12 (Wembanyama, Boston) : un clip de match où l'OCR lit beaucoup de textes (pubs du parquet, numéros, score)
dépassait MAX_FLOUS ; le dernier recours fusionnait TOUT en un rectangle flou couvrant les deux tiers de l'image."""
from squabot import passages


def _texte_partout():
    m = []
    for i in range(30):               # 30 lectures dispersées : pubs, numéros, score, et un vrai sous-titre en bas
        y = 0.1 + (i % 10) * 0.08
        x = 0.05 + (i % 3) * 0.3
        m.append((i * 0.5, i * 0.5 + 0.4, x, y, 0.2, 0.03))
    for k in range(8):
        m.append((k * 1.0, k * 1.0 + 1.2, 0.15, 0.86, 0.7, 0.05))   # sous-titre incrusté, bas de l'image
    return m


def test_aucun_flou_geant():
    g = passages.regrouper_flous(_texte_partout())
    assert len(g) <= passages.MAX_FLOUS
    for a, b, x0, y0, w, h in g:
        assert h <= passages.GRAND_H, (y0, h)
        assert w * h <= passages.GRANDE_AIRE, (w, h)


def test_le_vrai_sous_titre_reste_efface():
    g = passages.regrouper_flous(_texte_partout())
    assert any(y0 <= 0.86 and y0 + h >= 0.91 and w >= 0.6 for a, b, x0, y0, w, h in g)
