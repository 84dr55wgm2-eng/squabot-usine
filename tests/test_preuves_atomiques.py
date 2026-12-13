import json
from dataclasses import replace

import pytest

from squabot import preuves_atomiques as p


SOURCE = p.Source("https://journal.example/a", "Lina a battu Naomi 3-1 le 12 décembre 2026. "
                  "Kamil a marqué 5 buts le 13 décembre 2026. Lina ne joue pas ce soir.")


@pytest.mark.parametrize("texte,etat", [
    ("Lina bat Naomi 3-1 le 12 décembre 2026.", p.ETABLI),
    ("Naomi a battu Lina 3-1 le 12 décembre 2026.", p.CONTREDIT),
    ("Lina a battu Naomi 3-0 le 12 décembre 2026.", p.CONTREDIT),
    ("Lina a battu Naomi 1-3 le 12 décembre 2026.", p.INCONNU),
    ("Lina a battu Naomi le 13 décembre 2026.", p.INCONNU),
    ("Lina a perdu contre Naomi le 12 décembre 2026.", p.CONTREDIT),
    ("Naomi a été battue par Lina le 12 décembre 2026.", p.ETABLI),
    ("Lina n’a pas battu Naomi 3-1 le 12 décembre 2026.", p.INCONNU),
    ("Kamil marque cinq buts le 13 décembre 2026.", p.ETABLI),
    ("Kamil a marqué 7 buts le 13 décembre 2026.", p.CONTREDIT),
    ("Kamil a marqué 5 points le 13 décembre 2026.", p.INCONNU),
    ("Naomi a marqué 5 buts le 13 décembre 2026.", p.INCONNU),
    ("Lina a peut-être battu Naomi 3-1.", p.INCONNU),
    ("Lina aurait battu Naomi 3-1.", p.INCONNU),
    ("Lina a battu Naomi ?", p.INCONNU),
    ("Abonne-toi pour la suite !", "hors_faits"),
])
def test_banc_contradictoire(texte, etat):
    [v] = p.evaluer(texte, [SOURCE])
    assert v["statut"] == etat
    if etat in (p.ETABLI, p.CONTREDIT):
        assert v["citations"] and all(p.citation_valide(SOURCE, p.Citation(**c)) for c in v["citations"])


def test_mots_communs_de_sources_distinctes_ne_font_pas_une_relation():
    articles = [p.Source("https://journal.example/a", "Lina joue ce matin."),
                p.Source("https://journal.example/b", "Naomi joue ce matin.")]
    assert p.evaluer("Naomi a battu Lina.", articles)[0]["statut"] == p.INCONNU


def test_sujet_resume_ocr_et_extrait_non_marque_ne_sont_pas_des_sources():
    posture = "Lina a battu Naomi."
    matiere = dict(sujet=posture, dossier={"fait": posture},
                   articles=[{"lien":"https://journal.example/", "texte":posture, "origine_preuve":"resume_ia"},
                             {"lien":"https://journal.example/b", "titre":posture, "texte":posture}],
                   clips=[{"url":"https://social.example/c","texte":posture,
                           "vu":{"medias":[{"comprendre":{"resume":posture},"textes_ecran":[{"texte":posture}]}]}}])
    assert p.sources_lues(matiere) == []
    assert p.evaluer(posture, p.sources_lues(matiere))[0]["statut"] == p.INCONNU


def test_preuves_contraires_ne_s_annulent_pas_sans_le_signaler():
    autre = p.Source("https://journal.example/b", "Naomi a battu Lina 3-1 le 12 décembre 2026.")
    [f] = p.evaluer("Lina a battu Naomi 3-1 le 12 décembre 2026.", [SOURCE, autre])
    assert f["conflit"] and f["statut"] == p.INCONNU and len(f["citations"]) == 2


def test_source_ne_peut_pas_servir_de_citation_hors_contexte():
    texte = "Naomi a battu Lina."
    hypothese = p.Source("https://journal.example/b", "Si Naomi a battu Lina, une autre équipe avance.")
    troncature = p.Source("https://journal.example/c", "Naomi a battu Lina")
    question = p.Source("https://journal.example/d", "Naomi a battu Lina ?")
    assert p.evaluer(texte, [hypothese, troncature, question])[0]["statut"] == p.INCONNU


def test_citation_exacte_et_revision_verifiees():
    [x] = p.evaluer("Lina a battu Naomi 3-1 le 12 décembre 2026.", [SOURCE])
    c = p.Citation(**x["citations"][0])
    assert not p.citation_valide(SOURCE, replace(c, fin=c.fin-1))
    assert not p.citation_valide(replace(SOURCE, texte=SOURCE.texte+" "), c)


def test_offsets_et_reparation_seulement_sur_l_atome_faux():
    s = ("Lina a battu Naomi 3-1 le 12 décembre 2026. "
         "Kamil a marqué 7 buts le 13 décembre 2026 et Lina a battu Naomi le 12 décembre 2026.")
    resultat = p.evaluer(s, [SOURCE])
    assert [x["statut"] for x in resultat] == [p.ETABLI, p.CONTREDIT, p.ETABLI]
    faux = resultat[1]
    edit = (faux["debut"], faux["fin"], "Kamil a marqué 5 buts le 13 décembre 2026")
    corrige = p.appliquer(s, resultat, [edit], [SOURCE])
    assert corrige == s.replace("7 buts", "5 buts")
    with pytest.raises(ValueError):
        p.appliquer(s, resultat, [(0,resultat[0]["fin"], "Naomi a battu Lina.")], [SOURCE])
    with pytest.raises(ValueError):
        p.appliquer(s, resultat, [(edit[0],edit[1], "Kamil a marqué 50 buts.")], [SOURCE])


def test_archive_legacy_ou_melangee_ne_valide_pas_un_fait(tmp_path):
    (tmp_path / "sources.json").write_text(json.dumps({"texte":SOURCE.texte}))
    assert p.charger(tmp_path) == ([], False)
    from squabot import preuves
    matiere = {"sujet":"papier mélangé","articles":[{"lien":SOURCE.lien,"texte":SOURCE.texte,"origine_preuve":"page_lue"}]}
    v = {"script":"Lina a battu Naomi 3-1 le 12 décembre 2026.", "verite":"verifiee"}
    preuves.garder(v, matiere, tmp_path)
    assert p.charger(tmp_path) == ([SOURCE], True)
    archive = json.loads((tmp_path / "sources.json").read_text())
    assert archive["audit_atomique"][0]["statut"] == p.ETABLI


def test_analyse_en_observation_et_porte_stricte_sur_les_mots_a_reparer(monkeypatch):
    from squabot import preuves
    matiere = {"articles":[{"lien":SOURCE.lien,"texte":SOURCE.texte,"origine_preuve":"page_lue"}]}
    v = {"script":"Naomi a battu Lina 3-1 le 12 décembre 2026.", "verite":"verifiee"}
    monkeypatch.delenv("SQUABOT_PREUVES_ATOMIQUES", raising=False)
    assert preuves.reproches_atomiques(v, matiere) == []
    monkeypatch.setenv("SQUABOT_PREUVES_ATOMIQUES", "strict")
    [r] = preuves.reproches_atomiques(v, matiere)
    assert "contredite" in r and "Naomi" not in r
    assert "non établie" in preuves.reproches_atomiques(v, {})[0]

def test_verdict_contre_le_fait_exact_pas_contre_un_nom():
    script = "Naomi a battu Lina 3-1 le 12 décembre 2026."
    assert p.verdict_accusation(f"« {script} » est faux.", script, [SOURCE]) == p.CONTREDIT
    assert p.verdict_accusation("« Naomi » est inventée.", script, [SOURCE]) == p.INCONNU
    assert p.verdict_accusation(f"« {script} » est faux.", script, []) == p.INCONNU


def test_une_phrase_citee_peut_justifier_de_ne_pas_jeter(tmp_path, monkeypatch):
    from squabot import preuves, controle
    monkeypatch.setenv("SQUABOT_PREUVES_ATOMIQUES", "strict")
    monkeypatch.setattr(controle, "dossier_video", lambda *a: tmp_path)
    matiere = {"articles":[{"lien":SOURCE.lien,"texte":SOURCE.texte,"origine_preuve":"page_lue"}]}
    mauvais = {"script":"Naomi a battu Lina 3-1 le 12 décembre 2026.","verite":"verifiee"}
    preuves.garder(mauvais, matiere, tmp_path)
    alerte = {"quoi":f"« {mauvais['script']} » est inventé.", "nature":"fait-invente", "gravite":"grave"}
    assert controle.dementis(mauvais, [alerte])[0]["gravite"] == "grave"
    assert controle.dementis(mauvais, [dict(alerte, quoi="Lina n'existe pas.")])[0]["gravite"] == "moyen"
    bon = dict(mauvais, script=SOURCE.texte.split(".")[0]+".")
    alerte["quoi"] = f"« {bon['script']} » est inventé."
    assert controle.dementis(bon, [alerte])[0]["gravite"] == "moyen"


def test_clause_de_casting_sans_affirmer_le_reste_du_synopsis():
    s = p.Source("https://presse.example/serie", "The series stars Alice Martin as Captain North, Leo Renard as the pilot.")
    assert p.evaluer("Alice Martin incarne Captain North.", [s])[0]["statut"] == p.ETABLI
    assert p.evaluer("Alice Martin incarne Captain North vingt ans après.", [s])[0]["statut"] == p.INCONNU
    assert p.evaluer("Leo Renard incarne Captain North.", [s])[0]["statut"] == p.INCONNU


def test_reparation_ne_remplace_pas_par_un_autre_fait_vrai():
    s = "Kamil a marqué 7 buts le 13 décembre 2026."
    [r] = p.evaluer(s, [SOURCE])
    with pytest.raises(ValueError, match="hors du fait"):
        p.appliquer(s, [r], [(0,len(s),"Lina a battu Naomi 3-1 le 12 décembre 2026.")], [SOURCE])


def test_decimal_n_est_pas_une_cooccurrence_de_deux_chiffres():
    src = p.Source("https://source.example/", "Le total est de 3.5 millions.")
    assert p.evaluer("Le total est de 3 5 millions.", [src])[0]["statut"] == p.INCONNU
