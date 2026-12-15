"""15/12 — Habillage v2 : la charte de la chaîne (fiche, clé `charte`) pilote couleurs, polices et contours, en production.
Créateur (14/12) : « rends-toi compte du gap visuel » — l'identité codée en dur ne suivait plus les logos de Gemini."""
import re

from squabot import config, habillage_html as h

CHARTE = {"clair": "#EFE6D6", "accent": "#E10600", "encre": "#111111", "bandeau": "#E10600",
          "police_titre": "BigShouldersDisplay.ttf", "police_texte": "Anybody.ttf", "contour": 3, "inclinaison": -6}


def _fiche(monkeypatch, charte):
    vrai = config.compte
    monkeypatch.setattr(config, "compte", lambda n: {"charte": charte} if n == "test-chaine" else vrai(n))
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)


def test_charte_de_la_fiche_pilote_le_style_en_production(monkeypatch):
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)
    _fiche(monkeypatch, CHARTE)
    cle = h.style_chaine("test-chaine", "viral")
    assert cle != "viral" and cle in h.STYLES
    st = h.STYLES[cle]
    css = st["css"].split("#root")[-1]
    sous = re.search(r"\.sous \.boite\{([^}]*)\}", css).group(1)
    assert "#EFE6D6" in sous and "-webkit-text-stroke:3px #111111" in sous, "sous-titres aux couleurs de la charte"
    assert re.search(r"\.sous \.boite span\.cle\{[^}]*color:#E10600", css), "mot fort à la couleur d'accent"
    assert re.search(r"\.titre \.petit\{[^}]*background:#E10600", css), "bandeau à la couleur de la charte"
    assert {f for f, _ in st["polices"].values()} == {"BigShouldersDisplay.ttf", "Anybody.ttf"}
    assert "skewX(-6deg)" in css


def test_sans_charte_rien_ne_change(monkeypatch):
    monkeypatch.delenv("SQUABOT_ESSAI_STYLE", raising=False)
    _fiche(monkeypatch, None)
    assert h.style_chaine("test-chaine", "viral") == "viral"


def test_charte_invalide_refusee(monkeypatch):
    """Une police absente ou une couleur mal écrite ne casse pas la vidéo : on garde le style d'avant."""
    _fiche(monkeypatch, {**CHARTE, "police_titre": "Inexistante.ttf"})
    assert h.style_chaine("test-chaine", "viral") == "viral"
    _fiche(monkeypatch, {**CHARTE, "accent": "rouge"})
    assert h.style_chaine("test-chaine", "viral") == "viral"


def test_chaines_actives_ont_une_charte_valide():
    """Les 4 chaînes publiées ont leur charte (couleurs des logos), et elle se construit."""
    for cid, c in config.comptes().items():
        if not c.get("actif", True) or not c.get("youtube", True): continue
        assert c.get("charte"), f"{cid} : charte manquante"
        assert h.style_chaine(cid, "viral").startswith("charte-"), cid


def test_carte_de_fin_suit_la_charte(monkeypatch):
    """Le bouton s'abonner de fin prend l'accent et la police de la charte (il gardait les couleurs de l'ancien thème)."""
    from squabot import appel
    _fiche(monkeypatch, CHARTE)
    monkeypatch.setattr(config, "comptes", lambda: {"test-chaine": {"charte": CHARTE, "theme": "inexistant"}})
    i = appel.identite("test-chaine")
    assert i["accent"] == "#E10600" and i["fait"] == "#E10600" and i["police"] == "Anybody.ttf"
    _fiche(monkeypatch, None)
    monkeypatch.setattr(config, "comptes", lambda: {"test-chaine": {"theme": "inexistant"}})
    assert appel.identite("test-chaine")["accent"] == appel.IDENT["accent"]
