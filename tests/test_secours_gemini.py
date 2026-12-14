import datetime as dt
import json
import urllib.error

import pytest

from squabot import budget, config, llm, passerelle as p, preuves, qualite, redacteur, variete_image


def test_secours_et_doc_tardif(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "themes", lambda: {})
    monkeypatch.setattr(p, "lire", lambda: "")
    monkeypatch.setattr(p, "reponses_relais", lambda: "")
    monkeypatch.setattr(p, "relais_actif", lambda: False)
    monkeypatch.setattr(p, "minutes_avant", lambda c: 300)
    monkeypatch.setattr(redacteur, "videos", lambda: [])
    monkeypatch.setattr(redacteur, "completer", lambda v, *args: dict(v, id="video"))
    monkeypatch.setattr(qualite, "controler", lambda *args: ([], []))
    monkeypatch.setattr(variete_image, "a_l_ecriture", lambda *args: [])
    for nom in ("reparer_ecran", "a_l_ecriture", "garder"):
        monkeypatch.setattr(preuves, nom, lambda *args: [])
    rid = "c-2030-01-01-1000"
    texte = f"SCRIPT À ÉCRIRE id={rid}\nsecret"
    f = p.ATTENTE() / (rid + ".json")
    f.parent.mkdir(parents=True)
    date = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=26)).isoformat()
    f.write_text(json.dumps(dict(cid="c", theme="t", mode="m", matiere={}, le=date, creneau="2030-01-01 10:00")))
    p._noter_formulaire(texte)
    f.write_text(json.dumps(dict(json.loads(f.read_text()), formulaire=date)))
    appels = []
    def api(t):
        appels.append(t)
        return {"script": "secret"}
    monkeypatch.setattr(llm, "secours_gemini", api)
    monkeypatch.setenv("SQUABOT_SECOURS_MINUTES", "30")
    assert p.scripts() == [] and not appels
    monkeypatch.delenv("SQUABOT_SECOURS_MINUTES")
    assert p.attente_ecriture("c", "2030-01-01 10:00") == "attend"
    for nom in ("regles_completes", "doc_reponses", "lire_studio_frais", "gemini_muet",
                "elaguer", "verdicts", "repecher_verdicts", "ranger_releves", "ranger_idees"):
        monkeypatch.setattr(p, nom, lambda *args: None)
    def panne():
        raise OSError("secret")
    monkeypatch.setattr(p, "consignes", panne)
    monkeypatch.setattr(p, "lire", panne)
    p.recolter()
    video = tmp_path / "data/videos/video/video.json"
    assert json.loads(video.read_text())["redige_par"] == "secours-api"
    assert p._ligne_avec_id({"script": "secret"}, rid) in (f.parent.parent / "gemini_passerelle.md").read_text()
    monkeypatch.setattr(p, "lire", lambda: p._ligne_avec_id({"script": "tardif"}, rid))
    assert p.scripts() == [] and appels == [texte] and not f.exists()
    assert json.loads(video.read_text())["script"] == "secret"
    assert p.recolter() == []
    assert "tardif" not in (f.parent.parent / "gemini_passerelle.md").read_text()
    assert "secret" not in capsys.readouterr().out


@pytest.mark.parametrize("code,plafond", [(200, False), (429, False), (429, True), (503, False)])
def test_cles(monkeypatch, code, plafond):
    import io
    monkeypatch.setenv("GEMINI_API_KEY", "gratuite")
    monkeypatch.setenv("GEMINI_CLE_PRO", "pro")
    monkeypatch.setattr(budget, "depense_du_mois", lambda: budget.PLAFOND if plafond else 0)
    monkeypatch.setattr(budget.conso, "noter", lambda *args, **kwargs: None)
    appels = []
    def ouvrir(req, timeout):
        cle = req.get_header("X-goog-api-key")
        appels.append(cle)
        if cle == "gratuite" and code != 200:
            raise urllib.error.HTTPError("", code, "secret", {}, None)
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [
            {"text": '{"script":"ok"}'}]}}]}).encode())
    monkeypatch.setattr(budget.urllib.request, "urlopen", ouvrir)
    if plafond or code == 503:
        with pytest.raises(budget.PlafondAtteint if plafond else urllib.error.HTTPError):
            llm.secours_gemini("question")
    else:
        assert llm.secours_gemini("question") == {"script": "ok"}
    assert appels == (["gratuite", "pro"] if code == 429 and not plafond else ["gratuite"])
