"""17/12 (METRONOME-1712, défauts confirmés par Dot, PR 2 #7809232462) : la bascule remplaçante → ancienne version.
1) retrait de l'ancienne refusé : la remplaçante garde les deux IDs « retrait à vérifier », retenté au passage suivant ;
2) garde-créneau : seule l'ancienne version désignée est exemptée, une collision avec un tiers bloque l'envoi."""
import datetime, json
from squabot import publier


def _ecrire(base, i, d):
    (base / i).mkdir(); (base / i / "video.json").write_text(json.dumps(d))


def test_retrait_refuse_garde_les_deux_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    _ecrire(tmp_path, "v1", {"id": "v1", "compte": "c", "statut": "envoyee", "youtube_id": "OLD"})
    def refuse(c, y): raise RuntimeError("403 quota")
    monkeypatch.setattr(publier, "supprimer_youtube", refuse)
    v = {"id": "v2", "compte": "c", "statut": "envoyee", "youtube_id": "NEW", "remplace": "OLD"}
    assert publier.retirer_ancienne(v) is False
    assert v["remplace"] == "OLD" and v["retrait_a_verifier"] == "OLD" and "supprimee" not in v
    assert json.loads((tmp_path / "v1" / "video.json").read_text())["statut"] == "envoyee"   # original intact


def test_retrait_retente_au_passage_suivant(tmp_path, monkeypatch):
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    _ecrire(tmp_path, "v1", {"id": "v1", "compte": "c", "statut": "envoyee", "youtube_id": "OLD"})
    _ecrire(tmp_path, "v2", {"id": "v2", "compte": "c", "statut": "envoyee", "youtube_id": "NEW", "remplace": "OLD",
                             "retrait_a_verifier": "OLD"})
    retires = []
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: retires.append(y))
    assert publier.retraits_en_attente() == ["v2"]
    v2 = json.loads((tmp_path / "v2" / "video.json").read_text())
    assert retires == ["OLD"] and v2["supprimee"] == "OLD" and "remplace" not in v2 and "retrait_a_verifier" not in v2
    assert json.loads((tmp_path / "v1" / "video.json").read_text())["statut"] == "remplacee"


def test_collision_tierce_bloque_meme_une_remplacante(tmp_path, monkeypatch):
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    _ecrire(tmp_path, "old", {"id": "old", "compte": "c", "statut": "envoyee", "youtube_id": "OLD", "date_prevue": "2026-12-18 11:30"})
    q = datetime.datetime(2026, 12, 18, 11, 30, tzinfo=publier.PARIS)
    v = {"id": "neuve", "compte": "c", "remplace": "OLD"}
    assert not publier.creneau_deja_pris(v, q)                 # l'ancienne désignée ne bloque pas
    _ecrire(tmp_path, "tiers", {"id": "tiers", "compte": "c", "statut": "envoyee", "youtube_id": "TIERS", "date_prevue": "2026-12-18 11:30"})
    assert publier.creneau_deja_pris(v, q)                     # un troisième Short à la même minute bloque
