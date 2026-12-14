"""M1-10 : une carte d'effet (duel de chiffres) ne couvre jamais un visage (critère du créateur)."""
import pytest
from squabot.atelier_effets import place_hors_visages


def test_sans_visage_carte_reduite_et_centree():
    # créateur 14/12 : « trop gros » → 62 % au plus, centrée : haut = 60 + (1800 - 644,8) / 2 = 637,6
    assert place_hors_visages([]) == (218, 0.62)


def test_visage_en_haut_carte_dessous():
    # visage y 500..800 → bande gênée 480..865 ; place libre la plus grande : 865..1860 (995 px)
    dy, k = place_hors_visages([(400, 500, 300, 300)])
    assert k == 0.62
    assert dy == 620                     # 865 + (995 - 644,8) / 2 - 420
    haut, bas = 420 + dy, 420 + dy + 1040 * k
    assert haut >= 865 and bas <= 1860


def test_carte_jamais_minuscule():
    # visage plein écran : on garde une carte lisible (au moins 45 %) dans la plus grande place
    dy, k = place_hors_visages([(100, 300, 880, 1300)])
    assert k >= 0.45
