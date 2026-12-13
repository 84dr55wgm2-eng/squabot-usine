"""Tests du circuit de reprise de la passerelle Gemini, sans réseau."""
import datetime as dt
import json

from squabot import passerelle as p


def test_expirations_successives_ne_repoussent_pas_la_sonde(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "QUOTAS", lambda: tmp_path / "quotas.json")
    now = dt.datetime.now(dt.timezone.utc)
    first = (now + dt.timedelta(minutes=30)).isoformat()
    p.noter_sature("chat", first)
    initial = p._quotas()["chat"].copy()
    p.noter_sature("chat", (now + dt.timedelta(minutes=45)).isoformat())
    assert p._quotas()["chat"] == initial
    assert p.sature("chat")
    p.noter_retour("chat")
    assert not p.sature("chat")


def test_nouvel_echec_apres_fenetre_autorise_une_nouvelle_sonde(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "QUOTAS", lambda: tmp_path / "quotas.json")
    now = dt.datetime.now(dt.timezone.utc)
    p.QUOTAS().write_text(json.dumps({"chat": {
        "durees_min": [], "sature_depuis": (now - dt.timedelta(minutes=31)).isoformat(),
        "jusqu_a": (now - dt.timedelta(minutes=1)).isoformat(),
    }}))
    new_end = (now + dt.timedelta(minutes=30)).isoformat()
    p.noter_sature("chat", new_end)
    assert p._quotas()["chat"]["jusqu_a"] == new_end
    assert p.sature("chat")


def test_echeance_api_explicite_reste_actualisable(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "QUOTAS", lambda: tmp_path / "quotas.json")
    now = dt.datetime.now(dt.timezone.utc)
    p.noter_sature("api", (now + dt.timedelta(minutes=30)).isoformat())
    new_end = (now + dt.timedelta(minutes=45)).isoformat()
    p.noter_sature("api", new_end)
    assert p._quotas()["api"]["jusqu_a"] == new_end
