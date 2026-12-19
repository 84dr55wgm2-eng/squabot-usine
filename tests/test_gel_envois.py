"""AUDIT-4PORTES-1812@1 (Squa, 18/12) : gel des nouveaux envois. Avec `publication.envoi: gel` (cerveau.yaml, privé),
aucun envoi ni aucune reprogrammation ne part vers YouTube ; les retraits (passage en privé) restent permis."""
import pytest, urllib.request
from squabot import publier


def test_envoi_gele_bloque_envoi_et_reprogrammation(monkeypatch, capsys):
    appels = []
    monkeypatch.setattr(publier, "reglages", lambda: {"mode": "auto", "envoi": "gel"})
    monkeypatch.setattr(publier, "_jeton", lambda c: "x")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, **k: appels.append(req.get_method()) or type(
        "R", (), {"read": lambda s: b"{}", "__enter__": lambda s: s, "__exit__": lambda s, *a: None})())
    with pytest.raises(publier.EnvoiGele):
        publier.envoyer_youtube({"id": "a", "compte": "c"}, "f.mp4", None)
    with pytest.raises(publier.EnvoiGele):
        publier.reprogrammer_youtube("c", "yid", publier.datetime.datetime.now(publier.PARIS))
    assert appels == []
    publier.retirer_youtube("c", "yid")                      # le retrait reste permis pendant le gel
    assert appels == ["PUT"]
    assert "envoi gelé" in capsys.readouterr().out
