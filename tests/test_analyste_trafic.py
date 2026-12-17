"""17/12 (écart signalé par Dot, PR 2) : dans le diagnostic, une erreur de l'API Analytics et une vidéo sans vues
mesurées donnaient toutes deux « trafic None », et l'en-tête concluait « jamais montrée dans le fil ».
Une panne de mesure ne doit jamais se lire comme une absence de vues."""
import json
import urllib.parse

from squabot import analyste, config, publier


def test_diagnostic_distingue_erreur_api_et_absence_de_vues(tmp_path, monkeypatch):
    for vid in ("AAA", "BBB"):
        d = tmp_path / "data" / "videos" / vid
        d.mkdir(parents=True)
        (d / "video.json").write_text(json.dumps({"compte": "c1", "youtube_id": vid, "titre": vid, "statut": "publiee"}))
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "comptes", lambda: ["c1"])
    monkeypatch.setattr(publier, "_jeton", lambda cid: "jeton")

    def faux_api(url, jeton):
        if "youtube/v3/videos" in url:
            return {"items": [{"id": v, "contentDetails": {}, "status": {}, "statistics": {"viewCount": "0"}}
                              for v in ("AAA", "BBB")]}
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if q.get("filters") == ["video==AAA"]:
            raise RuntimeError("quota dépassé")
        if q.get("filters") == ["video==BBB"]:
            return {"columnHeaders": []}
        return {"rows": [["SHORTS", 10]]}

    monkeypatch.setattr(analyste, "_api", faux_api)
    out = analyste.diagnostic(forcer=True)
    vids = out["chaines"]["c1"]["videos"]
    assert vids["AAA"]["trafic"] is None and "quota" in vids["AAA"]["trafic_erreur"]
    assert vids["BBB"]["trafic"] == {} and "trafic_erreur" not in vids["BBB"]
    md = (tmp_path / "data" / "analyse" / "diagnostic.md").read_text()
    ligne_a = next(x for x in md.splitlines() if "« AAA »" in x)
    ligne_b = next(x for x in md.splitlines() if "« BBB »" in x)
    assert "NON MESURÉ" in ligne_a and "aucune vue mesurée" not in ligne_a
    assert "aucune vue mesurée" in ligne_b and "NON MESURÉ" not in ligne_b
    assert "n'a jamais été montrée" not in md
