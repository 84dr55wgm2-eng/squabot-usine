"""ROUTEUR-UNIQUE-1912@1 : contrat de routage unique de la salle commune (salle.decider), données FICTIVES seulement
(dépôt public : le registre réel vit dans le dépôt privé). Chaque test porte un défaut ou un contre-exemple."""
import copy
from squabot import salle

REG = {
    "identites": {
        "ROUGE-UN": {"famille": "ROUGE", "alias": ["R1"], "transports": [{"type": "ligne", "gabarit": "🔔 Rouge-un — ", "etat": "reel", "adaptateur": "fictif-a"}]},
        "ROUGE-DEUX": {"famille": "ROUGE", "alias": ["R2"], "transports": [{"type": "ligne", "gabarit": "🔔 Rouge-deux — ", "etat": "reel", "adaptateur": "fictif-b"}]},
        "VERT": {"famille": "VERT", "alias": ["VERT-BOUCLE"], "transports": [{"type": "ligne", "gabarit": "🔔 Vert — ", "etat": "reel", "adaptateur": "fictif-c"}]},
        "BLEU": {"famille": "BLEU", "alias": [], "transports": [{"type": "natif", "etat": "reel", "adaptateur": "lecture-native"}]},
        "GRIS": {"famille": "GRIS", "alias": [], "transports": [{"type": "ligne", "gabarit": "🔔 Gris — ", "etat": "ecrit", "adaptateur": None}]},
    },
    "familles": {"ROUGE": ["ROUGE-UN", "ROUGE-DEUX"], "VERT": ["VERT"], "BLEU": ["BLEU"], "GRIS": ["GRIS"]},
    "regles": {"max_profondeur": 3, "lignes_signal": 3},
}
V = {"version": 2, "hash": "0123456789abcdef", "le": "2026-12-19 05:00", "connues": ["fedcba9876543210", "0123456789abcdef"]}


def d(corps, etat=None, version=V, i=1):
    return salle.decider({"id": i, "body": corps}, etat or salle.etat_initial(), REG, version)


def test_pour_tous_est_information_seulement():
    r = d("R1 | M-1912@1 | POUR: TOUS | INFO | k1")
    assert r["reveils"] == [] and sorted(r["lecture"]) == sorted(REG["identites"])


def test_reveil_nomme_en_parallele_alias_dedoublonnes():
    r = d("BLEU | M-1912@1 | POUR: TOUS | RÉVEIL: r1, Rouge-un / vert-boucle; VERT | GO | k1\n🔔 Rouge-un — M-1912@1\n🔔 Vert — M-1912@1")
    assert r["reveils"] == ["ROUGE-UN", "VERT"] and r["erreurs"] == [] and r["profondeur"] == 1


def test_urgence_tous_et_reveil_tous_interdit():
    r = d("BLEU | M-1912@1 | URGENCE: TOUS | GO | k1\n🔔 Rouge-un — M-1912@1\n🔔 Vert — M-1912@1")
    assert r["reveils"] == ["ROUGE-UN", "VERT"]                         # BLEU auteur ; GRIS non prouvé ; ROUGE-DEUX sans signal
    assert "SANS-TRANSPORT-ACTIF:GRIS" in r["refus"] and "REVEIL-MANQUANT:ROUGE-DEUX" in r["refus"]
    assert "REVEIL-TOUS-INTERDIT" in d("BLEU | M-1912@1 | RÉVEIL: TOUS | GO | k1")["erreurs"]


def test_identite_famille_et_inconnu():
    r = d("BLEU | M-1912@1 | RÉVEIL: ROUGE, ZORGLUB | GO | k1\n🔔 Rouge-un — M-1912@1")
    assert r["reveils"] == [] and "DESTINATAIRE-AMBIGU:ROUGE" in r["erreurs"] and "DESTINATAIRE-INCONNU:ZORGLUB" in r["erreurs"]
    assert sorted(d("BLEU | M-1912@1 | POUR: ROUGE | INFO | k1")["lecture"]) == ["ROUGE-DEUX", "ROUGE-UN"]   # en lecture, la famille s'étend


def test_auteur_jamais_reveille_meme_par_sa_famille():
    r = d("ROUGE | M-1912@1 | RÉVEIL: R1, VERT | GO | k1\n🔔 Rouge-un — M-1912@1\n🔔 Vert — M-1912@1")
    assert r["reveils"] == ["VERT"] and "REVEIL-AUTEUR:ROUGE-UN" in r["erreurs"]


def test_signal_exact_obligatoire():
    assert d("BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1")["refus"] == ["REVEIL-MANQUANT:VERT"]
    assert d("BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1\n🔔 Vert — M-1912@2")["refus"] == ["SIGNAL-ID-DIFFERENT:VERT"]
    r = d("BLEU | M-1912@1 | POUR: TOUS | INFO | k1\n🔔 Vert — M-1912@1")
    assert r["reveils"] == [] and "REVEIL-NON-DEMANDE:VERT" in r["erreurs"]


def test_cle_non_consommee_par_un_refus_corrigible_puis_message_corrige():
    etat = salle.etat_initial()
    r1 = d("BLEU | M-1912@1 | RÉVEIL: VERT, R1 | GO | k1\n🔔 Vert — M-1912@1", etat)        # R1 sans signal
    salle.appliquer(etat, r1)
    assert r1["reveils"] == ["VERT"] and not r1["consomme_cle"] and "k1" not in etat["cles"]
    r2 = d("BLEU | M-1912@1 | RÉVEIL: VERT, R1 | GO | k1\n🔔 Vert — M-1912@1\n🔔 Rouge-un — M-1912@1", etat, i=2)
    assert r2["reveils"] == ["ROUGE-UN"] and "DEJA-REVEILLE:VERT" in r2["refus"] and r2["consomme_cle"]   # pas de double
    salle.appliquer(etat, r2)
    assert "DOUBLON-CLE" in d("BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1\n🔔 Vert — M-1912@1", etat, i=3)["erreurs"]


def test_reveil_echoue_au_transport_ne_compte_pas():
    etat = salle.etat_initial()
    r = d("BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1\n🔔 Vert — M-1912@1", etat)
    salle.appliquer(etat, r, reussis=[])                                   # l'envoi a échoué
    assert ("VERT", "M-1912@1") not in etat["reussis"] and etat["profondeur"]["M-1912@1"] == 0 and "k1" not in etat["cles"]
    r2 = d("BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1\n🔔 Vert — M-1912@1", etat, i=2)          # même clé k1 (Chat)
    assert r2["reveils"] == ["VERT"] and "DOUBLON-CLE" not in r2["erreurs"]


def test_echec_partiel_reprend_seulement_les_cibles_en_echec():
    etat = salle.etat_initial()
    s = "BLEU | M-1912@1 | RÉVEIL: VERT, R1 | GO | k1\n🔔 Vert — M-1912@1\n🔔 Rouge-un — M-1912@1"
    r = d(s, etat); salle.appliquer(etat, r, reussis=["VERT"])           # R1 a échoué au transport
    assert "k1" not in etat["cles"]
    r2 = d(s, etat, i=2); salle.appliquer(etat, r2)
    assert r2["reveils"] == ["ROUGE-UN"] and "DEJA-REVEILLE:VERT" in r2["refus"] and "k1" in etat["cles"]
    assert "DOUBLON-CLE" in d(s, etat, i=3)["erreurs"]                    # après réussite complète : plus rien


def test_reveil_sur_la_ligne_2_usage_reel():
    r = d("ROUGE-UN | A-1912@1 | POUR: TOUS | PROPOSITION | a\nRÉVEIL: BLEU,VERT\n🔔 Vert — A-1912@1\nTexte.")
    assert r["reveils"] == ["BLEU", "VERT"] and r["erreurs"] == []
    r = d("ROUGE-UN | A-1912@1 | POUR: TOUS | PROPOSITION | a\nRÉVEIL: BLEU,VERT\n\nTexte.")
    assert r["reveils"] == ["BLEU"] and r["refus"] == ["REVEIL-MANQUANT:VERT"] and not r["consomme_cle"]   # #7861812858
    r = d("ROUGE-UN | A-1912@1 | POUR: TOUS | INFO | a\nTexte libre\nRÉVEIL: VERT\n🔔 Vert — A-1912@1")
    assert r["reveils"] == []                                             # une clé perdue dans le texte n'est pas un en-tête


def test_empreintes_bloquent_toute_action_dependante():
    s = "BLEU | M-1912@1 | RÉVEIL: VERT | GO | k1\n🔔 Vert — M-1912@1\n"
    assert d(s + "etat:0123456789abcdef")["reveils"] == ["VERT"]
    assert d(s + "etat:0123456789ab")["reveils"] == ["VERT"]               # ancien format 12 = préfixe de la courante
    for cite, err in (("etat:fedcba9876543210", "STALE-HASH"), ("etat:fedcba987654", "STALE-HASH"),
                      ("etat:1111111111111111", "EMPREINTE-INCONNUE"), ("etat:0123456789abc", "EMPREINTE-INVALIDE"),
                      ("etat:zz23456789abcdef", "EMPREINTE-INVALIDE")):
        etat = salle.etat_initial(); r = d(s + cite, etat); salle.appliquer(etat, r)
        assert r["reveils"] == [] and err in r["erreurs"] and not r["consomme_cle"] and not etat["reussis"] and not etat["cles"], cite
    r = d(s + "etat:0123456789abcdef", version=None)
    assert r["reveils"] == [] and "VERSION-ILLISIBLE" in r["erreurs"]     # VERSION.json absente : aucune action dépendante


def test_profondeur_de_cascade_distincte_de_la_largeur():
    etat = salle.etat_initial(); out = []
    msgs = ["BLEU | C-1912@1 | RÉVEIL: R1, R2, VERT | GO | a\n🔔 Rouge-un — C-1912@1\n🔔 Rouge-deux — C-1912@1\n🔔 Vert — C-1912@1"]
    r = d(msgs[0], etat); salle.appliquer(etat, r)
    assert len(r["reveils"]) == 3 and etat["profondeur"]["C-1912@1"] == 1      # 3 en parallèle = 1 niveau


def test_boucle_circulaire_bornee():
    etat, reveils = salle.etat_initial(), []
    tour = ["R1 | B-1912@1 | RÉVEIL: VERT | GO | b{}\n🔔 Vert — B-1912@1", "VERT | B-1912@1 | RÉVEIL: R1 | GO | b{}\n🔔 Rouge-un — B-1912@1"]
    for i in range(12):
        r = d(tour[i % 2].format(i), etat, i=i); salle.appliquer(etat, r); reveils += r["reveils"]
    assert reveils == ["VERT", "ROUGE-UN"]                                  # chacun une fois par mission, puis plus rien


def test_profondeur_maximale():
    etat = salle.etat_initial()
    for i, (a, b, g) in enumerate([("BLEU", "R1", "Rouge-un"), ("R1", "R2", "Rouge-deux"), ("R2", "VERT", "Vert")]):
        r = d(f"{a} | P-1912@1 | RÉVEIL: {b} | GO | p{i}\n🔔 {g} — P-1912@1", etat, i=i); salle.appliquer(etat, r)
        assert r["reveils"]
    m2 = copy.deepcopy(REG)
    m2["identites"]["NOIR"] = {"famille": "NOIR", "transports": [{"type": "ligne", "gabarit": "🔔 Noir — ", "etat": "reel", "adaptateur": "x"}]}
    r = salle.decider({"id": 9, "body": "VERT | P-1912@1 | RÉVEIL: NOIR | GO | p9\n🔔 Noir — P-1912@1"}, etat, m2, V)
    assert r["reveils"] == [] and "MAX-PROFONDEUR" in r["erreurs"] and not r["consomme_cle"]


def test_evenements_desordonnes_rejoues_dans_l_ordre_de_creation():
    a = {"id": 2, "body": "BLEU | O-1912@1 | RÉVEIL: VERT | GO | o2\n🔔 Vert — O-1912@1"}
    b = {"id": 1, "body": "BLEU | O-1912@1 | RÉVEIL: VERT | GO | o1\n🔔 Vert — O-1912@1"}
    r = salle.rejouer([a, b], REG, V)
    assert [x["id"] for x in r] == [1, 2] and r[0]["reveils"] == ["VERT"] and "DEJA-REVEILLE:VERT" in r[1]["refus"]


def test_anciens_formats_ne_contournent_pas_les_controles():
    assert d("🔔 Vert — L-1912@1")["reveils"] == ["VERT"]                        # ancien format : ligne seule
    assert d("🔔 Vert — sans-version")["reveils"] == []                          # ID hors grammaire : rien
    assert d("VERT | x\n🔔 Vert — L-1912@1")["reveils"] == []                     # l'auteur ne se réveille pas
    r = d("🔔 Vert — L-1912@1\netat:1111111111111111")
    assert r["reveils"] == [] and "EMPREINTE-INCONNUE" in r["erreurs"]           # la citation vaut aussi en ancien format
    etat = salle.etat_initial(); salle.appliquer(etat, d("🔔 Vert — L-1912@1", etat))
    assert d("🔔 Vert — L-1912@1", etat, i=2)["reveils"] == []                    # pas de second réveil par l'ancien format
    assert d("GEMINI | L-1912@1 | FAIT\n🔔 Vert — L-1912@1")["reveils"] == []    # ligne 1 « GEMINI | » : jamais de signal


def test_transition_pour_nomme_plus_signal():
    assert d("BLEU | T-1912@1 | POUR: VERT | GO | t1\n🔔 Vert — T-1912@1")["reveils"] == ["VERT"]
    assert d("BLEU | T-1912@1 | POUR: TOUS | GO | t1\n🔔 Vert — T-1912@1")["reveils"] == []


def test_versionner_autorite_unique():
    t1, v1 = salle.versionner("# É\nA\n", "2026-12-19 04:00", [(7, "aaaaaaaaaaaaaaaa")])
    assert v1["version"] == 8 and len(v1["hash"]) == 16                     # ne recule jamais sous l'historique
    t2, v2 = salle.versionner("# É\nA2\n", "2026-12-19 05:00", [(7, "aaaaaaaaaaaaaaaa"), (8, v1["hash"])])
    assert v2["version"] == 9                                               # en-tête effacé, corps changé : l'historique décide (pas 1)
    ancien = f"VERSION 4 · hash {v1['hash'][:12]} · 2026-12-19 03:00 UTC\n\n# É\nA\n"
    t3, v3 = salle.versionner(ancien, "2026-12-19 06:00")
    assert v3["version"] == 4 and t3.startswith(f"VERSION 4 · hash {v1['hash']} · 2026-12-19 03:00 UTC")   # migration 12 → 16


def test_reveiller_compatible():
    assert salle.reveiller({"pour": "TOUS"}) == []
    assert salle.reveiller({"body": "BLEU | M-1912@1 | RÉVEIL: VERT | GO | k\n🔔 Vert — M-1912@1"}, REG) == ["VERT"]


def test_signal_cite_plus_bas_n_est_pas_un_signal():
    r = d("BLEU | Q-1912@1 | RÉVEIL: VERT | GO | q1\nVoici l'ancien message :\n🔔 Vert — Q-1912@1")
    assert r["reveils"] == [] and r["refus"] == ["REVEIL-MANQUANT:VERT"]


def test_versionner_en_tete_efface_corps_identique_garde_la_version():
    t1, v1 = salle.versionner("# É\nA\n", "2026-12-19 04:00", [(7, "aaaaaaaaaaaaaaaa")])
    t2, v2 = salle.versionner("# É\nA\n", "2026-12-19 05:00", [(7, "aaaaaaaaaaaaaaaa"), (8, v1["hash"])])
    assert v1["version"] == 8 and v2["version"] == 8                       # régénéré sans en-tête, même corps : pas de saut
    _, v3 = salle.versionner("# É\nB\n", "2026-12-19 06:00", [(8, v1["hash"])])
    assert v3["version"] == 9


# ── TRANSPORT-REEL-1912@1 : envois concrets, état « cable » (branché, pas activé), bloc de file ─────────────────────
REG_T = copy.deepcopy(REG)
REG_T["identites"]["ORANGE"] = {"famille": "ORANGE", "alias": [], "transports": [
    {"type": "ligne", "gabarit": "🔔 Orange — ", "pr": 9, "etat": "cable", "adaptateur": "commentaire-pr"}]}
REG_T["identites"]["MAUVE"] = {"famille": "MAUVE", "alias": [], "transports": [
    {"type": "ligne", "gabarit": "🔔 Mauve — ", "etat": "cable", "adaptateur": "bloc-etat", "bloc": "MAUVE"},
    {"type": "ligne", "gabarit": "🔔 Mauve — ", "etat": "cable", "adaptateur": "session", "cible": "fictive"}]}
REG_T["familles"].update({"ORANGE": ["ORANGE"], "MAUVE": ["MAUVE"]})
CORPS_T = "BLEU | M-1912@1 | RÉVEIL: ORANGE, MAUVE | GO | k1\n🔔 Orange — M-1912@1\n🔔 Mauve — M-1912@1"


def test_cable_ne_reveille_rien_tant_que_squa_ne_l_active_pas():
    r = salle.decider({"id": 7, "body": CORPS_T}, salle.etat_initial(), REG_T, V)
    assert r["reveils"] == [] and "SANS-TRANSPORT-ACTIF:ORANGE" in r["refus"] and salle.envois(r, REG_T) == []


def test_essai_cable_donne_les_envois_concrets_sans_texte_du_commentaire():
    etats = ("reel", "cable")
    r = salle.decider({"id": 7, "body": CORPS_T}, salle.etat_initial(), REG_T, V, etats)
    assert r["reveils"] == ["ORANGE", "MAUVE"]
    e = salle.envois(r, REG_T, etats)
    assert [x["sorte"] for x in e] == ["commentaire", "bloc", "session"]
    assert e[0]["pr"] == 9 and e[0]["texte"] == "🔔 Orange — M-1912@1\n(relais #7)"
    assert e[1]["bloc"] == "MAUVE" and e[1]["ligne"] == "- M-1912@1 · relais #7" and e[2]["cible"] == "fictive"
    assert all("GO" not in str(x) and "k1" not in str(x) for x in e)            # rien du commentaire n'est recopié


def test_rejeu_avec_cable_ne_reveille_qu_une_fois_par_mission():
    etats = ("reel", "cable")
    out = salle.rejouer([{"id": 7, "body": CORPS_T}, {"id": 8, "body": CORPS_T.replace("k1", "k2")}], REG_T, V, etats)
    assert out[0]["reveils"] == ["ORANGE", "MAUVE"] and out[1]["reveils"] == []
    assert "DEJA-REVEILLE:ORANGE" in out[1]["refus"]


def test_bloc_de_file_cree_idempotent_borne_et_texte_preserve():
    t = "# État\n\nligne gardée\n"
    t1 = salle.inserer_bloc(t, "MAUVE", "- A@1 · relais #1")
    assert t1.startswith(t.rstrip("\n")) and "<!-- FILE MAUVE -->\n- A@1 · relais #1\n<!-- /FILE MAUVE -->" in t1
    assert salle.inserer_bloc(t1, "MAUVE", "- A@1 · relais #1") == t1
    t2 = t1 + "après\n"
    for i in range(2, 30): t2 = salle.inserer_bloc(t2, "MAUVE", f"- A@{i} · relais #{i}", garder=5)
    assert t2.count("relais #") == 5 and "- A@29 · relais #29" in t2 and t2.endswith("après\n")
    assert salle.inserer_bloc(t2, "AUTRE", "- X@1 · relais #9").count("<!-- FILE ") == 2


def test_une_ligne_deposee_dans_un_bloc_de_file_ne_perime_aucune_citation():
    corps = "# État\n\nplan A\n"
    v1 = salle.versionner(corps, "2026-12-19 06:00")[1]
    t = salle.inserer_bloc(salle.versionner(corps, "2026-12-19 06:00")[0], "MAUVE", "- A@1 · relais #1")
    v2 = salle.versionner(t, "2026-12-19 06:10", [(v1["version"], v1["hash"])])[1]
    assert v2["version"] == v1["version"] and v2["hash"] == v1["hash"] and salle.empreinte(corps) == v1["hash"]
    v3 = salle.versionner(t.replace("plan A", "plan B"), "2026-12-19 06:20", [(v1["version"], v1["hash"])])[1]
    assert v3["version"] == v1["version"] + 1                       # un vrai changement d'état avance toujours


def test_regeneration_de_la_file_atelier_garde_les_lignes_de_relais():
    """Conflit reproduit par Chat (#7862407726) : inserer_bloc (transport) puis inserer_file (coordinateur, ordres de
    Chef) effaçait la mission relayée. Une ligne native, un relais, deux régénérations : le relais reste, une seule fois."""
    vide = "\n".join([salle._DEBUT, "## FILE ATELIER (fictif)", "- (aucun ordre)", salle._FIN])
    ordre = "\n".join([salle._DEBUT, "## FILE ATELIER (fictif)", "- 19/12 01 h 00 · X-1912@1 · GO · lien · ordre", salle._FIN])
    t = salle.inserer_file("# État\n", vide)
    t = salle.inserer_bloc(t, "ATELIER", "- M-1912@1 · relais #7")
    for b in (vide, ordre, ordre):
        t = salle.inserer_file(t, b)
        assert t.count("- M-1912@1 · relais #7") == 1
    assert "- (aucun ordre)" not in t and "X-1912@1 · GO" in t and t.startswith("# État")
    assert salle.inserer_file(salle.inserer_file("# État\n", vide), vide).count("- (aucun ordre)") == 1


def test_un_nouvel_ordre_dans_la_file_ne_perime_aucune_citation():
    base = salle.versionner("# État\n\nplan A\n", "2026-12-19 06:00")
    v1 = base[1]
    ordre = "\n".join([salle._DEBUT, "## FILE ATELIER (fictif)", "- 19/12 01 h 00 · X-1912@1 · GO · lien · ordre", salle._FIN])
    t2, v2 = salle.versionner(salle.inserer_file(base[0], ordre), "2026-12-19 06:10", [(v1["version"], v1["hash"])])
    assert (v2["version"], v2["hash"]) == (v1["version"], v1["hash"]) and "X-1912@1" in t2


def test_origine_en_ligne_2_ne_coupe_pas_l_en_tete_et_gemini_reveille_par_reveil_explicite():
    """Cas réel #7862727309 (contre-test de Chat #7862880805) : « ORIGINE: » en ligne 2 coupait l'en-tête, le RÉVEIL de la
    ligne 3 était perdu ; et l'outil de Gemini impose « GEMINI | », donc Gemini ne pouvait réveiller personne."""
    reg = copy.deepcopy(REG); reg["identites"]["GEMINI"] = {"famille": "GEMINI", "alias": [], "transports": [
        {"type": "ligne", "gabarit": "🔔 Gemini — ", "etat": "reel", "adaptateur": "fictif-g"}]}
    reg["familles"]["GEMINI"] = ["GEMINI"]
    def g(corps): return salle.decider({"id": 1, "body": corps}, salle.etat_initial(), reg, V)
    corps = "GEMINI | Q-1912@1 | TEST | POUR: VERT | q1\nORIGINE: GEMINI-CHAT (session) | RÔLE: AGENT\nRÉVEIL: VERT\n🔔 Vert — Q-1912@1\ntexte"
    assert salle.champs_entete(corps)[1].get("REVEIL", "").strip() == "VERT" and g(corps)["reveils"] == ["VERT"]
    assert g(corps.replace("🔔 Vert — Q-1912@1\n", ""))["refus"] == ["REVEIL-MANQUANT:VERT"]           # la cloche reste exigée
    assert g("GEMINI | Q-1912@1 | RÉVEIL: GEMINI | GO | q2\n🔔 Gemini — Q-1912@1")["reveils"] == []      # jamais soi-même
    assert g("GEMINI | Q-1912@1 | REÇU\n🔔 Vert — Q-1912@1")["reveils"] == []                         # un écho ne réveille pas
    assert g("BLEU | Q-1912@1 | RÉVEIL: VERT | GO | q3\nORIGINE: BLEU\n🔔 Vert — Q-1912@1")["reveils"] == ["VERT"]


def test_origine_verifiee_par_l_application_qui_poste():
    """SSE-ET-ROUTAGE-1912@1 : même compte pour toutes les IA ; l'application GitHub distingue les familles. Données
    fictives : application 11 = ROUGE, sans application = VERT."""
    reg = copy.deepcopy(REG); reg["applications"] = {"11": "ROUGE", "12": "VERT", "aucune": "VERT"}
    o = lambda corps, app=None: salle.origine({"id": 1, "body": corps, "performed_via_github_app": app}, reg)[0]
    assert o("R1 | M-1912@1 | GO", {"id": 11}) == "compatible"
    assert o("ROUGE | M-1912@1 | GO", {"id": 11}) == "compatible"               # famille déclarée
    assert o("VERT | M-1912@1 | GO", {"id": 11}) == "contradictoire"           # se dit VERT, posté par l'appli de ROUGE
    assert o("VERT | M-1912@1 | GO") == "indeterminee" and o("R1 | M-1912@1 | GO") == "indeterminee"   # nulle : rien
    assert o("VERT | M-1912@1 | GO", {"id": 12}) == "compatible"
    assert o("VERT | M-1912@1 | livré, reçu relayé par R1 | GO", {"id": 11}) == "relais-declare"     # cas #7811997140
    assert o("VERT | M-1912@1 | relayé par BLEU | GO", {"id": 11}) == "contradictoire"             # relais d'un autre
    assert o("INCONNU | M-1912@1 | GO", {"id": 11}) == "indeterminee" and o("R1 | x", {"id": 99}) == "indeterminee"
    assert salle.origine({"body": "R1 | x"}, REG)[0] == "indeterminee"          # registre sans applications
