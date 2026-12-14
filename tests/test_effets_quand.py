"""14/12 : chaque effet dit au rédacteur QUAND le prendre et quand l'éviter (choix par intention, plus l'ordre alphabétique)."""
import json
from squabot import atelier_effets as ae


def test_ranger_quand_et_catalogue(tmp_path, monkeypatch):
    d = tmp_path / "effets"; d.mkdir()
    (d / "duel-de-chiffres.json").write_text(json.dumps({"nom": "duel-de-chiffres", "description": "Duel.", "parametres": {"g": 1}}))
    (d / "zoom-b-b.json").write_text(json.dumps({"nom": "zoom-b-b", "description": "Zoom.", "parametres": {}}))
    monkeypatch.setattr(ae, "EFFETS", d)
    texte = ("bla\n[GEMINI-QUAND] duel-de-chiffres ; score final cité dans le script ; aucun chiffre à opposer\n"
             "[GEMINI-QUAND] effet-inconnu ; jamais ; toujours\n")
    assert ae.ranger_quand(texte) == ["duel-de-chiffres"]
    g = json.loads((d / "duel-de-chiffres.json").read_text())
    assert g["quand"] == "score final cité dans le script" and g["eviter"] == "aucun chiffre à opposer"
    cat = ae.effets_pour_redacteur()
    assert "quand : score final cité dans le script" in cat and "éviter : aucun chiffre à opposer" in cat
    assert ae.ranger_quand(texte) == []          # déjà rangé : rien ne change
