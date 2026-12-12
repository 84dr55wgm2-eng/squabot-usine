"""12/12 (créateur : « On peut analyser les commentaires pour aider la narration ? Et donner des ressources au bot pour
mieux répondre aux commentaires ? ») : les commentaires sous le clip d'origine et sous nos vidéos nourrissent l'écriture,
et le bot qui répond connaît la vidéo, sa vérification et ce que le public du clip en pense."""
import inspect, json


def _faux_monid(appels, sortie):
    def faux(action, corps):
        appels.append((action, corps))
        if action == "inspect":
            return 200, {"input": {"body": {"properties": {"video": {"type": "string"}, "limit": {"type": "integer"}}}},
                         "price": {"type": "PER_CALL", "amount": {"value": 0}}}
        return 200, {"output": sortie}
    return faux


def test_commentaires_du_clip_d_origine(tmp_path, monkeypatch):
    from squabot import config, monid, reseaux
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(monid, "CHAMP", {})
    appels = []
    sortie = {"comments": [{"text": "lol", "likes": 900},                                   # trop court : écarté
                           {"text": "Le gardien a rien vu venir 😭", "likes": 40},
                           {"text": "regarde https://spam.example @toto ce lien", "likes": 300},
                           {"text": "Le gardien a rien vu venir 😭", "likes": 2},              # doublon : écarté
                           {"text": "C'est qui le numéro 10 ??", "likes": 120}]}
    faux = _faux_monid(appels, sortie)
    url = "https://www.tiktok.com/@psg/video/7712345678?lang=fr"
    cs = reseaux.commentaires(url, envoyer=faux)
    assert [c["likes"] for c in cs] == [300, 120, 40]                                          # les plus aimés d'abord
    assert all("http" not in c["texte"] and "@" not in c["texte"] for c in cs)                  # ni lien ni @
    run = [c for a, c in appels if a == "run"]
    assert len(run) == 1 and run[0]["endpoint"] == "/free/tiktok/comments" and run[0]["provider"] == "sft"
    assert run[0]["input"]["body"] == {"video": "https://www.tiktok.com/@psg/video/7712345678", "limit": 20}   # sans « ?… »
    assert reseaux.commentaires(url, envoyer=faux) == cs and len([a for a, _ in appels if a == "run"]) == 1   # cache : 0 appel
    assert reseaux.commentaires("https://www.instagram.com/reel/abc/", envoyer=faux) == []   # pas d'accès Instagram
    assert reseaux._sorte("https://youtube.com/shorts/abcdef12") == "youtube"
    # le rédacteur les reçoit pour le TON et l'ANGLE, jamais comme des faits ; seulement sans réponses 𝕏 et pour le clip 1
    src = inspect.getsource(__import__("squabot.redacteur", fromlist=["x"]).resume_clip)
    assert "reseaux.commentaires(o[\"url\"])" in src and "jamais des faits" in src and "n == 1 and not rep" in src


def test_notre_public_et_matiere_des_reponses(tmp_path, monkeypatch):
    import datetime
    from squabot import config, reactions, repondre, reseaux
    monkeypatch.setattr(config, "RACINE", tmp_path)
    jour = datetime.date.today().isoformat()
    d = tmp_path / "data" / "analyse"; d.mkdir(parents=True)
    (d / "commentaires.json").write_text(json.dumps({
        "a": {"compte": "story2fou", "titre": "But à la 97e", "texte": "Super vidéo franchement bravo", "likes": 3, "date": jour},
        "b": {"compte": "story2fou", "titre": "But à la 97e", "texte": "Tu peux faire une vidéo sur Doué ?", "likes": 0, "date": jour},
        "c": {"compte": "frigodrama", "titre": "Pizza", "texte": "C'est quoi cette sauce ?", "likes": 9, "date": jour},
        "d": {"compte": "story2fou", "titre": "Vieux", "texte": "Commentaire beaucoup trop vieux ?", "likes": 50, "date": "2020-01-01"}}))
    dit = reactions.notre_public("story2fou")
    assert [c["texte"] for c in dit] == ["Tu peux faire une vidéo sur Doué ?", "Super vidéo franchement bravo"]   # demandes d'abord
    assert dit[0]["demande"] and "auteur" not in dit[0]                                         # jamais un nom
    assert "notre_public(cid)" in inspect.getsource(__import__("squabot.redacteur", fromlist=["x"]).ecrire)
    # le bot qui répond connaît la vidéo, si elle est vérifiée, et ce que le public du clip d'origine en dit
    v = tmp_path / "data" / "videos" / "v1"; v.mkdir(parents=True)
    (v / "video.json").write_text(json.dumps({"youtube_id": "YT1", "titre": "Le chat", "script": "Un chat…", "verite": "virale-non-verifiee",
                                              "description": "Un chat ouvre le frigo.", "sources": ["https://www.tiktok.com/@a/video/99"]}))
    monkeypatch.setattr(reseaux, "commentaires", lambda u, n=12, envoyer=None: [{"texte": "Mon chat fait pareil 😂", "likes": 5}])
    ctx = repondre._contexte({"video": "YT1"})
    assert ctx["description"] == "Un chat ouvre le frigo." and "non vérifiée" in ctx["verification"]
    assert ctx["public_du_clip_d_origine"] == ["Mon chat fait pareil 😂"]


def test_droits_reclames_et_sources_a_eviter(tmp_path, monkeypatch):
    """12/12 (monétisation, P0) : une vidéo bloquée ou refusée pour droits est relevée, remontée à son compte source, et un
    compte qui fait réclamer deux vidéos n'est plus proposé au rédacteur."""
    from squabot import config, droits, etat, x
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "stats").mkdir(parents=True); (tmp_path / "data" / "x").mkdir(parents=True)
    (tmp_path / "data" / "stats" / "story2fou.json").write_text(json.dumps({"reseaux": {"youtube": {"videos": {
        "A": {"vues": 10, "bloque": ["US", "GB"]}, "B": {"vues": 5, "rejet": "claim"}, "C": {"vues": 9, "bloque": []},
        "D": {"vues": 1, "autorise": ["FR"]}}}}}))
    for i, (yid, src) in enumerate([("A", "https://www.tiktok.com/@NBA/video/1"), ("B", "https://www.tiktok.com/@nba/video/2"),
                                    ("C", "https://x.com/abc/status/3"), ("D", "https://www.instagram.com/reel/XYZ/")]):
        d = tmp_path / "data" / "videos" / f"v{i}"; d.mkdir(parents=True)
        (d / "video.json").write_text(json.dumps({"id": f"v{i}", "youtube_id": yid, "compte": "story2fou", "sources": [src]}))
    (tmp_path / "data" / "x" / "2026-12-12.json").write_text(json.dumps([{"id": "XYZ", "reseau": "instagram", "compte": "ufc"}]))
    d = droits.relever()
    assert {v["youtube_id"] for v in d["videos"]} == {"A", "B", "D"}                       # C n'est pas touchée
    assert d["comptes"] == {"tiktok:nba": 2, "instagram:ufc": 1} and d["a_eviter"] == ["tiktok:nba"]
    assert droits.a_eviter() == {"tiktok:nba"}
    assert droits.compte_source("https://twitter.com/Foo/status/9") == "x:foo"
    src = inspect.getsource(x.candidats)
    assert "droits.a_eviter()" in src and "in eviter" in src
    assert "contentDetails" in inspect.getsource(etat.stats_youtube) and "droits.relever()" in inspect.getsource(etat.main)


def test_commentaires_400_redemande_et_maximum(tmp_path, monkeypatch):
    """12/12 (essai réel : code 400 avec un nombre demandé trop grand) : le nombre reste sous le maximum de la notice, et
    un refus 400 est redemandé une fois avec l'adresse seule."""
    from squabot import config, monid, reseaux
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(monid, "CHAMP", {})
    envois = []
    def faux(action, corps):
        if action == "inspect":
            return 200, {"input": {"body": {"properties": {"video": {"type": "string"}, "limit": {"type": "integer", "maximum": 25}}}},
                         "price": {"type": "PER_CALL", "amount": {"value": 0}}}
        envois.append(corps["input"]["body"])
        if "limit" in corps["input"]["body"]: return 400, {"code": 400, "message": "bad"}
        return 200, {"output": {"comments": [{"text": "Incroyable ce geste du gardien", "likes": 3}]}}
    cs = reseaux.commentaires("https://www.tiktok.com/@a/video/123", envoyer=faux)
    assert envois[0]["limit"] == 25 and envois[1] == {"video": "https://www.tiktok.com/@a/video/123"}
    assert cs == [{"texte": "Incroyable ce geste du gardien", "likes": 3}]
