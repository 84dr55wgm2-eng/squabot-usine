from outils.pilote_medias import voix_plausible


def test_voix_cassee_refusee():
    # cas réel Hull du 15/12 : « Un-zéro pour Hull, le promu ! » rendu en 19,9 s
    assert not voix_plausible("Un-zéro pour Hull, le promu !", 19.93)
    assert voix_plausible("Un-zéro pour Hull, le promu !", 2.1)
    assert voix_plausible("Près de quatre-vingts pour cent de possession… et zéro but.", 4.16)
    assert not voix_plausible("Dixième minute", 0.1)
