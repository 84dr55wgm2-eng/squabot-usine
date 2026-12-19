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


def test_retraits_recents_prouves_au_journal(tmp_path, monkeypatch, capsys):
    """18/12 (Chef, preuve pour Dot) : une vidéo supprimée ou retirée de YouTube dans les 2 derniers jours est cherchée
    dans la liste authentifiée des envois : « absente » au journal, sinon repassée en privé."""
    import datetime as dt, json
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    le = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    for nom, extra in (("a", {"statut": "envoyee", "youtube_id": "Ynew", "supprimee_youtube": "Yold"}),
                       ("b", {"statut": "rejete", "supprimee_youtube": "Ypresent"})):
        (tmp_path / nom).mkdir()
        (tmp_path / nom / "video.json").write_text(json.dumps({"id": nom, "compte": "c", "decisions": [{"le": le}], **extra}))
    monkeypatch.setattr(publier, "envois_recents", lambda c: [("Ypresent", "t", 3, "public", None)])
    retire = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: retire.append(y))
    publier.jetees()
    out = capsys.readouterr().out
    assert "c : retirée Yold : absente de la liste authentifiée des envois" in out
    assert "c : retirée Ypresent : encore présente (public), repassée en privé" in out and retire == ["Ypresent"]


def test_ffmpeg_installe_avant_publier():
    """19/12 (AUDIT-4PORTES) : les portes mesurent le fichier envoyé avec ffmpeg/ffprobe pendant `squabot publier` ;
    l'atelier ne l'installait qu'après (aperçus) → FileNotFoundError, 18 programmées retenues à tort."""
    from pathlib import Path
    y = (Path(__file__).parent.parent / ".github" / "workflows" / "publier.yml").read_text()
    assert 0 <= y.find("apt-get install -y -qq ffmpeg") < y.find("python -m squabot publier")


def test_retenue_levee_pendant_le_gel(monkeypatch):
    """Une programmée retenue dont les 4 portes repassent retrouve sa date même pendant le gel (restauration, pas un
    nouvel envoi) ; toute autre reprogrammation reste gelée."""
    appels = []
    monkeypatch.setattr(publier, "reglages", lambda: {"mode": "auto", "envoi": "gel"})
    monkeypatch.setattr(publier, "_jeton", lambda c: "x")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, **k: appels.append(req.get_method()) or type(
        "R", (), {"read": lambda s: b"{}", "__enter__": lambda s: s, "__exit__": lambda s, *a: None})())
    publier.reprogrammer_youtube("c", "yid", publier.datetime.datetime.now(publier.PARIS), restaurer=True)
    assert appels == ["PUT"]
    import inspect
    assert "restaurer=True" in inspect.getsource(publier.retenir_programmee)


def test_reveil_cloudflare_ne_se_redeploie_pas_sur_mcp():
    """18/12 (Chef) : l'envoi de cloudflare/mcp.js a redéployé le réveil (filtre « cloudflare/** » trop large)."""
    from pathlib import Path
    y = (Path(__file__).parent.parent / ".github" / "workflows" / "reveil-cloudflare.yml").read_text()
    assert '"cloudflare/**"' not in y and '"cloudflare/reveil.js"' in y and "mcp.js\"" not in y.split("paths:")[1].split("\n")[0]

