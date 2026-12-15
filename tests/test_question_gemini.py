from squabot import question_gemini


def test_repond_une_fois_par_question(tmp_path):
    (tmp_path / "q1.md").write_text("Question A")
    (tmp_path / "q2.md").write_text("Question B")
    (tmp_path / "q2-reponse.md").write_text("déjà faite")
    vus = []
    def demander(messages, **k):
        assert k["seulement"] == "gemini/"
        vus.append(messages[0]["content"]); return "réponse", "gemini/x"
    assert question_gemini.traiter(tmp_path, demander) == (1, 0)
    assert vus == ["Question A"]
    assert "réponse" in (tmp_path / "q1-reponse.md").read_text()
    assert question_gemini.traiter(tmp_path, demander) == (0, 0)
