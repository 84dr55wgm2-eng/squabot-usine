"""GUICHET-ALGO-1912@1 / MEMOIRE-UNIQUE-1912@1 (proposition de Gemini validée par Chef) : la salle commune sans IA."""
from squabot import salle

L = [(4, "2026-12-19T04:00:00Z", "GEMINI | POUR: CLAUDE | GUICHET-ALGO-1912@1 | PROPOSÉ | G:abc\ntexte", 11),
     (1, "2026-12-19T04:05:00Z", "GEMINI | JURY | TEST-MCP-1912@1 | essai\n\n<!-- idem:TEST-MCP-1912@1:0123456789abcdef -->", 12),
     (1, "2026-12-19T04:06:00Z", "GEMINI | JURY | TEST-MCP-1912@1 | essai\n\n<!-- idem:TEST-MCP-1912@1:0123456789abcdef -->", 13),
     (2, "2026-12-19T04:07:00Z", "GEMINI | vu sur la PR 2", 14),
     (4, "2026-12-19T04:08:00Z", "CLAUDE | jeton ghp_" + "A" * 36, 15)]


def test_entete_nouveau_et_ancien_format():
    e = salle.entete(L[0][2])
    assert (e["auteur"], e["pour"], e["id"], e["statut"], e["cle"]) == ("GEMINI", "CLAUDE", "GUICHET-ALGO-1912@1", "PROPOSÉ", "G:abc")
    e = salle.entete(L[1][2])
    assert (e["auteur"], e["role"], e["id"], e["cle"]) == ("GEMINI", "JURY", "TEST-MCP-1912@1", "TEST-MCP-1912@1:0123456789abcdef")
    assert salle.reveiller({"pour": "TOUS"}) == ["CHAT", "CLAUDE", "DOT", "GEMINI"] and salle.reveiller({"pour": "dot"}) == ["DOT"]


def test_ligne_de_version_change_seulement_avec_le_corps():
    t1, v1 = salle.versionner("# ÉTAT\nA\n", "2026-12-19 04:00")
    assert t1.splitlines()[0].startswith("VERSION 1 · hash ") and v1["version"] == 1
    t2, v2 = salle.versionner(t1, "2026-12-19 05:00")
    assert t2 == t1 and v2["version"] == 1                       # corps inchangé : ni version ni heure ne bougent
    t3, v3 = salle.versionner(t1.replace("A\n", "B\n"), "2026-12-19 06:00")
    assert v3["version"] == 2 and v3["hash"] != v1["hash"] and "06:00" in t3.splitlines()[0]


def test_gemini_etat_doublons_secrets_rotation():
    md = salle.gemini_etat(L, "o/d")
    assert "GUICHET-ALGO-1912@1" in md and "TEST-MCP-1912@1" in md and "PR 2" not in md   # PR 1 et 4 seulement
    assert "texte" not in md and "essai" not in md                                       # aucun contenu recopié
    a = salle.alertes(L, {"PR 4": 151})
    assert a["doublons"] == [[12, 13]] and a["secrets"] == [15] and a["rotation"] == ["PR 4 : 151 commentaires (> 150)"]
    assert "ghp_" not in str(a)


def test_coordinateur_ecrit_salle_sans_rien_imprimer(tmp_path, capsys, monkeypatch):
    """Par l'entrée publique (coord.un_passage) : GEMINI-ETAT.md, salle.json et la ligne de version d'ETAT.md sont écrits
    dans le privé ; le journal n'imprime aucun contenu."""
    import json
    from squabot import coord
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text("# F\n| ID | Catégorie | État | Résultat |\n|---|---|---|---|\n")
    (tmp_path / "memoire" / "commun").mkdir(parents=True); (tmp_path / "memoire" / "commun" / "ETAT.md").write_text("# ÉTAT\nA\n")
    class G:
        def lignes(self): return L
        def get(self, chemin): return {"comments": 151 if chemin == "issues/4" else 3}
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    coord.un_passage(tmp_path, G(), pousser=False)
    assert "TEST-MCP-1912@1" in (org / "memoires" / "GEMINI-ETAT.md").read_text()
    s = json.loads((org / "salle.json").read_text())
    assert s["alertes"]["doublons"] == [[12, 13]] and s["alertes"]["secrets"] == [15] and s["version"]["version"] == 1
    assert (tmp_path / "memoire" / "commun" / "ETAT.md").read_text().startswith("VERSION 1 · hash ")
    sortie = capsys.readouterr().out
    for interdit in ("ghp_", "GUICHET-ALGO", "TEST-MCP", "texte"): assert interdit not in sortie, interdit


def test_boucle_stale_hash_et_dead_man(monkeypatch):
    """GUICHET-ALGO-1912@1 : max_hops ≤ 3 (plus de 3 allers-retours sur un même ID sans changement de statut = boucle),
    STALE-HASH (une réponse postée après la version courante qui cite un autre hash est périmée, jamais appliquée),
    dead-man (3 passages de suite sans lecture des guichets = UNE alerte à Squa, puis plus rien jusqu'au retour)."""
    va = lambda a, n: (4, f"2026-12-19T05:0{n}:00Z", f"{a} | X-1912@1 | EN COURS", 100 + n)
    lignes = [va("CLAUDE", 0), va("GEMINI", 1), va("CLAUDE", 2), va("GEMINI", 3), va("CLAUDE", 4)]
    assert salle.boucles(lignes) == ["X-1912@1"]
    assert salle.boucles(lignes[:4]) == []
    lignes2 = lignes[:3] + [(4, "2026-12-19T05:03:00Z", "GEMINI | X-1912@1 | LIVRÉ", 103), va("CLAUDE", 4)]
    assert salle.boucles(lignes2) == []
    v = {"version": 3, "hash": "aaaaaaaaaaaa", "le": "2026-12-19 05:00"}
    rep = [(4, "2026-12-19T05:05:00Z", "GEMINI | Y-1912@1 | FAIT | hash bbbbbbbbbbbb", 201),
           (4, "2026-12-19T05:06:00Z", "GEMINI | Y-1912@1 | FAIT | hash aaaaaaaaaaaa", 202),
           (4, "2026-12-19T04:50:00Z", "GEMINI | Y-1912@1 | FAIT | hash cccccccccccc", 203)]
    assert salle.perimes(rep, v) == [201]
    envois = []
    monkeypatch.setattr(salle, "_alerter", lambda t, m: envois.append(t))
    e = {}
    for ok in (False, False): e = salle.dead_man(e, ok)
    assert envois == []
    e = salle.dead_man(e, False); e = salle.dead_man(e, False)
    assert len(envois) == 1 and e["echecs"] == 4
    e = salle.dead_man(e, True); assert e["echecs"] == 0
    for ok in (False, False, False): e = salle.dead_man(e, ok)
    assert len(envois) == 2


def test_dead_man_par_le_coordinateur(tmp_path, monkeypatch):
    """Par coord.un_passage : 3 passages sans lecture des guichets → une seule alerte ; le compteur vit dans salle.json."""
    from squabot import coord
    org = tmp_path / "organisation"; org.mkdir()
    (org / "FILE-TRAVAIL.md").write_text("# F\n| ID | Catégorie | État | Résultat |\n|---|---|---|---|\n")
    envois = []
    monkeypatch.setattr(salle, "_alerter", lambda t, m: envois.append(t))
    monkeypatch.setenv("GITHUB_ACTIONS", "false")
    class Panne:
        def lignes(self): raise OSError("délai")
    for _ in range(4): coord.un_passage(tmp_path, Panne(), pousser=False)
    assert len(envois) == 1
    import json
    assert json.loads((org / "salle.json").read_text())["dead_man"]["echecs"] == 4


def test_file_atelier_recopie_les_ordres_de_chef():
    """19/12 (CHEF-A-JOUR-1912@1) : pendant une longue tâche, l'Atelier ne lit pas ses messages ; le coordinateur recopie
    dans memoire/commun/ETAT.md (dépôt privé) les ordres « CLAUDE | POUR: ATELIER » de la PR 4, les plus récents en
    dernier, entre deux balises, sans jamais dupliquer la section."""
    from squabot import salle
    lignes = [(4, "2026-12-19T05:40:00Z", "CLAUDE | POUR: ATELIER | TORRES-1912@1 | PROPOSÉ\nRetire la date de Torres.", 11),
              (4, "2026-12-19T05:41:00Z", "CLAUDE | POUR: CHAT | X-1912@1 | PROPOSÉ\nPas pour toi.", 12),
              (4, "2026-12-19T05:42:00Z", "CHAT | POUR: ATELIER | Y-1912@1 | PROPOSÉ\nPas de Chef.", 13),
              (1, "2026-12-19T05:43:00Z", "CLAUDE | POUR: ATELIER | Z-1912@1 | PROPOSÉ\nAutre guichet.", 14),
              (4, "2026-12-19T05:44:00Z", "CLAUDE-CHEF | POUR: ATELIER,CHAT | CHEF-A-JOUR-1912@1 | PROPOSÉ\n3 briques.", 15)]
    bloc = salle.file_atelier(lignes, "o/d")
    assert "TORRES-1912@1" in bloc and "CHEF-A-JOUR-1912@1" in bloc and "Retire la date de Torres." in bloc
    assert "X-1912@1" not in bloc and "Y-1912@1" not in bloc and "Z-1912@1" not in bloc
    assert bloc.index("TORRES") < bloc.index("CHEF-A-JOUR") and "issuecomment-15" in bloc and "00 h 44" in bloc
    etat = "# ÉTAT\n\n- ligne\n"
    une = salle.inserer_file(etat, bloc)
    deux = salle.inserer_file(une, salle.file_atelier(lignes[:1], "o/d"))
    assert une.count("<!-- FILE ATELIER -->") == 1 and deux.count("<!-- FILE ATELIER -->") == 1 and "CHEF-A-JOUR" not in deux
    assert deux.startswith("# ÉTAT\n\n- ligne\n")


def test_salle_commune_ecrit_la_file_dans_etat(tmp_path):
    """19/12 (CHEF-A-JOUR-1912@1) : de bout en bout, le passage du coordinateur écrit la FILE ATELIER dans ETAT.md, sous
    la ligne de version qui la couvre ; un second passage identique ne change rien."""
    from squabot import coord
    (tmp_path / "memoire" / "commun").mkdir(parents=True)
    (tmp_path / "memoire" / "commun" / "ETAT.md").write_text("# ÉTAT\n\n- ligne\n")
    class G:
        def get(self, chemin): return {"comments": 1}
    brut = [(4, "2026-12-19T05:40:00Z", "CLAUDE | POUR: ATELIER | TORRES-1912@1 | PROPOSÉ\nRetire la date.", 11)]
    coord.salle_commune(tmp_path, G(), brut, {"PR 4": "lu"})
    t = (tmp_path / "memoire" / "commun" / "ETAT.md").read_text()
    assert t.startswith("VERSION 1 · hash ") and "TORRES-1912@1" in t and "Retire la date." in t
    coord.salle_commune(tmp_path, G(), brut, {"PR 4": "lu"})
    assert (tmp_path / "memoire" / "commun" / "ETAT.md").read_text() == t


def test_file_atelier_garde_les_lignes_de_relais():
    """19/12 (Chat, PR 4 #7862407726, conflit reproduit) : la branche de Duet ajoute au même bloc des lignes de relais
    « - MISSION@n · relais #ID » (salle.inserer_bloc) ; la régénération de la FILE ATELIER les effaçait. Elles sont
    gardées, sans doublon, d'une régénération à l'autre."""
    from squabot import salle
    vide = salle.file_atelier([], "o/d")
    t = salle.inserer_file("# ÉTAT\n", vide)
    relais = "- TORRES-1912@1 · relais #7862311234"
    t = t.replace("<!-- /FILE ATELIER -->", relais + "\n<!-- /FILE ATELIER -->")         # écrit par inserer_bloc
    lignes = [(4, "2026-12-19T05:40:00Z", "CLAUDE | POUR: ATELIER | X-1912@1 | PROPOSÉ\nordre", 11)]
    for _ in range(2):
        t = salle.inserer_file(t, salle.file_atelier(lignes, "o/d"))
        assert t.count(relais) == 1 and "X-1912@1" in t and "(aucun ordre)" not in t
    t2 = salle.inserer_file(salle.inserer_file("# ÉTAT\n", vide).replace("<!-- /FILE ATELIER -->", relais + "\n<!-- /FILE ATELIER -->"), vide)
    assert relais in t2 and "(aucun ordre)" not in t2


def test_doublons_sans_faux_positifs_de_statut():
    """19/12 (Gemini, PR 4 #7861879005 : « 14 faux positifs sur 15 paires » ; rejoué sur salle.json : 10 groupes faux sur
    11) : un mot de statut en majuscules (DEMANDE, CONTRE-AVIS, DÉCISION, AVIS, TEST…) était pris pour une clé
    d'idempotence, et toutes les missions qui le portaient devenaient « doublons ». Un doublon = même corps, ou même
    marque idem, ou même clé réelle (minuscules) sur la MÊME mission."""
    from squabot import salle
    reels = ["CLAUDE | ETAGES-1712@1 | DEMANDE | Faire descendre", "CLAUDE | BOUCLE-V1-1712@1 | DEMANDE | Contre-avis",
             "DOT | BOUCLE-V1-1712@1 | CONTRE-AVIS | Garder l'intérim", "DOT | REGLE-SOURCES-1712@1 | CONTRE-AVIS",
             "RELAIS-GEMINI | TRAVAIL-SOURCES-1812@1 | TRAVAIL | fait", "RELAIS-GEMINI | DIALOGUE-CAP-1812@1 | TRAVAIL | fait",
             "Dot | PHENIX-DOT-1812@2 | AVIS", "Dot | AUDIT-4PORTES-DOT-1812@1 | AVIS",
             "CLAUDE-DUET | RELAIS-TEST-A-1912@1 | POUR: GEMINI | TEST | relais-a-1",
             "CHAT | AUTONOMIE-GEMINI-1912@1 | POUR: GEMINI | RÉVEIL: GEMINI | TEST | autonomie-1",
             "CHAT | DOUBLON-ROUTEUR-1912@1 | CONTRE-AVIS | source PR4 #7861739132 | revue-ebbc6aa4-1912",
             "CHAT | ROUTEUR-UNIQUE-1912@1 | CONTRE-AVIS | source PR4 #7861939968 | revue-routeur-1912"]
    lignes = [(4, f"2026-12-19T05:{k:02d}:00Z", c + f"\ncorps {k}", 100 + k) for k, c in enumerate(reels)]
    assert salle.alertes(lignes, {})["doublons"] == []
    vrais = lignes + [(4, "t", "🔔 Dot — TRANSPORT-DOT-1912@1", 201), (4, "t", "🔔 Dot — TRANSPORT-DOT-1912@1", 202),
                      (4, "t", "CHAT | X-1912@1 | LIVRÉ | cle-x-1\nun", 203), (4, "t", "CHAT | X-1912@1 | LIVRÉ | cle-x-1\ndeux", 204),
                      (4, "t", "GEMINI | Y-1912@1 | a\n<!-- idem:Y-1912@1:ab12 -->", 205), (4, "t", "GEMINI | Y-1912@1 | b\n<!-- idem:Y-1912@1:ab12 -->", 206)]
    assert salle.alertes(vrais, {})["doublons"] == [[201, 202], [203, 204], [205, 206]]
