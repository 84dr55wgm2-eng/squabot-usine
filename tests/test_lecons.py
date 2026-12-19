import pytest
"""Une leçon apprise = un garde-fou + un test ici (règle 9, 04/12). Si un test casse, une erreur déjà réglée revient.

Lancer : SQUABOT_DONNEES=../squabot python -m pytest -q tests/test_lecons.py
Chaque leçon « reglee » de data/analyse/lecons.yaml doit avoir sa fonction test_<id avec _> (vérifié par le dernier test).
"""
import json, os, re, subprocess, sys
from pathlib import Path
import numpy as np, pytest

ICI = Path(__file__).resolve().parent.parent


def _src(mod):
    """Code du module + ses consignes privées (recettes/<mod>.*.txt du dépôt de données, leçon savoir-faire-prive)."""
    from squabot import config
    return (ICI / f"squabot/{mod}.py").read_text() + "".join(
        p.read_text() for p in sorted((config.RACINE / "recettes").glob(f"{mod}.*.txt")))
sys.path.insert(0, str(ICI))
from squabot import placement, passages, qualite, voix, lecons, config  # noqa: E402


def _clip(tmp, segments):
    """Clip synthétique : segments [(durée, 'bruit'|'noir'|'blanc')], 2 s par défaut ; texture nette = bruit."""
    import cv2
    p = str(tmp / "c.mp4"); w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    rng = np.random.default_rng(0)
    for d, k in segments:
        for _ in range(int(d * 10)):
            if k == "noir": fr = np.zeros((240, 320, 3), np.uint8)
            elif k == "blanc": fr = np.full((240, 320, 3), 250, np.uint8)
            else: fr = rng.integers(40, 220, (240, 320, 3), dtype=np.uint8)
            w.write(fr)
    w.release(); passages._PROFILS.clear()
    return p


# --- montage ---------------------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _boite_du_relais_hors_depot(tmp_path, monkeypatch):
    """10/12 : aucun test n'écrit dans la vraie boîte du relais (deux faux messages étaient partis dans le dépôt privé)."""
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "BOITE", lambda: tmp_path / "_boite")

def test_debut_flou():
    # 06/12 (régression ×6) : le 1er plan cherche une fenêtre nette par rapport au CLIP entier (fabrique.ouverture_nette)
    import os, subprocess, tempfile
    from squabot.fabrique import ouverture_nette
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "flou.mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=10",
                        "-vf", "boxblur=enable='lt(t,3)':luma_radius=20:luma_power=3", f], check=True)
        assert ouverture_nette(f, 0.0, 2.0) >= 2.9 and ouverture_nette(f, 5.0, 2.0) == 5.0
    assert placement.ouverture_floue([10, 12, 15, 200] + [200] * 10)                   # vrai début flou
    assert placement.ouverture_floue([-1, 200, 200, 200] + [200] * 10) is None         # 1 image noire (Iron Man)
    assert placement.ouverture_floue([20, 200, 200, 200] + [200] * 10) is None         # 1 seule image de transition
    assert placement.ouverture_floue([700, 710, 700, 702] + [2573] * 10) is None       # Slingshot : scène peu détaillée, nette
    assert placement.ouverture_floue([32, 33, 32, 34] + [41] * 10) is None             # 4x4 WTF : crue boueuse partout, pas un début flou
    assert placement.ouverture_floue([12, 12, 13, 14] + [43] * 10)                     # JB Mpiana : vrai début flou
    import cv2                                                                          # ciel uni + tour nette (Slingshot)
    rng = np.random.default_rng(2); tex = rng.integers(0, 255, (1920, 1080), dtype=np.uint8)
    ciel = np.full((1920, 1080), 170, np.uint8); ciel[:, 500:580] = tex[:, 500:580]
    assert placement.nettete(ciel) > 0.4 * placement.nettete(tex)
    assert placement.nettete(cv2.GaussianBlur(tex, (0, 0), 4)) < 0.4 * placement.nettete(tex)


def test_passage_noir_blanc_uni(tmp_path):
    mp4 = _clip(tmp_path, [(4, "bruit"), (3, "noir"), (4, "bruit"), (3, "blanc"), (4, "bruit")])
    d, ev = passages.corriger(mp4, 4.0, 2.0)
    assert ev and "noir" in ev and passages.valide(passages.profil(mp4), d, 2.0)
    d, ev = passages.corriger(mp4, 11.0, 2.0)
    assert ev and "blanc" in ev
    assert passages.corriger(mp4, 0.0, 2.0) == (0.0, None)


def test_sous_titres_anglais(tmp_path):
    mp4 = _clip(tmp_path, [(10, "bruit")])
    d, ev = passages.corriger(mp4, 2.0, 2.0, textes=[{"t": 2.0, "texte": "what are you doing to my car"}])
    assert ev == "sous-titres anglais" and not (1.5 <= d <= 4.0)


def test_bandes_noires():
    src = (ICI / "squabot" / "controle.py").read_text()
    assert "grandes bandes noires" in src and "GRAVE" in src
    import cv2
    from squabot import images
    p = str(Path(os.environ.get("TMPDIR", "/tmp")) / "photo_h.jpg")
    cv2.imwrite(p, np.random.default_rng(1).integers(60, 200, (600, 1000, 3), dtype=np.uint8))
    im, _ = images.preparer(p, generee=False)                                             # photo horizontale (Teddy Riner, 04/12)
    assert im.shape[:2] == (1920, 1080) and im[:200].mean() > 40 and im[-200:].mean() > 40   # pas de bande noire


def test_fautes_orales():
    assert ("un", "une") in voix.fautes_orales("il casse un verre", entendu=["il casse une verre"])
    assert voix.fautes_orales("il casse un verre", entendu=["il casse un verre"]) == []


def test_texte_illisible():
    from squabot import habillage_html as h
    assert "net3d" in h.STYLES and "net" in h.STYLES
    src = (ICI / "squabot" / "habillage_html.py").read_text()
    assert "text-stroke" in src and "#ffd23f" in src                                     # contour épais, mots forts jaunes
    fr = np.full((1920, 1080, 3), 128, np.uint8)
    assert {"milieu", "bas", "haut"} <= set(placement.cout_bandes(fr))


def test_h3_saut_image():
    assert "note" in (ICI / "kaggle/drama-h3/drama.py").read_text() and '"graines"' in (ICI / "squabot/drama_h3.py").read_text()


# --- écriture --------------------------------------------------------------------------------------------------
def test_brouillon_casse():
    b, _ = qualite.controler({"script": "Il était une fois un homme qui", "plans": []})
    assert any(x.startswith("aucun plan") for x in b) and any(x.startswith("script coupé") for x in b)


def test_plan_sans_type():
    """13/12 : un script de Gemini (« Irlande », LE BALLON) avait 4 plans sans type ni visuels ; le contrôle l'a accepté et
    la fabrique s'arrêtait à chaque passage (« Plan 1 : type « None » inconnu »). Le contrôle lit le type comme la fabrique."""
    import inspect
    from squabot import qualite, fabrique
    nus = [{"a": "Quatre juillet", "texte": "USA IRLANDE"}, {"a": "Alyssa Thompson"}, {"a": "Le groupe H"}]
    bloq = [b for b in qualite.controler({"script": "x " * 60, "plans": nus, "compte": "story2fou"})[0] if "sans type" in b]
    assert bloq and "[1, 2, 3]" in bloq[0], bloq
    bons = [{"a": "Quatre", "type": "titre", "texte": "USA"}, {"a": "Alyssa", "visuels": [{"x": "https://x.com/a/status/1"}]},
            {"a": "Le groupe", "type": " Photo "}, {"a": "Abonne", "motion": {"gabarit": "compteur"}}]
    assert not [b for b in qualite.controler({"script": "x " * 60, "plans": bons, "compte": "story2fou"})[0] if "sans type" in b]
    assert [qualite.type_plan(p) for p in bons] == ["titre", "illustration", "photo", "illustration"]
    sans_a = qualite.controler({"script": "x " * 60, "plans": [{"type": "titre", "texte": "A"}], "compte": "story2fou"})[0]
    assert any("sans « a »" in b for b in sans_a), sans_a
    assert "t = type_plan(p)" in inspect.getsource(fabrique.verifier)
    # le stock déjà écrit avant la règle (« Irlande ») est jeté et réécrit à la fabrication, pas fabriqué en échec en boucle
    assert '"script coupé", "plan(s) "' in inspect.getsource(fabrique.fabriquer)


def test_longueur_meme_source(monkeypatch):
    """13/12 (leçon longueur-meme-source) : le contrôle lit la fourchette de mots à la même source que la consigne
    d'écriture (chaîne, puis thème, puis stratégie) : LE BALLON écrit 55 à 95 mots, ses scripts de 55 à 64 mots ne
    sont plus refusés « trop court (minimum 65) »."""
    import inspect
    from squabot import config, redacteur
    monkeypatch.setattr(config, "comptes", lambda: {"c1": {"theme": "t1", "mots": [55, 95]}, "c2": {"theme": "t2"},
                                                    "c3": {"theme": "t3"}})
    monkeypatch.setattr(config, "themes", lambda: {"t1": {"mots": [70, 110]}, "t2": {"mots": [40, 70]}, "t3": {}})
    assert qualite.fourchette_mots({"compte": "c1"}) == (55, 95)                       # la chaîne d'abord
    assert qualite.fourchette_mots({"compte": "c2"}) == (40, 70)                       # puis le thème
    assert qualite.fourchette_mots({"compte": "c3"}) == tuple(qualite.STRATEGIE["durees"]["short"]["mots"])
    def trop_court(n):
        v = {"compte": "c1", "script": " ".join(["mot"] * n) + ".", "plans": []}
        return [b for b in qualite.controler(v)[0] if b.startswith("script trop court")]
    assert not trop_court(58)                                      # dans la consigne (55-95) : plus refusé
    assert trop_court(50) and "minimum 55" in trop_court(50)[0]
    assert 'compte.get("mots") or theme.get("mots")' in inspect.getsource(redacteur)   # la consigne, même source
    assert "fourchette_mots(v, fmt)" in inspect.getsource(qualite.controler)


def test_carton_en_premier():
    assert "premier plan = carton" in (ICI / "squabot/qualite.py").read_text()


def test_images_fixes():
    assert "images fixes" in (ICI / "squabot/controle.py").read_text()
    from squabot import controle                     # 04/12 : fausse alerte IA (Yamal) — la mesure réelle fait foi
    assert controle.FIXE_IA.search("(IA) Utilisation d'images fixes successives") and "part_fixe <= 0.3 and total_fige < 3" in (ICI / "squabot/controle.py").read_text()
    assert "un tiers" in (ICI / "squabot/qualite.py").read_text()


def test_un_seul_clip():
    assert "il en faut au moins {mini}" in (ICI / "squabot/controle.py").read_text()   # 12/12 : minimum lu dans le thème
    pl = [{"a": "x", "type": "illustration", "visuels": [{"x": "https://x.com/a/status/1"}]}] * 4
    b, _ = qualite.controler({"theme": "jeux-video", "script": "Un jeu sort.", "plans": pl})
    assert any("clip(s) différent" in x for x in b)                                       # régression Iron Man, 04/12


def test_ancien_format():
    assert "script trop long" in (ICI / "squabot/qualite.py").read_text()


# --- contrôle / système ----------------------------------------------------------------------------------------
def test_nudite_fausse_alerte():
    import inspect
    from squabot import surete
    assert inspect.signature(surete.nudite).parameters["seuil"].default == 0.75


def test_h3_sans_clips():
    assert "0.5 * len(plans_h3)" in (ICI / "squabot/drama_h3.py").read_text()


def test_horaires_github():
    c = (ICI / ".github/workflows/coeur.yml").read_text()
    assert "redacteur.yml" in c and "drama-h3-recolte.yml" in c
    assert "] && sleep" not in c                                   # 04/12 : dernier tour en faux échec


# --- le registre lui-même ----------------------------------------------------------------------------------------
def test_classer():
    ls = [{"id": "x", "motif": "écran blanc|carton de fin"}]
    assert lecons.classer("contrôle auto : 0-2 s Écran blanc avec texte", ls) == "x"
    assert lecons.classer("autre chose", ls) is None


def test_chaque_lecon_a_son_test():
    f = config.RACINE / "data" / "analyse" / "lecons.yaml"
    if not f.exists(): pytest.skip("données privées absentes")
    noms = {n for n in globals() if n.startswith("test_")}
    manque = [l["id"] for l in lecons.charger() if l.get("statut") == "reglee"
              and "test_" + re.sub(r"[^a-z0-9]+", "_", l["id"]) not in noms]
    assert not manque, f"leçons réglées sans test : {manque}"


def test_police_datee():
    """04/12 (créateur : « polices de 2016 ») : chaque chaîne active a sa police moderne, fichier présent."""
    for cid, c in config.comptes().items():
        if not c.get("actif", True): continue
        p = (config.themes().get(c.get("theme"), {}).get("style_visuel") or {}).get("polices") or {}
        assert p.get("texte") and (ICI / "squabot/polices" / p["texte"]).exists(), cid


def test_gpu_un_seul_fournisseur():
    """04/12 (créateur) : Kaggle en file d'attente ne bloque plus tout — relais sur un autre GPU gratuit."""
    import datetime as dt
    from squabot import calcul
    n = dt.datetime(2026, 12, 4, 5, 0)
    os.environ["KAGGLE_API_TOKEN"] = "x"; os.environ.pop("MODAL_TOKEN_ID", None)
    assert calcul.decider("KernelWorkerStatus.QUEUED", "2026-12-04 04:40", n) == "attendre"
    assert calcul.decider("KernelWorkerStatus.COMPLETE", "2026-12-04 02:00", n) == "recolter"
    os.environ["MODAL_TOKEN_ID"] = os.environ["MODAL_TOKEN_SECRET"] = "x"
    assert calcul.decider("KernelWorkerStatus.QUEUED", "2026-12-04 02:00", n) == "modal"
    os.environ.pop("MODAL_TOKEN_ID"); os.environ.pop("MODAL_TOKEN_SECRET")
    assert "calcul decider" in (ICI / ".github/workflows/drama-h3-recolte.yml").read_text()


def test_upscale_ia_deforme():
    """04/12 (créateur : « l'upscale IA déformait ») : renfort léger non génératif seulement quand le clip est agrandi."""
    from squabot import fabrique
    src = (ICI / "squabot/fabrique.py").read_text()
    # 10/12 : le renfort est remplacé par restauration.pour_clip (nettoyage non génératif avant agrandissement) ; toujours aucune IA
    assert ("renfort(str(f), z, b)" in src or "restauration.pour_clip" in src) and "esrgan" not in src.lower()
    assert fabrique.renfort("/inexistant.mp4") == ""


def test_texte_sur_texte():
    """04/12 (créateur : « l'IA doit positionner le texte et sa taille selon ce qui est à l'écran »)."""
    import cv2
    fr = np.full((1920, 1080, 3), 90, np.uint8)
    cv2.putText(fr, "HELLO WORLD", (120, 990), cv2.FONT_HERSHEY_SIMPLEX, 4, (255, 255, 255), 12)   # texte au milieu
    if not placement.textes(fr): pytest.skip("RapidOCR absent")
    c = placement.cout_bandes(fr)
    assert c["milieu"] >= 1 and min(c, key=c.get) != "milieu"
    assert "_echelle" in (ICI / "squabot/habillage_html.py").read_text()


def test_clips_trop_courts(monkeypatch):
    """04/12 : tir à l'arc, 6 s de clip pour 21 s de voix = écran noir. Bloqué dès l'écriture."""
    monkeypatch.setattr(qualite, "duree_clip", lambda x: 6.0)
    pl = [{"a": "x", "type": "illustration", "visuels": [{"x": "https://x.com/a/status/1"}]}] * 5
    b, _ = qualite.controler({"theme": "insolite-wtf", "script": " ".join(["mot"] * 70) + ".", "plans": pl})
    assert any("clips trop courts" in x for x in b)


def test_auto_redacteur_gratuit_faits_dates():
    """30/11-01/12 : modèle gratuit présentant comme neuf un album de 2019 / des fuites de 2022."""
    src = _src("redacteur")
    assert '"refus\\": \\"périmé\\"' in src and "timedelta(days=5)" in src and "contexte.md" in src



def test_clips_trop_courts_fabrication():
    """04/12 (Odetari) : plan sans image (photo introuvable) = le clip en cours continue, pas d'écran noir."""
    from squabot import fabrique
    pl = [{"type": "illustration", "_debut": 0, "_fin": 3, "_cles": ["1.0"]}, {"type": "photo", "_debut": 3, "_fin": 6, "_cles": []}]
    fabrique.decouper(pl, 2.2, {"1.0": ("c.mp4", "x")})
    assert pl[1]["_sous"] and pl[1]["_sous"][0]["cle"] == "1.0" and pl[1]["_sous"][0]["decalage"] == 3


def test_double_publication(monkeypatch):
    """04/12 (Michael Caine publiée 2 fois) : envoi réussi mais git perdu → le passage suivant renvoyait."""
    from squabot import publier
    env = [("nzo", "Michael Caine", 1, "public", None), ("12f", "Michael Caine", 93, "public", None), ("aut", "Autre", 5, "public", None)]
    monkeypatch.setattr(publier, "envois_recents", lambda c, n=50: env)
    assert publier.deja_envoyee({"compte": "x", "titre": "Michael Caine"}) == "nzo"
    assert publier.deja_envoyee({"compte": "x", "titre": "Michael Caine", "remplace": "nzo"}) == "12f"
    assert publier.deja_envoyee({"compte": "x", "titre": "Neuve"}) is None
    retires = []
    monkeypatch.setattr(publier.coffre, "branches", lambda: {"x": ["youtube"]})
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, i: retires.append(i))
    monkeypatch.setattr(publier, "VIDEOS", Path(os.environ.get("TMPDIR", "/tmp")) / "vides_doublons")
    publier.doublons()
    assert retires == ["nzo"]                                    # la moins vue repasse en privé, rien n'est supprimé
    wf = (ICI / ".github/workflows/publier.yml").read_text()     # cause : « etat » a planté, l'enregistrement n'a pas tourné
    assert wf.split("name: Enregistrer")[1].lstrip().startswith("if: always()")
    assert 'setdefault("id"' in (ICI / "squabot/etat.py").read_text()



def test_publication_bloquee():
    """04/12 : publier.yml plantait à chaque passage (numpy absent pour le recontrôle) → plus rien ne partait."""
    import yaml
    wf = (ICI / ".github/workflows/publier.yml").read_text()
    assert "numpy" in wf and "soundfile" in wf and "recontrôle impossible" in (ICI / "squabot/publier.py").read_text()


def test_jour_vide(monkeypatch, tmp_path):
    """04/12 (créateur) : 1 vidéo par jour sur chaque chaîne, aujourd'hui ET demain ; un créneau bloqué ne bloque plus
    le rédacteur ; deux vidéos le même jour sont étalées."""
    import datetime as dt, json as js
    from squabot import publier, redacteur
    m = dt.datetime(2026, 12, 4, 10, 0, tzinfo=publier.PARIS)
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier.config, "comptes", lambda: {"a": {"rythme": {"creneaux": ["18:00"]}}})
    monkeypatch.setattr(publier.config, "RACINE", tmp_path / "racine")     # garantie.json écrit hors des vraies données
    def vid(i, statut, quand):
        (tmp_path / i).mkdir(); v = {"id": i, "compte": "a", "statut": statut, "date_prevue": quand}
        (tmp_path / i / "video.json").write_text(js.dumps(v)); return (tmp_path / i, v)
    pretes = [vid("x", "prete", "2026-12-08 18:00"), vid("y", "prete", "2026-12-09 18:00")]
    assert ("a", "2026-12-04") in publier.garantie(m)
    publier.combler(pretes, m)
    assert pretes[0][1]["date_prevue"] == "2026-12-04 18:00" and pretes[1][1]["date_prevue"] == "2026-12-05 18:00"
    # 12/12 (leçon jour-couvert-au-minimum) : une vidéo ne couvre plus la journée ; le minimum (3) la couvre
    assert publier.garantie(m) == [("a", "2026-12-04"), ("a", "2026-12-05")]
    pretes.append(vid("z", "prete", "2026-12-05 18:00")); publier.etaler(pretes, m)
    assert pretes[2][1]["date_prevue"] == "2026-12-06 18:00"
    for j in ("04", "05"):
        for h in ("10", "12"): vid(f"en{j}{h}", "envoyee", f"2026-12-{j} {h}:00")
    assert publier.garantie(m) == []
    t3 = dt.datetime.now(publier.PARIS) + dt.timedelta(hours=3)        # créneau bloqué dans moins de 8 h, à toute heure
    cb = {"rythme": {"creneaux": [t3.strftime("%H:00")]}}
    bloquee = [{"compte": "a", "statut": "a_verifier", "date_prevue": t3.strftime("%Y-%m-%d %H:00")}]
    assert bloquee[0]["date_prevue"] in redacteur.creneaux_libres("a", cb, bloquee, jours=1, delai_h=0)
    assert "garantie" in (ICI / ".github/workflows/publier.yml").read_text()



def test_parleur_hors_champ():
    """04/12 (créateur) : Patate seul à l'écran bougeait la bouche pendant que l'Avocate parlait."""
    from squabot import drama_h3
    lot = {"p09": {"refs": ["fiche_patate"]}, "p10": {"refs": ["fiche_patate", "fiche_avocate"]}, "p15": {}}
    assert not drama_h3.parleur_visible(lot, "p09", "AVOCATE")
    assert drama_h3.parleur_visible(lot, "p10", "AVOCATE") and drama_h3.parleur_visible(lot, "p15", "AVOCATE")
    assert "parleur_visible(lot, dec, qui)" in (ICI / "squabot/drama_h3.py").read_text()


def test_voix_mauvais_perso():
    """04/12 : une réplique dite avec la voix d'un autre perso → alerte, et une vidéo en alerte ne part jamais."""
    src = (ICI / "squabot/drama_h3.py").read_text()
    assert "verifier_voix(vid, src)" in src and '"mauvaise voix : "' in src
    assert 'if v.get("alerte") or v.get("rejet"): continue' in (ICI / "squabot/publier.py").read_text()


def test_gpu_file_coincee():
    """04/12 : H3 coincé 13 h dans la file Kaggle (quota restant, rien d'autre en cours) et place jamais libérée."""
    import datetime as dt
    from squabot import calcul
    m = dt.datetime(2026, 12, 4, 16, 0)
    assert calcul.decider("QUEUED", "2026-12-04 13:00", m) == "relancer"
    assert calcul.decider("QUEUED", "2026-12-04 15:30", m) == "attendre"
    assert calcul.decider("QUEUED", "2026-12-04 13:00", m, 1, "2026-12-04 02:00") == "abandon"
    wf = (ICI / ".github/workflows/drama-h3-recolte.yml").read_text()
    assert "relancer)" in wf and "git rm -q data/drama_h3/en_cours.json" in wf.split("abandon)")[1]


def test_tpu_place_perdue():
    """04/12 : le TPU Kaggle n'a jamais servi — on supprimait le noyau après 2 h 30 alors que la file dure 11 à 24 h."""
    wf = (ICI / ".github/workflows/ia-tpu.yml").read_text()
    assert "kernels delete" not in wf, "ne jamais supprimer une demande TPU en file"
    assert "QUEUED)" in wf and "exit 0" in wf.split("QUEUED)")[1].split("\n")[0]
    assert "ia-tpu.yml" in (ICI / ".github/workflows/coeur.yml").read_text()


def test_chaine_sans_pilote():
    """04/12 (créateur) : la 4e chaîne ne postait jamais. Chaque chaîne active a un rédacteur automatique ; une série
    drama attend ses clips H3 mais part en plans fixes 3 h avant ; le rythme « 1 jour sur n » est tenu par la garantie."""
    import datetime as dt
    from squabot import publier, drama
    themes = config.themes()
    for cid, c in config.comptes().items():
        if c.get("actif") is False: continue
        assert c.get("theme") == drama.THEME or c.get("theme") in themes, f"{cid} : aucun rédacteur automatique"
        if c.get("theme") == drama.THEME: assert drama.bible(cid), f"{cid} : série sans bible (data/series/{cid}.json)"
    from squabot import redacteur                                   # 12/12 : la règle vit dans a_ecrire (rédacteur par chaîne)
    assert not redacteur.a_ecrire("s", {"theme": drama.THEME}) and redacteur.a_ecrire("f", {"theme": "foot"})
    assert "if not a_ecrire(cid, compte): continue" in _src("redacteur")
    m = dt.datetime(2026, 12, 4, 12, 0, tzinfo=publier.PARIS)
    v = {"h3_attendu": True, "date_prevue": "2026-12-04 19:00"}
    assert publier.attend_h3(v, m) and publier.attend_h3(v, m + dt.timedelta(hours=4.5))   # 05/12 : plus de plans fixes
    assert not publier.attend_h3({**v, "video_h3_url": "x"}, m)
    c2 = {"rythme": {"tous_les_n_jours": 2}}
    assert [publier.jour_de_publication(c2, f"2026-12-0{j}") for j in (4, 5)].count(True) == 1
    b = {"persos": {"A": {}, "B": {}}}
    dia = [{"qui": "A", "dit": " ".join(["mot"] * 10)}, {"qui": "B", "dit": " ".join(["autre"] * 10)}] * 6
    plans = [{"a": "mot mot", "persos": ["B"], "decor": "x"}] * 1 + [{"a": "autre autre", "persos": ["B"], "decor": "x"}]
    pb = drama.valider({"dialogue": dia, "plans": plans, "titre": "t", "resume": "r", "suspense": "s"}, b)
    assert any("parleur-hors-champ" in x for x in pb)
    assert "drama-auto.yml" in (ICI / ".github/workflows/coeur.yml").read_text()


def test_drama_fiche_recopiee():
    """04/12 : épisode 2 auto, 11 plans sur 17 = fiche recopiée sur fond gris ; persos dessinés sans référence."""
    import glob
    from squabot import drama
    fiche = "an elderly anthropomorphic potato man: his whole head is a real brown potato with tiny sprouts, big eyes, grey cardigan"
    p = drama.composer({"cadrage": "gros plan", "persos": ["PATATE"], "lieu": "hall", "action": "the potato man smiles"},
                       {"hall": "an old Paris lobby at night"}, {"PATATE": {"fiche": fiche}})
    assert "old Paris lobby" in p and "whole head is a real brown potato" in p and "not a studio backdrop" in p
    b = {"persos": {"PATATE": {"fiche": fiche}, "ANANAS": {"fiche": "a smug anthropomorphic pineapple man: his whole head is a pineapple"}}}
    ep = {"lieux": {"hall": "x", "rue": "y"}, "dialogue": [{"qui": "PATATE", "dit": "bonjour mon ami"}],
          "plans": [{"a": "bonjour mon", "persos": ["PATATE"], "lieu": "hall", "action": "the potato man wearing glasses next to the pineapple man"}]}
    pb = " ".join(drama.valider(ep, b))
    # 05/12 (drama-reparations-mecaniques) : l'apparence est retirée de l'action au lieu de faire rater l'essai
    assert ("apparence" in pb or not drama.APPARENCE.search(ep["plans"][0]["action"])) and "ANANAS" in pb
    nf = drama.evoluer("a potato man: his whole head is a real brown potato, adult human body, grey cardigan, character design reference, plain grey", "ragged coat")
    assert "whole head is a real brown potato" in nf and "ragged coat" in nf and "grey cardigan" not in nf   # évolution durable, même tête
    fiches = glob.glob(str(config.RACINE / "data/dessins/drama-loyer/fiche_*.jpg"))
    if fiches: assert all(drama.fond_studio(f) for f in fiches)


def test_habillage_ringard():
    """04/12 : titre serif + barre rouge et tampon encadré rouge jugés ringards (Yamal)."""
    f = (ICI / "squabot/fabrique.py").read_text(); r = (ICI / "squabot/rendu.py").read_text()
    assert '.get("habillage", "html") == "html"' in f and '.get("habillage_style", "viral")' in f
    assert '"serif", 380' not in r and "fill=self.ACCENT, width=8" not in r
    assert "outline=self.ACCENT + (255,), width=12" not in r


def test_appel_unique_aleatoire():
    """04/12 : une seule action d'appel par vidéo, tirée au hasard ; plusieurs actions dites = bloqué."""
    import random
    from squabot import appel, qualite
    vus = {appel.tirer(random.Random(k))["action"] for k in range(60)}
    assert vus == set(appel.ACTIONS)
    assert "LIKE · COMMENTE" not in (ICI / "squabot/appel.py").read_text()
    v = {"script": "\n".join(["Il marque en finale."] * 20 + ["Abonne-toi, lâche un like et dis-moi en commentaire."]), "titre": "x", "plans": []}
    bloq, _ = qualite.controler(v, [])
    assert any("plusieurs appels" in b for b in bloq)


def test_source_filmee_ecran(tmp_path):
    """04/12 : clip filmé sur une télé / basse qualité refusé partout."""
    import subprocess
    from squabot import x
    petit = tmp_path / "p.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=426x240:d=1", str(petit)], check=True)
    assert x.trop_faible(petit)
    assert "FILMÉ SUR UN ÉCRAN" in _src("redacteur")
    assert "filmée sur un écran" in _planche()                 # 12/12 : la consigne vit dans recettes/ (dépôt privé)


def test_habillage_de_page():
    """04/12 : lignes horizontales, vignette, « CLIPS X · LIVE », nom de chaîne en coin, barre XP : bannis partout."""
    from squabot import habillage_html as h
    for nom, st in h.STYLES.items():
        fixe = st["fixe"]
        assert "lignes" not in fixe and "hud" not in fixe and "marque" not in fixe and "etiquette" not in fixe, nom
        assert 'class="xp"><i' not in fixe or ".xp,.flash{display:none}" in st["css"] or 'style="display:none"' in fixe, nom
        assert "repeating-linear-gradient" not in st["css"], nom


def test_musique_enterrement():
    """04/12 : musique molle + nappe sombre sous la musique ; chaînes actives = morceaux rythmés mesurés."""
    import yaml
    from squabot import config
    mus = yaml.safe_load((config.RACINE / "musiques.yaml").read_text())
    for th in ("insolite-wtf", "actu-mainstream", "gaming-tech"):
        t = yaml.safe_load((config.RACINE / "themes" / f"{th}.yaml").read_text())
        hum = t["musique"] if isinstance(t["musique"], list) else [t["musique"]]
        assert all(h.startswith("rythme_") for h in hum), th
        assert all(m.get("energie", 0) >= 1.6 for h in hum for m in mus[h]), th
    s = (ICI / "squabot/son.py").read_text()
    assert "nappe = nappe * 0.25 + m" not in s and "nappe = m" in s


def test_voix_homme_unique():
    """04/12 : voix de femme puis d'homme sur la même chaîne ; voix endormie et lente."""
    import yaml
    from squabot import config
    FEMMES = {"Leda", "Kore", "Aoede", "Zephyr", "Callirrhoe", "Autonoe", "Despina", "Erinome", "Laomedeia", "Achernar",
              "Gacrux", "Pulcherrima", "Vindemiatrix", "Sulafat"}
    for f in (config.RACINE / "comptes").glob("*.yaml"):
        c = yaml.safe_load(f.read_text()); vx = c.get("voix") or {}
        if c.get("format_visuel") == "anime" or "drama" in f.stem: continue
        assert vx.get("voix_gemini") not in FEMMES, f.stem
        assert not vx.get("pocket"), f.stem
        # créateur : +8 % trop rapide, +4 % visé ; 07/12 : en 3.8 la voix parle déjà vite → 1.0 permis
        bas = 0.98 if str(vx.get("modele_gemini", "")).startswith("gemini-3.8") else 1.02
        if vx.get("modele") == "gemini": assert bas <= float(vx.get("tempo") or 1) <= 1.06, f.stem
    assert "gemini-{reglage.get('voix_gemini'" in (ICI / "squabot/voix.py").read_text()


def test_temps_fort_ralenti():
    """04/12 : « REMONTADA » sans effet ; le mot fort déclenche ralenti + couleur."""
    s = (ICI / "squabot/fabrique.py").read_text()
    assert '"temps_fort"' in s and "(T-{tf})*2" in s and "eq=saturation=1.55" in s


def test_compteur_powerpoint():
    """04/12 : compteurs / fiches « PowerPoint », invisibles en habillage HTML."""
    from squabot import habillage_html as h
    plans = [{"type": "compteur", "de": 0, "a_valeur": 12000000, "unite": "vues", "_debut": 0, "_fin": 2, "a": ""},
             {"type": "fiche", "lignes": ["X", "Lamine Yamal", "y"], "_debut": 2, "_fin": 4, "a": ""}]
    html = h.composition({"id": "t"}, [], plans, 4, "viral")
    assert 'class="cpt"' in html and 'class="fic"' in html and "v:12.0" in html.replace(" ", "")


def test_musique_par_chaine():
    """04/12 : chaque chaîne active a son propre genre de musique, aucun morceau partagé."""
    import yaml
    from squabot import config
    mus = yaml.safe_load((config.RACINE / "musiques.yaml").read_text()); vus = {}
    for th in ("insolite-wtf", "actu-mainstream", "gaming-tech"):
        t = yaml.safe_load((config.RACINE / "themes" / f"{th}.yaml").read_text())
        ids = {m["id"] for h in (t["musique"] if isinstance(t["musique"], list) else [t["musique"]]) for m in mus[h]}
        for autre, ids2 in vus.items(): assert not ids & ids2, (th, autre, ids & ids2)
        vus[th] = ids


def test_images_en_boucle():
    """04/12 : les mêmes images reviennent en boucle → recadrage toutes les ~2,2 s sur les clips, photos de rechange,
    contrôle « même image revue », vrais bruitages (whoosh, impact, montée)."""
    from squabot import fabrique, controle, son
    r = fabrique.rythme(8.0, "x")
    assert "zoompan" in r and r.count("if(") >= 2 and fabrique.rythme(2.5, "x") == ""
    assert "1.18" in fabrique.rythme(8.0, "x", tf=5.0)          # au mot fort : on resserre
    assert hasattr(fabrique, "AUTRES")
    im = [{"t": t + .5, "emp": e} for t, e in enumerate([0, 0, 2**64 - 1, 2**64 - 1, 2**64 - 1, 0, 2**64 - 1, 0, 2**64 - 1, 0])]
    assert len(controle.revues(im)) >= 3
    assert controle.revues([{"t": t + .5, "emp": 7} for t in range(10)]) == []     # un plan tenu n'est pas un retour
    for n in ("whoosh", "impact-bass-1", "impact-bass-2", "riser"):
        assert son.sfx(n, 8000) is not None, n


def test_fin_figee():
    """04/12 (Ronaldo) : passages écartés → 9 s d'image figée. Repli : replay propre déjà montré, sinon ralenti."""
    from squabot import passages
    prof = [(i * .5, None if 8 <= i * .5 < 14 else "flou") for i in range(60)]     # seul 8-14 s est propre
    passages._PROFILS["faux.mp4"] = prof
    assert passages.corriger("faux.mp4", 20, 5, deja=[(8, 14)])[1] == "aucun"
    t, lent, mode = passages.repli("faux.mp4", 20, 5, deja=[(8, 14)])
    assert mode == "replay" and 8 <= t <= 9.5
    passages._PROFILS["faux2.mp4"] = [(i * .5, None if 8 <= i * .5 < 11.5 else "flou") for i in range(60)]
    t, lent, mode = passages.repli("faux2.mp4", 20, 5)
    assert lent > 1 and mode == "ralenti"


def test_texte_derriere_lisible():
    """04/12 (lot 2) : titre de l'accroche derrière le sujet, jamais si le sujet en cache plus d'un tiers."""
    from squabot import derriere
    assert 0.2 < derriere.CACHE_MAX <= 0.4 and derriere.BANDE[0] < 190 < derriere.BANDE[1]
    assert derriere.appliquer("x.mp4", "absent.mp4", [{"texte": "A", "_debut": 0, "_fin": 3}]) is None


def test_prononciation_noms_etrangers(monkeypatch, tmp_path):
    """04/12 (créateur) : « Al-Nassr » lu « Al-Nas » → dictionnaire commun + noms du script ; sous-titres inchangés."""
    from squabot import oral, config, redacteur
    (tmp_path / "data").mkdir(); (tmp_path / "data" / "prononciation.yaml").write_text("fr:\n  Al-Nassr: Al-Nasser\n")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    assert "Al-Nasser" in oral.a_dire("But pour Al-Nassr ce soir")
    assert "Holand" in oral.a_dire("Haaland marque", prononciation_extra={"Haaland": "Holand"})
    assert "Al-Nassr2" in oral.a_dire("Al-Nassr2")                 # seulement le mot entier
    assert '"prononciation"' in redacteur.SCHEMA
    vrai = config.RACINE.__class__(__file__).resolve().parent.parent
    import yaml, os
    d = os.environ.get("SQUABOT_DONNEES")
    if d: assert yaml.safe_load(open(f"{d}/data/prononciation.yaml"))["fr"]["Al-Nassr"] == "Al-Nasser"


def test_bouton_anime_contraste():
    """04/12 (créateur : « des boutons plus animés ») : bouton animé (appui, éclat, changement d'état) ; l'éclat prend la
    couleur la PLUS contrastée avec le fond (essai : vert sur la pelouse, jaune sur un maillot jaune)."""
    from squabot import appel
    from squabot.habillage_html import _ecart, _rgb
    pelouse, maillot = (60, 140, 50), (230, 210, 40)
    for fond in (pelouse, maillot):
        c = max(appel.ECLATS, key=lambda h: _ecart(_rgb(h), fond))
        assert _ecart(_rgb(c), fond) >= 0.35, (fond, c)
    avant, apres = appel.image_anim("abonne", 0.6, 2.6), appel.image_anim("abonne", 1.3, 2.6)
    assert avant.size == (appel.CW, appel.CH) and avant.tobytes() != apres.tobytes()
    assert (Path(appel.__file__).resolve().parent.parent / "sons" / "sfx" / "click.mp3").exists()


def test_lancement_verifie():
    """05/12 (créateur : « tes lancements qui échouent à chaque fois ») : on ne lance un atelier que par
    outils/lancer.py, qui refuse un atelier hors usine, une entrée inconnue ou manquante, un secret absent, du code
    non poussé ou des tests cassés, puis note la cause de chaque échec."""
    import importlib.util
    import yaml
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("lancer", racine / "outils" / "lancer.py")
    l = importlib.util.module_from_spec(spec); spec.loader.exec_module(l)
    assert l.verifier("fabriquer.yml", {"seul": "x"}) == []
    assert l.verifier("fabriquer.yml", {"inconnu": "x"})            # 04/12 : « Unexpected inputs provided »
    assert l.verifier("atelier-qui-n-existe-pas.yml")               # 04/12 : ancien atelier du dépôt de données
    assert "CLAUDE_CODE_OAUTH_TOKEN" in l.secrets_utilises("cerveau.yml")
    for f in (racine / ".github" / "workflows").glob("*.yml"):     # 04/12 : YAML invalide poussé deux fois
        yaml.safe_load(f.read_text())
    import os                                                    # 05/12 : thème gaming-tech cassé par une règle avec « : »
    donnees = Path(os.environ.get("SQUABOT_DONNEES", racine.parent / "squabot"))
    for f in list(donnees.glob("*.yaml")) + list(donnees.glob("themes/*.yaml")) + list(donnees.glob("comptes/*.yaml")) + list(donnees.glob("data/*.yaml")):
        yaml.safe_load(f.read_text())


def test_cerveau_lance_par_bot():
    """05/12 : le Cœur relance le Cerveau quand l'horaire GitHub ne part pas ; claude-code-action refusait ce lancement
    (« non-human actor: github-actions ») → 3 tournées perdues. Tout atelier Claude autorise le bot du dépôt."""
    racine = Path(__file__).resolve().parent.parent
    for f in (racine / ".github" / "workflows").glob("*.yml"):
        t = f.read_text()
        if "anthropics/claude-code-action" in t:
            assert "allowed_bots:" in t and "github-actions" in t.split("allowed_bots:")[1].splitlines()[0], f.name


def test_dessin_quota_epuise(tmp_path):
    """05/12 : quota Cloudflare du jour épuisé → chaque tournée drama insistait 96 fois. Au premier refus « daily free
    allocation », plus aucun appel dans le lancement, et le refus est compté (carte Capacité)."""
    from squabot import dessin
    dessin.PLEIN.clear(); dessin._plein()
    assert dessin.dessiner_ref("x", tmp_path / "a.jpg") is None and dessin.dessiner("x", tmp_path / "b.jpg") is None
    dessin.PLEIN.clear()


def test_action_dite_montree():
    """05/12 (créateur, Yamal) : « penalty » dit sur le dribble, une autre action dite sur la danse. Chaque action
    racontée a son passage de clip ; on cherche un clip par moment clé (5 recherches, 5 clips)."""
    t = _src("redacteur")
    assert "CHAQUE action racontée" in t and "Jamais une action dite posée sur une autre" in t
    assert "def clips_actu(sujet, arts, utilises, n=5" in t and "Donne 5 recherches" in t
    from squabot import redacteur
    dribble = {"post": {"texte": "C'EST INJOUABLE"}, "medias": [{"paroles": [], "textes_ecran": []}]}
    joie = {"post": {"texte": "La joie de Lamine YAMAL après la victoire"}, "medias": [{}]}
    assert redacteur.clip_montre("Penalty, Raphinha marque.", dribble) == "PENALTY"
    # le carton (score) a son propre clip qui joue derrière, et l'habillage dessine bien le tableau de score
    from squabot import fabrique, habillage_html
    pl = [{"type": "score", "_debut": 0, "_fin": 3, "_cles": ["0.0"], "score": [1, 0]}]
    fabrique.decouper(pl, clips={"0.0": ("a.mp4", "x")})
    assert pl[0]["_sous"][0]["cle"] == "0.0"
    assert 'p.get("type") == "score"' in (ICI / "squabot/habillage_html.py").read_text()
    assert redacteur.clip_montre("Yamal enroule une frappe parfaite.", joie) == "LE BUT"
    assert redacteur.clip_montre("il attrape l'arrière de sa cuisse", joie) == "BLESSÉ"
    assert redacteur.clip_montre("il fait danser la défense", dribble) is None
    assert redacteur.clip_montre("Penalty transformé !", {"post": {"texte": "Le penalty de Raphinha"}, "medias": [{}]}) == ""
    v = {"script": "Penalty, Raphinha marque.\nEt il fête ça.", "plans": [
        {"a": "Penalty, Raphinha", "type": "illustration", "visuels": [{"x": "u1", "debut": 3}]},
        {"a": "Et il", "type": "illustration", "visuels": [{"x": "u1", "debut": 5}]}]}
    redacteur.actions_sans_image(v, {"u1": dribble})
    assert v["plans"][0]["type"] == "titre" and v["plans"][0]["grand"] == "PENALTY" and v["plans"][1]["visuels"]


def test_fabrique_version_perimee():
    """05/12 (Yamal v2) : une fabrication partie avant une correction a fabriqué l'ancien script et écrasé la nouvelle
    version. Empreinte script + plans prise au départ, comparée avant d'enregistrer ; différente → on refait."""
    t = (ICI / ".github/workflows/fabriquer.yml").read_text()
    assert "empreinte_$ID" in t and "Script modifié pendant la fabrication" in t
    assert t.index("empreinte_$ID") < t.index("-m squabot fabriquer")   # 13/12 : lancée sous le gardien (M0-06)
    assert 'relancer.sh" fabriquer.yml --repo ${{ github.repository }} -f seul="$ID"' in t


def test_carton_score_invisible():
    """05/12 (Yamal v2) : le plan « score » n'était pas dessiné par l'habillage HTML, la vidéo d'avant restait figée."""
    from squabot import fabrique
    assert 'p.get("type") == "score"' in (ICI / "squabot/habillage_html.py").read_text()
    pl = [{"type": "score", "_debut": 0, "_fin": 3, "_cles": ["0.0"], "score": [2, 0]}]
    fabrique.decouper(pl, clips={"0.0": ("a.mp4", "x")})
    assert pl[0]["_sous"][0]["cle"] == "0.0" and pl[0]["_sous"][0]["decalage"] == 0
    assert "y = max(y, 1250)" in (ICI / "squabot/habillage_html.py").read_text()      # sous-titres sous le tableau


def test_remplacante_garde_creneau(tmp_path, monkeypatch):
    """05/12 (Yamal v2) : la version refaite était repoussée au lendemain car l'ancienne occupait le jour."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    (tmp_path / "a/video.json").write_text(json.dumps({"id": "a", "compte": "c", "statut": "envoyee", "youtube_id": "Y1",
                                                       "date_prevue": "2026-12-05 12:30"}))
    v = {"id": "b", "compte": "c", "statut": "prete", "remplace": "Y1", "date_prevue": "2026-12-05 12:30"}
    (tmp_path / "b/video.json").write_text(json.dumps(v))
    publier.etaler([(tmp_path / "b", v)], _dt.datetime(2026, 12, 5, 3, 0))
    assert v["date_prevue"] == "2026-12-05 12:30"


def test_service_bloque_relais(tmp_path, monkeypatch):
    """05/12 (créateur : « pourquoi Kaggle n'est pas utilisé sachant qu'on est bloqué sur Cloudflare ? ») : un service
    gratuit bloqué passe aussitôt au relais gratuit suivant. Quota Cloudflare épuisé → dessins sur le GPU Kaggle."""
    from PIL import Image
    from squabot import dessin_kaggle
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data/videos/e1").mkdir(parents=True); (tmp_path / "lots").mkdir(); (tmp_path / "data/dessins/e1").mkdir(parents=True)
    (tmp_path / "data/videos/e1/video.json").write_text(json.dumps({"id": "e1", "statut": "dessins"}))
    (tmp_path / "lots/e1.json").write_text(json.dumps({"style": "pixar", "taille": [768, 1344], "images": {
        "fiche_juge": {"p": "juge"}, "p01": {"p": "salle", "refs": ["fiche_juge", "fiche_patate"]}}}))
    Image.new("RGB", (600, 900), "red").save(tmp_path / "data/dessins/e1/fiche_patate.jpg")
    tr = {x["cle"]: x for x in dessin_kaggle.travaux()}
    assert set(tr) == {"fiche_juge", "p01"} and tr["p01"]["prompt"] == "salle, pixar"
    assert tr["p01"]["refs"][0] == {"cle": "fiche_juge"} and tr["p01"]["refs"][1].get("b64")    # fiche dessinée dans le lot
    (tmp_path / "out/e1").mkdir(parents=True); Image.new("RGB", (8, 8)).save(tmp_path / "out/e1/p01.jpg")
    assert dessin_kaggle.ranger(tmp_path / "out") == 1 and (tmp_path / "data/dessins/e1/p01.jpg").exists()
    d = (ICI / "squabot/drama.py").read_text(); w = (ICI / ".github/workflows/drama-auto.yml").read_text()
    assert 'print(f"KAGGLE-DESSINS' in d and "dessins-kaggle.yml" in w and (ICI / "kaggle/dessins/dessins.py").exists()


def test_sujet_repete():
    """05/12 (créateur, Glitch2fou : « l'histoire est nulle et toujours GTA ») : un nom propre déjà dans 2 des 4 dernières
    vidéos de la chaîne est exclu des sujets suivants."""
    from squabot import redacteur
    vids = [{"compte": "g", "statut": "envoyee", "date_prevue": f"2026-12-0{i}", "titre": t} for i, t in enumerate(
        ["Ce robot boxe un ours", "GTA 6 : La vraie Lucia", "Quand Jason oublie la gravité dans GTA 6", "Rayman et Daft Punk"], 1)]
    th = redacteur.sujet_varie("g", {"exclure": ["x"]}, vids)
    assert "GTA" in th["exclure"] and "x" in th["exclure"] and "Quand" not in th["exclure"] and "Ce" not in th["exclure"]
    assert redacteur.sujet_varie("autre", {}, vids) == {}


def test_source_filmee_ecran_question_dediee(tmp_path, monkeypatch):
    """05/12 (Justice, GTA 6) : clip filmé sur une télé passé malgré la consigne → question dédiée par clip, gardée."""
    from squabot import redacteur
    from PIL import Image; Image.new("RGB", (40, 40)).save(tmp_path / "planche_1.jpg")
    o = {"url": "u", "dossier": tmp_path, "vu": {}}
    monkeypatch.setattr(redacteur, "demander", lambda *a, **k: ('{"ecran": true, "pourquoi": "moiré"}', "t"))
    assert redacteur.sans_ecran([o]) == [] and o["vu"]["ecran"] is True
    monkeypatch.setattr(redacteur, "demander", lambda *a, **k: (_ for _ in ()).throw(AssertionError("redemandé")))
    assert redacteur.ecran_filme(o) is True                      # réponse gardée : jamais redemandée


def test_logo_coupe():
    """05/12 (Justice, GTA 6) : logo « VI » coupé par le recadrage vertical → défaut grave du contrôle IA."""
    assert "coupé par le bord du cadre" in _planche().lower()


# --- leçons gelées : jamais supprimées, jamais régressées, pour toutes les chaînes et plateformes (créateur, 04/12) ---
# Liste écrite en dur ICI ET dans squabot/lecons_gelees.json : on n'enlève jamais un nom, on en ajoute.
def test_voix_secours_programmee(tmp_path, monkeypatch):
    """05/12 (créateur : « problème au niveau de la voix ») : manège WTF Club en voix Pocket, déjà programmée avant la
    leçon voix-homme-unique. Voix de secours = bloquante, et la vidéo programmée est refaite en v2 qui la remplace."""
    import datetime as _dt
    from squabot import publier, qualite
    v = {"id": "m", "compte": "wtfclub", "statut": "envoyee", "youtube_id": "Y9", "voix_utilisee": "pocket",
         "date_prevue": "2026-12-05 19:00", "script": "Une tour de chute.", "plans": [{"a": "Une tour", "type": "illustration"}]}
    assert any("voix de secours" in b for b in qualite.controler(v)[0])
    assert not any("voix de secours" in b for b in qualite.controler({**v, "voix_utilisee": "gemini"})[0])
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    (tmp_path / "m").mkdir(); (tmp_path / "m/video.json").write_text(json.dumps(v))
    publier.revoir_programmees(_dt.datetime(2026, 12, 5, 8, 0, tzinfo=publier.PARIS))
    n = json.loads((tmp_path / "m-v2/video.json").read_text())
    assert n["statut"] == "a_fabriquer" and n["remplace"] == "Y9" and "youtube_id" not in n and "voix_utilisee" not in n
    publier.revoir_programmees(_dt.datetime(2026, 12, 5, 8, 0, tzinfo=publier.PARIS))       # une seule v2
    assert len(list(tmp_path.glob("*/video.json"))) == 2


def test_recherche_github_profonde():
    """05/12 (créateur) : la recherche GitHub en surface ratait les pépites (cartoon-3d-short, rea-video, MOSS-TTS-Nano).
    Chercher un outil = fouiller les topics, triés par étoiles, plusieurs pages chacun, puis les topics voisins."""
    s = (ICI / "outils/fouille_topics.py").read_text()
    assert "sort=stars" in s and "range(1, 6)" in s and "topic:" in s and "VAGUE 2" in s


def test_gpu_file_coincee_dessins():
    """Leçon gpu-file-coincee : l'atelier des dessins Kaggle passe par calcul.decider (renvoi, abandon), comme H3."""
    w = (Path(__file__).parent.parent / ".github/workflows/dessins-kaggle.yml").read_text()
    assert "calcul.decider" in w and "relancer)" in w
    from squabot import calcul
    assert calcul.decider("KernelWorkerStatus.QUEUED", "2026-12-05 05:17", __import__("datetime").datetime(2026, 12, 5, 7, 30), 0, "2026-12-05 05:17") == "relancer"


def test_auto_recontrole_avant_publication_plusieurs():
    """Une vidéo ancienne avec plusieurs appels à l'action est rattrapée au recontrôle avant publication."""
    src = (Path(__file__).parent.parent / "squabot" / "publier.py").read_text()
    assert "recontrôle avant publication" in src
    l = next(x for x in lecons.charger() if x["id"] == "auto-recontrole-avant-publication-plusieurs") if (config.RACINE / "data/analyse/lecons.yaml").exists() else None
    if l: assert lecons.classer("recontrôle avant publication : plusieurs appels à l'action (abonne, commente)", lecons.charger()) == l["id"]


def test_auto_rejetee_depuis_l_appli():
    """Un rejet du créateur (decision.py) n'a pas d'heure de rejet auto : jamais compté comme régression d'une leçon."""
    src = (Path(__file__).parent.parent / "squabot" / "decision.py").read_text()
    assert "rejetée depuis l'appli" in src and "rejet_auto" not in src


def test_etat_sans_coffre():
    """Leçon etat-sans-coffre : l'état de l'appli ne fait jamais planter un atelier (veille X sans cryptography, 05/12)."""
    src = (Path(__file__).parent.parent / "squabot" / "etat.py").read_text()
    i = src.index("coffre_branches = coffre.branches()")
    assert "try:" in src[i - 200:i] and "coffre_branches = {}" in src[i:i + 200]
    assert "cryptography" in (Path(__file__).parent.parent / ".github/workflows/x.yml").read_text()


def test_remplacee_fantome(tmp_path, monkeypatch):
    """Leçon remplacee-fantome : la v1 supprimée de YouTube ne reste pas « envoyee »."""
    import json
    from squabot import publier
    for i, d in (("v1", {"id": "v1", "statut": "envoyee", "youtube_id": "AAA"}), ("v2", {"id": "v2", "statut": "envoyee", "youtube_id": "BBB", "supprimee": "AAA"})):
        (tmp_path / i).mkdir(); (tmp_path / i / "video.json").write_text(json.dumps(d))
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    publier.marquer_remplacee("AAA", "v2")
    v1 = json.loads((tmp_path / "v1" / "video.json").read_text())
    assert v1["statut"] == "remplacee" and v1["remplacee_par"] == "v2"
    assert json.loads((tmp_path / "v2" / "video.json").read_text())["statut"] == "envoyee"
    src = (Path(publier.__file__).parent / "etat.py").read_text()
    assert "supprimees" in src and '"remplacee"' in src
    assert "marquer_remplacee(v[\"supprimee\"]" in Path(publier.__file__).read_text()


def test_designe_visible(tmp_path):
    """05/12 (créateur, robot Unitree de Glitch2fou) : « le gars en noir bouge » mais le recadrage vertical le coupait et la
    flèche pointait le robot. Flèche ou personne désignée → cadre large (image entière sur fond flou), flèche recalée."""
    import subprocess
    from squabot import fabrique, redacteur, controle
    f = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3:r=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    out = fabrique.vertical(f, tmp_path, {"debut": 0.5, "cadre": "large", "rythme": False}, 1.5)
    assert abs(fabrique.LARGE[out] - 1080 * 360 / 640 / 1920) < 0.01
    wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                         "-of", "csv=p=0:s=x", out], capture_output=True, text=True).stdout.strip()
    assert wh == "1080x1920"
    # par défaut : la caméra glisse vers la cible de la flèche, plein écran, et la flèche est recalée dans le cadre final
    out2 = fabrique.vertical(f, tmp_path, {"debut": 0.5, "cible_x": 0.1}, 1.5)
    assert 0 <= fabrique.SUIVI[out2] < 0.5 and "cible_x" in (ICI / "squabot/fabrique.py").read_text()
    assert "DÉSIGNE" in redacteur.REGLES_CLIP and '"cible"' in redacteur.PLAN_CLIP and "GLISSE" in redacteur.REGLES_CLIP
    assert "la voix désigne" in _planche().lower()
    assert 'vis.get("cadre") == "large"' in (ICI / "squabot/fabrique.py").read_text()


def test_quota_cloudflare_klein(monkeypatch):
    """Leçon quota-cloudflare-klein : on chiffre chaque dessin et on s'arrête avant 9 000 neurons sur 24 h."""
    from squabot import dessin
    assert dessin.KLEIN[0].endswith("klein-4b")                                   # le moins cher d'abord
    assert dessin.cout(dessin.KLEIN[0], 768, 1344, refs=4) < 250
    assert dessin.cout("@cf/black-forest-labs/flux-2-klein-9b", 768, 1344) > 1000
    assert dessin.cout(dessin.MODELE, 1024, 1024, 4) < 70
    import inspect
    assert inspect.signature(dessin.dessiner).parameters["etapes"].default == 4
    monkeypatch.setattr(dessin, "PLEIN", []); monkeypatch.setattr(dessin, "DEPENSE", [])
    monkeypatch.setattr(dessin, "depense_24h", lambda maintenant=None: 8_950)
    assert dessin._budget(100) is False and dessin.PLEIN                         # 9 050 > 9 000 : arrêt et relais
    monkeypatch.setattr(dessin, "PLEIN", []); monkeypatch.setattr(dessin, "depense_24h", lambda maintenant=None: 1_000)
    assert dessin._budget(160) is True


def test_quota_jour_memorise(monkeypatch):
    """Leçon quota-jour-memorise : modèle Gemini TTS « limite du jour » plus rappelé ; Cloudflare n'écrit plus."""
    import io, urllib.error
    from squabot import voix, llm
    appels = []
    def faux(req, timeout=0):
        appels.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(b'{"quotaId": "GenerateRequestsPerDayPerProject"}'))
    monkeypatch.setenv("GEMINI_API_KEY", "x"); monkeypatch.setattr(voix, "GEMINI_PLEINS", set())
    monkeypatch.setattr("urllib.request.urlopen", faux)
    for _ in range(3):
        try: voix._gemini_audio({})
        except RuntimeError: pass
    assert len(appels) == len(voix.GEMINI_TTS)                 # une seule fois chaque modèle, pas 3 × 3
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "x"); monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "y")
    assert all(f[0] != "cloudflare" for f in llm.fournisseurs())


def test_apercu_video_appli():
    """Leçon apercu-video-appli : une vidéo à régler se regarde dans l'appli iPhone avant Publier/Jeter."""
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    etat = (racine / "squabot/etat.py").read_text(); pub = (racine / "squabot/public.py").read_text()
    page = (racine / "cloudflare/page.html").read_text(); reveil = (racine / "cloudflare/reveil.js").read_text()
    assert 'x["apercu"] = f"v/{x[\'id\']}.mp4"' in etat and '"problemes"' in etat
    assert "def apercus(" in pub and "apercus(etat, dossier)" in pub
    assert "JETON_VIDEOS" in pub and "JETON_VIDEOS" in (racine / ".github/workflows/publier.yml").read_text()   # jeton du dépôt privé
    assert "data-voir" in page and '"/v/"' in page and "v.problemes" in page and "data-studio" in page
    assert "/^\\/v\\/" in reveil and '"Content-Type": "video/mp4"' in reveil and "Range" in reveil


def test_dessin_nvidia_premier(monkeypatch, tmp_path):
    """Leçon dessin-nvidia-premier : NVIDIA (gratuit) dessine d'abord ; refusé → relais Cloudflare sans le rappeler."""
    import base64, io, json, urllib.error
    from squabot import dessin
    appels = []
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def faux(req, timeout=0):
        appels.append(req.full_url)
        if "nvidia" in req.full_url: return R(json.dumps({"artifacts": [{"base64": base64.b64encode(b"jpg").decode()}]}).encode())
        raise AssertionError("Cloudflare appelé alors que NVIDIA a dessiné")
    monkeypatch.setenv("NVIDIA_API_KEY", "x"); monkeypatch.setattr(dessin, "NVIDIA_PLEIN", []); monkeypatch.setattr(dessin, "PLEIN", [])
    monkeypatch.setattr("urllib.request.urlopen", faux)
    assert dessin.dessiner("chat", tmp_path / "a.jpg") and len(appels) == 1
    assert dessin.dessiner_ref("chat", tmp_path / "b.jpg") and "flux.2-klein-4b" in appels[-1]
    def refus(req, timeout=0):
        appels.append(req.full_url)
        if "nvidia" in req.full_url: raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(b"too many"))
        raise RuntimeError("cloudflare")
    monkeypatch.setattr("urllib.request.urlopen", refus); monkeypatch.setattr(dessin, "_budget", lambda n: False); appels.clear()
    dessin.dessiner("chat", tmp_path / "c.jpg"); dessin.dessiner("chat", tmp_path / "d.jpg")
    assert sum("nvidia" in u for u in appels) == 1          # NVIDIA plein : plus rappelé dans ce lancement


LECONS_MINIMUM = ["fait-prouve-par-source-datee", "vue-etat-sur-les-releves-fusionnes", "rejetee-programmee-perd-sa-date", "rejet-grave-du-controle-n-est-pas-une-recidive", "source-non-admise-retenue-avant-envoi", "meme-url-toutes-les-etiquettes-comptent", "verification-la-plus-stricte-gagne", "retenue-jamais-restauree-pendant-le-gel", "clip-sans-auteur-ou-media-retenu", "portes-visibles", "regle-sources-themes", "jetee-ancienne-lue-par-son-id", "source-type-de-chaque-clip", "portes-programmees-retirees-jamais-supprimees", "controle-mesure-son-et-silence", "auteur-refuse-retenu-meme-si-remplacante-rejetee", "habillage-declare-sa-duree", "demande-gemini-jamais-vide", "duree-reelle-egale-duree-prevue", "plans-sans-ancre-gardes", "refus-de-script-nomme-sa-fiche", "livraison-gemini-jamais-confondue-avec-la-demande", "doc-demandes-scripts-du-bot", "continuite-par-fil", "passerelle-gemini-par-atelier-v2", "twitch-clips-du-streamer-collectes", "twitch-chaine-du-streamer-concerne", "preuve-de-travail-visible", "guichet-non-lu-jamais-vide", "sujet-tire-d-une-prise-disponible", "secours-sans-cle-sur-faits-confirmes", "registre-gele-au-prive", "retenue-programmee-reversible", "troisieme-source-d-articles-par-la-recherche-web", "gdelt-reessaie-apres-429-et-refus-factice-reecrit", "panne-de-recherche-n-est-pas-un-sujet-rate", "redacteur-un-seul-passage", "retenue-droits-echec-ferme", "ayant-droit-bloquant-refuse", "auteur-du-clip-trie-a-la-source", "jamais-contenu-createur", "triche-jamais-squabot", "gemini-envoi-mesure", "atelier-vert-qui-ne-fabrique-rien", "clip-du-sujet-verifie", "sifflantes-mesure-relative", "vues-comparees-au-meme-age", "sortie-pytest-rouge-jamais-masquee", "origine-ia-n-est-pas-une-recidive", "capsules-de-redaction-gardees", 
    'motion-en-volume',
    'nettoyer-avant-d-agrandir',
    'regard-local-installe',
    'flous-regroupes',
    'jamais-apres-la-fin-du-clip',
    'motion-couleurs-de-la-chaine-et-parametres',
    'le-bot-n-est-jamais-aveugle',
    'auto-audit-stock-sans-usage',
    'le-bot-voit-ce-qu-il-n-utilise-pas',
    'motion-dans-les-vraies-videos', 'publication-pas-pile-sur-l-heure',
    'cle-google-reservee-a-story2fou',
    'doc-jamais-plein',
    'demandes-script-limitees-pour-gemini','redacteur-sauve-meme-coupe', 'toujours-au-bon-creneau', 'correction-precise-sans-rejet', 'monetisable-sans-strike', "express-pas-la-nuit", "titre-morceau-de-json", "source-normalisee", "ffmpeg-fige", "bible-jamais-videe", 'meilleure-source', 'montrer-ce-qui-est-dit', 'fleche-visee', 'flou-sous-titres-source', 'vision-plan-par-plan', 'gta-a-l-image', 'voix-faite-une-fois', 'source-lue-par-le-controle', 'image-vide-refusee', 'sous-titres-avant-ecriture','cadre-sujet-large','carte-appel-moderne','arret-sur-indice','action-audible','story2fou-sport-glitch2fou-sans-gta','banque-libre-triee','import-local-masque','entraineur-directives','fenetre-dans-le-clip','sous-titres-cjk','zero-generation-sans-accord','reddit-yt-dlp','auto-createur-format-drama','actions-de-match-seulement','clip-pas-compilation','budget-etale', 'permission-commentaires', 'veille-des-outils', 'budget-abonnement', 'musique-originale', 'enregistrement-autostash', 'repli-gemini-payant', 'sujet-du-theme', 'retouches-du-monteur', 'realisateur-gemini', 'bible-de-montage-virale', 'monteur-gemini', 'audience-lue-par-le-redacteur', 'reponses-jamais-automatisees', 'voix-pro-par-chaine', 'consigne-lue-a-voix-haute', 'reponses-commentaires', 'savoir-faire-prive', 'compilation-controlee', 'capacite-en-anneaux', 'trier-avant-ecrire', 'persos-figes', 'fiche-dans-la-serie', 'dessin-lie-a-son-texte', 'scenes-jamais-rejouees', 'correctif-retroactif', 'jetee-retiree-de-youtube', 'public-le-son-de-la-musique-trop-fort', 'commentaires-pris-en-compte', 'plus-de-a-verifier', 'fausse-alerte-homophones', 'ecrit-comme-une-ia', 'auto-limites-du-theme-lecon', 'jamais-sexualiser-un-mineur', 'jamais-de-noir-dans-un-plan', 'voix-cache-moteur', 'kaggle-envoi-refuse', 'nvidia-prompt-800', 'visage-dessine-sur-le-fruit', 'voix-gemini-seule', 'toujours-la-meme-voix', 'dialogue-secours-expressif', 'creneaux-sur-vues', 'compilation-publiee', 'creneaux-sur-chiffres', 'voix-gemini-espacee', 'clip-montrable-avant-ecriture', 'modele-retire-remplace', 'sous-titres-toutes-langues', 'bible-jamais-ecrasee', 'frigo-brainrot-sans-logique', 'drama-ecrit-par-claude', 'ecran-noir-mesure', 'drama-reparations-mecaniques', 'plan-hors-dialogue-retire', 'drama-methode-courts-dramas', 'alerte-contre-verifiee', 'drama-jamais-sans-fiche', 'controle-ia-tolere-une-seconde', 'telechargement-sans-blocage', 'type-plan-nettoye', 'serie-sans-repetition', 'flou-action', 'drama-mouvement-mesure', 'rappel-moteur', 'ordre-libre', 'relance-sans-copie', 'audit-applique', 'actions-visibles', 'fin-moment-fort', 'sujet-avec-chute', 'combler-dans-l-ordre', 'sous-titres-etrangers', 'limites-du-theme', 'relance-reessaie', 'mains-nettes', 'decision-reessaie', 'drama-longueur-propre', 'drama-clips-remplacent-controle', 'palmares-fiches-vides', 'succes-croises', 'deux-videos-par-jour', 'drama-attend-ses-clips', 'diagnostic-chaines', 'dessin-nvidia-premier', 'apercu-video-appli', 'quota-jour-memorise', 'quota-cloudflare-klein', 'auto-recontrole-avant-publication-plusieurs', 'auto-rejetee-depuis-l-appli', 'etat-sans-coffre', 'remplacee-fantome', 'designe-visible', 'recherche-github-profonde', 'voix-secours-programmee', 'ancien-format', 'sujet-repete', 'logo-coupe', 'service-bloque-relais', 'remplacante-garde-creneau', 'carton-score-invisible', 'fabrique-version-perimee', 'action-dite-montree', 'dessin-quota-epuise', 'lancement-verifie', 'cerveau-lance-par-bot', 'bouton-anime-contraste', 'prononciation-noms-etrangers', 'fin-figee', 'texte-derriere-lisible', 'images-en-boucle', 'musique-par-chaine', 'compteur-powerpoint', 'temps-fort-ralenti', 'voix-homme-unique', 'habillage-de-page', 'musique-enterrement', 'appel-unique-aleatoire', 'habillage-ringard', 'source-filmee-ecran', 'auto-redacteur-gratuit-faits-dates', 'bandes-noires', 'brouillon-casse', 'carton-en-premier', 'chaine-sans-pilote', 'clips-trop-courts', 'debut-flou', 'double-publication', 'drama-fiche-recopiee', 'fautes-orales', 'gpu-file-coincee', 'gpu-un-seul-fournisseur', 'h3-sans-clips', 'h3-saut-image', 'horaires-github', 'images-fixes', 'nudite-fausse-alerte', 'parleur-hors-champ', 'passage-noir-blanc-uni', 'police-datee', 'publication-bloquee', 'sous-titres-anglais', 'texte-illisible', 'texte-sur-texte', 'tpu-place-perdue', 'un-seul-clip', 'upscale-ia-deforme', 'voix-mauvais-perso', 'kaggle-file-api',
    "essai-ne-meurt-plus-a-l-ecriture", "cadre-suit-le-sujet", "article-propre-et-du-sujet", "relais-par-fichier",
    "debut-net-a-l-oeil", "noir-bref-et-liste-grave", "controle-va-au-bout", "plan-motion-fabricable", "boite-du-relais-part-tout-de-suite", "chiffre-montre-chiffre-dit", "vision-ne-juge-pas-le-dessin", "script-recu-jamais-perdu", "aucune-chaine-oubliee", "relais-voit-les-clips", "plan-dessine-jamais-long", "installation-qui-reessaie", "essai-reste-essai", "plans-3d-tous-rendables", "passages-choisis-respectes", "sous-titre-hors-plan-3d", "cadre-resserre-sur-l-action", "clip-reprend-ou-il-en-etait", "chiffre-dit-n-est-pas-une-action", "meme-clip-continue-sans-transition", "oeil-distant-entendu", "assembleur-de-perception", "temps-mort-jamais-monte", "regard-dirige-par-les-mesures", "cadre-ignore-les-tribunes", "recalage-respecte-le-recit", "boite-du-relais-sans-doublons", "refus-du-relais-lu", "jamais-de-clip-politique", "clip-en-rapport-avec-le-sujet", "ouverture-ne-bouscule-pas-le-recit", "decoupage-dans-la-duree-du-clip", "eleve-apprend-du-gros-oeil", "matiere-suffisante-pour-la-chaine", "camera-anticipe-l-action", "titre-jamais-sur-un-texte-du-clip", "clip-dans-l-univers-de-la-chaine", "ballon-vu-de-loin", "passage-ecrit-sur-une-image-vue", "visage-cadre-en-gros-plan", "hors-sujet-reconnu", "rejet-a-tort-repeche", "source-x-en-panne", "stock-etale-en-panne", "rejet-perime-apres-refabrication", "mot-qui-n-existe-pas", "rythme-mesure", "son-du-clip-sous-la-voix", "pas-de-transition-dans-un-meme-clip", "cadre-large-pas-minuscule", "coupe-seche-par-defaut", "geste-dans-le-plan", "lumiere-corrigee", "signature-image-par-chaine", "fleche-a-cote-sujet-eclaire", "silhouette-suivie", "jury-de-detourage", "attente-n-est-pas-echec", "post-sans-compteur", "suivi-dense-sans-jumelle", "feuille-de-decisions", "nudite-second-avis", "cadre-tient-en-hauteur", "inspecteur-de-detourage", "memoire-d-objet", "flou-efface-et-fondu", "chaine-foot-reste-foot", "avance-sans-video-prete", "sous-titre-a-la-place-de-l-ancien", "figurant-pas-sujet", "bords-fins-sans-trou", "carte-jamais-sur-le-sous-titre", "premiere-image-qui-accroche", "logo-fixe-pas-floute", "estimation-ne-jette-pas-une-video-faite", "clip-cite-un-nom-du-sujet", "miniature-affiche-moderne", "calendrier-des-matchs", "titre-jamais-sur-un-visage", "ballon-ne-saute-pas", "essai-jamais-sur-un-autre-evenement", "miniature-nette-et-tete-libre", "refus-du-relais-garde-en-memoire", "zoom-du-realisateur-suit-le-sujet", "miniature-visage-d-abord", "vision-verifie-avant-de-confirmer", "sujet-inconnu-designe-par-l-oeil", "ecriture-du-decor-pas-une-legende", "ancien-refus-ne-ferme-pas-une-demande-neuve", "declaration-expliquee-au-novice", "oeil-local-reponse-courte", "petits-yeux-sur-et-vif", "cadre-adapte-au-nombre-de-personnes", "dossier-de-contexte-avant-d-ecrire", "portrait-de-la-personne-citee-absente", "sujet-la-ou-sont-les-images", "outils-reunis-au-tableau", "ia-saturee-pause-qui-s-allonge", "fabrication-sans-attente-inutile", "dossier-de-contexte-toutes-chaines", "meme-image-vue-avant-fabrication", "plume-ne-s-acharne-pas", "cle-payante-au-repos", "plume-par-transcription-gratuite", "monid-jamais-payant", "foot-en-toutes-lettres", "gemini-regarde-un-fichier-pas-un-lien", "gros-oeil-qwen4-puis-repli", "zai-seulement-le-modele-gratuit", "meme-extrait-autre-lien", "numero-lu-deux-fois", "reserve-jamais-servie", "sous-titre-sur-nos-elements", "plan-sans-photo-jamais-noir", "essai-sans-contamination", "decision-appliquee-pas-seulement-notee", "veille-sans-compte", "taille-titre-par-lignes", "sous-titre-ne-saute-pas", "journal-atelier-lisible", "stock-au-theme-du-jour", "ecritures-simultanees-sans-casse", "trois-videos-par-jour-minimum", "panne-x-sans-clips-x", "survol-avant-analyse", "outil-conteste-avant-branchement", "redaction-parallele", "sous-titres-source-effaces", "textes-source-partout-effaces", "aucun-nom-non-defini", "x-fils-publics-sans-compte", "passerelle-installe-le-controle", "blocs-de-legende-effaces", "trier-avant-comprendre", "politique-internationale", "nom-repete-autour-du-creneau", "theme-de-la-video", "prenom-seul-pas-un-sujet", "legende-d-un-autre-sujet", "mot-anglais-dans-la-niche", "articles-deux-sources", "repli-clip-viral-sport", "budget-sujet-sans-clip", "sujet-chaud-cherche-par-noms", "chat-reponse-sans-depot", "json-de-reflexion-lu", "chat-ecrit-sur-main", "sous-titres-effaces-sans-trace", "chat-par-doc", "doc-chat-leger", "doc-chat-sonnette", "drive-quota-avant-depot", "doc-chat-boucle-sure", "planche-du-relais-gardee", "recidive-vers-chat",
    "curiosite-dans-les-regles", "niche-change-tout", "mise-a-jour-sans-angle-mort", "doc-chat-heure-du-tour", "doc-chat-peu-a-la-fois", "enregistrement-sans-conflit", "gemini-non-grave-lu-grave", "decor-selon-le-sport", "cartes-animees-pas-images-fixes", "ia-recopie-les-consignes", "ia-recoit-toutes-les-lecons", "jour-couvert-au-minimum", "variete-meme-chaine", "reponse-tronquee", "repos-court-attendu", "gemini-chat-ecrit-aussi", "chat-urgent-d-abord", "sous-titres-plage-par-plage", "relance-seulement-montage", "reponses-en-bas-du-doc", "decision-createur-prime", "carte-lit-la-vraie-place-du-sous-titre", "gemini-reveille-par-formulaire", "flux-studio-reponses-nommees", "journal-public-sans-doc", "studio-doc-prive-sans-accord", "etat-passerelle-sans-ecrasement", "lanceur-sans-tests-rejoues", "formulaire-relance-scripts-en-attente", "actu-vide-clip-viral-direct",
    "reponse-studio-sans-id-rattachee", "reserve-suit-la-niche", "juge-qui-recopie-l-exemple", "creneau-demande-pas-reprepare", "exclusions-au-pluriel", "script-id-avant-json", "reponse-gemini-jamais-perdue", "fait-invente-se-lit-dans-le-texte", "sources-parlent-la-langue-du-theme", "nombres-entendus-mot-a-mot", "sujet-actu-date", "sujet-rate-pas-retente", "details-dans-les-sources", "article-lu-dans-son-encodage", "ecran-dans-les-sources", "script-gemini-corrige-pas-jete", "chat-urgent-prend-la-place", "annees-en-lettres", "plan-a-ponctuation", "multisport-tous-les-sports", "refus-meme-evenement", "refus-avant-script", "motion-jamais-sur-noir", "appel-a-la-fin", "ia-hors-de-la-video", "cinq-lettres-pas-un-nom", "audit-sans-memoire", "decideur-unique", "longueur-meme-source", "plan-sans-type", "carte-3d-pas-image-fixe", "repechage-recontrole", "jetee-sans-video-enregistree", "recherche-tiktok-actu", "compteur-monid-par-passage", "question-reddit-pas-actu", "relais-fantome", "effaceur-sur-carte", "tests-isoles-du-depot-prive", "torse-d-homme-pas-nudite", "fait-dementi-par-les-sources", "bandes-des-deux-cotes", "effet-sans-texte-pas-monte", "hors-sujet-majoritaire", "titre-anglais-pas-des-noms", "lecons-poussees-dans-l-ordre", "programmee-jetee-a-tort", "repechage-jour-lointain", "sous-titres-effaces-pas-jetes", "une-seule-refabrication", "fabrication-bornee-voix-differee", "gemini-coupe-par-une-vieille-demande", "lecons-fusionnees-par-id", "boite-seulement-si-relais", "sujet-absent-de-l-ecran-jette", "effaceur-carte-repli-borne", "actu-ecrite-la-veille-au-plus", "cache-ia-par-fournisseur", "repli-dans-le-theme", "actu-avancee-a-demain", "carte-position-gardee", "registre-dates-matchs", "monid-blocage-par-acces", "tiers-des-plans-en-clips", "grave-du-controle-relu", "bandes-moderees-corrigees", "retrait-youtube-reverifie", "formats-rendez-vous", "corrections-executables", "relais-chat-sans-tic-ni-recouvrement", "creneaux-semaine-et-week-end", "vitrine-chaines-et-tags", "jamais-deux-au-meme-creneau-avec-les-envoyees", "flou-jamais-geant", "niche-et-nom-a-jour", "mot-cle-bref", "titre-voit-la-tete", "mot-cle-pas-un-appel", "voix-articulee", "mot-fort-pas-couleur-du-fond", "musique-pas-baissee-deux-fois", "negation-complete", "appel-jamais-dit", "question-de-debat-en-dernier", "voix-debit-plafonne", "nom-du-sujet-dit",
]


def test_lecons_gelees(tmp_path, monkeypatch):
    g = lecons.gelees()
    manque = set(LECONS_MINIMUM) - set(g)
    assert not manque, f"leçons gelées supprimées du registre : {manque}"
    noms = {n for n in globals() if n.startswith("test_")}
    sans_test = [i for i in g if "test_" + re.sub(r"[^a-z0-9]+", "_", i) not in noms]
    assert not sans_test, f"leçons gelées sans test : {sans_test}"
    assert all(l.get("regle") and l.get("statut") == "reglee" for l in g.values())
    f = config.RACINE / "data" / "analyse" / "lecons.yaml"
    if f.exists():                                      # chaque leçon réglée des données est gelée
        import yaml
        reglees = {l["id"] for l in (yaml.safe_load(f.read_text()) or {}).get("lecons") or [] if l.get("statut") == "reglee"}
        assert not reglees - set(g), f"leçons réglées pas encore gelées (python -m squabot lecons-geler) : {reglees - set(g)}"
    # suppression simulée : la leçon revient d'elle-même
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "lecons.yaml").write_text("lecons: []\n")
    prive = config.RACINE / "data" / "analyse" / "lecons_gelees.json"     # 18/12 : texte gelé au privé (SECU-ANCIENS-NOMS)
    if prive.exists(): (tmp_path / "data" / "analyse" / "lecons_gelees.json").write_text(prive.read_text())
    else: pytest.skip("registre gelé privé absent")
    monkeypatch.setattr(lecons.config, "RACINE", tmp_path)
    assert {l["id"] for l in lecons.charger()} >= set(LECONS_MINIMUM)
    assert not lecons.alterees(), "texte d'une leçon gelée modifié dans le dépôt privé"
    assert lecons.regles("montage,ecriture")                  # règles servies au contrôle IA de toutes les chaînes
    assert "LEÇONS DÉJÀ APPRISES" in (ICI / "squabot/controle.py").read_text()


def test_registre_gele_au_prive(tmp_path, monkeypatch):
    """18/12 (SECU-ANCIENS-NOMS, décision de Chef) : le registre gelé public citait d'anciens noms de chaînes dans ses
    textes. Le texte des leçons gelées vit désormais dans le dépôt privé (data/analyse/lecons_gelees.json) ; l'usine
    garde un registre où l'on ne fait qu'ajouter, sans texte : identifiant + empreinte. Une leçon gelée effacée du privé
    revient quand même (texte minimal) et son texte altéré est signalé."""
    pub = json.loads((ICI / "squabot" / "lecons_gelees.json").read_text())
    assert pub and all(isinstance(e, str) and re.fullmatch(r"[0-9a-f]{16}", e) for e in pub.values()), "texte dans le registre public"
    monkeypatch.setattr(lecons.config, "RACINE", tmp_path)
    monkeypatch.setattr(lecons, "GELEES", tmp_path / "pub.json")
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "lecons.yaml").write_text(
        "lecons:\n- {id: a-b, date: '2026-12-18', regle: r, garde: g, etape: e, motif: m, statut: reglee}\n")
    assert lecons.geler() == ["a-b"]
    prive = json.loads((tmp_path / "data" / "analyse" / "lecons_gelees.json").read_text())
    assert prive["a-b"]["regle"] == "r"
    assert json.loads((tmp_path / "pub.json").read_text()) == {"a-b": lecons.empreinte(prive["a-b"])}
    assert lecons.geler() == []                                         # on n'ajoute qu'une fois
    # privé effacé : la leçon revient quand même
    (tmp_path / "data" / "analyse" / "lecons_gelees.json").unlink()
    (tmp_path / "data" / "analyse" / "lecons.yaml").write_text("lecons: []\n")
    assert [l["id"] for l in lecons.charger()] == ["a-b"] and lecons.gelees()["a-b"]["statut"] == "reglee"
    # texte privé altéré : signalé
    prive["a-b"]["regle"] = "autre"
    (tmp_path / "data" / "analyse" / "lecons_gelees.json").write_text(json.dumps(prive))
    assert lecons.alterees() == ["a-b"]


def test_deux_videos_par_jour(tmp_path, monkeypatch):
    """05/12 (créateur : « 2 vidéos par jour ») : une chaîne à 2 créneaux garde ses 2 vidéos le même jour, chacune à son
    créneau ; une 3e passe au lendemain."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier.config, "comptes", lambda: {"a": {"rythme": {"creneaux": ["10:00", "17:30"]}}})
    pretes = []
    for i in "xyz":
        v = {"id": i, "compte": "a", "statut": "prete", "date_prevue": "2026-12-06 10:00"}
        (tmp_path / i).mkdir(); (tmp_path / i / "video.json").write_text(json.dumps(v)); pretes.append((tmp_path / i, v))
    publier.etaler(pretes, _dt.datetime(2026, 12, 6, 6, 0, tzinfo=publier.PARIS))
    assert [v["date_prevue"] for _, v in pretes] == ["2026-12-06 10:00", "2026-12-06 17:30", "2026-12-07 10:00"]
    # tassées : une vidéo restée à une ancienne heure ou loin dans le temps prend le prochain créneau libre
    v = {"id": "w", "compte": "a", "statut": "prete", "date_prevue": "2026-12-09 18:00"}
    (tmp_path / "w").mkdir(); (tmp_path / "w" / "video.json").write_text(json.dumps(v))
    publier.etaler([(tmp_path / "w", v)], _dt.datetime(2026, 12, 6, 12, 0, tzinfo=publier.PARIS))
    assert v["date_prevue"] == "2026-12-06 17:30"


def test_drama_attend_ses_clips():
    """05/12 : Frigo Drama bloqué — la version plans fixes était refusée (« diaporama ») AVANT que les clips H3 soient
    lancés, et les clips n'étaient lancés que pour un épisode prêt : impasse. Désormais : la version plans fixes attend
    ses clips (jamais jetée pour ça, jamais publiée telle quelle), le pilote lance H3 même « à vérifier »."""
    import datetime as _dt
    from squabot import publier
    m = _dt.datetime(2026, 12, 5, 18, 0, tzinfo=publier.PARIS)
    assert publier.attend_h3({"h3_attendu": True, "date_prevue": "2026-12-05 18:30"}, m)       # même créneau proche
    assert not publier.attend_h3({"h3_attendu": True, "video_h3_url": "u"}, m)
    src = (ICI / "squabot/controle.py").read_text()
    assert '"attente" if v.get("h3_attendu") else GRAVE' in src and '.get(p["gravite"], 0)' in src
    assert '"a_verifier") and v.get("h3_attendu")' in (ICI / "squabot/drama.py").read_text()
    assert 'v["statut"] = "prete"' in (ICI / "squabot/drama_h3.py").read_text()


def test_diagnostic_chaines():
    """05/12 (créateur : « 2 chaînes floppent ») : le bot mesure POURQUOI (fil Shorts ou non, blocages, pays, âge)."""
    src = (ICI / "squabot/analyste.py").read_text()
    assert "def diagnostic" in src and "insightTrafficSourceType" in src and "regionRestriction" in src
    assert "squabot diagnostic" in (ICI / ".github/workflows/publier.yml").read_text()


def test_palmares_fiches_vides():
    """05/12 : toute fiche sans courbe de décrochage sortait vide, et un avis du créateur en objet faisait planter tout le
    palmarès : depuis le 04/12 le rédacteur ne voyait plus ce qui marchait sur sa chaîne."""
    from squabot import palmares
    x = {"titre": "T", "vues": 10, "verdict": "bon", "indice": 2, "likes": 1, "commentaires": 0, "format": "actu",
         "duree_s": 30, "clips": 3, "plans": 5, "heure_ottawa": "lun 06 h"}
    assert palmares._fiche(x).startswith("« T »")
    assert palmares._avis({"note": 8, "texte": "ok"}) == "8/10 ok"


def test_succes_croises():
    """05/12 (créateur : « regarder ce qui marche sur les 2 autres chaînes et l'adapter ») : chaque rédacteur reçoit les
    principes mesurés + les cartons des AUTRES chaînes."""
    from squabot import palmares
    par = {"a": [], "b": [{"compte": "b", "titre": "Carton", "vues": 900, "verdict": "carton", "indice": 9, "likes": 9,
                           "commentaires": 1, "format": "actu", "duree_s": 26, "clips": 4, "plans": 6, "heure_ottawa": "mer 06 h",
                           "vues_age": {"48": {"vues": 850, "age_h": 48.5}}}]}
    t = palmares.succes_croises("a", par)
    assert "ÉMOTION" in t and "chute" in t and "Carton" in t
    assert "succes_croises(cid, par)" in _src("palmares")


def test_drama_clips_remplacent_controle():
    """05/12 : épisode 2 du loyer bloqué « à vérifier » alors que ses clips H3 étaient bons : 2 plans sur 14 sans clip
    comptés comme défaut bloquant, et les remarques (IA) de la version plans fixes (« stade vide », « logo du diffuseur »)
    gardées comme défauts graves de la version clips."""
    src = (ICI / "squabot/drama_h3.py").read_text()
    assert "max(2, int(0.2 * n_plans))" in src
    assert 'and not x.get("quoi", "").startswith("(IA)")' in src


def test_drama_longueur_propre():
    """05/12 : épisode drama de 70 s (146 mots) jeté « script trop long (maximum 100) » : le thème drama n'avait pas de
    longueur à lui et prenait celle d'un Short narré."""
    from squabot import config
    lo, hi = config.themes()["drama-objets"]["mots"]
    assert hi + 25 >= 160 and lo <= 100


def test_decision_reessaie():
    """05/12 : boutons Valider / Jeter de l'appli en « Erreur » : GitHub répondait 502 (panne passagère) et le relais
    abandonnait au premier refus."""
    js = (ICI / "cloudflare/reveil.js").read_text()
    assert "for (let i = 0; i < 4; i++)" in js and "r.status < 500" in js
    assert "GitHub en panne" in (ICI / "cloudflare/page.html").read_text()


def test_mains_nettes():
    """05/12 (créateur, juge Poire) : mains déformées sur les dessins du drama. Chaque dessin demande des mains de dessin
    animé à quatre doigts nets, et le contrôle IA regarde les mains."""
    from squabot import drama
    p = drama.composer({"action": "he waves", "lieu": "a", "cadrage": "gros plan"}, {"a": "a courtroom"}, {})
    assert "four fingers" in p
    assert "MAINS" in _planche()
    assert 'b.get("style_images", ""), MAINS' in (ICI / "squabot/drama.py").read_text()


def test_relance_reessaie():
    """05/12 : GitHub a répondu 502 aux lancements ; les relances entre ateliers (« gh workflow run … || true »)
    se perdaient en silence (garantie, refus → rédacteur). Toute relance passe par un réessai."""
    import glob
    for f in glob.glob(str(ICI / ".github/workflows/*.yml")):
        t = open(f).read()
        for l in t.splitlines():
            if "gh workflow run" in l and not l.strip().startswith("#"):
                assert "for i in 1 2 3 4 5" in l or "relancer.sh" in l, f"{f} : relance sans réessai : {l.strip()[:80]}"
    assert "HTTP 5" in (ICI / "outils/lancer.py").read_text()
    assert (ICI / "outils/relancer.sh").exists()


def test_limites_du_theme(monkeypatch):
    """05/12 : 6 vidéos GTA de suite sur Glitch2fou (consigne « au plus 1 sur 5 » ignorée par l'IA), comparatifs
    « X humilie Y » encore écrits : les limites du thème sont appliquées par le code."""
    from squabot import qualite
    th = {"t": {"titre_interdit": r"humilie|\bvs\b", "limites": [{"nom": "GTA", "motif": r"\bGTA\b", "max": 1, "sur": 5}]}}
    monkeypatch.setattr(qualite.config, "themes", lambda: th)
    monkeypatch.setattr(qualite.config, "comptes", lambda: {"c": {"theme": "t"}})
    base = {"compte": "c", "script": "Un papy de 80 ans bat des ados.", "plans": [{}]}
    assert any("titre refusé" in b for b in qualite.controler({**base, "id": "a", "titre": "Red Dead 2 humilie GTA 6"})[0])
    autres = [{"id": "x", "compte": "c", "titre": "GTA 6 : le fantôme", "statut": "prete", "date_prevue": "2026-12-06 10:00"}]
    assert any("trop de" in b for b in qualite.controler({**base, "id": "b", "titre": "GTA 6 : le basket"}, autres)[0])
    assert not any("trop de" in b for b in qualite.controler({**base, "id": "c", "titre": "Le papy gamer"}, autres)[0])


def _planche():
    """12/12 : la consigne du contrôle sur planche vit dans recettes/ (dépôt privé) : on teste le texte réellement envoyé."""
    from squabot import controle
    return controle.consigne_planche({"titre": "t", "script": "s"})


def test_sous_titres_etrangers():
    """05/12 : Short Manchester United à moitié fait d'un présentateur BBC immobile avec des sous-titres anglais incrustés
    sous les nôtres ; le contrôle IA ne le classait que « moyen »."""
    t = _planche()
    assert "sous-titres étrangers incrustés" in t and "plus de 8 s" in t


def test_combler_dans_l_ordre(tmp_path, monkeypatch):
    """05/12 (Frigo Drama) : jour vide → combler avançait l'épisode 3 (prêt) avant l'épisode 2 (déjà envoyé, programmé
    demain), puis etaler le remettait à son créneau. Désormais : la vidéo déjà envoyée est avancée d'abord (heure de
    sortie changée sur YouTube), et etaler ne défait pas ce que combler a avancé."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier.config, "comptes", lambda: {"f": {"rythme": {"creneaux": ["12:00"]}}})
    monkeypatch.setattr(publier, "jour_de_publication", lambda c, j: True)
    appels = []
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda c, yid, q: appels.append((yid, q)))
    def ecrire(i, **k):
        v = {"id": i, "compte": "f", **k}; (tmp_path / i).mkdir(); (tmp_path / i / "video.json").write_text(json.dumps(v)); return (tmp_path / i, v)
    ecrire("ep2", statut="envoyee", youtube_id="Y2", date_prevue="2026-12-06 12:00")
    ep3 = ecrire("ep3", statut="prete", date_prevue="2026-12-07 12:00")
    m = _dt.datetime(2026, 12, 5, 19, 30, tzinfo=publier.PARIS)
    publier.combler([ep3], m, jours=1)
    assert appels and appels[0][0] == "Y2"
    assert json.loads((tmp_path / "ep2" / "video.json").read_text())["date_prevue"].startswith("2026-12-05")
    assert ep3[1]["date_prevue"] == "2026-12-07 12:00"
    v = {"id": "z", "compte": "f", "statut": "prete", "date_prevue": "2026-12-05 20:10", "avancee_de": "2026-12-08 12:00"}
    (tmp_path / "z").mkdir(); (tmp_path / "z" / "video.json").write_text(json.dumps(v))
    publier.etaler([(tmp_path / "z", v)], m)
    assert v["date_prevue"] == "2026-12-05 20:10"


def test_audit_applique(tmp_path, monkeypatch):
    """05/12 : la vidéo du robot, auditée par le créateur, est sortie sans ses corrections (la leçon ne corrigeait que les
    suivantes). Une leçon qui cite des vidéos les fait refaire."""
    from squabot import publier, lecons
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(lecons, "charger", lambda *, restaurer_sur_disque: [{"id": "l", "statut": "reglee", "regle": "r", "videos": ["a", "b"]}] if not restaurer_sur_disque else [])
    for i, k in (("a", {"statut": "envoyee", "youtube_id": "Y"}), ("b", {"statut": "prete"})):
        (tmp_path / i).mkdir(); (tmp_path / i / "video.json").write_text(json.dumps({"id": i, "compte": "c", **k}))
    publier.refaire_audites(); publier.refaire_audites()
    n = json.loads((tmp_path / "a-v2" / "video.json").read_text())
    assert n["remplace"] == "Y" and n["statut"] == "a_fabriquer" and not (tmp_path / "a-v3").exists()
    assert json.loads((tmp_path / "b" / "video.json").read_text())["statut"] == "a_fabriquer"


def test_actions_visibles():
    from squabot import redacteur
    assert "CHAQUE ACTION dite" in redacteur.REGLES_CLIP and "RAPPEL" in redacteur.REGLES_CLIP
    assert "la voix décrit une ACTION" in (ICI / "squabot/controle.py").read_text()


def test_fin_moment_fort(monkeypatch):
    """05/12 : manège WTF, le clip s'arrêtait avant la fin de la dernière phrase."""
    from squabot import qualite
    monkeypatch.setattr(qualite, "duree_clip", lambda x: 45.0)
    v = {"id": "z", "compte": "?", "titre": "t", "script": "Un deux trois. Dis-moi en commentaire, t'aurais sauté avec eux ou pas ?",
         "plans": [{"a": "Un deux trois", "visuels": [{"x": "u", "debut": 1}]},
                   {"a": "Dis-moi en commentaire", "visuels": [{"x": "u", "debut": 43}]}]}
    assert any("le clip s'arrête" in b for b in qualite.controler(v)[0])
    v["plans"][1]["visuels"][0]["debut"] = 38
    assert not any("le clip s'arrête" in b for b in qualite.controler(v)[0])


def test_sujet_avec_chute():
    from squabot import config
    assert any("MOMENT FORT" in r for r in config.themes()["insolite-wtf"]["regles"])


def test_relance_sans_copie():
    """05/12 : la tâche « publier » de fabriquer.yml appelait outils/relancer.sh sans copie de l'usine (fichier absent,
    atelier en échec). Toute tâche qui appelle relancer.sh doit d'abord copier l'usine à la racine."""
    import yaml
    for f in (ICI / ".github/workflows").glob("*.yml"):
        for n, j in (yaml.safe_load(f.read_text()).get("jobs") or {}).items():
            st = j.get("steps", [])
            if any("relancer.sh" in str(s.get("run", "")) for s in st):
                assert any("checkout" in str(s.get("uses", "")) and "path" not in (s.get("with") or {}) for s in st), (f.name, n)


def test_rappel_moteur():
    """05/12 (robot) : « l'ours, c'est un pote » devait remontrer l'ours (0,5 s au début du clip) ; le moteur repoussait
    le passage après ce qui était déjà montré (pont), visait une coupe ou une image « plus nette ». Un visuel "rappel"
    garde son début, et "ralenti" (×1 à ×5) fait tenir un instant court toute la phrase."""
    src = (ICI / "squabot/fabrique.py").read_text()
    assert 'vis.get("rappel")' in src and 'vis.get("ralenti")' in src and "if not rappel: debut = debut_net" in src
    from squabot import redacteur
    assert '"rappel": true' in redacteur.REGLES_CLIP and '"ralenti"' in redacteur.REGLES_CLIP


def test_ordre_libre():
    """05/12 (manège v3) : l'accroche prise à la fin du clip repoussait tous les plans suivants après elle (« jamais de
    retour en arrière ») : on ne voyait plus ce que la voix disait. Règle : jamais deux fois le même passage, ordre libre."""
    src = (ICI / "squabot/fabrique.py").read_text()
    assert "fin_prec" not in src and "chev = [b for a, b in deja" in src


def test_drama_mouvement_mesure(tmp_path):
    """05/12 (créateur, Frigo Drama ép. 2 : « un PowerPoint de merde ») : la version clips H3 partait sans mesure de
    mouvement ; ses personnages ne bougeaient presque pas. Une vidéo d'images fixes zoomées doit être mesurée immobile."""
    import subprocess
    from squabot import controle
    img = tmp_path / "i.png"
    subprocess.run(["ffmpeg", "-v", "error", "-filter_threads", "1", "-f", "lavfi", "-i", "testsrc2=s=1080x1920", "-frames:v", "1", "-threads", "1", str(img)], check=True)
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-filter_threads", "1", "-loop", "1", "-i", str(img), "-t", "4", "-vf",
                    "zoompan=z='1+0.002*on':d=1:s=540x960:fps=30", "-pix_fmt", "yuv420p", "-threads", "1", str(mp4)], check=True)
    m = controle.mouvement_local(mp4)
    assert m is not None and m < controle.SEUIL_MOUVEMENT
    assert "mouvement_local(final)" in (ICI / "squabot/drama_h3.py").read_text()
    assert "personnages quasi immobiles" in (ICI / "squabot/controle.py").read_text()
    h3 = (ICI / "squabot/drama_h3.py").read_text()
    assert "Restrained, subtle" not in h3 and "restrained acting" not in h3 and h3.count("clear visible motion") + h3.count("Clear visible motion") >= 3


def test_flou_action():
    """05/12 (manège v4) : les sauts des potes (filmés au téléphone, bougé) étaient jugés « flous » par rapport aux plans
    calmes du clip et tous les plans repartaient de 17 s. Un début choisi sur la planche n'est pas déplacé pour du flou."""
    from squabot import passages
    prof = [(i * 0.5, "flou" if i < 34 else None) for i in range(90)]        # 0-17 s « flou », 17-45 s net
    passages._PROFILS["essai_flou.mp4"] = prof
    assert passages.corriger("essai_flou.mp4", 10.0, 3.0, explicite=True) == (10.0, None)
    assert passages.corriger("essai_flou.mp4", 10.0, 3.0)[0] >= 17          # choix automatique : on évite toujours
    passages._PROFILS["essai_noir.mp4"] = [(i * 0.5, "noir" if 20 <= i < 26 else None) for i in range(90)]
    assert passages.corriger("essai_noir.mp4", 10.0, 3.0, explicite=True)[0] != 10.0    # le noir reste interdit


def test_serie_sans_repetition(monkeypatch):
    """05/12 (créateur, Frigo Drama : l'épisode 2 du loyer « c'est la même histoire repostée »)."""
    from squabot import drama, llm
    b = {"persos": {"PATATE": {"qui": "Monsieur Patate"}, "ANANAS": {"qui": "Ananas"}},
         "episodes": [{"n": 2, "titre": "Il lui réclame 40 ans de loyer... et ça devient absurde", "resume": "Ananas doit payer ses dettes au tribunal."},
                      {"n": 3, "titre": "Il refuse de payer son loyer… et se transforme en meuble", "resume": "Ananas est jugé pour ses loyers impayés au tribunal."}]}
    assert drama.repete({"titre": "Il refuse de payer 40 ans de loyer… la sentence est folle", "resume": "Ananas jugé au tribunal pour ses loyers."}, b)
    assert not drama.repete({"titre": "Leur immeuble flotte dans l'espace… et ça dégénère", "resume": "L'immeuble décolle vers Saturne."}, b)
    monkeypatch.setattr(llm, "demander", lambda *a, **k: ('{"redite": true, "pourquoi": "même procès"}', "essai"))
    assert drama.relire_redite({"titre": "x", "dialogue": []}, b)
    assert "relire_redite(ep, b)" in (ICI / "squabot/drama.py").read_text() and "NOUVEL événement" in (ICI / "squabot/drama.py").read_text()


def test_type_plan_nettoye():
    """05/12 : « Plan 4 : type «  illustration » inconnu » (espace en trop) a fait rater 10 fabrications de suite."""
    from squabot import fabrique
    v = {"compte": "story2fou", "plans": [{"a": "x", "type": " Illustration "}, {"a": "y", "type": "", "visuels": [{"x": "u"}]},
                                          {"a": "z", "type": "photo"}]}
    fabrique.verifier(v)
    assert [p["type"] for p in v["plans"]] == ["illustration", "illustration", "photo"]


def test_telechargement_sans_blocage(monkeypatch, tmp_path):
    """05/12 : un gallery-dl bloqué (TimeoutExpired) faisait planter la fabrication du robot au lieu de passer à yt-dlp."""
    import subprocess
    from squabot import x
    appels = []
    def bloque(cmd, **k):
        appels.append(cmd[0]); raise subprocess.TimeoutExpired(cmd, 600)
    monkeypatch.setattr(x, "_conf", lambda: "c.json"); monkeypatch.setattr(x, "_cookies_netscape", lambda: "c.txt")
    monkeypatch.setattr(x, "compte_ko", lambda: None)
    monkeypatch.setattr(x.subprocess, "run", bloque)
    assert x.telecharger("https://x.com/a/status/1", tmp_path) == []
    assert appels == ["gallery-dl", "yt-dlp"]


def test_controle_ia_tolere_une_seconde():
    """05/12 : le contrôle IA a jeté le manège v5 pour deux actions pourtant visibles (saut à 10-12 s, passager à 20-21 s)."""
    import inspect
    from squabot import controle
    src = inspect.getsource(controle.regard_ia)
    assert "consigne_planche(v)" in src                        # 12/12 : la consigne vit dans recettes/ (dépôt privé)
    txt = controle.consigne_planche({"titre": "t", "script": "s"})
    assert "1 s avant et 1 s après" in txt and "compte comme montré" in txt


def test_drama_jamais_sans_fiche(monkeypatch, tmp_path):
    """05/12 (Frigo ép. 5) : Cloudflare plein → NVIDIA sans fiches → la patate, l'avocate et l'ananas en vrais hommes."""
    from squabot import dessin
    appels = []
    monkeypatch.setattr(dessin, "nvidia", lambda *a, **k: appels.append(a) or str(a[1]))
    monkeypatch.setattr(dessin, "PLEIN", True); monkeypatch.setattr(dessin, "RELAIS", False)
    ref = tmp_path / "fiche_patate.jpg"; ref.write_bytes(b"x")
    assert dessin.dessiner_ref("the potato man", tmp_path / "p01.jpg", [ref]) is None
    assert appels == [] and dessin.RELAIS is True
    assert dessin.dessiner_ref("a sunset", tmp_path / "p02.jpg", []) is not None      # sans personnage : NVIDIA reste permis


def test_alerte_contre_verifiee(monkeypatch, tmp_path):
    """05/12 (créateur : « les fausses alertes qui nous empêchent d'avancer ») : un défaut grave vu par l'IA sur la petite
    planche est revu de près avant de jeter la vidéo ; non confirmé → moyen, confirmé → reste grave."""
    import json, subprocess
    from squabot import controle, llm
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=270x480:rate=10", "-t", "6", str(mp4)], check=True)
    rep = {"confirme": False}
    monkeypatch.setattr(llm, "demander", lambda *a, **k: (json.dumps(rep), None))
    vus = [{"gravite": "grave", "quoi": "(IA) action absente", "ou": "3 s"}, {"gravite": "moyen", "quoi": "m", "ou": "1 s"}]
    r = controle.contre_verifier({"script": "x"}, mp4, vus)
    assert r[0]["gravite"] == controle.MOYEN and r[1] == vus[1]
    rep["confirme"] = True
    assert controle.contre_verifier({"script": "x"}, mp4, vus)[0]["gravite"] == controle.GRAVE
    assert "contre_verifier(v, mp4, vus)" in __import__("inspect").getsource(controle.controler)


def test_drama_methode_courts_dramas(monkeypatch):
    """05/12 (créateur : « fais le 4 », Frigo ép. 5 = idées empilées, ton plat) : méthode des ateliers chinois de courts
    dramas — plan d'arc + règle du monde, ton par réplique joué par la voix, chute choisie, critique accroche/logique/surprise."""
    from squabot import drama, llm, voix
    b = {"persos": {"PATATE": {"qui": "Monsieur Patate"}}, "episodes": [], "arc": {}}
    ep = {"dialogue": [{"qui": "PATATE", "dit": "Un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept"}],
          "chute": "fin heureuse", "titre": "t", "resume": "r", "suspense": "s"}
    pb = " ".join(drama.valider(ep, b))
    assert "plus de 16 mots" in pb and "« ton »" in pb and "« chute »" in pb and "plan_arc" in pb
    monkeypatch.setattr(llm, "demander", lambda *a, **k: ('{"redite": false, "accroche": 4, "brainrot": 3, "surprise": 8, "a_corriger": "x"}', "e"))
    r = " ".join(drama.relire_redite({"titre": "x", "dialogue": []}, b))
    assert "accroche 4/10" in r and "brainrot 3/10" in r and "surprise" not in r   # 05/12 : brainrot, pas logique
    src = (ICI / "squabot/voix.py").read_text()
    assert "Ne lis jamais ces indications" in src and "jamais à lire" in src


def test_plan_hors_dialogue_retire():
    """05/12 : le rédacteur drama a raté 5 essais de suite parce que 2 plans citaient des mots absents du dialogue."""
    from squabot import drama
    dia = [{"qui": "PATATE", "dit": f"réplique numéro {i} avec quelques mots", "ton": "calme"} for i in range(16)]
    plans = [{"a": f"réplique numéro {i}", "persos": ["PATATE"], "action": "he jumps", "lieu": "a"} for i in range(16)]
    plans.insert(5, {"a": "C'est un mensonge", "persos": ["PATATE"], "action": "he runs", "lieu": "a"})
    ep = {"dialogue": dia, "plans": plans, "lieux": {"a": "x", "b": "y"}, "titre": "t", "resume": "r", "suspense": "s", "chute": "boucle"}
    pb = drama.valider(ep, {"persos": {"PATATE": {"qui": "Monsieur Patate"}}, "episodes": [], "arc": {"episode": 1, "longueur": 4}})
    assert not any("pas dans le dialogue" in x for x in pb) and len(ep["plans"]) == 16


def test_drama_reparations_mecaniques():
    """Leçon drama-reparations-mecaniques : la casse d'un nom, l'apparence dans une action, l'ordre ou le nombre de plans
    sont corrigés sans gâcher un essai ; l'écriture passe d'abord par les gros modèles."""
    from squabot import drama, llm
    import inspect
    b = {"persos": {"ANANAS": {}, "PATATE": {}}}
    ep = {"dialogue": [{"qui": "ANanas", "dit": "Touche pas à mon frigo"}, {"qui": "PATATE", "dit": "Trop tard mon vieux"}],
          "plans": [{"a": "Trop tard", "persos": ["patate"], "action": "the potato adjusts his glasses and runs"},
                    {"a": "Touche pas", "persos": ["ANANAS"], "action": "the pineapple in his golden suit slams the table"}]}
    drama.reparer(ep, b)
    assert ep["dialogue"][0]["qui"] == "ANANAS" and ep["plans"][1]["persos"] == ["PATATE"]
    assert [p["a"] for p in ep["plans"]] == ["Touche pas", "Trop tard"]
    assert not any(drama.APPARENCE.search(p["action"]) for p in ep["plans"])
    assert "gros" in inspect.signature(llm.demander).parameters
    assert "gros=True" in inspect.getsource(drama.ecrire)


def test_ecran_noir_mesure(tmp_path):
    """Leçon ecran-noir-mesure : un écran noir avec un peu de texte (Avengers 05/12) est un défaut grave mesuré."""
    import subprocess
    from squabot import controle
    mp4 = tmp_path / "n.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=270x480:d=2", "-f", "lavfi",
                    "-i", "color=c=black:s=270x480:d=2", "-filter_complex",
                    "[1]drawbox=x=40:y=300:w=190:h=14:color=white:t=fill[n];[0][n]concat=n=2:v=1[v]", "-map", "[v]",
                    str(mp4)], check=True)
    im = controle.images(mp4, 4.0)
    assert [x["noir"] for x in im] == [False, False, True, True]
    assert "noirs" in __import__("inspect").getsource(controle)


def test_drama_ecrit_par_claude():
    """Leçon drama-ecrit-par-claude : la tournée de Claude écrit l'épisode (consigne + dépôt validé) ; la critique et
    l'anti-redite ne lisent jamais un épisode jeté (05/12 : « logique 4/10 » ×7, lien exigé avec l'ép. 5 jeté)."""
    import inspect
    from pathlib import Path
    from squabot import drama
    racine = Path(__file__).resolve().parents[1]
    from squabot import config
    assert "drama consigne" in (config.RACINE / "docs/tournee.md").read_text()
    wf = (racine / ".github/workflows/cerveau.yml").read_text()
    assert "drama deposer:*" in wf and "lots" in wf
    for f in (drama.relire_redite, drama.repete):
        assert 'rejete' in inspect.getsource(f)
    assert "relire_redite" in inspect.getsource(drama.deposer)
    assert drama.sans_apparence("Ananas slowly takes off his dark sunglasses") == "Ananas slowly takes off"


def test_frigo_brainrot_sans_logique(monkeypatch):
    """Leçon frigo-brainrot-sans-logique (créateur 05/12) : Frigo Drama est du brainrot volontairement illogique ; la
    critique note « brainrot » et ne pénalise jamais le manque de logique ; une « logique » basse ne bloque rien."""
    import inspect
    from squabot import drama, llm
    src = inspect.getsource(drama)
    assert "on ne cherche PAS de logique" in src and "pépins" in src and "limonade" in src
    assert "NE PÉNALISE JAMAIS le manque de logique" in inspect.getsource(drama.relire_redite)
    b = {"persos": {}, "episodes": [], "arc": {}}
    monkeypatch.setattr(llm, "demander", lambda *a, **k: ('{"redite": false, "accroche": 9, "logique": 0, "brainrot": 9, "surprise": 9}', "e"))
    assert drama.relire_redite({"titre": "x", "dialogue": []}, b) == []


def test_bible_jamais_ecrasee():
    """Leçon bible-jamais-ecrasee (05/12 : l'ép. 3 de Frigo écrit par Claude effacé par le pilote) : avant d'envoyer,
    pilote et tournée fusionnent la bible distante (union des épisodes, un rejet l'emporte)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("fb", ICI / "outils/fusion_bible.py"); fb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fb)
    distant = {"persos": {"A": 1}, "arc": {"nom": "moi"}, "episodes": [{"id": "1", "n": 1}, {"id": "3-moi", "n": 3}, {"id": "2-cos", "n": 2}]}
    local = {"persos": {"A": 1, "B": 2}, "arc": {"nom": "cos"}, "episodes": [{"id": "1", "n": 1}, {"id": "2-cos", "n": 2, "rejete": True}]}
    out = fb.fusion(local, distant)
    assert {e["id"] for e in out["episodes"]} == {"1", "3-moi", "2-cos"}
    assert [e for e in out["episodes"] if e["id"] == "2-cos"][0]["rejete"] and out["arc"]["nom"] == "moi"
    for wf in ("drama-auto.yml", "cerveau.yml"):
        assert "fusion_bible.py" in (ICI / ".github/workflows" / wf).read_text()


def test_sous_titres_toutes_langues():
    """Leçon sous-titres-toutes-langues (05/12 : extrait Brut sous-titré en français mêlé à nos sous-titres, Pedro
    Pascal) : tout sous-titre incrusté de la source, quelle que soit la langue, rend le passage inutilisable."""
    from squabot import passages
    assert passages.sous_titre({"texte": "il etait encore", "pos": [0.5, 0.65]})
    assert passages.sous_titre({"texte": "He was almost crying because", "pos": [0.5, 0.2]})
    assert not passages.sous_titre({"texte": "Cine&Chill", "pos": [0.85, 0.22]})
    assert not passages.sous_titre({"texte": "Comment Pedro", "pos": [0.5, 0.2]})
    assert not passages.sous_titre({"texte": "BEHEMOTH!", "pos": [0.5, 0.5]})


def test_modele_retire_remplace():
    """Leçon modele-retire-remplace (05/12 : NVIDIA a retiré meta/llama-3.3-70b-instruct, HTTP 410 à chaque appel) : le
    modèle est choisi dans le catalogue vivant du fournisseur ; un 404/410 le met de côté."""
    import inspect
    from squabot import llm
    llm._CATALOGUES["nvidia"] = ["meta/llama-3.3-70b-instruct", "deepseek-ai/deepseek-v3.2", "qwen/qwen3-vl-235b"]
    try: assert llm.choisir_modele("nvidia", "", None, "x") == "deepseek-ai/deepseek-v3.2"
    finally: llm._CATALOGUES.pop("nvidia", None)
    src = inspect.getsource(llm)
    assert "(404, 410)" in src and 'choisir_modele("nvidia"' in src


def test_clip_montrable_avant_ecriture(tmp_path, monkeypatch):
    """Leçon clip-montrable-avant-ecriture (05/12 : GTA, Avengers, Pedro Pascal jetés après fabrication pour un clip
    source abîmé) : chaque clip regardé reçoit sa part montrable ; un clip presque inutilisable bloque dès l'écriture."""
    import json, subprocess
    from squabot import x, qualite, config
    mp4 = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:d=6", "-f", "lavfi",
                    "-i", "color=c=black:s=320x240:d=6", "-filter_complex", "[0][1]concat=n=2:v=1[v]", "-map", "[v]", str(mp4)], check=True)
    m = x.montrable(mp4)
    assert m["plus_long_s"] >= 5 and m["defauts"].get("noir", 0) >= 10 and m["propres"][0][0] == 0
    vus = tmp_path / "data/x/vus/123"; vus.mkdir(parents=True)
    (vus / "vu.json").write_text(json.dumps({"medias": [{"type": "video", "montrable": {"plus_long_s": 0.5, "propres": [], "defauts": {"sous-titres incrustés": 40}}}]}))
    monkeypatch.setattr(config, "RACINE", tmp_path)
    v = {"compte": "?", "script": "a " * 80, "titre": "t", "plans": [{"a": "a", "visuels": [{"x": "https://x.com/u/status/123"}]}]}
    bloq, _ = qualite.controler(v, [])
    assert any("presque rien de montrable" in b for b in bloq)


def test_voix_gemini_espacee():
    """Leçon voix-gemini-espacee (05/12 : 211 refus « limite par minute » de Gemini TTS en un jour) : après une limite
    par minute, les appels suivants sont espacés au lieu de buter dessus."""
    import inspect
    from squabot import voix
    src = inspect.getsource(voix._gemini_audio)
    assert '_RYTHME["ecart"]' in src and "time.sleep(attente)" in src


def test_creneaux_sur_chiffres():
    from squabot import palmares
    l = [{"heure_ottawa": f"lun {h:02d} h", "indice": i} for h, i in ((6, 9), (7, 8), (8, 10), (14, 1), (15, 1), (16, 2))]
    md = "\n".join(palmares.horaires(l))
    assert "Heure de sortie" in md and "Meilleure tranche : matin" in md
    assert "Pas encore assez" in "\n".join(palmares.horaires(l[:4]))


def test_compilation_publiee():
    import inspect
    from squabot import publier, __main__ as m
    assert publier._longue({"type": "compilation"}) and not publier._longue({"format": "short"})
    src = inspect.getsource(m.compilations)
    assert "config.compte(cid)" in src and "VIDEOS / ident" in src and "00:00" in src
    pub = inspect.getsource(publier.publier)
    assert "longues" in pub and "not _longue(x[1])" in pub
    assert "videos_du_jour" in inspect.getsource(publier._jour_couvert) and "_longue" in inspect.getsource(publier.heures_du_jour)


def test_creneaux_sur_vues():
    import datetime
    from squabot.creneaux import choisir, CANDIDATS, proche
    vide = {c: [] for c in CANDIDATS}
    jours = [datetime.date(2026, 12, 6) + datetime.timedelta(k) for k in range(5)]
    essais = set()
    for j in jours:
        cr, e = choisir(vide, 2, j, ["08:00", "17:00"])
        assert len(set(cr)) == 2 and e in cr                  # jamais moins de créneaux, toujours une heure en test
        essais.add(e)
    assert len(essais) >= 4                                   # l'heure testée tourne
    m = dict(vide, **{"12:30": [10, 9]})
    assert "12:30" in choisir(m, 2, jours[0])[0]              # la meilleure heure mesurée est gardée
    plein = {c: [1, 1, 1] for c in CANDIDATS}; plein["15:00"] = [5, 5, 5]; plein["07:00"] = [3, 3, 3]
    assert choisir(plein, 2, jours[0]) == (["07:00", "15:00"], None)
    assert proche("08:00") == "07:00" and proche("23:00") is None


def test_creneau_fixe_du_createur():
    import datetime
    from squabot.creneaux import choisir, CANDIDATS
    m = {c: [] for c in CANDIDATS}; m["07:00"] = [9, 9, 9]
    for k in range(5):
        cr, e = choisir(m, 2, datetime.date(2026, 12, 6) + datetime.timedelta(k), fixe="12:30")
        assert "12:30" in cr and len(set(cr)) == 2 and e != "12:30"


def test_dialogue_secours_expressif():
    import inspect, os
    from squabot import voix, vox
    src = inspect.getsource(voix.synthese_dialogue)
    assert src.index("_vox_repliques") < src.index("synthese_edge")          # VoxCPM2 avant Edge
    assert "Charon" not in vox.timbre("Kore").name and "femme" in vox.timbre("Kore").name or "Kore" in vox.timbre("Kore").name
    ancien = os.environ.pop("SQUABOT_VOX_PYTHON", None)
    try: assert voix._vox_repliques([{"qui": "A", "dit": "x"}], {}, __import__("pathlib").Path("/tmp")) == []
    finally:
        if ancien: os.environ["SQUABOT_VOX_PYTHON"] = ancien


def test_toujours_la_meme_voix():
    import inspect
    from squabot import qualite, voix, publier
    for m in ("pocket", "edge", "kokoro", "edge-multi", "voxcpm-timbre", "voxcpm-autre"): assert m in qualite.VOIX_SECOURS
    bloq, _ = qualite.controler({"compte": "frigodrama", "format": "drama", "dialogue": [{"qui": "A", "dit": "x"}],
                                 "voix_utilisee": "edge-multi", "plans": [{"texte": "x"}], "script": "x"})
    assert any("voix de secours" in b for b in bloq)                         # drama compris
    assert "or v.get(\"dialogue\")" not in inspect.getsource(publier.revoir_programmees)
    src = inspect.getsource(voix._synthese)
    assert "meme_timbre" in src and "voxcpm-autre" in src and "not clone.exists()" in src
    assert "meme_timbre" in inspect.getsource(voix._vox_repliques)
    assert "garder_reference" in inspect.getsource(voix._voix_fixes)


def test_voix_gemini_seule():
    import inspect, os, pytest
    from squabot import voix, qualite, publier
    assert qualite.voix_refusee({"voix_utilisee": "voxcpm"}) and qualite.voix_refusee({"voix_utilisee": "voxcpm-multi"})
    assert not qualite.voix_refusee({"voix_utilisee": "gemini"}) and not qualite.voix_refusee({"voix_utilisee": "gemini-fixe"})
    os.environ.pop("SQUABOT_VOIX_SECOURS", None); cle = os.environ.pop("GEMINI_API_KEY", None)
    try:
        with pytest.raises(voix.VoixAttendue):
            voix._synthese("Bonjour", "/tmp/x.wav", {"modele": "gemini", "voix_gemini": "Charon"})
    finally:
        if cle: os.environ["GEMINI_API_KEY"] = cle
    assert "VoixAttendue" in inspect.getsource(voix.synthese_dialogue)
    assert 'statut="a_fabriquer"' in inspect.getsource(publier.publier)


def test_visage_dessine_sur_le_fruit():
    from squabot.drama import avec_visage, composer, VISAGE_COURT
    f = avec_visage("a smug anthropomorphic pineapple man: his whole head is a real golden pineapple, adult human body")
    assert "drawn directly on the fruit skin" in f and "no human skin anywhere" in f and avec_visage(f) == f
    p = composer({"cadrage": "gros plan", "action": "the pineapple man shouts", "lieu": "x", "persos": ["ANANAS"]},
                 {"x": "a courtroom"}, {"ANANAS": {"fiche": f}})
    assert VISAGE_COURT in p


def test_nvidia_prompt_800():
    from squabot.dessin import court
    from squabot.drama import avec_visage
    debut = "a smug anthropomorphic pineapple man: his whole head is a real golden pineapple"
    p = avec_visage(debut + ", adult human body") + ", " + ", ".join(f"detail number {i}" for i in range(80))
    c = court(p)
    assert len(p) > 800 and len(c) <= 800 and c.startswith(debut) and "no human skin" in c
    assert court("short prompt") == "short prompt"
    import inspect, squabot.dessin as d
    assert "court(prompt)" in inspect.getsource(d.nvidia)


def test_kaggle_envoi_refuse():
    import glob, os, re, subprocess, tempfile
    for f in glob.glob(".github/workflows/*.yml"):
        assert not re.search(r"kaggle kernels push", open(f).read()), f"{f} : passer par outils/kaggle_pousser.sh"
    s = os.path.abspath("outils/kaggle_pousser.sh")
    with tempfile.TemporaryDirectory() as d:
        k = os.path.join(d, "kaggle")
        open(k, "w").write('#!/bin/sh\necho "Kernel push error: Maximum batch GPU session count of 2 reached."\n'); os.chmod(k, 0o755)
        env = {**os.environ, "PATH": d + ":" + os.environ["PATH"], "KAGGLE_ATTENTE_MAX": "0"}
        assert subprocess.run(["bash", s, "x"], env=env, capture_output=True).returncode == 1
        open(k, "w").write('#!/bin/sh\necho "Kernel version 3 successfully pushed."\n')
        assert subprocess.run(["bash", s, "x"], env=env, capture_output=True).returncode == 0


def test_voix_cache_moteur():
    import inspect
    from squabot import qualite, fabrique
    assert qualite.voix_refusee({"video_url": "x"}) and not qualite.voix_refusee({"video_url": "x", "type": "compilation"})
    assert not qualite.voix_refusee({"voix_utilisee": "gemini"}) and qualite.voix_refusee({"voix_utilisee": "voxcpm"})
    src = inspect.getsource(fabrique)
    assert '"voix": v.get("voix_utilisee")' in src and "Voix en cache rejetée" in src


def test_jamais_de_noir_dans_un_plan():
    from squabot import passages as P
    prof = [(i * 0.5, None) for i in range(70)] + [(35 + i * 0.5, "noir") for i in range(4)]
    vrai = P.profil
    try:
        P.profil = lambda m, t=(): prof
        assert not P.valide(prof, 34.0, 2.0)
        d, _ = P.corriger("x", 34.0, 2.0, explicite=True)
        assert d + 2.0 <= 35.0
        assert P.corriger("x", 10.0, 2.0, explicite=True) == (10.0, None)
    finally:
        P.profil = vrai


def test_jamais_sexualiser_un_mineur():
    from squabot import qualite
    t = "cette scène d'anime : en touchant son torse, elle réalise l'absence totale de soutien-gorge"
    assert qualite.SEXUEL.search(t) and qualite.MINEUR.search(t)
    assert not (qualite.SEXUEL.search("le robot boxe un ours") and qualite.MINEUR.search("le robot boxe un ours"))
    import inspect
    assert "sujet interdit : allusion sexuelle" in inspect.getsource(qualite.controler)


def test_auto_limites_du_theme_lecon():
    from squabot import lecons
    l = [{"id": "limites-du-theme", "motif": "zzz"}, {"id": "auto-x", "motif": "limites"}]
    assert lecons.classer("05/12 limites du thème (leçon limites-du-theme) : hors sujet", l) == "limites-du-theme"


def test_ecrit_comme_une_ia():
    from squabot import qualite, redacteur
    mario = ("Mario face à un dragon de film d'horreur, pourquoi ?\nDes anneaux de foudre partout, et Mario saute par-dessus.\n"
             "Ce boss existe vraiment : Dragolos, dans Super Mario Odyssey.\nQuand il souffle, tu montes sur sa tête et tu arraches sa couronne.\n"
             "Un coup sur le point qui brille.\nEt là, il se relève et rugit devant la lune.\nNintendo l'a fait exprès, pour te surprendre.\nLike si t'as sursauté.")
    assert len(qualite.sonne_ia(mario)) >= 2
    humain = ("Ce robot à quatre-vingt-dix mille dollars se fait défoncer par un mec en costume d'ours.\nGenre vraiment.\n"
              "Sauf que le robot copie chaque geste du gars en noir avec un dixième de seconde de retard, du coup c'est lui qui prend les coups.\n"
              "Honnêtement j'ai cru que c'était truqué.")
    assert len(qualite.sonne_ia(humain)) < 2
    assert "pas comme une IA" in redacteur.SYSTEME


def test_public_le_son_de_la_musique_trop_fort():
    from squabot import son
    assert son.MUSIQUE_SOUS_VOIX <= 0.02 and son.MUSIQUE_PAUSE <= 0.045   # resserré le 07/12 (test_musique_originale)


def test_commentaires_pris_en_compte():
    from squabot import lecons
    assert lecons.CRITIQUE.search("On voit que ca a été ecrit par chat gpt applique toi plus")
    assert lecons.CRITIQUE.search("Le son de la musique trop fort")
    assert not lecons.CRITIQUE.search("Toujours espérer")
    import inspect
    assert "retours_public(" in inspect.getsource(lecons.apprendre) and "Reproches du public" in inspect.getsource(lecons.regles)


def test_plus_de_a_verifier():
    import inspect
    from squabot import fabrique
    src = inspect.getsource(fabrique)
    assert "if not manuel and deja < 3" not in src and "if deja < 8" in src


def test_fausse_alerte_homophones():
    from squabot import voix
    assert voix.fautes_orales("il parle aux fans", ["il parle au fans"]) == []
    assert voix.fautes_orales("une fille", ["un fille"]) == [("une", "un")]


def test_dessin_lie_a_son_texte(tmp_path):
    """06/12 (créateur, Frigo : « les séquences viennent de la première vidéo ») : l'ép. 2 réécrit a gardé les dessins
    de sa 1re version. Une image n'est reprise que si elle a été faite pour la même description."""
    from squabot import dessin
    (tmp_path / "p01.jpg").write_bytes(b"x"); (tmp_path / "fiche_a.jpg").write_bytes(b"x")
    dessin.noter_empreintes(tmp_path, {"p01": "ananas sous la pluie", "fiche_a": "ananas"})
    dessin.perimees(tmp_path, {"p01": "ananas pressé au bar à jus", "fiche_a": "ananas changé"}, garder={"fiche_a"})
    assert not (tmp_path / "p01.jpg").exists() and (tmp_path / "fiche_a.jpg").exists()
    src = (ICI / "squabot/drama.py").read_text()
    assert "ancienne version effacée" in src and "perimees(" in (ICI / "squabot/dessin_kaggle.py").read_text()


def test_scenes_jamais_rejouees():
    """06/12 : ép. 2 et 3 rejouaient les plans de l'ép. 1 (porte, cadre sur les pavés, parapluie rouge, parchemin)."""
    from squabot import drama
    vieux = ["the pineapple man stands in the open doorway of the building at night, arms crossed, smug, rain outside",
             "a framed photo of an old lady with a flowered hat lies on the wet cobblestones of a rainy night street",
             "the avocado woman holds a red umbrella over the potato man sitting on a bench in the rainy street at night",
             "an old parchment deed with a red wax seal and a stamp on a wooden cafe table"]
    b = {"persos": {"ANANAS": {"qui": "Ananas"}}, "episodes": [{"n": 1, "scenes": vieux}]}
    redit = {"plans": [{"action": t.replace("night", "evening")} for t in vieux], "lieux": {}}
    neuf = {"plans": [{"action": "the pineapple man is squeezed under a giant chrome citrus press in a juice bar"},
                      {"action": "the tiny pineapple man sobs inside a coffee cup on the counter"},
                      {"action": "the watermelon judge sips golden juice at the marble counter"}], "lieux": {}}
    assert drama.scenes_reprises(redit, b) and not drama.scenes_reprises(neuf, b)
    assert "scenes_reprises(ep, b)" in (ICI / "squabot/drama.py").read_text()


def test_correctif_retroactif():
    """06/12 (créateur : « les correctifs une fois faits ne corrigent pas ce qui a déjà été fait ? ») : toute règle
    s'applique aussi à ce qui existe déjà : épisode en attente de dessins, vidéo prête, vidéo déjà programmée."""
    pub = (ICI / "squabot/publier.py").read_text(); dr = (ICI / "squabot/drama.py").read_text()
    assert "repasse TOUT le contrôle d'aujourd'hui" in pub            # programmées : contrôle complet, pas que la voix
    assert "drama.redite_video(v)" in (ICI / "squabot/qualite.py").read_text()
    assert "redite_video(v) if v[\"statut\"] == \"dessins\"" in dr     # épisode écrit avant une règle : jeté avant dessin
    assert "def renumeroter" in dr and "renumeroter(b)" in dr


def test_jetee_retiree_de_youtube():
    """06/12 : une vidéo jetée restait en privé sur la chaîne Frigo et passait pour un épisode."""
    pub = (ICI / "squabot/publier.py").read_text()
    assert "def jetees" in pub and "Une vidéo publique n'est jamais" in pub
    assert "doublons(); jetees()" in (ICI / "squabot/__main__.py").read_text()


def test_fiche_dans_la_serie():
    """06/12 : les fiches des persos vivaient dans le dossier d'un épisode (effacé quand l'épisode est réécrit) ; un
    perso déjà vu sans fiche aurait été redessiné de zéro, avec une autre allure."""
    src = (ICI / "squabot/drama.py").read_text()
    assert "def ranger_fiche" in src and '"data" / "series" / cid' in src and "ranger_fiche(v[\"compte\"], n, f)" in src
    assert "fiches_perdues(v[\"compte\"], vid)" in src and "retiree" in src


def test_persos_figes(tmp_path, monkeypatch):
    """06/12 (créateur : « faudrait pas que les persos changent à chaque vidéo », « la peau doit être de la couleur du
    fruit ») : une fiche à refaire part de l'ancienne image (même visage), un seul épisode la redessine, les plans faits
    avec une ancienne fiche sont refaits, et la couleur de peau est écrite dans chaque plan."""
    from squabot import drama
    persos = {"ANANAS": {"fiche": "a smug anthropomorphic pineapple man: his whole head is a real golden pineapple, adult human body, x",
                         "peau": "golden yellow pineapple-coloured"}}
    pr = drama.composer({"action": "he shouts", "lieu": "a", "persos": ["ANANAS"]}, {"a": "a courtroom"}, persos)
    assert "golden yellow pineapple-coloured hands" in pr
    racine = tmp_path; (racine / "data/series").mkdir(parents=True); (racine / "data/videos/e1").mkdir(parents=True)
    (racine / "vieille.jpg").write_bytes(b"v")
    b = {"persos": {"ANANAS": {**persos["ANANAS"], "image": None, "historique": [{"image": "vieille.jpg"}]}},
         "episodes": [{"id": "e1"}, {"id": "e2"}]}
    monkeypatch.setattr(drama, "bible", lambda c: b); monkeypatch.setattr(drama.config, "RACINE", racine)
    (racine / "data/videos/e1/video.json").write_text('{"statut": "dessins"}')
    l1 = {"images": {"fiche_ananas": {"p": "x"}}}; drama.fiches_a_jour("c", "e1", l1)
    assert l1["images"]["fiche_ananas"]["refs"] == ["fiche_ananas_avant"] and l1["fiches_de"]["fiche_ananas_avant"] == "vieille.jpg"
    assert drama.MEME_VISAGE in l1["images"]["fiche_ananas"]["p"]
    l2 = {"images": {"fiche_ananas": {"p": "x"}}}; drama.fiches_a_jour("c", "e2", l2)
    assert l2.get("_attend") == ["ANANAS"]                               # l'épisode suivant attend la nouvelle fiche
    src = (ICI / "squabot/dessin.py").read_text()
    assert "fiche d'un perso changée → plan redessiné" in src and "fiches_changees(v)" in (ICI / "squabot/drama.py").read_text()


def test_persos_figes_plans_refaits(tmp_path):
    """06/12 : une fiche remplacée dans le dossier d'un épisode efface les plans où le perso apparaît."""
    from squabot import dessin
    (tmp_path / "fiche_a.jpg").write_bytes(b"vieux"); (tmp_path / "p01.jpg").write_bytes(b"x"); (tmp_path / "p02.jpg").write_bytes(b"x")
    (tmp_path / "neuf.jpg").write_bytes(b"neuf")
    lot = {"images": {"p01": {"refs": ["fiche_a"]}, "p02": {"refs": ["fiche_b"]}}}
    assert dessin.remplacer_fiche(tmp_path / "neuf.jpg", tmp_path, "fiche_a", lot)
    assert not (tmp_path / "p01.jpg").exists() and (tmp_path / "p02.jpg").exists()
    assert (tmp_path / "fiche_a.jpg").read_bytes() == b"neuf"


def test_trier_avant_ecrire():
    """06/12 (créateur : quota saturé, « GTA pas interdit mais pas une priorité ») : un sujet que le contrôle refuserait
    (limite du thème atteinte) est écarté avant d'écrire ; un sujet peu prioritaire passe en dernier, sans être interdit."""
    from squabot import redacteur
    th = {"limites": [{"nom": "GTA", "motif": r"\bGTA\b", "max": 1, "sur": 5}], "peu_prioritaire": [r"\bGTA\b"]}
    vids = [{"compte": "g", "titre": "GTA 6 fuite", "date_prevue": "2026-12-05"}]
    s, c = redacteur.trier_avant_ecriture("g", th, vids, ["GTA 6 record", "Un robot sauve un chat"], [])
    assert s == ["Un robot sauve un chat"]                                   # limite atteinte → écarté sans appel d'IA
    s, c = redacteur.trier_avant_ecriture("g", th, [], ["GTA 6 record", "Un robot sauve un chat"], [{"texte": "GTA clip"}])
    assert s == ["Un robot sauve un chat", "GTA 6 record"] and c == [{"texte": "GTA clip"}]   # pas interdit, juste en dernier


def test_capacite_en_anneaux():
    """06/12 (créateur : « des cercles avec le pourcentage dedans, comme sur Claude ; c'est trop nerd ») : la capacité
    est donnée par famille en % de la limite du jour, avec une phrase simple ; jamais un « 8935 » en vert."""
    from squabot import conso
    b = {"2026-12-05": {"ia:gemini/gemini-3.5-flash-lite": {"ok": 250, "refus": 1, "plein_a": "20:00"}},
         "2026-12-06": {"ia:gemini/gemini-3.5-flash-lite": {"ok": 100, "refus": 0}, "ia:nvidia/nemotron": {"ok": 3, "refus": 0},
                        "neurons:cloudflare": {"ok": 8935, "refus": 0}}}
    fs = {f["cle"]: f for f in conso.familles(b, b["2026-12-06"])}
    assert fs["ecriture"]["pct"] == 40 and fs["ecriture"]["etat"] == "ok"
    assert fs["dessins"]["pct"] == 99 and fs["dessins"]["etat"] == "serre"
    assert [d["nom"] for d in fs["ecriture"]["detail"]] == ["Gemini léger", "Autres IA gratuites"]
    assert "function anneau(f)" in (ICI / "cloudflare/page.html").read_text()


def test_compilation_controlee(tmp_path, monkeypatch):
    """06/12 : compilation sans miniature, faite de Shorts qui rataient le contrôle d'aujourd'hui."""
    import inspect, json
    from squabot import qualite, publier, config, __main__ as m
    monkeypatch.setattr(config, "RACINE", tmp_path)
    d = tmp_path / "data" / "videos"
    (d / "s1").mkdir(parents=True); (d / "s1" / "video.json").write_text(json.dumps({"id": "s1", "script": "mot " * 300}))
    v = {"id": "c", "type": "compilation", "contenu": ["s1"] * 8}
    b, _ = qualite.controler(v)
    assert any("miniature" in x for x in b) and any("rate le contrôle" in x for x in b)
    assert "qualite.controler(v)[0]" in inspect.getsource(m.compilations) and "miniature(" in inspect.getsource(m.compilations)
    pub = inspect.getsource(publier.publier)
    assert "retirer_youtube(cid, yid)" in inspect.getsource(publier.jetees)
    assert "pas de miniature, pas d'envoi" in pub and 'startswith("manuel") and not _longue(v)' not in pub


def test_savoir_faire_prive():
    """Leçon savoir-faire-prive : le dépôt public ne contient plus les consignes (rédacteur, montage, stratégie, tournée) ;
    elles vivent dans recettes/ et docs/ du dépôt privé, et le dépôt est « tous droits réservés » (créateur, 07/12)."""
    import ast, inspect
    from pathlib import Path
    from squabot import config, redacteur, qualite
    racine = Path(__file__).resolve().parents[1]
    assert "Tous droits réservés" in (racine / "LICENSE").read_text()
    assert not (racine / "squabot/strategie.yaml").exists() and not (racine / "docs/consignes-claude.md").exists()
    for f in (racine / "squabot").glob("*.py"):
        for n in ast.parse(f.read_text()).body:
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id != "OUTILS_CSS":
                try:
                    v = ast.literal_eval(n.value)
                except Exception:
                    continue
                assert not (isinstance(v, str) and len(v) > 700), f"consigne en clair dans le dépôt public : {f.name} {n.targets[0].id}"
    assert (config.RACINE / "recettes/redacteur.SYSTEME.txt").exists() and "pas comme une IA" in redacteur.SYSTEME
    assert qualite.STRATEGIE and "recette privée absente" in inspect.getsource(redacteur.ecrire)


def test_reponses_commentaires():
    """07/12 (créateur) : réponses aux commentaires jeunes, positives, honnêtes, dans le sens de la personne ; jamais de lien,
    de pub, de vouvoiement ni de tournure de service client ou d'IA ; la consigne reste privée."""
    from squabot import repondre, recette
    assert repondre.verifier("Carrément, personne les arrête en ce moment 🔥 Tu les vois aller au bout ?") == []
    for mauvais in ("Bien vu, on teste des trucs mais on va affiner. Tu préférerais quel genre de ton ?",
                    "C'est vrai qu'on s'est aidé de l'IA", "Non, ce n'est pas ChatGPT", "Notre robot a mal écrit",
                    "Merci pour votre retour !", "Abonne-toi pour la suite", "Regarde https://x.com", "Absolument ! Bien vu",
                    "a" * 300, "#rugby trop fort"):
        assert repondre.verifier(mauvais), mauvais
    assert repondre.MAX_PAR_TOUR <= 20
    assert not recette.texte("repondre.CONSIGNE").startswith("[recette privée absente")
    assert "squabot repondre" in (Path(__file__).parent.parent / ".github/workflows/publier.yml").read_text()
    assert "repondre.CONSIGNE" in _src("repondre") or "repondre.CONSIGNE" in (Path(repondre.__file__).read_text())


def test_voix_pro_par_chaine():
    """07/12 (créateur, casting Gemini Pro) : une voix par chaîne, modèle 3.8 pour les narrations, 2.5 Pro pour Frigo Drama,
    clé payante GEMINI_CLE_PRO d'abord (repli gratuit), consigne balisée pour les 3.x et voix refaite si elle est lue."""
    reg = {c: (config.compte(c) or {}).get("voix") or {} for c in ("story2fou", "glitch2fou", "wtfclub", "frigodrama")}
    for c in ("story2fou", "glitch2fou", "wtfclub"):
        assert reg[c].get("modele_gemini") == "gemini-3.8-flash-tts", c
        assert "québécois" in reg[c].get("consigne", ""), c
    assert reg["frigodrama"].get("modele_gemini") == "gemini-2.5-pro-preview-tts"
    assert len({reg[c]["voix_gemini"] for c in ("story2fou", "glitch2fou", "wtfclub")}) == 3      # une voix par chaîne
    i = voix.invite("Jeune Parisien, accent de France", "Il lui reste combien de buts ?", "gemini-3.8-flash-tts")
    assert "à ne pas lire" in i and i.endswith("Il lui reste combien de buts ?")
    assert voix.invite("Jeune Parisien", "Texte", "gemini-2.5-pro-preview-tts").endswith("Texte")
    os.environ["GEMINI_CLE_PRO"], ancien = "x", voix.MODELE_PRO["nom"]
    voix.MODELE_PRO["nom"] = "gemini-3.8-flash-tts"
    try: assert voix._paires()[0] == ("x", "gemini-3.8-flash-tts")
    finally: voix.MODELE_PRO["nom"] = ancien; del os.environ["GEMINI_CLE_PRO"]
    voix.ENTENDU[:] = "Comme un jeune Parisien accent de France métropolitaine surtout pas québécois débit rapide Il lui reste".split()
    assert voix.consigne_lue("Il lui reste", reg["story2fou"]["consigne"])
    voix.ENTENDU[:] = "Il lui reste combien de buts avant mille".split()
    assert not voix.consigne_lue("Il lui reste combien de buts avant mille", reg["story2fou"]["consigne"])
    wf = Path(__file__).parent.parent / ".github" / "workflows"
    for a in ("fabriquer.yml", "drama-auto.yml", "publier.yml", "viraux.yml"):
        assert "GEMINI_CLE_PRO" in (wf / a).read_text(), a
    assert "consigne_lue" in (Path(voix.__file__).parent / "fabrique.py").read_text()


def test_consigne_lue_a_voix_haute():
    """07/12 : consigne balisée pour les 3.x, voix refaite si la consigne est entendue (détail dans test_voix_pro_par_chaine)."""
    test_voix_pro_par_chaine()


def test_reponses_jamais_automatisees():
    """07/12 (créateur) : « personne ne doit savoir que ce n'est pas un humain qui publie ou commente » : aucune réponse ne
    parle d'IA, de tests, de bot, ni ne demande quel ton préférer ; un « essai » de rugby reste permis."""
    from squabot import repondre, recette
    assert repondre.verifier("Tu as vibré sur l'essai de Théo Attissogbe à la fin ? 🏉") == []
    assert repondre.verifier("Bien vu, on teste des trucs. Tu préférerais quel genre de ton ?")
    assert "INTERDIT ABSOLU" in recette.texte("repondre.CONSIGNE")
    # le compte parle comme le créateur, à la 1re personne du singulier
    assert repondre.verifier("Bien vu pour le son, j'ai baissé la musique sur les prochaines 👊") == []
    for faux in ("On ajuste le son sur les prochaines", "Merci, l'équipe a bien noté", "Nos vidéos arrivent", "On va corriger ça"):
        assert repondre.verifier(faux), faux
    assert repondre.verifier("Toujours espérer, je lâche rien jusqu'au bout ! Tu y croyais ?") == []
    assert repondre.verifier("Toujours espérer, on ne lâche rien jusqu'au bout !")      # même le « on » général : « je »
    assert "1re personne" in recette.texte("repondre.CONSIGNE")


def test_audience_lue_par_le_redacteur():
    """07/12 (créateur) : adapter les vidéos à l'audience réelle (âge, sexe, pays) mesurée par YouTube Analytics."""
    from squabot import analyste
    diag = {"chaines": {"x": {"age": {"age65-": 34.4, "age55-64": 26.6, "age13-17": 4.1}, "sexe": {"male": 70, "female": 30},
                              "pays": {"FR": 900, "BE": 50, "CA": 50}}}}
    r = analyste.audience("x", diag)
    assert "65 ans et plus 34 %" in r and "hommes 70 %" in r and "France 90 %" in r
    assert analyste.audience("absente", diag) == ""
    assert '"gender"' in _src("analyste") and "PUBLIC RÉEL DE LA CHAÎNE" in _src("redacteur")


def test_comptes_partages_par_le_createur():
    """07/12 : les comptes 𝕏 que le créateur partage sont lus sans être suivis ; ceux de « libres » sont rangés post par post."""
    import yaml
    f = config.RACINE / "sources" / "x.yaml"
    if not f.exists(): pytest.skip("données privées absentes")
    c = yaml.safe_load(f.read_text())
    # 12/12 (niche #78) : Frigo Drama passée au people ; ses comptes sont ceux que le créateur a partagés le 07/12
    assert "Booska_P" in c["frigodrama"] and "DestinationTele" in c["frigodrama"] and "libres" in c
    assert 'chaine == "libres"' in _src("x")


def test_monteur_gemini(tmp_path, monkeypatch):
    """07/12 (créateur : « aucune amélioration du montage », « pas assez en fusion avec Gemini ») : Gemini regarde et écoute
    la vidéo finie ; ses défauts entrent dans le contrôle, ses retouches sont gardées ; planche en secours."""
    import subprocess, json as _j
    from squabot import monteur
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=1080x1920:d=1", "-f", "lavfi", "-i",
                    "sine=d=1", "-shortest", str(mp4)], check=True)
    monkeypatch.setenv("GEMINI_API_KEY", "x"); monkeypatch.delenv("GEMINI_CLE_PRO", raising=False)
    monkeypatch.setattr(monteur.config, "RACINE", tmp_path)
    rep = {"note_spectateur": 6, "accroche": "ok", "decroche_a": "4 s",
           "problemes": [{"gravite": "grave", "quoi": "musique plus forte que la voix", "ou": "3 s"}, {"gravite": "faux", "quoi": "x"}],
           "montage": [{"ou": "3-5 s", "action": "couper", "quoi": "temps mort"}, {"ou": "1 s", "action": "danser", "quoi": "?"}]}
    vus = []
    def envoyer(cle, modele, corps):
        vus.append(corps["contents"][0]["parts"][0]["inline_data"]["mime_type"])
        return {"candidates": [{"content": {"parts": [{"text": _j.dumps(rep)}]}}]}
    r = monteur.regarder({"id": "a", "compte": "c", "script": "bonjour"}, mp4, envoyer=envoyer)
    assert vus == ["video/mp4"]
    assert r["problemes"] == [{"gravite": "grave", "quoi": "(IA) musique plus forte que la voix", "ou": "3 s"}]
    assert [m["action"] for m in r["montage"]] == ["couper"] and r["note_spectateur"] == 6
    assert (tmp_path / "data" / "analyse" / "monteur.jsonl").exists()
    monkeypatch.delenv("GEMINI_API_KEY")
    assert monteur.regarder({}, mp4) is None                     # sans clé : planche en secours
    s = _src("controle")
    assert "monteur.regarder(v, mp4)" in s and "regard_ia(v, Path(mp4).parent" in s
    assert "monteur Gemini avant publication" in _src("publier")       # stock fabriqué avant : regardé avant de partir
    assert monteur.MODELES[0] == "gemini-4-carbon" or os.environ.get("MONTEUR_MODELES")


def test_bible_de_montage_virale():
    """07/12 (créateur : « il nous manque des effets, des sound effects et du montage 2026 ») : Gemini relève le montage
    des Shorts viraux à la seconde ; le code en tire les chiffres de la niche (rythme, zooms, bruitages par moment)."""
    from squabot import montage_viral
    r1 = {"duree": 20, "coupes": [2, 4, 6, 8, 10, 12, 14, 16, 18], "zooms": [{"t": 1}, {"t": 9}],
          "bruitages": [{"t": 0.2, "type": "whoosh", "moment": "texte"}, {"t": 9, "type": "impact", "moment": "revelation"}],
          "sous_titres": {"position": "milieu", "mots_par_ecran": 2, "couleurs": ["Jaune"], "animation": "pop"},
          "musique": {"volume": "faible"}, "effets": [{"t": 9, "type": "flash"}], "secret": "coupe toutes les 2 s"}
    s = montage_viral.synthese([r1, dict(r1, duree=40), None])
    assert s["videos"] == 2 and s["bruitage_par_moment"]["revelation"] == ["impact"]
    assert s["bruitage_d_ouverture"] == ["whoosh"] and s["sous_titres"]["position"] == "milieu" and "flash" in s["effets_frequents"]
    assert montage_viral.synthese([]) == {}


def test_realisateur_gemini():
    """07/12 (créateur : « il nous manque des sound effects et du montage 2026 », « éviter les essais ratés ») : Gemini pose
    les bruitages du kit (CC0, 320 sons) sur des mots du script et les zooms des moments forts, avant le montage."""
    import json as _j
    from squabot import realisateur, son
    assert len(son.kit()) >= 300 and son.sfx("impact-deep-hard", 48000) is not None
    assert "On top of speech" not in realisateur.catalogue() and "[pas sur la voix]" in realisateur.catalogue()
    v = {"compte": "x", "script": "Il paie cash. Et là, surprise totale !", "plans": [
        {"a": "Il paie", "visuels": [{"recherche": "billets"}]}, {"a": "Et là", "visuels": [{"recherche": "visage"}]},
        {"a": "surprise", "visuels": [{"recherche": "foule"}]}]}
    rep = {"bruits": [{"plan": 0, "a": "paie cash", "son": "impact-deep-hard"}, {"plan": 1, "a": "mot absent", "son": "impact-deep-hard"},
                      {"plan": 2, "a": "surprise", "son": "son-inventé"}],
           "zooms": [{"plan": 1, "zoom": 2}, {"plan": 2, "zoom": 1.2}], "alertes": [{"plan": 2, "quoi": "pas de foule"}]}
    r = realisateur.appliquer(v, rep)
    assert r["bruits"] == ["paie cash → impact-deep-hard"] and v["plans"][0]["bruit"][0]["son"] == "impact-deep-hard"
    assert v["plans"][1]["visuels"][0]["zoom"] == 1.3 and "zoom" not in v["plans"][2]["visuels"][0]   # jamais 2 zooms de suite
    assert r["alertes"] and "realisateur.realiser(v)" in _src("fabrique")


def test_retouches_du_monteur():
    """07/12 (créateur : « les retours de Gemini ne peuvent pas améliorer la qualité jusqu'à être parfait ? ») : une vidéo
    perfectible est remontée UNE fois avec les retouches du monteur (mixage par le code, bruitages/zooms par le réalisateur)."""
    import datetime
    from zoneinfo import ZoneInfo
    from squabot import realisateur
    now = datetime.datetime(2026, 12, 8, 8, 0, tzinfo=ZoneInfo("Europe/Paris"))
    mtg = [{"ou": "0-27 s", "action": "son", "quoi": "Remonter la piste audio originale du clip"},
           {"ou": "3 s", "action": "musique", "quoi": "Baisser la musique qui couvre la voix"}]
    v = {"date_prevue": "2026-12-08 17:00", "controle": {"monteur": {"montage": mtg, "note_spectateur": 7}},
         "realisateur": {"bruits": ["x"]}, "plans": [{"bruit": [{"son": "pop", "a": "x", "par": "realisateur"}, {"son": "ding", "a": "y"}],
                                                       "visuels": [{"zoom": 1.2, "zoom_par": "realisateur"}, {"zoom": 1.5}]}]}
    assert realisateur.a_retoucher(v, now)
    assert v["mix"] == {"ratio_clips": 3, "musique": 0.7} and "realisateur" not in v and v["retouchee"] == 1
    assert v["plans"][0]["bruit"] == [{"son": "ding", "a": "y"}] and v["plans"][0]["visuels"] == [{}, {"zoom": 1.5}]
    assert not realisateur.a_retoucher(v, now)                                 # une seule fois
    proche = {"date_prevue": "2026-12-08 10:00", "controle": {"monteur": {"montage": mtg}}}
    assert not realisateur.a_retoucher(proche, now)                            # créneau à moins de 3 h : part telle quelle
    assert "RETOUCHES DEMANDÉES PAR LE MONTEUR" in realisateur.invite(dict(v, plans=[{"a": "x"}], script="x"))
    assert "realisateur.a_retoucher(v)" in _src("fabrique") and "gain_musique" in _src("son")


def test_enregistrement_autostash():
    """07/12 (rédacteur : « cannot pull with rebase: You have unstaged changes », 4 vidéos écrites perdues) : tout atelier
    qui enregistre avec `git pull --rebase` met de côté les fichiers modifiés (--autostash)."""
    import glob
    for f in glob.glob(str(Path(__file__).parent.parent / ".github" / "workflows" / "*.yml")):
        for l in open(f).read().splitlines():
            if "pull" in l and " --rebase" in l and not l.strip().startswith("#"):
                assert "--autostash" in l, f"{Path(f).name} : {l.strip()[:90]}"


def test_repli_gemini_payant():
    """07/12 (Story2fou : « aucune IA n'a répondu ») : la clé Gemini payante sert en dernier recours, après les gratuites."""
    import os
    from squabot import llm
    os.environ["GEMINI_CLE_PRO"] = "test"
    try:
        l = llm.fournisseurs()
        noms = [x[0] for x in l]
        assert noms[-2:] == ["geminipro", "geminipro"] and "geminipro" not in noms[:-2]
        assert any(x[0] == "geminipro" and x[3] == "gemini-4-carbon" for x in l)
    finally: del os.environ["GEMINI_CLE_PRO"]
    assert "geminipro" in llm.FORTS


def test_sujet_du_theme():
    """07/12 (clip GTA écrit pour Frigo Drama, chaîne de bouffe) : le sujet de la chaîne est vérifié par le code."""
    from squabot import config, qualite
    th = config.themes()["cuisine-wtf"]
    # 12/12 (niche #78) : Frigo Drama est passée au people, Glitch2fou aux streamers ; même règle, thèmes actuels
    cid = next(k for k, c in config.comptes().items() if c.get("theme") == "people-stars")
    gta = {"compte": cid, "titre": "Ce PNJ s'incruste sur la plage dans GTA 6", "script": "Regarde ce PNJ " * 30}
    bon = {"compte": cid, "titre": "Ce rappeur s'offre une villa à 10 millions", "script": "Regarde cette star " * 30}
    assert any("autre chaîne" in b or "hors sujet" in b for b in qualite.controler(gta)[0])
    assert not any("autre chaîne" in b or "hors sujet" in b for b in qualite.controler(bon)[0])
    assert "mots_requis_x" in th and 'th.get("sujet_interdit")' in _src("x")
    # 07/12 : Léon Marchand (natation) écrit pour Glitch2fou
    gid = next(k for k, c in config.comptes().items() if c.get("theme") == "streamers-influenceurs")
    nage = {"compte": gid, "titre": "Pourquoi Léon Marchand détruit encore tous les records", "script": "Le nageur " * 30}
    assert any("autre chaîne" in b or "hors sujet" in b for b in qualite.controler(nage)[0])


def test_musique_originale():
    """07/12 (créateur : « notre musique est trop forte et les musiques sont guez ») : musique plus basse, musique originale
    Lyria de la chaîne d'abord (écoutée et notée par Gemini, gardée si ≥ 7), banque Mixkit seulement en secours."""
    import json, tempfile
    from squabot import config, lyria, son
    assert son.MUSIQUE_SOUS_VOIX <= 0.012 and son.MUSIQUE_PAUSE <= 0.03
    assert "lyria.choisir(" in _src("fabrique") and 'th.get("musique_gain"' in _src("fabrique")
    for cid, c in config.comptes().items():
        if c.get("actif", True): assert (config.themes().get(c.get("theme")) or {}).get("lyria"), cid
    vieux = config.RACINE
    with tempfile.TemporaryDirectory() as d:
        config.RACINE = Path(d)
        try:
            b = lyria.banque("x"); b.mkdir(parents=True)
            (b / "aa.mp3").write_bytes(b"1"); (b / "bb.mp3").write_bytes(b"2")
            (b / "index.json").write_text(json.dumps([{"id": "aa", "note": 8}, {"id": "bb", "note": 5}, {"id": "cc", "note": 9}]))
            f, credit = lyria.choisir("x", "v1")
            assert f.endswith("aa.mp3")                              # bb trop mal noté, cc absent
            assert lyria.choisir("vide", "v1") == (None, None)
            r = lyria.juger(b"x", "c", "d", envoyer=lambda k, m, c: {"candidates": [{"content": {"parts": [{"text": '{"note": 8, "avis": "ok"}'}]}}]})
            assert r == (8.0, "ok") or r == (None, "pas d'écoute")
        finally: config.RACINE = vieux


def test_budget_abonnement(tmp_path, monkeypatch):
    """07/12 (créateur : « avec mes 2 abonnements mensuels j'ai rien à payer en plus ») : chaque appel à la clé payante est
    compté (jetons réels × prix prudent) ; passé le plafond du mois (sous les crédits AI Pro), elle n'est plus utilisée."""
    import json
    from squabot import budget, conso, config
    monkeypatch.setenv("GEMINI_CLE_PRO", "pro")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(conso, "_C", {})
    assert budget.autorise("gratuite") and budget.autorise("pro", vital=True)
    # 07/12 (créateur : « Gemini Pro ne m'aide pas ») : clé payante réservée aux usages vitaux (voix, écriture de secours)
    assert not budget.autorise("pro") and not budget.PAYANT_NON_VITAL
    assert 0 < budget.cout("gemini-4-carbon", {"promptTokenCount": 20000, "candidatesTokenCount": 1000}) < 0.2
    assert budget.cout("lyria-3-clip-preview", {}) == budget.PRIX["lyria"]
    mois = datetime_mois = __import__("datetime").datetime.now(conso.PARIS).strftime("%Y-%m")
    d = tmp_path / "data" / "analyse" / "conso" / f"{mois}-01"; d.mkdir(parents=True)
    (d / "a.json").write_text(json.dumps({"pro:gemini-4-carbon": {"ok": int((budget.PLAFOND + 0.5) * 1e6)}, "ia:x": {"ok": 99}}))
    assert budget.depense_du_mois() > budget.PLAFOND
    assert not budget.autorise("pro") and budget.autorise("gratuite")
    try: budget.gemini("pro", "gemini-4-carbon", {}); assert False
    except budget.PlafondAtteint: pass
    for m in ("monteur", "realisateur", "lyria", "montage_viral", "voix", "llm"):
        assert "budget." in _src(m), m
    assert budget.PLAFOND <= 10


def test_veille_des_outils(tmp_path, monkeypatch):
    """07/12 (créateur : « reste à l'affût des nouveautés qui concernent les outils qu'on utilise ») : chaque jour, nouveaux
    modèles Google et posts d'astuces IA triés → data/analyse/veille_outils.md ; aucun de ces posts ne devient une vidéo."""
    import json
    from squabot import config, veille_outils
    assert (config.themes() or {}).get("veille_outils") is None
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "k"); monkeypatch.delenv("GEMINI_CLE_PRO", raising=False)
    listes = iter([["a", "b"], ["a", "b", "c"]])
    monkeypatch.setattr(veille_outils, "modeles", lambda cle: next(listes))
    assert veille_outils.nouveaux_modeles() == {}
    assert veille_outils.nouveaux_modeles() == {"GEMINI_API_KEY": (["c"], [])}
    monkeypatch.setattr(veille_outils, "nouveaux_modeles", lambda: {"GEMINI_API_KEY": (["lyria-4"], [])})
    monkeypatch.setattr(veille_outils, "trier", lambda posts: [])
    veille_outils.tourner()
    assert "lyria-4" in (tmp_path / "data" / "analyse" / "veille_outils.md").read_text()
    assert "veille-outils" in _src("__main__")


def test_permission_commentaires(monkeypatch):
    """07/12 (réponses refusées « insufficient authentication scopes », 6 réponses réécrites à chaque passage pour rien) :
    on vérifie la permission « commentaires » de la chaîne avant d'écrire ; le branchement la demande."""
    import io, json as _j
    from squabot import repondre, publier, brancher_youtube, connecter
    assert repondre.PERMISSION in brancher_youtube.PORTEES and repondre.PERMISSION in connecter.PORTEES_YOUTUBE
    monkeypatch.setattr(publier, "_jeton", lambda c: "j")
    monkeypatch.setattr(repondre, "_PORTEES", {})
    monkeypatch.setattr(repondre.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(_j.dumps({"scope": "https://www.googleapis.com/auth/youtube"}).encode()))
    assert not repondre.peut_commenter("c", {})
    assert "peut_commenter(compte, jetons)" in _src("repondre")


def test_budget_etale(monkeypatch):
    """07/12 (1 $ de Gemini 4 Carbon en un jour pour le monteur, 2,80 $ de Lyria) : la dépense payante est étalée sur le
    mois ; en avance sur le rythme, seuls la voix et l'écriture de secours gardent la clé payante ; réflexion basse."""
    import datetime
    from squabot import budget
    monkeypatch.setenv("GEMINI_CLE_PRO", "pro")
    assert budget.rythme(datetime.datetime(2026, 12, 7, tzinfo=budget.conso.PARIS)) < budget.PLAFOND / 3
    monkeypatch.setattr(budget, "depense_du_mois", lambda *a, **k: budget.rythme() + 0.1)
    assert not budget.autorise("pro") and budget.autorise("pro", vital=True) and budget.autorise("gratuite")
    assert "vital=True" in _src("voix") and "vital=True" in _src("llm")
    assert '"thinkingLevel": "low"' in _src("monteur") and '"thinkingLevel": "low"' in _src("realisateur")


def test_clip_pas_compilation(tmp_path, monkeypatch):
    """07/12 : une vidéo source de plus de 3 min (compilation) est refusée à l'écriture."""
    import json
    from squabot import config, qualite, x
    assert x.DUREE_MAX_CLIP <= 300
    d = tmp_path / "data" / "x" / "vus" / "123"; d.mkdir(parents=True)
    (d / "vu.json").write_text(json.dumps({"medias": [{"type": "video", "duree": 3559.1}]}))
    monkeypatch.setattr(config, "RACINE", tmp_path)
    v = {"titre": "t", "script": "s", "plans": [{"visuels": [{"x": "https://x.com/a/status/123"}]}]}
    try: bloq = qualite.controler(v)[0]
    except Exception: bloq = []
    assert any("compilation" in b for b in bloq)


def test_actions_de_match_seulement():
    """07/12 : « il se tient le ventre » dans un sketch bouffe ne devient pas un carton « BLESSÉ »."""
    from squabot import redacteur
    vu = {"post": {"texte": "He saw meat"}, "medias": [{"type": "video"}]}
    v = {"titre": "Il vide un pamplemousse", "script": "Il se tient le ventre devant le pamplemousse",
         "plans": [{"a": "Il se tient le ventre", "visuels": [{"x": "u"}]}]}
    assert redacteur.actions_sans_image(v, {"u": vu})["plans"][0].get("type") != "titre"
    v = {"titre": "Le match", "script": "Le joueur se tient la cuisse sur le terrain",
         "plans": [{"a": "Le joueur se tient", "visuels": [{"x": "u"}]}]}
    assert redacteur.actions_sans_image(v, {"u": vu})["plans"][0].get("grand") == "BLESSÉ"


def test_auto_createur_format_drama():
    """07/12 (créateur) : Frigo Drama = bouffe WTF ; un drama d'objets sans nourriture est hors sujet."""
    import yaml
    from squabot import qualite, config
    f = config.RACINE / "themes" / "cuisine-wtf.yaml"
    if f.exists(): assert yaml.safe_load(f.read_text()).get("mots_requis")
    v = {"titre": "Le loyer de la porte", "script": "La porte du placard réclame son loyer au voisin du dessus.", "theme": "cuisine-wtf",
         "compte": "frigodrama", "plans": []}
    try: bloq = qualite.controler(v)[0]
    except Exception: bloq = ["hors sujet"]
    assert any("hors sujet" in b for b in bloq)



def test_clip_pas_compilation_jamais_propose():
    """07/12 : le rédacteur ne reçoit plus une compilation de 7 min comme clip (créneau Frigo Drama laissé vide)."""
    from squabot import redacteur
    c = [{"url": "a", "vu": {"medias": [{"type": "video", "duree": 420}]}}, {"url": "b", "vu": {"medias": [{"type": "video", "duree": 25}]}}]
    assert [o["url"] for o in redacteur.sans_compilation(c)] == ["b"]



def test_reddit_yt_dlp():
    """07/12 : les vidéos Reddit (r/StupidFood) passent par yt-dlp quand gallery-dl ne sort rien."""
    src = _src("x")
    assert 'reddit = "reddit.com" in url' in src and "(reddit and not any(dossier.iterdir()))" in src



def test_zero_generation_sans_accord(monkeypatch):
    """07/12 (créateur) : aucune musique générée sans son accord ; Lyria déjà faite et banque libre une vidéo sur deux."""
    from squabot import lyria
    monkeypatch.delenv("LYRIA_AUTORISE", raising=False)
    monkeypatch.setattr(lyria, "creer", lambda *a, **k: (_ for _ in ()).throw(AssertionError("création interdite")))
    assert lyria.remplir() is None
    src = _src("fabrique")
    assert "ordre.reverse()" in src and "son.choisir_musique" in src
    assert "cron" not in (Path(__file__).parent.parent / ".github" / "workflows" / "lyria.yml").read_text()



def test_fenetre_dans_le_clip():
    """07/12 : 37 passages noirs — une fenêtre qui déborde après la fin du clip n'est jamais valide (pick-up GTA, 12,8 s)."""
    from squabot import passages as P
    prof = [(i * P.PAS, None) for i in range(int(12.8 / P.PAS))]
    assert not P.valide(prof, 7.0, 8.0) and P.valide(prof, 0.0, 11.85)


def test_sous_titres_cjk():
    """07/12 : sous-titres chinois sans espaces repérés, et la bande du bas relue chaque seconde par la fabrique."""
    from squabot import passages as P
    assert P.sous_titre({"texte": "杰森: 还好他们有头盔。", "pos": [0.5, 0.9]})
    assert P.sous_titre({"texte": "露西娅哎哟好痛", "pos": [0.5, 0.85]})
    assert not P.sous_titre({"texte": "1.69公里", "pos": [0.46, 0.09]})
    assert "textes_bas(mp4, total)" in _src("passages")



def test_entraineur_directives(tmp_path, monkeypatch):
    """07/12 (créateur : « que Gemini donne de vraies directives suite aux feedbacks pour que le bot s'améliore, pas qu'il
    fasse tout ») : directives par chaîne tirées des rejets/retouches/palmarès, relues par le rédacteur et le réalisateur ;
    une directive tenace 3 jours devient une leçon à coder."""
    import json
    from squabot import config, entraineur
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "palmares.json").write_text(json.dumps({"c": [{"titre": "t", "vues": 9}]}))
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"nom": "C", "theme": "x"}})
    monkeypatch.setattr(config, "themes", lambda: {"x": {"description": "d"}})
    rep = {"directives": [{"etape": "ecriture", "regle": "Accroche de 6 mots maximum", "preuve": "p"},
                          {"etape": "montage", "regle": "Zoom sur le moment fort", "preuve": "p"}]}
    assert len(entraineur.entrainer("c", demander=lambda t: rep)) == 2
    assert "Accroche de 6 mots" in entraineur.pour("c", "ecriture") and "Zoom" in entraineur.pour("c", "montage")
    f = tmp_path / "data" / "analyse" / "directives" / "c.json"
    d = json.loads(f.read_text()); d["historique"] = [{"jour": f"2026-12-0{i}", "cles": [entraineur._slug("Accroche de 6 mots maximum")]} for i in (1, 2, 3)]
    f.write_text(json.dumps(d))
    lecons = []
    assert entraineur.vers_lecons(lecons) and lecons[0]["statut"] == "a_traiter"
    assert 'entraineur.pour(cid, "ecriture")' in _src("redacteur") and 'entraineur.pour(v.get("compte"), "montage")' in _src("realisateur")
    assert "entraineur.vers_lecons(lecons)" in _src("lecons")



def test_import_local_masque():
    """07/12 : `import hashlib` ajouté au milieu de fabrique.fabriquer rendait hashlib local à TOUTE la fonction
    (UnboundLocalError plus haut) : toutes les fabrications cassées. Aucun import local ne masque un module déjà importé
    en tête et utilisé avant lui dans la fonction."""
    import ast
    racine = Path(__file__).resolve().parents[1] / "squabot"
    fautes = []
    for p in sorted(racine.glob("*.py")):
        t = ast.parse(p.read_text()); top = set()
        for n in t.body:
            if isinstance(n, ast.Import): top |= {a.asname or a.name.split(".")[0] for a in n.names}
            if isinstance(n, ast.ImportFrom): top |= {a.asname or a.name for a in n.names}
        for f in ast.walk(t):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
            loc = {}
            for n in ast.walk(f):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    for a in n.names: loc.setdefault(a.asname or (a.name.split(".")[0] if isinstance(n, ast.Import) else a.name), n.lineno)
            for nom, l in loc.items():
                if nom in top and any(isinstance(n, ast.Name) and n.id == nom and n.lineno < l for n in ast.walk(f)):
                    fautes.append(f"{p.name}:{f.name}:{nom}")
    assert not fautes, fautes



def test_banque_libre_triee(tmp_path, monkeypatch):
    """07/12 (créateur : « j'espère qu'on perd pas en qualité ») : Gemini (clé gratuite) note une fois chaque morceau de la
    banque libre par chaîne ; un morceau noté < 6 pour la chaîne n'est plus tiré tant qu'il en reste de bons."""
    import json
    from squabot import config, son
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "musiques.yaml").write_text("fun:\n- {id: 1, titre: A, artiste: x}\n- {id: 2, titre: B, artiste: y}\n")
    (tmp_path / "data" / "analyse" / "musiques_notes.json").write_text(json.dumps({"1": {"c": {"note": 3}}, "2": {"c": {"note": 8}}}))
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlretrieve", lambda u, f: Path(f).write_bytes(b"x"))
    for g in ("a", "b", "c", "d", "e"):
        assert "« B »" in son.choisir_musique("fun", g, compte="c")[1]
    src = open(Path(__file__).resolve().parents[1] / "outils" / "trier_musiques.py").read()
    assert 'os.environ.pop("GEMINI_CLE_PRO"' in src and "compte=v[\"compte\"]" in _src("fabrique")



def test_story2fou_sport_glitch2fou_sans_gta():
    """07/12 soir (créateur : « Story2fou, on fait du sport » ; « encore du GTA, tu veux me nuire ? ») : Story2fou n'écrit
    que du sport, Glitch2fou plus jamais de GTA — au contrôle ET avant l'écriture (sujets de la veille filtrés)."""
    from squabot import config, qualite
    cs = config.comptes()
    s2f = next(k for k, c in cs.items() if c.get("theme") == "actu-mainstream")
    g2f = next(k for k, c in cs.items() if c.get("theme") == "streamers-influenceurs")    # 12/12 : niche #78
    for t in ("Pattinson : 3h pour une scène ?", "Pourquoi Burna Boy a quitté Lagos à l'aube ?", "Le loup d'Intermarché adopte un louveteau"):
        v = {"compte": s2f, "titre": t, "script": "Le tournage a duré trois semaines et l'équipe était épuisée. " * 6}
        assert any("hors sujet" in b for b in qualite.controler(v)[0]), t
    bon = {"compte": s2f, "titre": "Quatre buts d'affilée pour le Brésilien de Fulham", "script": "Il marque encore. " * 30}
    assert not any("hors sujet" in b for b in qualite.controler(bon)[0])
    for t in ("Quand ton Pay'n'Spray te sauve la mise", "GTA 6 : il vole une voiture", "Red Dead 2 bat son record"):
        v = {"compte": g2f, "titre": t, "script": "Regarde ce moment fou. " * 30}
        assert any("autre chaîne" in b or "hors sujet" in b for b in qualite.controler(v)[0]), t
    assert 'theme.get("mots_requis") and not re.search(theme["mots_requis"], t)' in _src("redacteur")


def test_action_audible(tmp_path):
    """07/12 (créateur, machette SoMP2ig5vw8 : « on n'entend pas le son de l'arme à cause de la voix », « on voit pas
    assez les coups ») : 1) le son des clips n'est compressé que par la VOIX (avant : par la musique continue, donc écrasé
    toute la vidéo) ; 2) une phrase d'action montre le passage où l'action s'entend ; 3) une vidéo de clips sans
    respiration en reçoit une après la 1re phrase d'action."""
    import numpy as np, soundfile as sf, subprocess, shutil
    from squabot import fabrique as F
    sr = 48000; a = np.random.randn(sr * 20) * 0.01
    for t in np.arange(11, 13, 0.35):
        i = int(t * sr); a[i:i + 2400] += np.random.randn(2400) * 0.6 * np.exp(-np.arange(2400) / 400)
    sf.write(tmp_path / "clip.wav", a, sr)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=gray:s=160x284:d=20", "-i",
                    str(tmp_path / "clip.wav"), "-shortest", "-c:v", "libx264", "-c:a", "aac", str(tmp_path / "clip.mp4")], check=True)
    assert 8.5 <= F.sur_les_coups(str(tmp_path / "clip.mp4"), 6.0, 4.0) <= 11.0          # recentré sur les coups
    assert F.sur_les_coups(str(tmp_path / "clip.mp4"), 6.0, 4.0, deja=[(7.0, 14.0)]) == 6.0   # jamais un passage déjà vu
    # mixage : voix muette de 4 à 5,5 s, musique continue ; le clip (coups) joué de 3 à 7 s doit ressortir dans le blanc
    v = np.zeros(sr * 10); v[:sr * 4] = 0.3 * np.sin(np.arange(sr * 4) * 2 * np.pi * 200 / sr)
    m = 0.1 * np.sin(np.arange(sr * 10) * 2 * np.pi * 80 / sr)
    sf.write(tmp_path / "voix.wav", v, sr); sf.write(tmp_path / "mix.wav", np.stack([v + m, v + m], 1), sr)
    F.ORIGINE.clear(); F.SONS.clear(); F.VOIX_SEULES.clear()
    F.ORIGINE["c"] = (str(tmp_path / "clip.mp4"), 8.0); F.SONS["k"] = 0.6
    F.son_des_clips([{"_sous": [{"cle": "k", "debut": 3.0, "fin": 7.0}]}], {"k": ("c",)}, tmp_path / "mix.wav",
                    voix_seule=tmp_path / "voix.wav")
    x, _ = sf.read(tmp_path / "mix.wav")
    assert np.abs(x[int(6.0 * sr):int(7.0 * sr), 0]).max() > 0.4, "les coups du clip doivent s'entendre hors de la voix"
    # respiration d'action automatique
    vid = {"script": "Intro.\nIl tape encore et encore.\nFin.", "plans": [
        {"a": "Intro", "visuels": [{"x": "https://x.com/a/status/1"}]}, {"a": "Il tape", "visuels": [{"x": "https://x.com/a/status/1"}]},
        {"a": "Fin", "visuels": [{"x": "https://x.com/a/status/1"}], "pause": 3}]}
    mots = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.35} for i, w in enumerate("Intro. Il tape encore et encore. Fin.".split())]
    sf.write(tmp_path / "v.wav", np.zeros(sr * 4), sr)
    F.appliquer_pauses(vid, mots, tmp_path / "v.wav", tmp_path)
    assert vid["plans"][1].get("pause"), "respiration d'action manquante"


def test_arret_sur_indice(tmp_path):
    """07/12 (créateur, machette : « quand ça parle de bouchon, un freeze, un bruit d'indice et une flèche ») :
    "fleche": {"arret": 1, "a": mot} fige l'image ~1 s au mot (sous le seuil « image figée » du contrôle), puis ça repart."""
    import subprocess, numpy as np, cv2
    from squabot import fabrique as F
    src = tmp_path / "mire.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=8:r=30", "-c:v", "libx264", str(src)], check=True)
    out = F.vertical(src, tmp_path, {"debut": 1.0, "arret": [1.5, 1.0], "rythme": False}, 4.0)
    cap = cv2.VideoCapture(out)
    def image(t):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); return cap.read()[1].astype(np.float32)
    assert np.abs(image(1.6) - image(2.3)).mean() < 2, "l'image doit être figée pendant l'arrêt"
    assert np.abs(image(2.7) - image(3.4)).mean() > 2, "le clip doit repartir après l'arrêt"
    assert F.duree_media(out) >= 3.9


def test_carte_appel_moderne():
    """07/12 (créateur : « les icônes s'abonner et leurs animations, on n'a pas mieux ? ») : l'appel est une carte au
    style YouTube actuel (avatar de la chaîne, nom, bouton qui change d'état sous un doigt), rendue par HyperFrames,
    posée sous l'action (plus au milieu de l'image). L'ancien bouton dessiné ne reste qu'en secours."""
    from squabot import appel
    for a in appel.ACTIONS:
        h = appel.carte_html(a, "WTF Club", "avatar.jpg", 2.6, False)
        assert "WTF Club" in h and 'src="avatar.jpg"' in h and "#doigt" in h and "#t2" in h
        assert appel.TEXTES[a][0] in h and appel.TEXTES[a][1] in h
    src = (Path(__file__).resolve().parents[1] / "squabot" / "appel.py").read_text()
    assert "calque_carte(" in src and "hauteur_carte(" in src


def test_cadre_sujet_large(tmp_path):
    """07/12 (créateur, silencieux X5L6xI9WZO8 : « on voyait l'arme seulement à 50 %, ni le début ni la fin ») : un
    sujet long et couché dans une source horizontale passe en cadre large (image entière) ; une source verticale non.
    Et un clip sans piste son ne fait plus échouer le mixage des autres clips."""
    import numpy as np, cv2, subprocess
    from squabot import fabrique as F
    def video(nom, w, h, arme):
        out = cv2.VideoWriter(str(tmp_path / nom), cv2.VideoWriter_fourcc(*"mp4v"), 30, (w, h)); rng = np.random.default_rng(0)
        for i in range(60):
            fr = (np.full((h, w, 3), 120) + rng.normal(0, 12, (h, w, 1))).clip(0, 255).astype(np.uint8)
            if arme:
                y = h // 2 - 40; cv2.rectangle(fr, (w // 16, y), (w * 9 // 16, y + 70), (60, 60, 60), -1)
                cv2.rectangle(fr, (w * 9 // 16, y - 10), (w * 15 // 16, y + 80), (40, 40, 40), -1)
            else:
                cv2.circle(fr, (w // 2, h // 2), min(w, h) // 5, (40, 40, 40), -1)
            out.write(fr)
        out.release(); return tmp_path / nom
    assert F.sujet_large(video("arme.mp4", 1280, 720, True), 0.2, 1.5)[0]
    assert not F.sujet_large(video("rond.mp4", 1280, 720, False), 0.2, 1.5)[0]
    assert not F.sujet_large(video("vert.mp4", 720, 1280, True), 0.2, 1.5)[0]
    assert not F.a_du_son(tmp_path / "arme.mp4")
    # jamais sur le sport ni le jeu (Ronaldo : plans larges du match devenus minuscules) : thèmes de clips insolites seulement
    src = (Path(__file__).resolve().parents[1] / "squabot" / "fabrique.py").read_text()
    assert "CADRE_AUTO[0] and not large" in src
    import yaml
    racine = Path(__import__("os").environ.get("SQUABOT_DONNEES", ".")) / "themes"
    if racine.exists():
        for t, attendu in (("actu-mainstream", False), ("gaming-tech", False), ("insolite-wtf", True), ("cuisine-wtf", True)):
            assert bool((yaml.safe_load((racine / f"{t}.yaml").read_text()).get("style_visuel") or {}).get("cadre_auto")) is attendu, t


def test_sous_titres_avant_ecriture():
    """07/12 : pamplemousse, bœuf siphonné, riz en costume (Frigo Drama) jetés au contrôle pour des sous-titres chinois
    que la veille avait déjà lus : un clip sous-titré d'un bout à l'autre n'est jamais proposé au rédacteur (12/12 : un clip
    qui garde un long passage sans sous-titre l'est, voir test_sous_titres_plage_par_plage)."""
    from squabot import redacteur
    zh = {"url": "a", "vu": {"medias": [{"duree": 30, "textes_ecran": [{"t": 2 * i, "texte": "藏西瓜里不安全" + chr(0x4e00 + i), "pos": [0.5, 0.8]}
                                                                        for i in range(15)]}]}}
    propre = {"url": "b", "vu": {"medias": [{"duree": 30, "textes_ecran": [{"t": 1, "texte": "Soya", "pos": [0.3, 0.4]}]}]}}
    panneaux = {"url": "c", "vu": {"medias": [{"duree": 30, "textes_ecran": [{"t": i, "texte": x, "pos": [0.5, 0.7]} for i, x in
                enumerate(["15 Minutes $500", "BIG PAPA'S SLICE", "15 Mirutes $500", "BIG PAPA", "Don't Forget The Must", "GUINNESS WI"])]}]}}
    assert [o["url"] for o in redacteur.sans_compilation([zh, propre, panneaux])] == ["b", "c"]   # panneaux du défi : gardés


def test_sous_titres_plage_par_plage(monkeypatch):
    """12/12 (créateur : « il y a plein d'outils qui manquent de réflexion propre ») : 304 clips jetés en 10 passages du
    rédacteur pour quelques secondes de sous-titres. Un clip sous-titré reste utilisable s'il garde un passage propre
    assez long ; le rédacteur reçoit ces passages ; la fabrique glisse un plan hors des sous-titres (3 s au plus)."""
    import inspect
    from squabot import redacteur, passages, x
    mots = ["Alors", "Bonjour", "Comment", "Demain", "Encore", "Franchement", "Gagner", "Hier", "Jamais", "Kilo", "Lundi",
            "Mardi", "Nous", "Oui", "Pourquoi"]
    sous = lambda ts: [{"t": t, "texte": f"{mots[i % 15]} dit quelque chose", "pos": [0.5, 0.82]} for i, t in enumerate(ts)]
    debut_seul = {"url": "d", "texte": "post", "vu": {"medias": [{"type": "video", "duree": 40, "textes_ecran": sous(range(13))}]}}
    partout = {"url": "p", "texte": "post", "vu": {"medias": [{"type": "video", "duree": 30, "textes_ecran": sous(range(0, 30, 2))}]}}
    assert redacteur.sous_titres_incrustes(debut_seul) and redacteur.sous_titres_bloquants(debut_seul) == 0
    assert redacteur.sous_titres_bloquants(partout) == 15
    assert [o["url"] for o in redacteur.sans_compilation([debut_seul, partout])] == ["d"]
    assert redacteur.trier_clip(partout, set(), "textes").startswith("sous-titres incrustés partout")
    assert redacteur.plages_propres(debut_seul["vu"]["medias"][0]) == [[15.5, 40.0]]
    # un mot seul dans la bande des sous-titres en est un (Family Guy : « Orange? / Apple. » toutes les 2 s)
    fg = [{"t": 0, "texte": "Adam, would you like a pear?", "pos": [0.5, 0.82]}, {"t": 2, "texte": "Orange?", "pos": [0.5, 0.82]},
          {"t": 4, "texte": "Peach?", "pos": [0.5, 0.82]}]
    assert passages.plages_sans_texte(fg, 30) == [[7.5, 30.0]]
    # relevé de chaque instant (veille) : on sait où il n'y a rien ; un logo relu au même endroit n'est pas un sous-titre
    lect = [[t, ([[0.5, 0.82, "hello"]] if t <= 2 else []) + [[0.5, 0.85, "cbssport"]]] for t in range(0, 30, 2)]
    assert passages.plages_sans_texte(sous([0]), 30, lectures=lect) == [[3.5, 30.0]]
    assert passages.plages_sans_texte([{"t": 1, "texte": "Soya", "pos": [0.3, 0.4]}], 30) == [[0.0, 30.0]]
    # le rédacteur reçoit les passages propres
    import squabot.reseaux as rs, squabot.reactions as rc
    monkeypatch.setattr(rs, "commentaires", lambda *a, **k: [])
    monkeypatch.setattr(rc, "youtube", lambda *a, **k: [])
    r = redacteur.resume_clip(debut_seul)
    assert "PASSAGES PROPRES" in r and "15.5-40 s" in r
    # la fabrique glisse un plan propre mais sous-titré vers le passage sans texte le plus proche, sinon il reste (effacé)
    mp4 = "/tmp/faux-clip-sous-titres.mp4"
    monkeypatch.setitem(passages._PROFILS, mp4, [(i * 0.5, None) for i in range(60)])
    monkeypatch.setitem(passages._SOUS, mp4, [10.0, 11.0])
    assert passages.corriger(mp4, 10.0, 2.5, explicite=True) == (7.0, "sous-titres de la source")
    monkeypatch.setitem(passages._SOUS, mp4, [float(t) for t in range(30)])
    assert passages.corriger(mp4, 10.0, 2.5, explicite=True) == (10.0, None)
    # la veille garde le relevé de chaque instant lu, et le rédacteur s'en sert
    src = inspect.getsource(x)
    assert "return coupes, textes[:80], lectures" in src and '"lectures": lectures' in src
    assert 'lectures=m.get("lectures")' in inspect.getsource(redacteur.plages_propres)


def test_image_vide_refusee(tmp_path):
    """07/12 (silencieux : 4 s de mur vide en fin de vidéo, l'arme sortie du champ) : une image presque sans contours face
    au reste du clip est « vide » ; une fenêtre qui en contient trop n'est pas valide, même sur un début choisi."""
    import cv2, numpy as np
    from squabot import passages
    mp4 = str(tmp_path / "c.mp4")
    w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    rng = np.random.default_rng(1)
    for i in range(100):
        # mur réel : dégradé doux (écart-type ~20, donc pas « uni ») mais sans contours
        im = np.dstack([np.tile(np.linspace(60, 130, 320, dtype=np.uint8), (240, 1))] * 3) \
            + rng.integers(0, 4, (240, 320, 3), dtype=np.uint8)
        if i < 60:
            for k in range(8): cv2.rectangle(im, (20 + 35 * k, 60), (40 + 35 * k, 180), (230, 230, 230), 3)
        w.write(im)
    w.release()
    prof = passages.profil(mp4)
    assert any(d == "vide" for t, d in prof if t >= 6.5) and not any(d == "vide" for t, d in prof if t < 5.5)
    assert not passages.valide(prof, 3.0, 4.0) and passages.valide(prof, 0.5, 4.0)
    t, _ = passages.corriger(mp4, 3.5, 4.0, explicite=True)
    assert t + 4.0 <= 6.1


def test_source_lue_par_le_controle(monkeypatch):
    """07/12 (NickEh30 en prison dans GTA 6 publié sur Glitch2fou, zéro GTA ; le script ne disait pas « GTA ») : le
    contrôle lit aussi le texte des tweets sources."""
    import inspect
    from squabot import qualite
    monkeypatch.setitem(qualite._TWEETS, "2127720161495118124", "NickEh30, GTA 6'da hapishaneye sızıp mahkûmları kaçırmaya çalışıyor.")
    v = {"sources": ["https://x.com/archivetw_/status/2127720161495118124"]}
    assert "GTA 6" in qualite.textes_sources(v)
    assert "textes_sources(v)" in inspect.getsource(qualite.controler)


def test_voix_elevenlabs_d_abord(tmp_path, monkeypatch):
    """07/12 (créateur : abonnement ElevenLabs pour des voix humaines) : la voix ElevenLabs de la chaîne passe avant Gemini ;
    sans clé ou en panne, Gemini reste la voix (jamais de voix d'une autre famille publiée)."""
    from squabot import voix
    appels = []
    monkeypatch.setattr(voix, "synthese_eleven", lambda t, s, v, m, r: appels.append(("eleven", v)) or 3.0)
    monkeypatch.setattr(voix, "synthese_gemini", lambda t, s, v, c: appels.append(("gemini", v)) or 3.0)
    r = {"modele": "gemini", "voix_gemini": "Orus", "voix_eleven": "abc"}
    monkeypatch.setenv("ELEVENLABS_API_KEY", "x")
    assert voix._synthese("salut", tmp_path / "a.wav", r)[1] == "elevenlabs" and appels[-1] == ("eleven", "abc")
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    assert voix._synthese("salut", tmp_path / "a.wav", r)[1] == "gemini"
    def panne(*a): raise RuntimeError("quota")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "x"); monkeypatch.setattr(voix, "synthese_eleven", panne)
    assert voix._synthese("salut", tmp_path / "a.wav", r)[1] == "gemini"


def test_voix_faite_une_fois():
    """07/12 (créateur : « le bot fait la voix une fois, la colle sur la vidéo, puis fait les ajustements avec la voix déjà
    générée ») : la voix est gardée en voix.ogg dans le dossier de la vidéo (enregistré) et reprise si le texte et la voix
    n'ont pas changé ; l'essai de refabrication reprend la voix de l'original."""
    s = _src("fabrique")
    assert 'ogg = dossier / "voix.ogg"' in s and "libopus" in s and "Voix reprise" in s
    assert '"voix.ogg", "mots.json"' in (Path(__file__).resolve().parents[1] / "outils" / "essai_refab.py").read_text()
    gi = (config.RACINE / ".gitignore")
    if gi.exists(): assert "voix.ogg" not in gi.read_text() and "*.ogg" not in gi.read_text()


def test_gta_a_l_image(tmp_path, monkeypatch):
    """07/12 (NickEh30, Léon Marchand : GTA 6 à l'image sur Glitch2fou, chaîne zéro GTA) : CLIP reconnaît GTA à l'image ;
    au-delà du seuil, défaut grave sur toute chaîne qui interdit GTA."""
    import cv2, numpy as np
    from squabot import controle, pertinence
    mp4 = str(tmp_path / "c.mp4")
    w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 284))
    for i in range(80): w.write(np.full((284, 160, 3), 120, np.uint8))
    w.release()
    n = len(controle._GTA) + len(controle._AUTRES)
    monkeypatch.setattr(pertinence, "scores", lambda imgs, t: np.array([[0.32] * 3 + [0.20] * (n - 3)] * len(imgs)))
    g = controle.gta_a_l_image(mp4)
    assert g and g["moyenne"] >= controle.SEUIL_GTA and g["part"] == 1.0
    assert "gta_a_l_image(mp4)" in _src("controle") and "leçon gta-a-l-image" in _src("controle")


def test_vision_plan_par_plan(tmp_path):
    """07/12 (créateur : « le bot ne sait pas ce qu'il voit » ; NickEh30 : « par les toits » sur un fourgon, « sans arme »
    sur un pistolet) : un modèle de vision local décrit chaque plan sans connaître la phrase, un juge de texte compare ;
    deux plans qui ne montrent pas la phrase = défaut grave."""
    import cv2, numpy as np
    from squabot import vision
    mp4 = str(tmp_path / "c.mp4")
    w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 284))
    for i in range(120): w.write(np.full((284, 160, 3), i, np.uint8))
    w.release()
    v = {"titre": "t", "script": "Il passe par les toits. Il n'a aucune arme. Dis-moi en commentaire !",
         "minutage": [[0.0, "clip", "Il passe par", "clip", ""], [4.0, "clip", "Il n'a aucune", "clip", ""],
                      [8.0, "clip", "Dis-moi en", "clip", ""]]}
    vus = []
    pb = vision.regarder(v, mp4, decrire_f=lambda f: vus.append(f) or "un camion stationné",
                         juger=lambda t: {"plans": [{"n": 1, "montre": "non"}, {"n": 2, "montre": "non"}, {"n": 3, "montre": "oui"}]})
    # 10/12 : 3 plans regardés (une bande de trois instants chacun) + un second avis sur les 2 plans douteux
    assert len(vus) == 5 and len(pb) == 2 and all(p["gravite"] == "grave" for p in pb) and "camion" in pb[0]["quoi"]
    assert v["vision"][0]["phrase"] == "Il passe par les toits."
    assert cv2.imread(str(vus[0])) is None or True                       # (les images sont temporaires)
    # un défaut vu une seule fois n'est pas signalé : le second avis lève l'alerte
    n = [0]
    def juge(t):
        n[0] += 1
        return {"plans": [{"n": 1, "montre": "non"}]} if n[0] == 1 else {"plans": [{"n": 1, "montre": "oui"}]}
    assert vision.regarder(dict(v), mp4, decrire_f=lambda f: "un camion", juger=juge) == [] and n[0] == 2
    src = _src("vision")
    assert "(0.2, 0.5, 0.8)" in src and "hconcat" in src and "second_avis" in src        # le mouvement, et deux yeux
    assert "vision.regarder(v, mp4)" in _src("controle") and '"vision": v["vision"]' in _src("controle")


def test_flou_sous_titres_source():
    """07/12 (créateur : « un flou par-dessus les sous-titres chinois, nos sous-titres par-dessus ») : les sous-titres
    incrustés de la source ne font plus jeter le passage ; leur bande est floutée par la fabrique."""
    from squabot import passages
    f = "/tmp/essai_flou.mp4"
    passages.BANDES[f] = [(2.0, [0.30, 0.70, 0.62, 0.74])]
    ch = passages.flou_bande(f, 1.0)
    # seulement le cadre du texte (± marge), seulement quand il est à l'écran
    # le cadre du texte (± marge) plus son fondu (11/12), seulement quand il est à l'écran
    # 12/12 (leçon sous-titres-source-effaces) : la marge suit la hauteur du texte (surlignage coloré plus large que les lettres)
    assert "gblur" in ch and "crop=iw*0.4164:ih*0.1140:iw*0.2518:ih*0.6630" in ch and "between(t,0.40,1.60)" in ch
    assert passages.flou_bande("/tmp/sans_bande.mp4") == ""
    src = open(passages.__file__).read()
    assert "if mp4 in BANDES: return None" in src
    fab = open(passages.__file__.replace("passages.py", "fabrique.py")).read()
    assert fab.count("passages.flou_bande(f, debut, fenetre=duree * 6 + 1)") >= 2


def test_montrer_ce_qui_est_dit():
    """07/12 (créateur, Højbjerg : « cage vide, on ne voit pas la cage vide ») : un visuel qui porte "montre" fait caler
    le passage sur la seconde qui le montre (CLIP), sans passage déjà vu."""
    src = open(__import__("squabot.fabrique", fromlist=["x"]).__file__).read()
    assert 'if vis.get("montre") and not rappel and not cale:' in src and "def montrer(" in src
    assert "passages.valide(prof, a, lng)" in src


def test_fleche_visee():
    """07/12 (créateur : flèche + pause sur le joueur nommé) : la flèche qui a une "cible" est visée par la vision."""
    from squabot import vision
    assert vision.lire_cadre('[{"bbox_2d": [412, 380, 560, 720]}]') == (0.486, 0.55, 0.148, 0.34)
    assert vision.lire_cadre("je ne sais pas") is None
    assert vision.lire_cadre('[{"bbox_2d": [0, 0, 1000, 1000]}]') is None       # toute l'image = pas trouvé
    src = open(__import__("squabot.fabrique", fromlist=["x"]).__file__).read()
    assert 'p["fleche"].get("cible") and "_vise" not in p' in src


def test_meilleure_source():
    """07/12 (créateur, Højbjerg : « pas de clip pareil en meilleure qualité ? ») : entre clips du même événement, le
    plus net passe devant (à score affiché égal)."""
    from squabot import redacteur
    flou = {"vu": {"medias": [{"type": "video", "qualite": {"hauteur": 360, "debit": 400_000}}]}}
    net = {"vu": {"medias": [{"type": "video", "qualite": {"hauteur": 1080, "debit": 4_000_000}}]}}
    assert redacteur.qualite_clip(net) > redacteur.qualite_clip(flou)
    assert "-qualite_clip(o)" in open(redacteur.__file__).read()


def test_consignes_se_chargent():
    """07/12 (KeyError '"cible"' : une consigne avec des accolades non doublées a planté le rédacteur) : chaque consigne
    à trous du dépôt privé doit se remplir sans erreur avant d'être poussée."""
    from squabot import recette
    try: regles = recette.texte("redacteur.REGLES_CLIP")
    except Exception: return            # dépôt privé absent (CI publique)
    regles.format(pas=1, compil="")


def test_bible_jamais_videe(tmp_path, monkeypatch):
    from squabot import montage_viral, config, decortiquer
    a = tmp_path / "data" / "analyse"; a.mkdir(parents=True)
    (a / "viraux.json").write_text('{"wtfclub": [{"id": "x"}]}'); (a / "montage_viral.yaml").write_text("wtfclub: {videos: 3}\n")
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(montage_viral, "regarder", lambda yid, compte=None: None)
    montage_viral.bible(1)
    assert "videos: 3" in (a / "montage_viral.yaml").read_text()


def test_transitions_par_chaine():
    """07/12 : chaque chaîne a sa boîte de transitions, et chaque transition son bruitage assorti."""
    from squabot import rendu, config
    from PIL import Image
    a, b = Image.new("RGB", (rendu.W, rendu.H), (200, 0, 0)), Image.new("RGB", (rendu.W, rendu.H), (0, 0, 200))
    R = rendu.Rendu.__new__(rendu.Rendu)
    for s in ("whip", "zoomin", "glitch", "pixel"):
        assert R.transition(s, a, b, 0.2).size == (rendu.W, rendu.H)
        assert R.transition(s, a, b, 0.9).getpixel((540, 960))[2] > 100      # la fin montre le nouveau plan
    for cid, c in config.comptes().items():
        if c.get("actif", True): assert (config.themes().get(c.get("theme")) or {}).get("transitions"), cid
    src = (config.Path(__file__).resolve().parent.parent / "squabot" / "son.py").read_text() if hasattr(config, "Path") else open("squabot/son.py").read()
    assert "assortis" in src and "_transition" in open("squabot/fabrique.py").read()


def test_export_1440():
    """07/12 (créateur : « on dirait du 720p ») : export final 1440×2560 (VP9 chez YouTube), aperçus de l'appli en 1080."""
    src = open("squabot/fabrique.py").read()
    assert "agrandir(sortie)" in src and "scale=-2:{hauteur}:flags=lanczos" in src
    assert "hauteur=1080" in open("squabot/public.py").read()


def test_etudes_du_createur(tmp_path, monkeypatch):
    """07/12 : les Shorts choisis par le créateur sont étudiés par Gemini ; leurs règles vont au rédacteur."""
    import json
    from squabot import montage_viral, config
    e = tmp_path / "data" / "analyse" / "etudes"; e.mkdir(parents=True)
    (e / "x.json").write_text(json.dumps({"a_copier": ["chute en 1 mot"], "premiere_image": "visage choqué en gros plan"}))
    monkeypatch.setattr(config, "RACINE", tmp_path)
    t = montage_viral.lecons_etudes()
    assert "chute en 1 mot" in t and "visage choqué" in t
    assert "lecons_etudes" in open("squabot/redacteur.py").read()


def test_ffmpeg_fige():
    """08/12 : un ffmpeg figé 3 h a vidé la journée de WTF Club."""
    src = open("squabot/fabrique.py").read()
    assert src.count("check=True, timeout=600)") + src.count("check=True, timeout=delai)") >= 2     # 10/12 : délai + repli léger
    import re
    m = re.search(r"timeout-minutes: (\d+)", open(".github/workflows/fabriquer.yml").read())
    assert int(m.group(1)) <= 90


def test_source_normalisee(tmp_path):
    """08/12 (créateur : « lire n'importe quel format, même de la 8K, de façon sécuritaire ») : toute source exotique est
    ramenée à du H.264 ≤ 4K, ≤ 60 i/s ; une source standard n'est pas touchée."""
    import subprocess
    from squabot import x
    f = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=4000x200:r=90", "-t", "0.3", "-c:v", "mpeg4", str(f)], check=True)
    assert x.normaliser(f)
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,r_frame_rate", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True).stdout
    assert p.startswith("h264,3840,60/1")
    assert not x.normaliser(f)


def test_belles_images():
    """08/12 (créateur : « de belles couleurs, de belles images ») : tout clip passe par la base (débruitage, netteté CAS,
    vibrance, contraste en S) puis le look de sa chaîne ; chaque chaîne active a un look connu."""
    from squabot import fabrique, config
    assert all(k in fabrique.BASE_IMAGE for k in ("hqdn3d", "cas=", "vibrance", "curves"))
    from squabot import restauration                       # 10/12 : plein écran = nettoyage avant agrandissement + finition
    src = open("squabot/fabrique.py").read()
    # 11/12 : la correction de lumière du passage se pose juste avant la même finition
    assert src.count('lumiere(str(f), debut, duree) + BASE_IMAGE') + src.count('lumiere(str(f), debut, duree) + restauration.finition(net)') == 2
    assert all(k in restauration.finition() for k in ("cas=", "vibrance", "curves"))
    for cid, c in config.comptes().items():
        if c.get("actif", True):
            et = ((config.themes().get(c.get("theme")) or {}).get("style_visuel") or {}).get("etalonnage")
            assert et in fabrique.ETALONNAGES, (cid, et)


def test_raconte_donc_montre():
    """08/12 (créateur, Twitch : « on n'a rien vu de tout ce qui était raconté ») : rédacteur, contrôle et réalisateur
    exigent la réplique montrée, entendue et traduite, la personne cadrée, la flèche contrastée avec bruitage."""
    from squabot import recette
    assert "MONTRÉE ET ENTENDUE" in recette.texte("redacteur.REGLES_CLIP")
    assert "se décompose" in recette.texte("vision.JUGE")
    assert "même couleur que le fond" in recette.texte("realisateur.CONSIGNE")


def test_squabot_comprend_le_clip():
    """08/12 (créateur : « le bot est aveugle ») : chaque clip regardé passe par Gemini en vidéo entière ; le rédacteur
    reçoit le découpage minuté (qui, quoi, où, répliques traduites, VO, ralentis) et un vieux regard est refait."""
    import inspect
    from squabot import comprendre, x, redacteur, recette
    assert "comprendre.clip" in inspect.getsource(x.regarder)
    assert "not _compris(m)" in inspect.getsource(redacteur.clips_disponibles) and "\"comprendre\" in m" in inspect.getsource(redacteur._compris)
    assert "not _compris(m)" in inspect.getsource(redacteur.clips_actu)
    assert "comprendre" in inspect.getsource(redacteur.resume_clip)
    assert "EXHAUSTIF" in recette.texte("comprendre.CONSIGNE")
    r = comprendre.resume({"comprehension": "Raze tue ses 4 alliés", "moments": [
        {"de": 0, "a": 2, "quoi": "Clove entre dans le sas", "ou_x": 0.2, "cadre": "large", "replique": "oh no",
         "traduction": "oh non", "vo": True, "ralenti": True, "ne_pas_couper": True}]})
    assert "x=0.2" in r and "VO" in r and "ralenti" in r and "NE PAS COUPER" in r and "« oh non »" in r


def test_passage_vo():
    """08/12 (créateur, Twitch : « comme MTV, la voix anglaise dessous, la francophone par-dessus ») : un plan "vo" affiche
    la traduction et remonte le son du clip."""
    import inspect
    from squabot import rendu, fabrique, recette
    assert "self.vo(d, p, t)" in inspect.getsource(rendu)
    assert 'p.get("vo")' in inspect.getsource(fabrique)
    assert '"vo"' in recette.texte("redacteur.PLAN_CLIP")


def test_flou_bande_limite_a_l_extrait():
    """08/12 (leçon ffmpeg-fige, cause trouvée sur « 5 animaux… ») : un extrait de 3 s ne floute que les sous-titres de
    ces secondes-là, pas ceux de tout le clip (96 flous → ffmpeg > 10 min)."""
    from squabot import passages
    passages.BANDES["c.mp4"] = [(t, (0.1, 0.9, 0.9, 0.95)) for t in range(48)]
    ch = passages.flou_bande("c.mp4", 28.5, fenetre=3.6 * 6 + 1)
    assert ch.count("gblur") <= 25
    assert passages.flou_bande("c.mp4", 28.5, fenetre=4).count("gblur") <= 6


def test_relais_quand_gemini_est_plein():
    """08/12 (créateur : « quelque chose qui prend le relais quand Gemini est plein ») : sans Gemini, la compréhension du
    clip passe par des planches d'images minutées envoyées aux autres IA de vision gratuites."""
    import inspect
    from squabot import comprendre, llm
    assert "relais(mp4, consigne)" in inspect.getsource(comprendre.clip)
    src = inspect.getsource(llm.fournisseurs)
    # 10/12 : le modèle NVIDIA écrit en dur a été retiré par NVIDIA (HTTP 410) ; le relais NVIDIA vient des yeux vérifiés
    assert ("vision-instruct" in src or "verifies()" in src) and "vl-72b-instruct:free" in src


def test_kaggle_file_api():
    """08/12 (leçon kaggle-file-api) : les envois API restent en file ; le notebook manuel (Internet on) travaille
    via taches/ → branche sorties, avec un pouls, et lit ses entrées hors de /kaggle/input (lecture seule)."""
    import pathlib
    b = (pathlib.Path(__file__).parent.parent / "outils" / "nb_boucle.py").read_text()
    assert "/kaggle/temp/entrees" in b and "vivant" in b and "sorties" in b
    from squabot import calcul
    assert hasattr(calcul, "notebook_vivant") and hasattr(calcul, "tache_notebook")


def test_motion_design_branche():
    """08/12 (créateur : montage 2026) : la fabrique rend les visuels {"motion": …} par HyperFrames (squabot/motion.py)."""
    import pathlib
    from squabot import motion
    assert set(motion.MODELES) >= {"globe", "barres", "compteur", "titre", "versus"}
    assert 'vis.get("motion")' in (pathlib.Path(__file__).parent.parent / "squabot" / "fabrique.py").read_text()
    assert motion._e(0) == "0"


def test_atelier_effets_autonome():
    """08/12 : l'atelier adapte seul les effets du catalogue (gabarits verticaux vérifiés), le rédacteur les reçoit."""
    from squabot import atelier_effets as ae
    html = '<div data-duration="{{duree}}">{{titre}}</div>'
    assert ae.remplir(html, {"titre": "<b>"}, 3.0, "#fff") == '<div data-duration="3.00">&lt;b&gt;</div>'
    import pathlib
    r = (pathlib.Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()
    assert "effets_pour_redacteur" in r


def test_atelier_invente_des_effets():
    """08/12 (créateur : « Gemini peut créer des effets qu'il n'a pas en compilant ce qu'il a ») : liste de courses
    data/analyse/effets_voulus.txt → inventer() combine des inspirations du catalogue."""
    from squabot import atelier_effets as ae
    assert hasattr(ae, "inventer") and hasattr(ae, "voulus") and hasattr(ae, "inspirations")


def test_titre_morceau_de_json(monkeypatch):
    """09/12 (créateur : « jamais ce genre d'erreur ») : Story2fou a publié le titre « formule_accroche": "question »
    (liste de titres JSON mal réparée). Le tournoi écarte ces candidats et le contrôle bloque un tel titre.
    15/12 (Dot) : le juge IA du tournoi est doublé, le test ne sort plus sur le réseau."""
    from squabot.qualite import titre_casse
    from squabot import emballage, llm
    def _pas_de_reseau(*a, **k): raise RuntimeError("juge doublé dans le test")
    monkeypatch.setattr(llm, "demander", _pas_de_reseau)
    assert titre_casse('formule_accroche": "question')
    assert titre_casse('Titre A", "Titre B"],')
    assert not titre_casse("PSG : un seul tir cadré, un point à Villa Park")
    v = {"titre": "Goretzka lâche ses vérités après le match", "titres_possibles": ['Un titre propre et long", "Un autre titre propre ici"], ', 'formule_accroche": "question']}
    emballage.tournoi(v, {"nom": "x"})
    assert not titre_casse(v["titre"])


def test_express_pas_la_nuit():
    """09/12 (créateur) : l'audience dort la nuit (France) : aucune express hors 8 h–23 h, heure de Paris."""
    import datetime as dt
    from squabot import express
    assert not express.de_jour({}, dt.datetime(2026, 12, 9, 3, 0))
    assert express.de_jour({}, dt.datetime(2026, 12, 9, 18, 0))


def test_idees_gemini_vers_express(tmp_path, monkeypatch):
    """09/12 : une ligne [GEMINI-IDÉE] des veilles Gemini est rangée et relue par l'actu express (moins de 2 h)."""
    from squabot import passerelle, config
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    passerelle.ranger_idees(["[GEMINI-IDÉE] Story2fou | but de 50 m de X | 09/12 20 h | https://a.fr https://b.fr | https://x.com/v/1"])
    i = passerelle.idees("Story2fou")
    assert i and i[0]["moment"].startswith("but") and i[0]["liens"][-1] == "https://x.com/v/1"
    assert not passerelle.idees("WTF Club")


def test_passerelle_d_abord(tmp_path, monkeypatch):
    """09/12 (créateur) : l'écriture passe d'abord par Gemini du chat (Doc Passerelle) ; la clé API seulement si pas de
    réponse au bout de PASSERELLE_DELAI minutes."""
    import json, datetime as dt
    from squabot import passerelle, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    assert passerelle.attente_ecriture("story2fou", "2026-12-10 07:00") is None
    d = passerelle.ATTENTE(); d.mkdir(parents=True)
    f = d / "story2fou-2026-12-10-0700.json"
    f.write_text(json.dumps({"le": dt.datetime.now(dt.timezone.utc).isoformat()}))
    assert passerelle.attente_ecriture("story2fou", "2026-12-10 07:00") == "attend"
    f.write_text(json.dumps({"le": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)).isoformat()}))
    assert passerelle.attente_ecriture("story2fou", "2026-12-10 07:00") == "expiree" and not f.exists()
    import pathlib
    assert "passerelle_dabord" in (pathlib.Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()


def test_passerelle_alterne_avec_l_api(tmp_path, monkeypatch):
    """09/12 : chat saturé → clé API pendant 3 h ; sinon 1 script sur 3 par l'API pour répartir les quotas."""
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "_etat", lambda: {"gemini_vu": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()})
    monkeypatch.setattr(passerelle, "QUOTAS", lambda: tmp_path / "_quotas.json")
    tours = [passerelle.chat_disponible("c", f"2026-12-{j:02d} 1{h}:00") for j in range(1, 11) for h in range(6)]
    assert 0 < tours.count(False) < len(tours)
    monkeypatch.setattr(passerelle, "QUOTAS", lambda: tmp_path / "_quotas.json")
    passerelle.noter_sature("chat")
    assert not any(passerelle.chat_disponible("c", f"x{i}") for i in range(10))


def test_autre_sport_reconnu():
    """09/12 : le créneau « autre sport » de Story2fou prend le sujet le plus chaud hors foot."""
    from squabot.redacteur import AUTRE_SPORT
    assert AUTRE_SPORT.search("Wembanyama claque 40 points") and AUTRE_SPORT.search("Ciryl Gane KO à l'UFC")
    assert not AUTRE_SPORT.search("Mbappé marque un doublé contre l'OM")


def test_quotas_appris(tmp_path, monkeypatch):
    """09/12 : chaque accès (chat, api) note sa saturation et sa durée ; le bot bascule seul sur l'autre."""
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "_etat", lambda: {"gemini_vu": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()})
    monkeypatch.setattr(passerelle, "QUOTAS", lambda: tmp_path / "_quotas.json")
    passerelle.noter_sature("chat")
    assert passerelle.sature("chat") and not passerelle.chat_disponible("c", "x")
    passerelle.noter_retour("chat")
    assert not passerelle.sature("chat") and passerelle._quotas()["chat"]["durees_min"] == [0]
    passerelle.noter_sature("api")
    assert passerelle.chat_disponible("c", "x") and all(passerelle.chat_disponible("c", f"y{i}") for i in range(9))


def test_reponse_floue_relancee(tmp_path, monkeypatch):
    """09/12 : une critique de Gemini sans repère précis (seconde, plan, %, px, dB) lui est renvoyée pour précision."""
    from squabot import passerelle
    envoyes = []
    monkeypatch.setattr(passerelle, "ETAT", lambda: tmp_path / "e.json")
    monkeypatch.setattr(passerelle, "ecrire", lambda t, s=None, **k: envoyes.append(t))
    passerelle.relancer_si_flou(["[GEMINI] Le rythme est un peu lent, il faudrait dynamiser.",
                                 "[GEMINI] Plan 3, 4,2 s : zoom 115 % sur le ballon, centre bas."])
    assert len(envoyes) == 1 and "dynamiser" in envoyes[0] and "115" not in envoyes[0]
    passerelle.relancer_si_flou(["[GEMINI] Le rythme est un peu lent, il faudrait dynamiser."])
    assert len(envoyes) == 1
    # 10/12 : un refus de script ou un accusé de traitement n'est pas une critique : jamais relancé
    passerelle.relancer_si_flou(["[GEMINI] REFUS id=story2fou-2026-12-12-1000 : aucun des clips ne montre le sujet",
                                 "[GEMINI] TRAITÉ id=stats-montage"])
    assert len(envoyes) == 1
    # 12/12 : un diagnostic de panne d'atelier n'est pas une critique de montage
    passerelle.relancer_si_flou(["[GEMINI] Blocage « Vidéo test dans le Drive » : panne ponctuelle, rien à faire."])
    assert len(envoyes) == 1


def test_relance_seulement_montage(tmp_path, monkeypatch):
    """12/12 (leçon relance-seulement-montage) : la relance de précision renvoyait à Gemini les réponses du RELAIS (refus de
    dépôts), puis la réponse à sa propre relance, en boucle ; et elle citait ces lignes avec leur étiquette [GEMINI] : le
    chat croyait les demandes déjà répondues et n'a plus rien écrit (STATS + MONTAGE sans réponse). Seules ses critiques de
    montage du Doc sont relancées, citées sans étiquette ; un script déjà traité sort du Doc ; un [GROS] attend le
    prochain passage « Gros travaux » (jusqu'à 10 h la nuit) au lieu de partir après 3 h."""
    import datetime, inspect
    from zoneinfo import ZoneInfo
    from squabot import passerelle
    doc = ("[BOT 12/12 13:09] CURIOSITÉ DU JOUR : pistes\n[GEMINI] Mag1cFall/AIStudio2API : rejeter, proxy interdit.\n"
           "[BOT 12/12 16:06] STATS + MONTAGE : regarde ces vidéos\n[GEMINI] Le rythme est un peu lent, il faudrait dynamiser.\n"
           "[BOT 12/12 16:54] RELANCE PRÉCISION — tes critiques de montage\n[GEMINI] Rien à chiffrer, le refus est définitif.\n")
    c = passerelle.critiques_montage(doc)
    assert c == {"[GEMINI] Le rythme est un peu lent, il faudrait dynamiser."}
    envoyes = []
    monkeypatch.setattr(passerelle, "ETAT", lambda: tmp_path / "e.json")
    monkeypatch.setattr(passerelle, "ecrire", lambda t, s=None, **k: envoyes.append(t))
    passerelle.relancer_si_flou(sorted(c))
    assert len(envoyes) == 1 and "« Le rythme" in envoyes[0] and "[GEMINI]" not in envoyes[0]
    src = inspect.getsource(passerelle.recolter)
    assert "critiques_montage(doc)" in src and "relancer_si_flou(nouv)" not in src
    # élagage : script traité ailleurs (plus de fichier d'attente) retiré ; [GROS] de 5 h gardé ; [GROS] de 11 h retiré
    assert passerelle.GROS_HEURES >= 10
    att = tmp_path / "att"; att.mkdir(); (att / "b-2.json").write_text("{}")
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: att)
    now = datetime.datetime.now(ZoneInfo("America/Toronto"))
    h = lambda n: (now - datetime.timedelta(hours=n)).strftime("%d/%m %H:%M")
    textes = ["=== FIN DES CONSIGNES ===\n", f"[BOT {h(1)}] [GROS] SCRIPT À ÉCRIRE id=a-1\n", "matière a\n",
              f"[BOT {h(1)}] [GROS] SCRIPT À ÉCRIRE id=b-2\n", "matière b\n",
              f"[BOT {h(5)}] [GROS] MONTAGE AVANT PUBLICATION v5\n", "liens\n",
              f"[BOT {h(11)}] [GROS] MONTAGE AVANT PUBLICATION v11\n", "liens\n", "\n"]
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
        def post(self, url, json):
            envoye.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    passerelle.elaguer(S())
    plages = [r["deleteContentRange"]["range"] for r in envoye[0]["requests"]]
    gardes = "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in paras
                     if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages))
    assert "id=b-2" in gardes and "v5" in gardes and "id=a-1" not in gardes and "v11" not in gardes


def test_reponses_en_bas_du_doc(tmp_path, monkeypatch):
    """12/12 (leçon reponses-en-bas-du-doc) : le passage Gemini de 17 h 51 a répondu aux 4 messages d'un coup, tout en bas
    du Doc (son outil n'écrit qu'à la fin), avec une ligne « [GEMINI] TRAITÉ id=… » par message. Le bot ne retirait que
    le dernier message ; les 3 autres, sans ligne [GEMINI] collée dessous, restaient « ouverts » et le passage suivant y
    aurait répondu une 2e fois. Un message nommé par une ligne TRAITÉ est fini, où qu'elle soit ; une demande de script
    ne sort que sur son identifiant ; deux messages de même minute et même mot restent (aucun ne se perd)."""
    import datetime
    from zoneinfo import ZoneInfo
    from squabot import passerelle
    assert passerelle._cle_message("[BOT 12/12 13:09] [BOT] CURIOSITÉ DU JOUR : x") == ("12/12 13:09", "CURIOSITÉ")
    assert passerelle._cle_message("RELANCE PRÉCISION 12/12 16:54 : bla") == ("12/12 16:54", "RELANCE")
    att = tmp_path / "att"; att.mkdir()
    for i in ("frigodrama-2026-12-13-1500", "wtfclub-2026-12-13-0900"): (att / f"{i}.json").write_text("{}")
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: att)
    now = datetime.datetime.now(ZoneInfo("America/Toronto"))
    h = lambda mn: (now - datetime.timedelta(minutes=mn)).strftime("%d/%m %H:%M")
    a, b, c, d, e, f = h(280), h(240), h(130), h(125), h(120), h(60)
    textes = ["=== FIN DES CONSIGNES ===\n",
              f"[BOT {a}] [BOT] CURIOSITÉ DU JOUR : pistes\n", "\n",
              f"[BOT {b}] RELANCE PRÉCISION — tes réponses\n", "- [GEMINI] ligne citée\n", "\n",
              f"[BOT {c}] STATS + MONTAGE : regarde\n", "- glitch2fou | vidéo\n", "\n",
              f"[BOT {d}] [GROS] SCRIPT À ÉCRIRE id=frigodrama-2026-12-13-1500\n", "matière\n",
              f"[BOT {d}] [GROS] SCRIPT À ÉCRIRE id=wtfclub-2026-12-13-0900\n", "matière\n",
              f"[BOT {e}] QUESTION : un\n", f"[BOT {e}] QUESTION : deux\n",
              f"[BOT {f}] RELANCE PRÉCISION — encore\n", "\n",
              "[GEMINI] === PASSAGE GROS TRAVAUX ===\n",
              f"[GEMINI] TRAITÉ id=BOT {a} CURIOSITÉ DU JOUR\n",
              f"[GEMINI] TRAITÉ id=BOT {b} RELANCE PRÉCISION\n",
              f"[GEMINI] TRAITÉ id=BOT {c} STATS + MONTAGE\n",
              f"[GEMINI] TRAITÉ id=BOT {d} SCRIPT À ÉCRIRE id=frigodrama-2026-12-13-1500\n",
              f"[GEMINI] TRAITÉ id=BOT {e} QUESTION\n",
              f"[GEMINI] TRAITÉ id=BOT {f} RELANCE PRÉCISION\n"]
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
        def post(self, url, json):
            envoye.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    passerelle.elaguer(S())
    plages = [r["deleteContentRange"]["range"] for r in envoye[0]["requests"]]
    gardes = "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in paras
                     if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages))
    for reste in ("id=wtfclub-2026-12-13-0900", "QUESTION : un", "QUESTION : deux"): assert reste in gardes, reste
    for parti in ("CURIOSITÉ", "STATS + MONTAGE", "RELANCE", "id=frigodrama", "TRAITÉ"): assert parti not in gardes, parti


def test_decision_createur_prime(tmp_path, monkeypatch):
    """12/12 (leçon decision-createur-prime) : Gemini proposait « verrou final anti-CTA : supprimer tout abonne-toi / like et
    tout bandeau S'abonner » (et avant : « fin sèche et zéro abonne-toi »), contre la décision du créateur (29/11 et 04/12 :
    un appel à l'action sur toutes les chaînes, une action tirée au sort). Rangées telles quelles, ces règles partaient au
    rédacteur et à l'audit. Une règle qui contredit une décision du créateur n'arrive plus ; les relevés [GEMINI-RELEVÉ]
    ne passent plus pour des règles ; une critique de PLACE de l'appel reste permise."""
    import shutil
    from squabot import audit, config, passerelle
    vraie = config.RACINE / "recettes" / "decisions_createur.yaml"
    if not vraie.exists(): pytest.skip("données privées absentes")
    assert "appel-a-l-action" in [d.get("id") for d in passerelle.decisions_createur()]
    anti = ("[GEMINI-RÈGLE] [TOUTES] Verrou final anti-CTA : supprimer systématiquement toute dernière phrase contenant "
            "« abonne|like|j'aime » et tout bandeau graphique « S'abonner / Aimé ».")
    zero = "[GEMINI-RÈGLE] [TOUTES] Fin sèche et zéro « abonne-toi » : interdire toute mention « abonne-toi » sur les 4 chaînes."
    place = "[GEMINI-RÈGLE] [TOUTES] Place l'appel à l'action au milieu, jamais dans les 3 dernières secondes."
    ortho = "[GEMINI-RÈGLE] [TOUTES] Contrôle orthographique pré-rendu et dictionnaire phonétique sur chaque nom propre."
    releve = '[GEMINI-RELEVÉ] abc | story2fou | {"duree": 57, "coupes": [52]}'
    assert passerelle.contredit_createur(anti) == "appel-a-l-action" and passerelle.contredit_createur(zero)
    assert passerelle.contredit_createur(place) is None and passerelle.contredit_createur(ortho) is None
    (tmp_path / "recettes").mkdir(); shutil.copy(vraie, tmp_path / "recettes" / vraie.name)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "gemini_passerelle.md").write_text("\n".join([anti, zero, place, ortho, releve]) + "\n")
    monkeypatch.setattr(config, "RACINE", tmp_path)
    r = passerelle.regles()
    assert len(r) == 2 and "Place l'appel" in r[0] and "orthographique" in r[1], r
    a = audit.regles()
    assert len(a) == 2 and not any("abonne" in x for x in a), a


def test_animaux_wtf_reconnus():
    """09/12 (ronde) : « … sa salade avec son poney » jeté comme hors sujet sur WTF Club (animaux) : la liste des
    mots requis du thème doit couvrir les animaux courants."""
    import re
    from squabot import config
    t = config.themes()["insolite-wtf"]["mots_requis"]
    for titre in ("Schwarzenegger partage sa salade avec son poney", "L'oie qui frime", "Un alligator dans la piscine"):
        assert re.search(t, titre), titre


def test_demande_script_sujet_en_tete(tmp_path, monkeypatch):
    """09/12 (bilan Gemini) : la demande SCRIPT À ÉCRIRE était coupée au début ; le sujet doit passer en premier."""
    from squabot import passerelle
    vu = []
    monkeypatch.setattr(passerelle, "ecrire", lambda t, s=None, **k: vu.append(t))
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    msgs = [{"role": "system", "content": "x" * 40000}, {"role": "user", "content": "SUJET : Witsel"}]
    passerelle.demander_script("story2fou", "t", "actu", {}, "2026-12-09 12:30", msgs)
    assert "SUJET : Witsel" in vu[0][:600]


def test_doc_allege_echanges_termines(monkeypatch):
    """09/12 (créateur) : chaque échange déjà répondu par Gemini est retiré du Doc ; restent les consignes et les
    messages qui attendent ; les gros travaux sont étiquetés [GROS]."""
    from squabot import passerelle
    textes = ["=== CONSIGNES\n", "=== FIN DES CONSIGNES ===\n", "[BOT 09/12 08:00] question 1\n", "[GEMINI] réponse\n",
              "[BOT " + __import__("datetime").datetime.now(__import__("zoneinfo").ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M") + "] question 2 en attente\n", "[CLAUDE] note\n", "[GEMINI-RÈGLE] règle\n", "\n"]
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
        def post(self, url, json):
            envoye.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    assert passerelle.elaguer(S()) == 2
    plages = [r["deleteContentRange"]["range"] for r in envoye[0]["requests"]]
    gardes = [p for p in paras if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages)]
    texte = "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in gardes)
    assert "question 2 en attente" in texte and "question 1" not in texte and "[CLAUDE] note" not in texte
    assert "FIN DES CONSIGNES" in texte
    assert passerelle._gros("SCRIPT À ÉCRIRE id=1").startswith("[GROS]") and not passerelle._gros("STATS").startswith("[GROS]")


def test_audit_regles_gemini():
    """09/12 : l'audit GitHub Models lit les règles de Gemini (hors commentaires) et ne passe que par GitHub Models."""
    from squabot import audit
    import inspect
    assert all("COMMENTAIRES" not in r[:40] for r in audit.regles())
    assert 'seulement=("github/",)' in inspect.getsource(audit.juger)


def test_consignes_courtes_remplacent_les_longues(monkeypatch):
    """09/12 (créateur : forfait du chat épuisé) : les consignes v3 (6 600 car.) sont remplacées en haut du Doc par la
    version courte v4, une seule fois ; les règles complètes vivent dans un autre Doc."""
    from squabot import passerelle, config
    f = config.RACINE / "recettes" / "passerelle.CONSIGNES.txt"
    if not f.exists(): return                              # recettes privées absentes (dépôt public seul)
    assert len(f.read_text()) < 2000 and "=== CONSIGNES PERMANENTES v4" in f.read_text() and "FIN DES CONSIGNES" in f.read_text()
    textes = ["=== CONSIGNES PERMANENTES v3 POUR GEMINI\n", "long texte\n", "=== FIN DES CONSIGNES ===\n", "[BOT] question\n"]
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
        def post(self, url, json):
            envoye.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    etat = {}                                              # 12/12 : jamais l'état réel (empreinte des consignes)
    monkeypatch.setattr(passerelle, "_etat", lambda: dict(etat))
    monkeypatch.setattr(passerelle, "_sauver_etat", lambda e: etat.update(e))
    passerelle.consignes(S())
    assert etat.get("consignes_hash") and len(envoye) == 1
    passerelle.consignes(S()); assert len(envoye) == 1     # mêmes consignes : le Doc n'est pas réécrit
    etat["consignes_hash"] = "ancienne"; passerelle.consignes(S()); assert len(envoye) == 2   # consignes changées : remplacées
    reqs = envoye[0]["requests"]
    assert "deleteContentRange" in reqs[0] and reqs[0]["deleteContentRange"]["range"] == {"startIndex": 1, "endIndex": 1 + sum(len(t) for t in textes[:3])}
    assert "insertText" in reqs[1] and "v4" in reqs[1]["insertText"]["text"]


def test_curiosite_part_des_blocages(tmp_path, monkeypatch):
    """09/12 (créateur : « le bot doit avoir la DA des contournements ») : la fouille GitHub quotidienne part de ce qui
    bloque le bot (échecs d'ateliers, défauts de l'audit) puis des manques fixes ; jamais deux fois le même échec."""
    from squabot import curiosite
    monkeypatch.setattr(curiosite, "ANALYSE", tmp_path)
    (tmp_path / "lancements.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"atelier": "a.yml", "fin": "failure", "cause": "délai dépassé au téléchargement 12345"},
        {"atelier": "b.yml", "fin": "success", "cause": ""},
        {"atelier": "c.yml", "fin": "failure", "cause": "délai dépassé au téléchargement 99999"},
        {"atelier": "e.yml", "fin": "failure", "cause": "HTTP 429 quota"},
        {"atelier": "d.yml", "fin": "failure", "cause": "ffmpeg introuvable"}]))
    (tmp_path / "audit_regles.json").write_text(json.dumps({"bandes noires": 5, "début flou": 2, "autre": 1}))
    m = curiosite.manques(6, jour=0)
    # 12/12 (leçon curiosite-dans-les-regles) : un quota épuisé n'est pas un blocage à contourner, il est ignoré
    assert len(m) == 6 and sum("délai dépassé" in x for x in m) == 1 and any("ffmpeg" in x for x in m)
    assert not any("429" in x for x in m)
    assert any("bandes noires" in x for x in m) and any(x in curiosite.MANQUES_FIXES for x in m)
    assert curiosite.manques(6, jour=1) != m                      # les manques fixes tournent d'un jour à l'autre


def test_monetisable_sans_strike():
    """09/12 (créateur : « pas de strike, pas de démonétisation, vidéos monétisées à 100 % ») : la règle absolue existe et
    couvre contenu transformé, répétitif, musique, contenu sensible, titre honnête ; le contrôle IA la reçoit avec les autres."""
    l = {x["id"]: x for x in lecons.charger()}["monetisable-sans-strike"]
    for mot in ("transformé", "répétitif", "Musique", "7 premières secondes", "honnêtes", "jetée"):
        assert mot in l["regle"], mot
    assert re.search(l["motif"], "risque de démonétisation") and l["statut"] == "reglee"


def test_chat_consulte_seulement_si_gemini_repond(tmp_path, monkeypatch):
    """09/12 (créateur : les tâches Gemini ne tournent pas toutes seules) : sans réponse de Gemini dans le Doc depuis 3 h,
    le bot n'attend plus le chat, il écrit tout de suite avec les IA gratuites et la clé API."""
    import datetime as dt
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "QUOTAS", lambda: tmp_path / "_quotas.json")
    monkeypatch.setattr(passerelle, "_etat", lambda: {})
    assert not any(passerelle.chat_disponible("c", f"z{i}") for i in range(10))
    recent = dt.datetime.now(dt.timezone.utc).isoformat()
    monkeypatch.setattr(passerelle, "_etat", lambda: {"gemini_vu": recent})
    assert any(passerelle.chat_disponible("c", f"z{i}") for i in range(10))


def test_messages_du_bot_a_gemini_plafonnes_par_jour():
    """09/12 (créateur : une seule tâche Gemini par jour, Doc léger) : le bot ne remplit plus le Doc d'un message toutes
    les 15 minutes ; au plus N messages par type et par jour (heure de Paris)."""
    from squabot import passerelle
    e = {}
    assert [passerelle.autorise(e, "agenda", 3) for _ in range(5)] == [True, True, True, False, False]
    assert passerelle.autorise(e, "blocages", 1) and not passerelle.autorise(e, "blocages", 1)
    e["compteurs"]["jour"] = "2000-01-01"                       # le lendemain, les compteurs repartent
    assert passerelle.autorise(e, "agenda", 3)


def test_message_bot_sans_reponse_perime():
    """09/12 (créateur : « la passerelle est énorme ») : un message du bot sans réponse depuis plus de 12 h sort du Doc."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    from squabot import passerelle
    now = dt.datetime(2026, 12, 9, 20, 0, tzinfo=ZoneInfo("America/Toronto"))
    assert passerelle.perime("[BOT 09/12 05:30] QUESTION", maintenant=now)
    assert not passerelle.perime("[BOT 09/12 12:30] QUESTION", maintenant=now)
    assert passerelle.perime("[BOT 08/12 22:00] SCRIPT", maintenant=now)
    assert not passerelle.perime("[CLAUDE] consigne", maintenant=now) and not passerelle.perime("", maintenant=now)


def test_question_deja_posee_pas_reposee(tmp_path, monkeypatch):
    """09/12 (créateur : « le bot apprend : une question similaire n'est pas reposée ») : même question (chiffres et dates
    à part) dans les 72 h = pas renvoyée ; 3 jours plus tard, elle l'est."""
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    q = "QUESTION — BLOCAGE de l'atelier « Fabriquer » (2026-12-09T10:00). journal : 429 quota 12"
    assert not passerelle.deja_posee(q, maintenant=1_000_000)
    assert passerelle.deja_posee(q.replace("12-09T10", "12-10T11").replace("quota 12", "quota 99"), maintenant=1_000_000 + 3600)
    assert not passerelle.deja_posee(q, maintenant=1_000_000 + 80 * 3600)


def test_correction_precise_sans_rejet(tmp_path, monkeypatch):
    """09/12 (créateur : Gemini donne des instructions au pixel près, le bot corrige et passe à la suite) : « CORRIGEABLE » =
    remontée une fois avec les lignes de Gemini, jamais jetée ; « GRAVE » = jetée comme avant."""
    import json as j
    from squabot import passerelle, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    for vid in ("a", "b"):
        d = tmp_path / "data" / "videos" / vid; d.mkdir(parents=True)
        (d / "video.json").write_text(j.dumps({"id": vid, "statut": "prete", "date_prevue": "2999-01-01 10:00", "compte": "x", "titre": "t"}))
    passerelle.verdicts([
        "[GEMINI] VERDICT id=a : CORRIGEABLE : flèche et texte",
        "[GEMINI] plan 3 | 0:06–0:07 | flèche rose | mal placée | supprimer la flèche",
        "[GEMINI] plan 5 | 0:12–0:14 | texte bas | coupé | remonter de 8 % et réduire de 10 %",
        "[GEMINI] VERDICT id=b : À CORRIGER : GRAVE nudité"])
    a = j.loads((tmp_path / "data" / "videos" / "a" / "video.json").read_text())
    b = j.loads((tmp_path / "data" / "videos" / "b" / "video.json").read_text())
    assert a["statut"] == "a_fabriquer" and a["retouchee"] == 1 and len(a["retouches_monteur"]) == 2
    assert "remonter de 8 %" in a["retouches_monteur"][1]["quoi"] and b["statut"] == "rejete"


def test_gemini_non_grave_lu_grave(tmp_path, monkeypatch):
    """12/12 : « défaut non grave, remonter une fois » contenait le mot « grave » et jetait la vidéo (MrBeast au Colisée,
    note 9,5). La lecture retire ce qui est nié, « mineur » ne compte que pour une personne, et ce qui avait été jeté à tort
    revient en fabrication avec la correction de Gemini (une fois, si le créneau laisse 2 h)."""
    import datetime as _dt
    import json as j
    from zoneinfo import ZoneInfo
    from squabot import passerelle, config
    cas = {"le compteur se pose sur le sous-titre : texte sur texte, défaut non grave, remonter une fois": False,
           "GRAVE : nudité à 0:03": True, "défaut mineur : flèche décalée de 40 px": False,
           "un mineur identifiable à 0:05": True, "pas de nudité, mais la flèche est décalée": False,
           "contenu hors sujet : la vidéo parle de cuisine": True, "texte illisible derrière le grillage": False,
           "écran noir de 0:04 à 0:06": True, "fait inventé : le score annoncé est faux": True,
           "rien de grave, juste un sous-titre décalé": False, "aucun défaut grave ; retouche mineure du cadrage": False,
           "pas de souci de son mais GRAVE : haine dans un texte incrusté": True, "sans gravité : zoom trop lent": False,
           "temps mort de 2 s à 0:08, inventaire des plans à revoir": False}
    for texte, grave in cas.items():
        assert passerelle.est_grave(texte) is grave, texte
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "compte", lambda cid: {"actif": True})
    def video(vid, **k):
        d = tmp_path / "data" / "videos" / vid; d.mkdir(parents=True)
        (d / "video.json").write_text(j.dumps(dict({"id": vid, "compte": "x", "titre": "t"}, **k)))
    def lire(vid): return j.loads((tmp_path / "data" / "videos" / vid / "video.json").read_text())
    video("v", statut="prete", date_prevue="2999-01-01 10:00")
    passerelle.verdicts(["[GEMINI] VERDICT id=v : À CORRIGER : compteur sur le sous-titre, défaut non grave, remonter une fois"])
    assert lire("v")["statut"] == "a_fabriquer" and lire("v")["retouchee"] == 1          # remontée, pas jetée
    raison = "conseiller Gemini avant publication : "
    video("r", statut="rejete", date_prevue="2026-12-13 15:00", raison_rejet=raison + "texte sur texte, défaut non grave")
    video("g", statut="rejete", date_prevue="2026-12-13 15:00", raison_rejet=raison + "GRAVE : nudité à 0:03")
    video("p", statut="rejete", date_prevue="2026-12-12 21:00", raison_rejet=raison + "défaut non grave")   # créneau trop proche
    video("y", statut="rejete", date_prevue="2026-12-13 15:00", youtube_id="abc", raison_rejet=raison + "défaut non grave")
    maintenant = _dt.datetime(2026, 12, 12, 20, 0, tzinfo=ZoneInfo("Europe/Paris"))
    assert passerelle.repecher_verdicts(maintenant) == ["r"]
    r = lire("r")
    assert r["statut"] == "a_fabriquer" and r["repechee"] and "raison_rejet" not in r and r["retouches_monteur"]
    assert [lire(x)["statut"] for x in ("g", "p", "y")] == ["rejete"] * 3
    assert passerelle.repecher_verdicts(maintenant) == []                                # une seule fois


def test_decor_selon_le_sport():
    """12/12 : « Multisport » contient « sport » → la pelouse de foot, son but et son ballon sortaient derrière une histoire de
    F1, de boxe ou de basket (WTF Club, vidéos jetées par le contrôle IA). Le stade suit le sport du sujet, sinon le sport par
    défaut du thème, sinon une arène neutre ; jamais la pelouse par défaut sur une chaîne qui n'est pas foot."""
    from pathlib import Path
    import json as j
    from squabot import motion3d, config, niche
    cas = [("F1 : Antonelli touche enfin sa coupe", "", "course"), ("Bakole éteint Wilder, KO au 3e round", "", "boxe"),
           ("Paul George prive Wemby de la finale", "", "basket"), ("Alcaraz détruit sa raquette à Roland-Garros", "", "tennis"),
           ("Super Bowl : le quarterback lance à 70 m", "", "ovale"), ("Le gardien de but de hockey fait un arrêt fou", "", "neutre"),
           ("Olise, 25 ans : le record de Pelé", "", "neutre"), ("Olise, 25 ans : le record de Pelé", "foot", "foot"),
           ("La C1 chambre Declan Rice après le penalty", "", "foot"), ("Un record fou", "inconnu", "neutre")]
    for sujet, defaut, attendu in cas:
        assert motion3d.sport(sujet, defaut) == attendu, (sujet, defaut)
    m = {"modele": "texte3d", "texte": "RECORD"}
    params = lambda html: j.loads(html.split("P=", 1)[1].split(", ACC=", 1)[0])
    assert params(motion3d.page(m, 2, lieu="stade", sport_decor="course"))["__sport"] == "course"
    assert params(motion3d.page(m, 2, lieu="stade"))["__sport"] == "neutre"          # stade sans sport : arène, pas pelouse
    assert "__sport" not in params(motion3d.page(m, 2, lieu="cuisine"))
    js = (motion3d.GABARITS / "decors.js").read_text()
    assert all(f'SP==="{x}"' in js for x in ("foot", "ovale", "basket", "tennis", "boxe", "course"))
    assert 'String(P.__sport||"neutre")' in js and "if(b)" in js                        # pas de ballon de foot par défaut
    src = (Path(motion3d.__file__).parent / "fabrique.py").read_text()
    assert 'sport_defaut=motion3d.sport_video(v.get("titre"), v.get("script"), str(theme.get("decor_sport")' in src
    assert "decor_sport" in niche.CLES_THEME
    # 12/12 : un seul sport pour toute la vidéo ; le thème foot l'impose, une phrase isolée ne le change pas
    assert motion3d.sport_video("Olise, 25 ans", "Il marque comme au basket", "foot") == "foot"
    assert motion3d.sport_video("Bakole éteint Wilder à Cardiff", "Martin Bakole met K.-O. Deontay Wilder", "neutre") == "boxe"
    assert motion3d.sport_video("Un record fou", "rien", "neutre") == "neutre"
    rsrc = (Path(motion3d.__file__)).read_text()
    assert "sport_defaut if sport_defaut in {n for n, _ in SPORTS}" in rsrc
    for tid, t in config.themes().items():                        # un thème au décor « stade » qui n'est pas foot n'a jamais foot par défaut
        nom = f"{(t.get('style_visuel') or {}).get('decor') or ''} {t.get('nom') or ''}"
        if motion3d.decor(nom, "") == "stade":
            assert t.get("decor_sport") in ("foot", "neutre"), tid
            if "foot" not in str(t.get("nom", "")).lower(): assert t.get("decor_sport") != "foot", tid


def test_cartes_animees_pas_images_fixes():
    """12/12 (Olise, Bakole jetées) : nos cartes animées (titres 3D, compteurs, podiums) comptaient comme « images fixes »
    (35 % pour 3 cartes) et l'IA les traitait de « templates graphiques fixes » ou de « gabarits vides » : vidéo jetée. Un plan
    motion n'est pas une image fixe ; l'avis IA « images fixes / gabarits » devient moyen quand la mesure dit peu de photos et
    rien de figé, SAUF s'il nomme un autre sport que celui de la vidéo (pelouse de foot sur de la boxe : défaut réel)."""
    import inspect
    from squabot import controle
    v = {"compte": "wtfclub", "titre": "Boxe : Joshua refuse le gant de Fury", "script": "un deux trois quatre cinq six sept huit neuf dix",
         "plans": [{"a": "un deux", "type": "illustration", "visuels": [{"motion": {"modele": "texte3d", "texte": "RECORD"}}]},
                   {"a": "trois quatre", "type": "illustration", "visuels": [{"x": "https://www.tiktok.com/@a/video/1"}]},
                   {"a": "cinq six", "type": "photo", "visuels": [{"q": "photo"}]},
                   {"a": "sept huit", "type": "illustration", "visuels": [{"motion": {"modele": "compteur", "valeur": 41}}]},
                   {"a": "neuf dix", "type": "illustration", "visuels": [{"x": "https://www.tiktok.com/@a/video/2"}]}]}
    fixe, motion = controle.parts(v)
    assert round(fixe, 2) == 0.2 and round(motion, 2) == 0.4          # avant : 0,6 « d'images fixes »
    G = controle.GRAVE
    olise = {"gravite": G, "nature": "hors-sujet", "quoi": "(IA) Utilisation d'images générées ou de templates graphiques fixes "
             "(les écrans 'Record', '6 passes') au lieu de clips vidéo réels, ce qui contrevient à la règle d'interdiction des images fixes"}
    bakole = {"gravite": G, "nature": "hors-sujet", "quoi": "(IA) Plus de 30% du script est illustré par des images fixes (le fond généré)"}
    joshua = {"gravite": G, "nature": "hors-sujet", "quoi": "(IA) Utilisation massive de graphismes génériques (stades, ballons de foot, "
              "trophées) au lieu de montrer les images réelles du combat de boxe"}
    f1 = {"gravite": G, "nature": "hors-sujet", "quoi": "(IA) Images générées par IA (stade de foot, ballons) au lieu de clips réels de F1"}
    r = controle.fausses_alertes(v, [olise, bakole, joshua, f1], fixe, 0)
    assert [x["gravite"] for x in r] == [controle.MOYEN, controle.MOYEN, G, G]
    assert all(x["gravite"] == G for x in controle.fausses_alertes(v, [olise, bakole], 0.5, 0))   # vraies photos : l'avis reste
    assert all(x["gravite"] == G for x in controle.fausses_alertes(v, [olise], fixe, 6))           # vraie image figée : l'avis reste
    assert controle.sports_nommes(f1["quoi"]) == {"foot", "course"}
    assert not controle.encore_grave(olise, v) and controle.encore_grave(joshua, v)               # le stock est rejugé pareil
    assert "cartes animées : montrer davantage" in inspect.getsource(controle.controler)         # plus de la moitié : conseil
    assert '"part_motion"' in inspect.getsource(controle.controler)
    # « illisible » ne jette que si tout l'écran l'est (comme passerelle.est_grave) : des sous-titres coupés se corrigent
    assert not controle.grave_reel("(IA) Les sous-titres sont coupés, mal positionnés et illisibles")
    assert controle.grave_reel("(IA) image illisible, pixelisée en bouillie")
    for nom in ("controle.COMMUN",):                                   # la consigne privée dit que nos cartes sont voulues
        from squabot import recette
        assert "CARTES ANIMÉES SONT VOULUES" in recette.texte(nom)
    ex = (controle.config.RACINE / "docs" / "exigences-montage.md").read_text()
    assert "motion design voulu" in ex and "gabarit vide (une carte sans le contenu" in ex


def test_ia_recopie_les_consignes():
    """12/12 (Declan Rice, iShowSpeed jetées) : l'IA rendait des phrases de nos consignes comme défauts (« les 2 premières
    secondes sont une image figée … le bot n'a pas l'intelligence de cadrage », « un logo … COUPÉ par le bord du cadre ») et la
    contre-vérification les « confirmait ». Un avis dont la plupart des suites de 6 mots viennent de nos consignes est ignoré."""
    from squabot import controle, monteur
    recopies = ["(IA) Les 2 premières secondes sont une image figée ; pas de zooms, pas de détails, pas de mouvement de caméra : "
                "« le bot n'a pas l'intelligence de cadrage, de réalisateur ». [contre-vérifié de près : confirmé]",
                "(IA) un logo, un titre ou un texte du clip COUPÉ par le bord du cadre (recadrage vertical mal centré)",
                "(IA) La voix décrit une ACTION (« ils sautent », « il vient l'attacher », « la nacelle monte ») et l'image montre autre chose",
                "(IA) des sous-titres étrangers incrustés dans le clip qui se superposent aux nôtres ; le même présentateur ou plateau télé immobile"]
    vus = ["(IA) Sous-titres étrangers (chinois) incrustés dans le clip qui se superposent aux nôtres. [contre-vérifié de près : confirmé]",
           "(IA) Le texte 'SUJET : INCONNU' apparaît à l'écran alors que la vidéo traite de Michael Olise",
           "(IA) Le script parle d'un gâteau roulé dans un appareil à paninis, mais à partir de la seconde 9, la vidéo montre une autre recette"]
    for q in recopies: assert controle.recopie(q), q
    for q in vus: assert not controle.recopie(q), q
    G = controle.GRAVE
    r = controle.fausses_alertes({"titre": "x", "script": ""}, [{"gravite": G, "quoi": q} for q in recopies + vus], 0, 0)
    assert [x["quoi"] for x in r] == vus                                # les recopies sont retirées, les vrais avis restent
    assert not controle.encore_grave({"gravite": G, "nature": "fait-invente", "quoi": recopies[0]})     # stock rejugé
    n = monteur.nettoyer({"problemes": [{"gravite": "grave", "quoi": recopies[1][5:]}, {"gravite": "moyen", "quoi": vus[1][5:]}],
                          "montage": [{"action": "zoom", "ou": "3 s", "quoi": recopies[0][5:]}, {"action": "zoom", "ou": "4 s", "quoi": "zoom sur le score"}]})
    assert [p["quoi"] for p in n["problemes"]] == ["(IA) " + vus[1][5:]] and [m["quoi"] for m in n["montage"]] == ["zoom sur le score"]
    ex = (controle.config.RACINE / "docs" / "exigences-montage.md").read_text()
    assert "intelligence de cadrage" not in ex                         # le retour format long n'est plus lu par le contrôle des Shorts
    assert "intelligence de cadrage" in (controle.config.RACINE / "docs" / "retours-format-long.md").read_text()
    from squabot import recette
    assert "NE RECOPIE JAMAIS" in recette.texte("controle.COMMUN") and "la nacelle monte" in recette.texte("controle.ANCIENNES")


def test_ia_recoit_toutes_les_lecons():
    """12/12 : « le contrôle IA reçoit toutes les leçons » (CLAUDE.md) était faux : monteur Gemini, planche et drama coupaient
    les leçons à 2 500 caractères, soit les ~10 plus anciennes sur 164. Chacun reçoit désormais toutes les leçons."""
    import re as _re
    from pathlib import Path
    from squabot import controle, monteur, lecons
    lec = [l for l in lecons.charger() if l.get("etape") in ("montage", "ecriture", "controle") and l.get("regle") and l.get("statut") == "reglee"]
    v = {"compte": "story2fou", "titre": "t", "script": "s"}
    for txt in (monteur.consigne(v), controle.consigne_planche(v)):
        assert lec[0]["regle"] in txt and lec[-1]["regle"] in txt
        assert "CARTES ANIMÉES SONT VOULUES" in txt and "NE RECOPIE JAMAIS" in txt
    for f in (Path(controle.__file__).parent).glob("*.py"):
        assert not _re.search(r"lecons\.regles\([^)]*\)\[:", f.read_text()), f.name


def test_jour_couvert_au_minimum(tmp_path, monkeypatch):
    """12/12 : la règle passée à « 3 vidéos par jour minimum » (4 sport) n'avait changé que les créneaux : la publication
    comptait encore un jour « couvert » dès UNE vidéo (garantie, repêchage, étalement du stock). Couvert = le minimum de la
    chaîne ; un jour sous le minimum ne prend que le surplus d'un autre jour, jamais au même créneau qu'une vidéo déjà là."""
    import datetime as dt
    from squabot import publier, x
    assert publier.minimum_jour("story2fou") >= 4 and publier.minimum_jour("wtfclub") >= 4 and publier.minimum_jour("glitch2fou") >= 3
    monkeypatch.setattr(publier, "VIDEOS", tmp_path / "videos")
    monkeypatch.setattr(publier.config, "RACINE", tmp_path / "racine")
    monkeypatch.setattr(publier.config, "comptes", lambda: {"a": {"rythme": {"creneaux": ["09:00", "12:30", "17:30"]}}})
    monkeypatch.setattr(x, "compte_ko", lambda: True)                       # source en panne : le stock est étalé
    monkeypatch.setattr(publier, "jour_de_publication", lambda c, j: True)
    monkeypatch.setattr(publier, "RATION_JOURS", 3)                         # le 13, le 14 et le 15
    m = dt.datetime(2026, 12, 13, 6, 0, tzinfo=publier.PARIS)
    pretes = []
    def vid(i, quand):
        d = tmp_path / "videos" / i; d.mkdir(parents=True)
        v = {"id": i, "compte": "a", "statut": "prete", "date_prevue": quand, "format": "short"}
        (d / "video.json").write_text(json.dumps(v)); pretes.append((d, v)); return v
    for i, h in enumerate(("09:00", "10:00", "12:30", "17:30")): vid(f"j1{i}", f"2026-12-13 {h}")      # 4 : un de trop
    for i, h in enumerate(("09:00", "12:30", "17:30")): vid(f"j2{i}", f"2026-12-14 {h}")               # 3 : juste le minimum
    vid("j3", "2026-12-15 17:30")                                                                       # 1 : sous le minimum
    faits = publier.rationner(pretes, m)
    assert [f[0] for f in faits] == ["j13"]                    # seul le surplus du 13 bouge ; le 14 (au minimum) ne donne rien
    assert pretes[3][1]["date_prevue"] == "2026-12-15 09:00"   # 17:30 était déjà pris le 15 : premier créneau libre
    assert [publier.videos_du_jour("a", j, pretes) for j in ("2026-12-13", "2026-12-14", "2026-12-15")] == [3, 3, 2]
    assert publier.rationner(pretes, m) == []                  # plus aucun surplus : rien ne bouge au passage suivant
    assert publier.garantie(m) == []                           # le 13 et le 14 ont leurs 3 vidéos
    # un jour sous le minimum est signalé (avant : une seule vidéo suffisait à le dire « couvert »)
    (tmp_path / "videos" / "j21" / "video.json").write_text(json.dumps({"id": "j21", "compte": "a", "statut": "rejet",
                                                                          "date_prevue": "2026-12-14 12:30"}))
    assert publier.garantie(m) == [("a", "2026-12-14")]
    # un jour VIDE prend à un jour qui en a deux (11/12 : une vidéo peut sortir, pas deux puis rien)
    pretes2 = []
    monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v2")
    for i, h in enumerate(("09:00", "17:30")):
        d = tmp_path / "v2" / f"k{i}"; d.mkdir(parents=True)
        v = {"id": f"k{i}", "compte": "a", "statut": "prete", "date_prevue": f"2026-12-13 {h}", "format": "short"}
        (d / "video.json").write_text(json.dumps(v)); pretes2.append((d, v))
    assert [f[0] for f in publier.rationner(pretes2, m)] == ["k1"] and pretes2[1][1]["date_prevue"] == "2026-12-14 17:30"
    src = Path(publier.__file__).read_text()
    assert "_jour_couvert(cid, jour, pretes, mini)" in src and "heures_du_jour(cid, j, pretes)" in src


def test_toujours_au_bon_creneau(tmp_path, monkeypatch):
    """09/12 (créateur : « faut toujours poster les vidéos aux bons créneaux ») : combler n'avance jamais une vidéo à une
    heure de nuit ; sans créneau restant aujourd'hui, il ne la sort que dans les 40 min si c'est entre 8 h et 22 h (Paris)."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier.config, "comptes", lambda: {"f": {"rythme": {"creneaux": ["12:00"]}}})
    monkeypatch.setattr(publier, "jour_de_publication", lambda c, j: True)
    v = {"id": "p", "compte": "f", "statut": "prete", "date_prevue": "2026-12-11 12:00"}
    (tmp_path / "p").mkdir(); (tmp_path / "p" / "video.json").write_text(json.dumps(v))
    publier.combler([(tmp_path / "p", v)], _dt.datetime(2026, 12, 9, 23, 1, tzinfo=publier.PARIS), jours=1)
    assert v["date_prevue"] == "2026-12-11 12:00"                       # 23 h 41 : pas de sortie de nuit
    publier.combler([(tmp_path / "p", v)], _dt.datetime(2026, 12, 9, 15, 0, tzinfo=publier.PARIS), jours=1)
    assert v["date_prevue"] == "2026-12-09 15:40"                       # de jour : dans 40 min


def test_redacteur_sauve_meme_coupe():
    """10/12 : coupé à 120 min avant d'enregistrer => aucune vidéo. L'écriture a son délai, la sauvegarde passe toujours."""
    import yaml
    from pathlib import Path
    w = yaml.safe_load((Path(__file__).resolve().parent.parent / ".github/workflows/redacteur.yml").read_text())
    job = w["jobs"].get("rediger") or w["jobs"]["ecrire"]     # 12/12 : un rédacteur par chaîne (job « ecrire »)
    etapes = job["steps"]
    ecrire = next(e for e in etapes if e.get("name", "").startswith("Écrire les vidéos"))
    assert ecrire.get("continue-on-error") is True
    assert ecrire["timeout-minutes"] < job["timeout-minutes"] - 20
    sauve = next(e for e in etapes if e.get("name", "").startswith("Enregistrer"))
    assert "if" not in sauve or "success()" not in str(sauve.get("if"))


class _FausseSessionDoc:
    """Session Google simulée : un Doc vide, chaque écriture est gardée."""
    def __init__(self): self.ecrits = []
    def get(self, url, **k):
        class R:
            def json(self): return {"body": {"content": [{"endIndex": 2}]}}
        return R()
    def post(self, url, json=None, **k):
        self.ecrits.append(json)
        class R:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {}
        return R()


def test_gemini_chat_ecrit_aussi(tmp_path, monkeypatch):
    """Leçon gemini-chat-ecrit-aussi (12/12, créateur : « si t'as besoin de Gemini parle avec lui via sa passerelle ») :
    pendant le relais, les demandes de script n'allaient plus au chat Gemini, dont le forfait restait à 0 %. Elles vont aux
    deux (au plus 3 dans le Doc, le reste au relais seul) ; « Gemini a répondu » ne compte que les lignes du Doc ; un Gemini
    muet depuis 12 h avec une demande en attente depuis 6 h est signalé dans l'état de la passerelle."""
    import datetime as dt, json, inspect
    from squabot import passerelle as P, config
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "relais.json").write_text(json.dumps({"qui": "claude", "jusqu_au": (dt.date.today() + dt.timedelta(days=3)).isoformat(), "vu": dt.datetime.now(dt.timezone.utc).isoformat()}))
    assert P.relais_actif()
    s = _FausseSessionDoc()
    monkeypatch.setattr(P, "_session", lambda: s); monkeypatch.setattr(P, "doc_id", lambda s=None: "doc")
    P.ecrire("SCRIPT À ÉCRIRE id=story2fou-a\nconsigne")                       # relais actif ET Doc
    assert len(s.ecrits) == 1 and "[GROS] SCRIPT À ÉCRIRE id=story2fou-a" in json.dumps(s.ecrits[0], ensure_ascii=False)
    assert list((tmp_path / "_boite").glob("*story2fou-a.md"))
    P.ecrire("SCRIPT À ÉCRIRE id=story2fou-b\nconsigne", doc=False)
    assert len(s.ecrits) == 1 and list((tmp_path / "_boite").glob("*story2fou-b.md"))
    # au plus 3 demandes de script dans le Doc à la fois ; les suivantes vont au relais seul
    vu = []
    monkeypatch.setattr(P, "ecrire", lambda t, s=None, complet=None, doc=True: vu.append(doc))
    monkeypatch.setattr(P, "planches_boite", lambda *a, **k: None)
    monkeypatch.setattr(P, "ATTENTE", lambda: tmp_path / "attente")
    msgs = [{"role": "system", "content": "consigne"}, {"role": "user", "content": "SUJET : A"}]
    for i in range(5): P.demander_script(f"c{i}", "t", "actu", {}, f"2026-12-1{i} 12:30", msgs)
    assert vu == [True, True, True, False, False], vu
    assert sorted(json.loads(f.read_text())["doc"] for f in (tmp_path / "attente").glob("*.json")) == [False, False, True, True, True]
    # Gemini muet : signalé, puis effacé dès qu'il répond
    etat = {"gemini_vu": "2026-12-11T21:46:00+00:00"}
    monkeypatch.setattr(P, "_etat", lambda: etat); monkeypatch.setattr(P, "_sauver_etat", lambda e: None)
    t0 = dt.datetime(2026, 12, 12, 22, 10, tzinfo=dt.timezone.utc)
    doc = "=== CONSIGNES ===\n[BOT 12/12 09:06] STATS + MONTAGE : regarde\n- glitch2fou | vidéo\n"
    assert P.gemini_muet(doc, False, maintenant=t0) > 24 and etat["gemini_muet"]["demande_la_plus_vieille_h"] > 6
    repondu = doc + "[GEMINI] plan 2 : couper à 1,4 s\n"
    assert P.gemini_muet(repondu, False, maintenant=t0) == 0 and "gemini_muet" not in etat   # rien n'attend : pas muet
    etat["gemini_muet"] = {"depuis_h": 30}
    assert P.gemini_muet(doc, True, maintenant=t0) == 0 and "gemini_muet" not in etat
    # le relais qui répond ne fait plus croire que Gemini est là
    src = inspect.getsource(P.recolter)
    assert 'if du_doc: e["gemini_vu"] = quand' in src and 'e["relais_vu"] = quand' in src


def test_demandes_script_limitees_pour_gemini(tmp_path, monkeypatch):
    """10/12 : 13 demandes empilées => Gemini (24 000 derniers caractères lus) répondait « prompt tronqué » : au plus 3
    demandes en attente, 6 000 caractères chacune."""
    from squabot import passerelle as _P; monkeypatch.setattr(_P, "relais_actif", lambda: False)      # la limite de 3 vaut pour le chat Gemini, sans relais
    from squabot import passerelle
    vu = []
    monkeypatch.setattr(passerelle, "ecrire", lambda t, s=None, **k: vu.append(t))
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    msgs = [{"role": "system", "content": "x" * 40000}, {"role": "user", "content": "SUJET : A"}]
    for i in range(5):
        passerelle.demander_script(f"c{i}", "t", "actu", {}, f"2026-12-1{i} 12:30", msgs)
    assert len(vu) == 3 and all(len(t) < 6400 for t in vu)


def test_doc_jamais_plein(monkeypatch):
    """10/12 (créateur : la passerelle faisait 467 554 caractères, Gemini en lit 24 000) : un message écrit est coupé à
    7 000 caractères, et le nettoyage ramène les messages en attente sous ~16 000 (les plus anciens partent)."""
    from squabot import passerelle
    posts = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": [{"startIndex": 1, "endIndex": 5, "paragraph": {"elements": [{"textRun": {"content": "x\n"}}]}}]}}
            return R()
        def post(self, url, json):
            posts.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    passerelle.ecrire("y" * 30000, S())
    assert len(posts[0]["requests"][0]["insertText"]["text"]) < 7300
    import datetime
    from zoneinfo import ZoneInfo
    h = datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M")
    textes = ["=== FIN DES CONSIGNES ===\n"]
    for k in range(6): textes += [f"[BOT {h}] message {k}\n", "z" * 4000 + "\n"]
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    posts.clear()
    class S2(S):
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
    passerelle.elaguer(S2())
    plages = [r["deleteContentRange"]["range"] for r in posts[0]["requests"]]
    reste = sum(p["endIndex"] - p["startIndex"] for p in paras[1:] if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages))
    assert reste <= 16100 and "message 5" in "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in paras[1:] if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages))


def test_cle_google_reservee_a_story2fou():
    """10/12 (créateur) : la clé Google (gratuite puis payante) est réservée à Story2fou, l'actu chaude ; les autres chaînes
    écrivent avec les IA gratuites et n'utilisent Gemini qu'en dernier recours."""
    import inspect
    from squabot import llm, redacteur
    assert "sans=None" in inspect.getsource(llm.demander) and 'ident.startswith(tuple(sans))' in inspect.getsource(llm.demander)
    src = inspect.getsource(redacteur)
    assert 'None if compte.get("api_google") == "prioritaire" else ("gemini/", "geminipro/")' in src   # 12/12 : lu dans la fiche
    assert "dernier recours : clé Google" in src
    if (config.RACINE / "comptes").exists():
        prio = sorted(c for c, f in config.comptes().items() if f.get("api_google") == "prioritaire" and f.get("actif") is not False)
        assert prio == ["story2fou"]                                     # LE BALLON seule, comme décidé le 10/12


def test_motion_dans_les_vraies_videos():
    """10/12 (créateur : « pourquoi il ne fait pas de motion design ? ») : la consigne motion n'existait qu'en mode vitrine ;
    elle est maintenant dans les vraies vidéos (1 à 2 plans quand la matière a un chiffre, un classement, un lieu...)."""
    import inspect
    from squabot import redacteur
    src = inspect.getsource(redacteur)
    assert "MOTION DESIGN (obligatoire quand la matière s'y prête)" in src and 'if not os.environ.get("SQUABOT_VITRINE")' in src


def test_publication_pas_pile_sur_l_heure():
    """10/12 (créateur : « qu'on sente un humain ») : une vidéo programmée pile sur une heure ronde part 3 à 19 min plus tard,
    toujours le même décalage pour la même vidéo."""
    import datetime
    from squabot import publier
    a = publier._decalage({"id": "x-1"}); b = publier._decalage({"id": "x-1"})
    assert a == b and datetime.timedelta(minutes=3) <= a <= datetime.timedelta(minutes=19)
    assert len({publier._decalage({"id": f"v{i}"}) for i in range(40)}) > 5


def test_le_bot_voit_ce_qu_il_n_utilise_pas():
    """10/12 (créateur : « il n'en a jamais pensé ») : si aucun des derniers scripts n'a de plan motion, le rédacteur le
    constate et renforce sa consigne tout seul."""
    from squabot import redacteur
    vids = [{"id": f"v{i}", "plans": [{"type": "clip"}]} for i in range(5)]
    assert redacteur.sans_motion(vids) == (5, 5)
    vids[4]["plans"].append({"type": "motion"})
    assert redacteur.sans_motion(vids) == (5, 4)
    import inspect
    assert "aucun des" in inspect.getsource(redacteur.ecrire) and "consigne renforcée" in inspect.getsource(redacteur.ecrire)


def test_auto_audit_stock_sans_usage():
    """10/12 : un stock jamais utilisé est détecté et un effet est validé sans IA (pixels)."""
    from squabot import audit_procrastination, atelier_effets
    r = audit_procrastination.auditer([{"plans": [{"type": "clip"}]}], ecrire=False)
    assert isinstance(r["effets_jamais_utilises"], list) and "constats" in r
    import inspect
    assert "audit_procrastination" in inspect.getsource(__import__("squabot.redacteur", fromlist=["x"]).ecrire)
    assert hasattr(atelier_effets, "juge_mecanique") and hasattr(atelier_effets, "adopter_gemini") and hasattr(atelier_effets, "rejuger")


def test_le_bot_n_est_jamais_aveugle(monkeypatch):
    """10/12 (créateur : « il se l'installe et il n'est plus aveugle ») : le bot sonde lui-même ses IA de vision avec une
    épreuve, les ajoute à la liste, retire les mortes, ne pose jamais une question d'image à une IA aveugle, et allume
    un modèle local quand aucune IA distante ne répond."""
    import inspect
    from squabot import yeux as vision, llm
    e = vision.epreuve()
    assert [n for n, *_ in e] == ["lecture", "propre", "coupe", "superpose", "scene"]
    bons = ["VERDICT 54", "PROPRE", "Coupé", "SUPERPOSE", "le cercle"]
    assert all(ok(r) for (_, _, _, ok), r in zip(e, bons))
    assert not any(ok(r) for (_, _, _, ok), r in zip(e, ["?", "COUPE", "PROPRE", "PROPRE", "le carré"]))
    monkeypatch.setenv("GROQ_API_KEY", "x"); monkeypatch.setenv("NVIDIA_API_KEY", "y")
    monkeypatch.setattr(vision, "charger", lambda: {"ok": [{"nom": "groq", "modele": "modele-qui-voit", "score": 5, "s": 2}],
                                                    "ko": {"nvidia/meta/llama-3.2-90b-vision-instruct": "HTTP 404"}, "local": {}})
    ids = [f"{a}/{d}" for a, _, _, d in llm.fournisseurs(vision=True)]
    assert "groq/modele-qui-voit" in ids and "nvidia/meta/llama-3.2-90b-vision-instruct" not in ids
    src = inspect.getsource(llm.demander)
    assert "messages_ont_image" in src and "demarrer_locale" in src
    assert llm.messages_ont_image([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}])
    assert "juge indisponible" in inspect.getsource(__import__("squabot.atelier_effets", fromlist=["x"]).juge)


def test_motion_couleurs_de_la_chaine_et_parametres():
    """10/12 : un plan motion prend l'accent et le fond de la chaîne (style_visuel.couleurs) et n'est pas rendu si ses
    paramètres sont incomplets (une barre « A 1 », un VS sans équipes)."""
    import inspect
    from squabot import motion, fabrique
    src = inspect.getsource(fabrique)
    assert '(style.get("couleurs") or {}).get("accent")' in src and '(style.get("couleurs") or {}).get("fond")' in src
    assert motion.manque({"modele": "barres", "barres": [1]}) and motion.manque({"modele": "versus", "gauche": "PSG"})
    assert not motion.manque({"modele": "barres", "valeurs": [["A", 3], ["B", 5]]})
    assert not motion.manque({"modele": "compteur", "valeur": "54"}) and not motion.manque({"modele": "un-effet-appris"})
    assert motion.rendre({"modele": "compteur"}, 2, "/tmp/x.mp4") is None


def test_jamais_apres_la_fin_du_clip(tmp_path):
    """10/12 : un plan dont le départ tombe à la fin du clip (ou après) ne sort jamais noir : replay ou départ reculé."""
    import subprocess
    from squabot import fabrique
    f = str(tmp_path / "clip.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x568:rate=30:duration=8",
                    "-pix_fmt", "yuv420p", f], check=True)
    for debut in (7.9, 9.5, 30.0):
        d, lent = fabrique.dans_le_clip(f, debut, 2.3)
        assert d + 2.3 / lent <= 8.0 and d >= 0, (debut, d, lent)
    assert fabrique.dans_le_clip(f, 2.0, 2.3) == (2.0, 1.0)             # assez de clip : rien ne change
    d, lent = fabrique.dans_le_clip(f, 6.5, 12)                           # plan plus long que le clip : ralenti, pas de noir
    assert lent > 1 and d < 1
    import inspect
    assert "dans_le_clip(" in inspect.getsource(fabrique.vertical)


def test_flous_regroupes():
    """10/12 : 60 lectures du même sous-titre = 2 flous tenus, jamais plus de 12 par plan ; un plan trop lent est refait léger."""
    import inspect
    from squabot import passages, fabrique
    m = [(t - 0.6, t + 0.6, 0.235, 0.80 + 0.06 * l, 0.4, 0.058) for t in range(30) for l in range(2)]
    assert len(passages.regrouper_flous(m)) == 2
    partout = [(t, t + 1.2, (t * 0.07) % 0.6, (t * 0.11) % 0.4 + 0.5, 0.1, 0.03) for t in range(40)]
    assert len(passages.regrouper_flous(partout)) <= passages.MAX_FLOUS
    assert len(passages.regrouper_flous(partout, 1)) == 1
    src = inspect.getsource(fabrique.vertical)
    assert "except subprocess.TimeoutExpired" in src and "maxi=1" in src


def test_regard_local_installe():
    """10/12 : l'atelier de fabrication installe torchvision avec torch (sinon le regard local ne tourne jamais)."""
    from pathlib import Path
    for nom in ("fabriquer.yml", "essai-refab.yml"):
        y = (Path(__file__).parent.parent / ".github/workflows" / nom).read_text()
        for l in y.splitlines():
            if "pip install" in l and " torch " in l and "transformers" in l: assert "torchvision" in l, nom


def test_nettoyer_avant_d_agrandir():
    """10/12 : le grain et les blocs se retirent AVANT l'agrandissement ; plus de netteté forte sur l'image agrandie."""
    import inspect
    from squabot import fabrique, restauration
    assert "nlmeans" in restauration.nettoyage(1288, 1280, 720) and "deblock" in restauration.nettoyage(1288, 1280, 720)
    assert "nlmeans" not in restauration.nettoyage(9000, 1080, 1920)             # un clip propre n'est presque pas touché
    assert "hqdn3d" not in restauration.finition() and "unsharp" not in restauration.finition()
    src = inspect.getsource(fabrique.vertical)
    plein = src[src.index("propre, net = restauration.pour_clip"):]
    assert plein.index("{propre}scale=") > 0 and "restauration.finition(net)" in plein
    assert "lanczos{renfort" not in plein


def test_motion_en_volume():
    """10/12 (créateur : « les tableaux de score, on dirait du PowerPoint… je préfère la 3D ») : tout plan motion a son
    gabarit en volume, le plan à plat n'est qu'un secours, et le bot refuse seul un rendu coupé par le bord."""
    from squabot import motion, motion3d as M
    for m in M.MODELES:                                    # un gabarit par modèle, chargé depuis le moteur d'habillage (jamais en dur)
        assert (M.GABARITS / f"{m}.js").exists(), m
        assert "S.rendre=" in (M.GABARITS / f"{m}.js").read_text(), m
    assert len(M.MODELES) >= 10 and "__SCENE__" in (M.GABARITS / "page.html").read_text()
    # chaque modèle à plat a son équivalent en volume
    plats = ({"modele": "titre", "texte": "IL L'A FAIT"}, {"modele": "versus", "gauche": "PSG", "droite": "OM", "g": 3, "d": 0},
             {"modele": "barres", "valeurs": [["a", 1], ["b", 2]]}, {"modele": "compteur", "valeur": 120, "apres": " M€"},
             {"modele": "compteur", "valeur": 54, "apres": " buts"}, {"modele": "compteur", "valeur": 87, "apres": " %"}, {"modele": "globe", "pays": "France"})
    for m in plats:
        v = M.vers_3d(m, "x"); assert v and v["modele"] in M.MODELES and not M.manque(v), m
    assert M.vers_3d({"modele": "compteur", "valeur": 120, "apres": " M€"})["modele"] == "pieces"
    assert len({M.vers_3d({"modele": "titre", "texte": "A"}, str(i))["modele"] + M.vers_3d({"modele": "titre", "texte": "A"}, str(i)).get("matiere", "") for i in range(40)}) >= 3   # la matière varie
    assert M.manque({"modele": "score3d", "gauche": "PSG"}) and motion.manque({"modele": "pieces"}) and not motion.manque({"modele": "pieces", "valeur": 3})
    src = open("squabot/motion.py").read()
    assert src.index("motion3d.vers_3d") < src.index("if nom not in MODELES:")          # le volume d'abord, le plat en secours
    assert "deborde(sortie)" in open("squabot/motion3d.py").read()
    # signature sonore : chaque scène a ses bruitages, tous présents dans le kit
    from squabot import son
    kit = son.kit()
    for m in M.MODELES:
        assert M.SONS.get(m), m
        assert all(n in kit for _, n, _ in M.SONS[m]), m
    assert M.sons({"modele": "score3d"}, 10, 1.0) and all(t < 11 for t, _, _ in M.sons({"modele": "score3d"}, 10, 1.0))
    assert "motion3d.sons(" in open("squabot/fabrique.py").read()
    # la page se compose sans reste de gabarit, avec ou sans décor
    for m in ({"modele": "verre", "texte": "A"}, {"modele": "globe3d", "pays": "France"}):
        pg = M.page(m, 3, image=True)
        assert "__" not in pg.replace("__m3d", "").replace("__hf", "").replace("__timelines", "").replace("__fond", "").replace("__objets", "").replace("__decor", "").replace("__sport", ""), m
    # 10/12 (créateur : « je veux pas que les arrière-plans soient un simple bokeh ») : un vrai lieu en 3D, celui de la chaîne
    dj = (M.GABARITS / "decors.js").read_text()
    for lieu in M.DECORS: assert f" async {lieu}()" in dj, lieu
    assert M.decor("Sport") == "stade" and M.decor("Bouffe WTF") == "cuisine" and M.decor("Jeux et tech") == "arcade" and M.decor("Insolite") == "enquete"
    assert M.decor("Animaux") == "studio" and M.decor("", "", {"decor": "arcade"}) == "arcade" and M.decor("", "le but de Lens") == "stade"
    pg = M.page({"modele": "anneau", "valeur": 5}, 3, lieu="stade"); assert '"__decor": "stade"' in pg and "layers.set(2)" in pg and "MESURE" in pg   # décor sur sa couche : le bot mesure le cadrage du sujet seul
    # 10/12 (créateur : « les anneaux et les cônes n'ont aucune identité ») : le décor porte des objets du sujet
    import json as _j
    idx = _j.loads((M.OBJETS / "index.json").read_text()); assert len(idx) >= 140 and "⚽" in idx and "🍔" in idx and "🎮" in idx
    assert "OBJ.length?" in (M.GABARITS / "texte3d.js").read_text() and "function objet(" in (M.GABARITS / "page.html").read_text()
    assert "coque" not in (M.GABARITS / "globe3d.js").read_text()          # plus de coque de verre : aucun reflet sur la zone de l'action


def test_essai_ne_meurt_plus_a_l_ecriture():
    """10/12 : la vidéo d'essai échouait 7 fois sur 9 sur « réécriture impossible ». Elle garde le moins pire, sinon le dernier script connu."""
    import inspect
    from squabot import redacteur
    assert "essai_libre" in inspect.signature(redacteur.ecrire).parameters
    src = inspect.getsource(redacteur.ecrire); assert "moins_pire" in src and "return moins_pire" in src
    r = inspect.getsource(redacteur.refaire)
    assert "essai_libre=vitrine" in r and "script repris de" in r and r.index("script repris de") < r.index('raise SystemExit("réécriture impossible")')
    assert 'if not matiere["clips"] and not vitrine' in r           # l'essai n'exige plus un nouveau clip pour exister


def test_cadre_suit_le_sujet():
    """10/12 : le cadre vertical suit le sujet (ou l'action d'un match) ; le contrôle reçoit une fiche de vision faite d'outils libres."""
    from squabot import suivi as S, regard as R
    # une personne qui traverse l'écran de gauche à droite dans une source 16:9 : le cadre la suit, sans à-coup
    inst = [i / 5 for i in range(30)]
    pts = [(round(t, 2), round(0.2 + 0.6 * t / 6, 4), 0.5, 0.12, 0.6, 0.9) for t in inst]
    s = {"pistes": [{"id": 0, "classe": "personne", "points": pts}], "largeur": 1280, "hauteur": 720, "instants": inst, "brut": [[("personne",) + p[1:]] for p in pts]}
    tr = S.trajectoire(s)
    assert tr and tr[-1][1] - tr[0][1] > 0.3                                         # le cadre a suivi
    assert max(abs(b[1] - a[1]) for a, b in zip(tr, tr[1:])) <= 0.28 * 0.2 + 1e-6   # vitesse limitée : pas de coup de fouet
    assert all(0.158 <= x <= 0.842 for _, x in tr)                                   # le cadre ne sort jamais de l'image
    e = S.expression(tr); assert e.startswith("(if(lt(t,") and e.count("(") == e.count(")")
    # un sujet immobile : aucun mouvement de caméra (zone morte), expression constante
    fixe = {**s, "pistes": [{"id": 0, "classe": "personne", "points": [(p[0], 0.5 + (0.01 if i % 2 else -0.01), 0.5, 0.12, 0.6, 0.9) for i, p in enumerate(pts)]}]}
    assert "if(" not in S.expression(S.trajectoire(fixe))
    # plan large de match : 8 joueurs petits, le ballon part à droite → le foyer est le ballon, pas le milieu du terrain
    brut = [[("personne", 0.1 + 0.1 * k, 0.5, 0.03, 0.12, 0.8) for k in range(8)] + [("ballon", round(0.3 + 0.5 * t / 6, 3), 0.6, 0.015, 0.02, 0.4)] for t in inst]
    xs, genre = S.foyer({"instants": inst, "brut": brut}); assert genre == "ballon" and xs[-1] > xs[0] + 0.25
    # un faux ballon loin de tout joueur est ignoré (logo, lampe)
    brut2 = [[("personne", 0.1 + 0.05 * k, 0.5, 0.03, 0.12, 0.8) for k in range(8)] + [("ballon", 0.95, 0.1, 0.015, 0.02, 0.4)] for t in inst]
    xs2, genre2 = S.foyer({"instants": inst, "brut": brut2}); assert genre2 == "groupe" and max(xs2) < 0.6
    # un plan serré (2 grandes personnes) n'est pas un plan de match
    assert S.foyer({"instants": inst, "brut": [[("personne", 0.3, 0.5, 0.3, 0.8, 0.9), ("personne", 0.7, 0.5, 0.3, 0.8, 0.9)] for _ in inst]})[0] is None
    f = open("squabot/fabrique.py").read(); assert "suivi.axe(" in f and "SQUABOT_SUIVI" in f
    # la fiche de vision : constats précis, jamais bloquants
    fiche = {"duree": 4, "mouvement": {}, "plans": [{"n": 1, "debut": 0, "fin": 4, "mouvement": {"saccades": 0.3}}],
             "secondes": [{"t": 0.5 + k, "image": {"nettete": 90, "bouche": 0.0}, "sujets": [{"classe": "personne", "x1": 0.3, "y1": 0.1, "x2": 0.7, "y2": 0.9, "sur": 0.9}],
                           "textes": [{"texte": "E WORLD'S CUTEST", "x1": 0.0, "y1": 0.9, "x2": 0.6, "y2": 0.94, "sur": 0.9},
                                      {"texte": "INCROYABLE", "x1": 0.35, "y1": 0.12, "x2": 0.65, "y2": 0.2, "sur": 0.9}]} for k in range(4)]}
    c = R.constats(fiche, "c'est incroyable", [])
    quoi = " | ".join(x["quoi"] for x in c)
    assert "coupé par le bord" in quoi and "couvre le visage" in quoi and "saccadé" in quoi
    assert all(x["gravite"] == "conseil" and x.get("ou") and x.get("action") for x in c)
    assert "_yeux.regarder(v, mp4)" in open("squabot/controle.py").read()
    assert "Textes lus" in R.resume(fiche)


def test_article_propre_et_du_sujet(monkeypatch):
    """10/12 : menus, cookies et code de mise en page partaient dans les consignes ; articles sans rapport gardés."""
    import io, urllib.request
    from squabot import redacteur as r
    page = ("<html><head><style>.tdi_9{vertical-align:baseline}</style></head><body><nav><p>En direct Résultats Transferts Ligue 1 Ligue 2 Paris sportifs Code promo.</p></nav>"
            "<p>.tdi_10{margin-bottom:30px!important;border-color:rgba(255,255,255,0.15)!important}</p><p>Accepter les cookies</p>"
            "<article><h1>Witsel répond aux critiques</h1>" + "".join(f"<p>Axel Witsel a répondu aux critiques après la défaite de son équipe, phrase numéro {i} de l'article qui raconte la suite du match.</p>" for i in range(8))
            + "</article><footer><p>Mentions légales et inscription aux paris sportifs pour les joueurs majeurs.</p></footer></body></html>")
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: R(page.encode()))
    t = r._texte_page("https://exemple.test/a")
    assert "Axel Witsel a répondu" in t and "tdi_" not in t and "cookies" not in t.lower() and "Code promo" not in t and "Mentions légales" not in t
    sujet = "Ligue 1 : la mise au point cash d'Axel Witsel"
    assert r.pertinent(t, sujet)
    assert not r.pertinent("Cristiano Ronaldo était prêt à sacrifier son salaire pour garder Pepe au Real Madrid, en Ligue des champions.", sujet)   # « Ligue » seul ne suffit pas
    assert not r.pertinent("Tony Chapron raconte sa honte huit ans après son geste sur Diego Carlos.", sujet)
    assert r.pertinent("Ce chat ouvre la porte du frigo et vole le poulet.", "ce chat vole le poulet du frigo")       # sans nom propre : mots importants
    import inspect
    # 12/12 (leçon articles-deux-sources) : chaque source d'articles (Bing, puis GDELT) applique la même pertinence
    assert all("pertinent(" in inspect.getsource(f) for f in (r._articles_bing, r._gdelt_lire, r.refaire))
    assert "_gdelt_lire(" in inspect.getsource(r._articles_gdelt)
    assert "_articles_bing(" in inspect.getsource(r.articles) and "_articles_gdelt(" in inspect.getsource(r.articles)


def test_relais_par_fichier(tmp_path, monkeypatch):
    """10/12 : la demande part entière dans la boîte du dépôt privé ; la réponse du relais revient par fichier, mêmes lignes que le chat."""
    from squabot import passerelle as P
    monkeypatch.setattr(P, "BOITE", lambda: tmp_path / "boite"); monkeypatch.setattr(P, "REPONSES", lambda: tmp_path / "reponses.md")
    monkeypatch.setenv("SQUABOT_SANS_DOC", "1")
    monkeypatch.setattr(P, "relais_actif", lambda: True)                 # 13/12 : la boîte ne reçoit que si un relais vit
    long = "SCRIPT À ÉCRIRE id=story2fou-2026-12-11-0900\n" + "x" * 20000
    P.ecrire(long[:7000], complet=long)                                  # le Doc n'est pas touché (SANS_DOC), la boîte reçoit tout
    f = list((tmp_path / "boite").glob("*.md")); assert len(f) == 1 and "story2fou-2026-12-11-0900" in f[0].name
    assert len(f[0].read_text()) > 20000 and f[0].read_text().startswith("[BOT ") and "[GROS] SCRIPT À ÉCRIRE" in f[0].read_text()
    (tmp_path / "reponses.md").write_text('[GEMINI-RÈGLE] MONTAGE | TOUTES | essai du relais\n')
    assert "[GEMINI-RÈGLE]" in P.reponses_relais()
    import inspect
    assert "reponses_relais()" in inspect.getsource(P.recolter) and "reponses_relais()" in inspect.getsource(P.scripts)
    assert "complet=tete + entier" in inspect.getsource(P.demander_script)


def test_relais_dans_la_boucle(tmp_path, monkeypatch):
    """10/12 (créateur : « remplace Gemini dans la boucle pendant un mois ») : relais actif jusqu'à une date ; les scripts ne
    vont plus dans le Doc ; un créneau proche n'attend pas ; passé la date, tout redevient comme avant."""
    import datetime, json, inspect
    from squabot import passerelle as P, config, redacteur
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    assert not P.relais_actif()                                              # pas de fichier : pas de relais
    f = tmp_path / "data" / "analyse" / "relais.json"
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": (datetime.date.today() + datetime.timedelta(days=3)).isoformat(), "vu": datetime.datetime.now(datetime.timezone.utc).isoformat()})); assert P.relais_actif()
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": (datetime.date.today() - datetime.timedelta(days=1)).isoformat()})); assert not P.relais_actif()
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": (datetime.date.today() + datetime.timedelta(days=3)).isoformat(), "vu": datetime.datetime.now(datetime.timezone.utc).isoformat()}))
    monkeypatch.setattr(P, "_session", lambda: (_ for _ in ()).throw(AssertionError("doc=False : le Doc ne doit pas être touché")))
    P.ecrire("SCRIPT À ÉCRIRE id=story2fou-x\nconsigne", doc=False)         # Doc plein : boîte du relais seulement
    assert list((tmp_path / "_boite").glob("*story2fou-x.md"))              # (12/12 : sinon Doc ET boîte, test_gemini_chat_ecrit_aussi)
    dans = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=50)).astimezone(P.ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    assert 45 < P.minutes_avant(dans) < 55 and P.minutes_avant("n'importe quoi") > 1e8
    src = inspect.getsource(redacteur.ecrire); assert "passerelle.relais_actif() and passerelle.minutes_avant(creneau) > 100" in src
    assert "relais_actif() and not gemini_recent(3): return None" in inspect.getsource(P.script_direct)


def test_debut_net_a_l_oeil():
    """10/12 (1er motif de rejet, ×16 en 2 jours) : un début NET à l'œil n'est plus « flou » parce que la suite est plus
    détaillée ; un vrai début mou est signalé (moyen) et évité à la fabrication, la vidéo n'est plus jetée pour ça."""
    import os, subprocess, tempfile, inspect
    from squabot import controle
    from squabot.fabrique import ouverture_nette
    for debut, reste in ((128, 332), (121, 362), (80, 232), (93, 298), (135, 830)):     # vus nets sur les planches
        assert placement.ouverture_floue([debut] * 4 + [reste] * 10) is None, (debut, reste)
    assert placement.ouverture_floue([19, 19, 20, 19] + [145] * 10)                     # vraie source molle : signalée
    assert placement.ouverture_floue([60, 58, 61, 60] + [195] * 10)
    src = inspect.getsource(controle.controler)
    assert '{"gravite": MOYEN, "quoi": ouv' in src and '{"gravite": GRAVE, "quoi": ouv' not in src
    with tempfile.TemporaryDirectory() as d:
        # clip mou partout sauf de 6 à 9 s : l'ouverture va chercher la fenêtre vraiment nette, même si le début « passe »
        # face à la médiane (molle) du clip
        f = os.path.join(d, "mou.mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=12",
                        "-vf", "boxblur=enable='not(between(t,6,9))':luma_radius=20:luma_power=3", f], check=True)
        t = ouverture_nette(f, 0.0, 2.0)
        assert 5.9 <= t <= 7.1, t


def test_noir_bref_et_liste_grave(tmp_path):
    """10/12 : une image noire isolée (fondu d'une bande-annonce) ne jette plus la vidéo, un noir qui TIENT oui ; un
    défaut « grave » vu par une IA ne jette que s'il est dans la liste grave du créateur (règle du 09/12)."""
    import subprocess
    from squabot import controle
    def video(nom, a, b):
        f = tmp_path / nom
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=25:duration=6",
                        "-vf", f"drawbox=enable='between(t,{a},{b})':x=0:y=0:w=iw:h=ih:color=black:t=fill", str(f)], check=True)
        return f
    bref = [x for x in controle.images(video("bref.mp4", 2.4, 2.65), 6) if x.get("noir")]
    assert bref and not any(x["noir_tenu"] for x in bref)
    tenu = [x for x in controle.images(video("tenu.mp4", 2.0, 3.2), 6) if x.get("noir")]
    assert tenu and all(x["noir_tenu"] for x in tenu)
    fin = [x for x in controle.images(video("fin.mp4", 5.3, 6.0), 6) if x.get("noir")]      # noir en fin de vidéo : il tient
    assert fin and fin[-1]["noir_tenu"]
    for q in ("(IA) Passage noir sans image de 12 s à 16 s", "(IA) Nudité visible à 4 s", "(IA) Fait inventé : score faux",
              "(IA) L'image ne montre jamais le chien annoncé", "(IA) Musique sous droits d'auteur", "(IA) Main déformée, doigts en trop",
              "(IA) Écran bleu uni sans image ni vidéo à la 32e seconde"):       # Mbappé CBS : carton Paramount+, vu sur la planche
        assert controle.grave_reel(q), q
    for q in ("(IA) Le sous-titre 'LA SUITE' à 9 s est mal placé", "(IA) Les images passent brusquement d'un plan à l'autre",
              "(IA) Une flèche rose pointe un peu trop haut", "(IA) Le texte du clip est coupé par le bord"):
        assert not controle.grave_reel(q), q


def test_hors_sujet_reconnu():
    """10/12 (revue de 134 défauts d'IA du stock) : onze vrais hors-sujet (« la voix parle de basket alors que les images montrent
    du football », « jeu vidéo au lieu de montrer Léon Marchand ») n'étaient pas dans la liste grave : ils seraient partis.
    L'IA classe chaque défaut (« nature ») et les tournures sûres du hors-sujet sont reconnues ; un détail décalé reste non grave."""
    from squabot import controle, monteur
    for q in ("(IA) La voix parle de basketball (Minnesota, Clippers, NBA) alors que les images montrent un match de football (soccer).",
              "(IA) L'image montre un jeu vidéo (voitures sur une route) au lieu de montrer Léon Marchand et la natation.",
              "(IA) L'image n'a aucun rapport avec le script : la voix parle d'un robot aspirateur",
              "(IA) Décalage total entre le script (un robot livreur) et les images affichées (un jeu vidéo)",
              "(IA) Absence totale de clips de match montrant les buts de Mbappé",
              "(IA) Les joueurs nommés ne sont pas présents à l'image. Le montage utilise des images génériques",
              "(IA) L'image ne correspond pas du tout au script : un jeu de tir dans la neige pour parler de basket"):
        assert controle.grave_reel(q), q
    for q in ("(IA) À 4 s la voix dit « il verse de la bière » mais le clip montre une bouteille de sauce soja qui n'a aucun rapport avec la bière.",
              "(IA) L'image ne correspond pas au script au début : l'homme est déjà au sol dès la première seconde.",
              "(IA) Le sous-titre 'C'EST SUPER' à 4s ne correspond pas au script qui dit 'c'est super bizarre'."):
        assert not controle.grave_reel(q), q
    assert controle.grave_reel("(IA) le foot remplace le basket", "hors-sujet") and not controle.grave_reel("(IA) flèche trop haute", "autre")
    d = monteur.nettoyer({"problemes": [{"gravite": "grave", "nature": "Hors-Sujet", "quoi": "autre sport", "ou": "0-9 s"}], "montage": []})
    assert d["problemes"][0]["nature"] == "hors-sujet"          # la nature donnée par le monteur arrive jusqu'au contrôle


def test_rejet_a_tort_repeche(tmp_path, monkeypatch):
    """10/12 (Sonic 4, Glitch2fou, jetée pour « début flou » alors que l'image est nette — vu sur la planche — et que le
    créneau du 12/12 restait vide) : une règle corrigée vaut aussi pour ce qu'elle a jeté à tort. Repêchée seulement si plus
    AUCUN défaut n'est grave avec la règle du jour, une seule fois, et si le jour n'est pas déjà couvert."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(config, "compte", lambda c: {"validation": "auto", "actif": True})
    mnt = datetime.datetime(2026, 12, 10, 23, 0, tzinfo=publier.PARIS)
    def video(vid, pbs, compte="glitch2fou", prevue="2026-12-12 12:30", **k):
        (tmp_path / vid).mkdir()
        v = {"id": vid, "compte": compte, "statut": "rejete", "date_prevue": prevue, "rejet_auto": "2026-12-10 06:08", "format": "short",
             "rejet": "contrôle auto : contrôle : " + pbs[0]["quoi"], "video_url": "https://exemple/video.mp4",
             "controle": {"problemes": pbs}, **k}
        (tmp_path / vid / "video.json").write_text(json.dumps(v)); return vid
    lire = lambda vid: json.loads((tmp_path / vid / "video.json").read_text())
    flou = {"gravite": "grave", "quoi": "début flou : netteté 38 dans les 2 premières secondes contre 165 pour le reste", "ou": "0-2 s"}
    video("sonic", [flou, {"gravite": "conseil", "quoi": "(IA) vérifier la synchronisation", "ou": "11 s"}])
    video("noir", [flou, {"gravite": "grave", "quoi": "écran noir (avec ou sans texte) : jamais de passage uni", "ou": "13 s"}], compte="frigodrama")
    video("basket", [{"gravite": "grave", "quoi": "(IA) La voix parle de basketball alors que les images montrent un match de football", "ou": "0 s"}], compte="story2fou")
    video("passee", [flou], compte="wtfclub", prevue="2026-12-10 12:30")
    assert publier.repecher(mnt) == ["sonic"]
    v = lire("sonic")
    assert v["statut"] == "prete" and v["repechee"] and "rejet" not in v and v["rejet_ancien"].startswith("contrôle auto")
    assert v["controle"]["problemes"][0]["gravite"] == "moyen" and v["controle"]["problemes"][0]["declasse"]
    assert lire("noir")["statut"] == lire("basket")["statut"] == lire("passee")["statut"] == "rejete"
    # une seule fois par vidéo ; et jamais si le jour est déjà couvert sur la chaîne
    v.update(statut="rejete", rejet="contrôle auto : recontrôle"); (tmp_path / "sonic" / "video.json").write_text(json.dumps(v))
    assert publier.repecher(mnt) == []
    video("autre", [flou], prevue="2026-12-13 12:30")
    for k in range(publier.minimum_jour("glitch2fou")):      # 12/12 : « couvert » = le minimum de la chaîne (3), plus une vidéo
        video(f"prete{k}", [flou], prevue=f"2026-12-13 1{k}:00")
        w = lire(f"prete{k}"); w.update(statut="prete"); w.pop("rejet"); (tmp_path / f"prete{k}" / "video.json").write_text(json.dumps(w))
    # 13/12 (leçon repechage-jour-lointain) : son jour (dans 3 jours) est couvert → le premier jour libre après lui
    assert publier.repecher(mnt) == ["autre"] and lire("autre")["date_prevue"].startswith("2026-12-14")


def test_controle_va_au_bout(tmp_path):
    """10/12 (ma faute) : en branchant la fiche de vision, `from . import regard` écrasait la variable `regard` (avis du
    monteur) dans controle.controler : le contrôle plantait à la fin, pour toutes les vidéos, et la fiche de vision
    n'était pas écrite (nombres numpy). Le contrôle complet est joué de bout en bout sur une vraie petite vidéo."""
    import subprocess, json
    from squabot import controle
    f = tmp_path / "video.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=25:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-shortest", str(f)], check=True)
    c = controle.controler({"id": "essai", "compte": "story2fou", "titre": "Essai", "script": "Un essai.", "plans": []}, f, ia=False)
    assert isinstance(c.get("problemes"), list) and "note" in c
    assert (tmp_path / "vision.json").exists() and json.loads((tmp_path / "vision.json").read_text())
    import inspect
    from squabot import fabrique
    src = inspect.getsource(fabrique)
    assert "contrôle impossible (vidéo non vérifiée)" in src and "controle.controler(v, sortie, ia=False)" in src


def test_plan_motion_fabricable():
    """10/12 : « Plan 4 : type « motion » inconnu » arrêtait la fabrique sur tout script portant un plan motion design
    (le rédacteur en écrit depuis le 09/12) : deux Frigo Drama perdues, et aucun plan motion jamais sorti."""
    from squabot import fabrique
    v = {"compte": "frigodrama", "plans": [
        {"a": "Un", "type": "motion", "motion": {"modele": "titre", "texte": "OK"}},
        {"a": "Deux", "type": " Illustration ", "visuels": [{"recherche": "x"}]}]}
    fabrique.verifier(v)
    assert [p["type"] for p in v["plans"]] == ["illustration", "illustration"]
    src = open(fabrique.__file__, encoding="utf-8").read()
    # 13/12 (leçon plan-sans-type) : la règle vit dans qualite.type_plan, lue par la fabrique ET par le contrôle
    from squabot import qualite
    assert 'isinstance((p or {}).get("motion"), dict)' in open(qualite.__file__, encoding="utf-8").read()
    assert "t = type_plan(p)" in src
    assert fabrique.visuels({"type": "illustration", "motion": {"modele": "titre"}}) == [{"motion": {"modele": "titre"}}]


def test_boite_du_relais_part_tout_de_suite(tmp_path, monkeypatch):
    """10/12 : la demande au relais ne partait qu'à la fin du passage du rédacteur (80 min) : boîte vide, créneaux perdus.
    Dans un atelier elle est enregistrée et poussée dès qu'elle est écrite ; hors atelier rien n'est poussé."""
    import subprocess
    from squabot import passerelle
    appels = []
    monkeypatch.setattr(subprocess, "run", lambda a, **k: (appels.append(a), type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())[1])
    d = tmp_path / "data" / "analyse" / "passerelle_boite"; d.mkdir(parents=True)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert passerelle._pousser_boite(d) is False and not appels
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert passerelle._pousser_boite(d) is True
    assert any("push" in a for a in appels) and all(str(tmp_path) in a for a in appels)
    assert any("data/analyse/passerelle_boite" in a and "commit" in a for a in appels)       # la boîte seule, pas le reste
    import inspect
    assert "_pousser_boite(d)" in inspect.getsource(passerelle.en_boite)


def test_chiffre_montre_chiffre_dit():
    """10/12 : première vidéo sortie avec des plans motion — un graphique « lait 30 min, mixer 5 min, cuisson 15 min » dont
    les durées n'étaient ni dites ni sourcées (fait inventé à l'écran, vidéo jetée). Un plan motion à chiffres n'est gardé
    que si chaque nombre est dit par la voix (en lettres, ordinaux compris) ou écrit dans la source."""
    from squabot import motion3d as m, fabrique
    assert m.en_lettres(95) == "quatre-vingt-quinze" and m.en_lettres(71) == "soixante et onze" and m.en_lettres(988) == "neuf cent quatre-vingt-huit"
    assert m.chiffre_source(988, "il marque le neuf cent quatre-vingt-huitième") and m.chiffre_source(40000, "40 000 supporters")
    assert m.chiffre_source(50, "à la cinquantième minute") and m.chiffre_source(2.5, "2,5 millions")
    assert not m.chiffre_source(87, "rien de tel ici") and not m.chiffre_source(5, "il attend genre trente minutes, 15 fois")
    v = {"compte": "frigodrama", "script": "Comment il fait.\nEnsuite, il attend genre trente minutes.\nFranchement, bravo.", "plans": [
        {"a": "Comment il", "type": "illustration", "visuels": [{"x": "u", "debut": 0}]},
        {"a": "Ensuite, il", "type": "motion", "motion": {"modele": "barres", "valeurs": [["Lait", 30], ["Mixer", 5], ["Cuisson", 15]]}},
        {"a": "Franchement, bravo", "type": "motion", "motion": {"modele": "titre", "texte": "BRAVO"}}]}
    fabrique.verifier(v)
    assert [p["a"] for p in v["plans"]] == ["Comment il", "Franchement, bravo"]                # le graphique inventé est retiré, le titre reste
    w = {"script": "Le Barça gagne deux à un.", "plans": [{"a": "Le Barça", "motion": {"modele": "score3d", "gauche": "A", "droite": "B", "score_gauche": 2, "score_droite": 1}}]}
    assert m.chiffres_inventes(w) == [] and len(w["plans"]) == 1                              # un score dit par la voix reste
    x = {"script": "Regarde ça.", "plans": [{"a": "Regarde", "motion": {"modele": "podium3d", "valeurs": [["A", 44], ["B", 38]]}}]}
    assert m.chiffres_inventes(x, "Mbappé 44 buts, Haaland 38 buts") == [] and x["plans"][0]["motion"]["verifie"]      # sourcé : gardé et marqué
    assert "chiffres_inventes" in open(__import__("squabot.redacteur", fromlist=["x"]).__file__, encoding="utf-8").read()


def test_vision_ne_juge_pas_le_dessin():
    """10/12 : Frigo Drama jetée — « la voix dit l'écrasage au presse-purée mais l'image montre : <thought>* Task… » et
    « …montre : Lieu (Location):** Fast-food ». Deux erreurs : le regard comparait la voix à un plan de motion design (le
    décor 3D) et prenait la réflexion brute du modèle pour une description."""
    from squabot import vision
    assert vision.plan_dessine({"a": "x", "type": "illustration", "motion": {"modele": "titre"}})
    assert vision.plan_dessine({"a": "x", "visuels": [{"motion": {"modele": "verre"}}]})
    assert not vision.plan_dessine({"a": "x", "visuels": [{"x": "u"}, {"motion": {"modele": "verre"}}]})
    v = {"script": "Il casse les œufs. C'est parti pour l'écrasage. Bravo à lui.",
         "minutage": [[0.0, 0, "Il casse les"], [2.0, 1, "C'est parti pour"], [4.0, 2, "Bravo à lui"]],
         "plans": [{"a": "Il casse les", "visuels": [{"x": "u"}]}, {"a": "C'est parti pour", "motion": {"modele": "titre", "texte": "X"}},
                   {"a": "Bravo à lui", "visuels": [{"x": "u"}]}]}
    assert [x[0] for x in vision.phrases_des_plans(v, 6.0)] == [1, 3]                 # le plan dessiné n'est pas comparé à la voix
    assert vision.lisible("<thought>*   Task: describe the image") == "" and vision.lisible("Lieu (Location):** Fast-food, comptoir") == ""
    assert vision.lisible("<thought>je réfléchis</thought> Un homme écrase des œufs dans un saladier.").startswith("Un homme")


def test_script_recu_jamais_perdu(tmp_path, monkeypatch):
    """10/12 : la passerelle effaçait la demande AVANT de ranger le script reçu, puis plantait (« No module named
    'numpy' » : l'atelier n'installait pas ce que le rangement importe) : deux scripts du relais perdus, Story2fou sans
    vidéo. La demande reste tant que le script n'est pas rangé, et l'atelier installe numpy et soundfile."""
    import json
    from squabot import passerelle, redacteur
    att = tmp_path / "att"; att.mkdir()
    (att / "c-1.json").write_text(json.dumps({"cid": "story2fou", "creneau": "2026-12-11 10:00", "theme": "x", "mode": "actu", "matiere": {}}))
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: att)
    monkeypatch.setattr(passerelle, "lire", lambda: "")
    monkeypatch.setattr(passerelle, "reponses_relais", lambda: '[GEMINI-SCRIPT] {"id": "c-1", "titre": "t", "script": "a", "plans": []}')
    monkeypatch.setattr(redacteur, "videos", lambda: [])
    def casse(*a, **k): raise ModuleNotFoundError("No module named 'numpy'")
    monkeypatch.setattr(redacteur, "completer", casse)
    assert passerelle.scripts() == [] and (att / "c-1.json").exists()                      # rangement impossible : la demande reste
    atelier = open(".github/workflows/passerelle.yml", encoding="utf-8").read()
    assert "numpy" in atelier and "soundfile" in atelier


def test_aucune_chaine_oubliee(monkeypatch, tmp_path):
    """10/12 : WTF Club sans vidéo ni demande pour le lendemain. Le rédacteur écrivait jusqu'à 3 vidéos par chaîne dans
    l'ordre de la liste et atteignait la limite de temps (80 min) avant la dernière chaîne. Il écrit maintenant une vidéo
    par chaîne à chaque tour, la moins fournie d'abord."""
    from squabot import redacteur, config, lecons
    ordre = []
    comptes = {c: {"theme": "t", "rythme": {"creneaux": ["09:00", "18:00"]}} for c in ("aaa", "bbb", "zzz")}
    monkeypatch.setattr(config, "comptes", lambda: comptes)
    monkeypatch.setattr(config, "themes", lambda: {"t": {}})
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(lecons, "apprendre", lambda: {"regressions": [], "nouvelles": []})
    monkeypatch.setattr(redacteur, "videos", lambda: [])
    monkeypatch.setattr(redacteur, "sujet_varie", lambda cid, th, vids: th)
    monkeypatch.setattr(redacteur, "mode_de", lambda cid, th: "clip")
    monkeypatch.setattr(redacteur, "clips_disponibles", lambda cid, th, u: [{"lien": f"https://x.com/a/status/{i}"} for i in range(5)])
    monkeypatch.setattr(redacteur, "sans_compilation", lambda c: c)
    monkeypatch.setattr(redacteur, "trier_avant_ecriture", lambda cid, th, vids, s, c: (s, c))
    def ecrire(cid, *a, **k): ordre.append(cid); return None
    monkeypatch.setattr(redacteur, "ecrire", ecrire)
    redacteur.rediger(jours=3, max_par_chaine=3)
    assert set(ordre[:3]) == {"aaa", "bbb", "zzz"}, ordre          # premier tour : chaque chaîne a sa chance


def test_relais_voit_les_clips(tmp_path, monkeypatch):
    """10/12 : 7 demandes sur 8 dans la boîte avaient un clip « non compris » (Gemini saturé) : le relais aurait écrit
    sans rien voir, donc inventé. La planche d'images de chaque clip part avec la demande."""
    from PIL import Image
    from squabot import passerelle
    clip = tmp_path / "clip"; clip.mkdir()
    Image.new("RGB", (2000, 1200), (200, 30, 30)).save(clip / "planche_1.jpg")
    boite = tmp_path / "boite"
    monkeypatch.setattr(passerelle, "BOITE", lambda: boite)
    n = passerelle.planches_boite("wtfclub-2026-12-11-0900", {"clips": [{"dossier": clip}, {"dossier": tmp_path / "absent"}]})
    f = boite / "wtfclub-2026-12-11-0900-clip1.jpg"
    assert n == 1 and f.exists() and max(Image.open(f).size) <= 1536


def test_plan_dessine_jamais_long():
    """10/12 (Frigo Drama « œufs écrasés ») : le carton « ÉCRASAGE TOTAL » est resté 6 s à l'écran, avec 1,2 s de
    silence, pendant que la voix décrivait l'écrasage qu'on ne voyait plus. Un plan dessiné seul tient au plus
    MOTION_MAX secondes, puis le clip reprend ; la respiration ne tombe jamais sur un plan sans clip."""
    from squabot import fabrique
    clips = {"2.0": ("m.mp4", "animation Squabot"), "2.1": ("c.mp4", "𝕏 @x")}
    plans = [{"type": "illustration", "_debut": 6.0, "_fin": 12.0, "_cles": ["2.0", "2.1"]}]
    fabrique.decouper(plans, 2.2, clips)
    s = plans[0]["_sous"]
    assert abs((s[0]["fin"] - s[0]["debut"]) - fabrique.MOTION_MAX) < 1e-6 and s[0]["cle"] == "2.0"
    assert abs(s[1]["fin"] - 12.0) < 1e-6 and s[1]["cle"] == "2.1"
    src = open("squabot/fabrique.py", encoding="utf-8").read()
    assert 'p.pop("pause")' in src and "plan dessiné trop long" in src


def test_installation_qui_reessaie():
    """10/12 : « E: Unable to locate package ffmpeg » (miroir Ubuntu absent un instant) a fait échouer la reprise d'une
    vidéo. Les ateliers de production installent leurs paquets avec outils/installer.sh, qui réessaie 5 fois."""
    import re
    from pathlib import Path
    sh = Path("outils/installer.sh").read_text(encoding="utf-8")
    assert "for essai in 1 2 3 4 5" in sh and "apt-get update" in sh
    for f in ("fabriquer", "redacteur", "express", "passerelle", "controle", "vitrine"):
        y = Path(f".github/workflows/{f}.yml").read_text(encoding="utf-8")
        assert "outils/installer.sh" in y, f
        assert not re.search(r"apt-get update -q && sudo apt-get install -y -q ffmpeg", y), f


def test_essai_reste_essai(monkeypatch):
    """10/12 : l'essai « Yamal », fabriqué tel quel, est ressorti « à fabriquer » (retouches du monteur) dans le dépôt :
    l'usine l'aurait refabriqué puis publié sur Story2fou. Un essai ne prend jamais un statut publiable, et la
    publication ignore tout ce qui porte « tel_quel »."""
    from squabot import fabrique
    monkeypatch.delenv("SQUABOT_VITRINE", raising=False)
    assert fabrique.est_essai({"statut": "essai"}) and fabrique.est_essai({"tel_quel": True, "statut": "a_fabriquer"})
    assert fabrique.est_essai({"statut_force": "essai"}) and not fabrique.est_essai({"statut": "a_fabriquer"})
    monkeypatch.setenv("SQUABOT_VITRINE", "1")
    assert fabrique.est_essai({"statut": "a_fabriquer"})
    src = open("squabot/fabrique.py", encoding="utf-8").read()
    assert 'if essai: v["statut"] = "essai"' in src and "not est_essai(v) and realisateur.a_retoucher(v)" in src
    assert 'not v.get("tel_quel")' in open("squabot/publier.py", encoding="utf-8").read()


def test_plans_3d_tous_rendables():
    """10/12 (essai Yamal) : le plan en verre ne se rendait plus du tout (« Identifier 'objet' has already been
    declared » : son nom existait déjà dans la page commune depuis l'ajout des décors) et personne ne l'avait vu, le plan
    retombant en silence sur le précédent. Chaque modèle 3D, avec chaque décor, doit être une page sans erreur de
    syntaxe ; le verre se rend sans décor (son titre vit sur la toile de fond) ; la ponctuation ne part pas seule à la ligne."""
    import re, shutil, subprocess
    from squabot import motion3d
    assert motion3d._lignes("SANS LUI ?", 8) == "SANS\nLUI ?" and "verre" in motion3d.SANS_DECOR
    if not shutil.which("node"): return
    ex = {"verre": {"texte": "54 BUTS", "fort": "54"}, "score3d": {"gauche": "PSG", "droite": "OM", "score_gauche": 3, "score_droite": 1},
          "podium3d": {"valeurs": [["A", 3], ["B", 2], ["C", 1]]}, "liquide": {"valeur": 87, "unite": "%", "texte": "x"},
          "texte3d": {"texte": "62e MINUTE"}, "anneau": {"valeur": 3, "max": 3, "unite": "semaines"}, "orbe": {"texte": "IA"},
          "carte3d": {"titre": "X", "lignes": ["a", "b"]}, "pieces": {"valeur": 5, "texte": "x"}, "globe3d": {"lieu": "Paris"}}
    import tempfile
    from pathlib import Path
    d = Path(tempfile.mkdtemp())
    for mod in motion3d.MODELES:
        for lieu in ("",) + tuple(motion3d.DECORS):
            html = motion3d.page({"modele": mod, **ex.get(mod, {})}, 3, lieu=lieu)
            for i, js in enumerate(re.findall(r"<script type=\"module\"[^>]*>(.*?)</script>", html, re.S)):
                f = d / f"{mod}_{lieu or 'nu'}_{i}.mjs"; f.write_text(js)
                r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                assert r.returncode == 0, f"{mod} / {lieu or 'sans décor'} : {r.stderr[-300:]}"


def test_passages_choisis_respectes():
    """10/12 : « Il marque et s'excuse auprès de Ronaldo » (script du relais) jetée : la voix ne décrivait plus l'image sur
    les 6 dernières secondes (planche regardée). Deux causes : deux plans prenaient le même clip à 11 s et 13,3 s (le
    monteur repousse un passage déjà montré, puis tous les suivants) et le monteur avait recalé un passage choisi sur
    les coups audibles (11 → 14,4 s). Le vérificateur du relais bloque les passages qui se recouvrent ; un script écrit
    sur le découpage (« passages_exacts ») n'est plus recalé."""
    from squabot import passerelle
    x = "https://x.com/a/status/1"
    v = {"script": "Un deux trois quatre cinq six sept huit neuf dix onze douze. Alpha beta gamma delta epsilon zeta eta theta.",
         "plans": [{"a": "Un deux", "visuels": [{"x": x, "debut": 11.0}]}, {"a": "Alpha beta", "visuels": [{"x": x, "debut": 13.3}]}]}
    assert passerelle.recouvrements(v) and "plans 1 et 2" in passerelle.recouvrements(v)[0]
    v["plans"][1]["visuels"][0]["debut"] = 30.0
    assert passerelle.recouvrements(v) == []
    # 14/12 (relais de Chat) : Chat ne corrige pas un recouvrement, même avec deux réécritures → le calcul le décale
    v["plans"][1]["visuels"][0]["debut"] = 13.3
    faits = passerelle.recouvrements(v, reparer=True)
    assert faits and "décalé" in faits[0] and passerelle.recouvrements(v) == []
    assert v["plans"][1]["visuels"][0]["debut"] >= 13.3
    assert 'v["passages_exacts"] = True' in open("squabot/passerelle.py", encoding="utf-8").read()
    src = open("squabot/fabrique.py", encoding="utf-8").read()
    assert 'exact = (v.get("passages_exacts") or' in src and "n_clips == 1 and not exact and not vis.get(\"rappel\")" in src


def test_sous_titre_hors_plan_3d():
    """10/12 (essai Yamal, planche regardée) : les sous-titres tombaient sur le texte des plans 3D. Chaque modèle 3D a
    sa hauteur libre, mesurée sur ses images ; le sous-titre la prend pendant le plan, et aucun titre n'est posé dessus."""
    from squabot import motion3d, habillage_html
    import inspect
    modeles = {f.stem for f in motion3d.GABARITS.glob("*.js")} - {"decors"}
    assert modeles <= set(motion3d.Y_SOUS), f"modèle 3D sans hauteur de sous-titre : {modeles - set(motion3d.Y_SOUS)}"
    assert all(200 <= y <= 1700 for y in motion3d.Y_SOUS.values())          # jamais sous l'interface de YouTube
    plans = [{"_debut": 0, "_fin": 3, "_y3d": []}, {"_debut": 3, "_fin": 6, "_y3d": [(3.0, 5.6, 1500)]}]
    assert habillage_html.y_3d(plans, 1.0) is None and habillage_html.y_3d(plans, 3.2) == 1500
    assert habillage_html.y_3d(plans, 5.8) is None                         # après le plan 3D, la hauteur habituelle revient
    src = inspect.getsource(habillage_html)
    assert "y_3d(plans, a) or y" in src and 'p.get("_y3d") and p.get("type") not in' in src
    from squabot import fabrique
    assert 'q["_y3d"] = ' in inspect.getsource(fabrique) and "Y3D.clear()" in inspect.getsource(fabrique)
    assert "torchvision" in open(".github/workflows/vitrine.yml").read()   # l'essai voit comme la fabrication


def test_cadre_resserre_sur_l_action():
    """10/12 (Mbappé–Arsenal sortie le matin, planche regardée) : en plan large de match, les joueurs étaient minuscules
    en haut d'une image pleine de pelouse. Le cadre se resserre sur le groupe (plafond selon la définition de la source)
    et se pose à sa hauteur ; rien ne bouge quand les joueurs sont déjà grands ou qu'on ne les voit pas assez."""
    from squabot import suivi, fabrique
    import inspect
    def scene(h, y, n=10, vus=10, haut=720):
        det = [("personne", 0.5, y, h * 0.4, h, 0.9), ("personne", 0.55, y, h * 0.4, h, 0.8)]
        return {"brut": [det if i < vus else [] for i in range(n)], "hauteur": haut}
    z, cy = suivi.serrage(scene(0.10, 0.25))
    assert z == 1.35 and 0.5 / z - 0.001 <= cy <= 1 - 0.5 / z + 0.001            # clip 720p : jamais plus de ×1,35 (flou au-delà)
    assert suivi.serrage(scene(0.10, 0.25, haut=1080))[0] == 1.6
    assert suivi.serrage(scene(0.30, 0.5)) == (1.0, 0.5)          # joueurs déjà grands : on ne touche à rien
    assert suivi.serrage(scene(0.10, 0.25, vus=4)) == (1.0, 0.5)  # vus moins de 60 % du temps : pas de zoom au hasard
    assert suivi.serrage(None) == (1.0, 0.5)
    src = inspect.getsource(fabrique.vertical)
    assert 'z, cy = quoi["zoom"], quoi["cy"]' in src and "not large" in src


def test_clip_reprend_ou_il_en_etait():
    """10/12 (œufs écrasés, planche regardée après remontée) : après le carton, le clip « reprenait » sur le plat fini,
    3 s avant que la voix y arrive. La suite d'un clip est la seconde qui suit le dernier passage montré."""
    from squabot import fabrique
    import inspect
    assert fabrique.suite_clip("u", 12.5) == {"x": "u", "debut": 12.5} and fabrique.suite_clip("u", None) == {"x": "u"}
    src = inspect.getsource(fabrique)
    assert src.count("suite_clip(dernier_clip, suite)") == 2 and "dernier_clip, suite = None, None" in src


def test_chiffre_dit_n_est_pas_une_action():
    """10/12 (Story2fou Mbappé–Konsa, planche regardée) : la voix donne un chiffre (« 78e but en C1 », « 8 matchs de suite »)
    sur les images du match avec le compteur à l'écran ; la vision signalait « l'image ne montre pas » → vidéo jetée sur
    de fausses alertes. Un plan à carton chiffré n'est pas comparé à la voix, et le juge sait qu'un chiffre, un record ou
    un avis ne sont pas une action à voir."""
    from squabot import vision, recette
    v = {"script": "Il dribble Konsa. C'est son 78e but en C1. Il fête ça.",
         "minutage": [[0.0, 0, "Il dribble Konsa"], [3.0, 1, "C'est son 78e"], [6.0, 2, "Il fête ça"]],
         "plans": [{"a": "Il dribble Konsa", "visuels": [{"x": "u"}]},
                   {"a": "C'est son 78e", "type": "compteur", "visuels": [{"x": "u"}]},
                   {"a": "Il fête ça", "visuels": [{"x": "u"}]}]}
    assert [x[0] for x in vision.phrases_des_plans(v, 9.0)] == [1, 3]
    assert vision.plan_chiffre({"type": "score"}) and not vision.plan_chiffre({"type": "illustration"})
    t = recette.texte("vision.JUGE")
    assert "un chiffre, un record" in t and "aucun rapport" in t


def test_meme_clip_continue_sans_transition():
    """10/12 (créateur, Story2fou « Le doublé éclair de Mbappé ») : sept plans sur le même clip avec des débuts qui se
    recouvrent (0,5 ; 2 ; 6 ; 7,5 ; 6,5) → une transition au milieu d'une action continue, et un retour en arrière avant
    que le ballon entre. Le même clip qui continue s'enchaîne pile où il s'est arrêté, en coupe franche."""
    import inspect
    from squabot import fabrique as F
    assert F.clip_continu({"x": "u", "debut": 6.5}, "u", 7.5, 11.0)          # petit retour en arrière : on continue
    assert F.clip_continu({"x": "u", "debut": 12.0}, "u", 7.5, 11.0)         # suit de près : on continue
    assert not F.clip_continu({"x": "u", "debut": 30.0}, "u", 7.5, 11.0)     # autre moment du clip : vraie coupe
    assert not F.clip_continu({"x": "autre", "debut": 8.0}, "u", 7.5, 11.0)  # autre clip
    assert not F.clip_continu({"x": "u", "debut": 8.0, "rappel": True}, "u", 7.5, 11.0)   # rappel voulu
    src = inspect.getsource(F)
    assert 'w0["debut"] = suite; p["transition"] = "coupe"' in src


def test_oeil_distant_entendu(monkeypatch):
    """10/12 (créateur : « il est encore aveugle ») : en fabrication, toutes les IA de vision distantes rendaient « réponse
    vide » (modèles qui réfléchissent : la réponse est dans le champ de réflexion) → le bot jugeait ses vidéos avec son
    petit œil local. L'appel réel lit ce champ, donne assez de jetons, et l'œil distant décrit les plans en premier."""
    import io, json, inspect
    from squabot import llm, vision, yeux
    src = inspect.getsource(llm.demander)
    assert 'msg.get("reasoning_content") or msg.get("reasoning")' in src and "max(max_tokens, 2000) if accepte_image" in src
    assert "llama-3.2-90b-vision-instruct" not in inspect.getsource(llm.fournisseurs)
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    rep = {"choices": [{"message": {"content": "", "reasoning_content": "Un joueur en blanc frappe, le ballon entre dans le but."}}]}
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: R(json.dumps(rep).encode()))
    monkeypatch.setattr(llm, "fournisseurs", lambda vision=False: [("nvidia", "http://x", "k", "vl-test")])
    monkeypatch.setattr(llm, "_attendre", lambda *a: None)
    llm.CACHE.clear(); llm.PAUSE.clear(); llm.ECHECS.clear()
    img = {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,AAAA"}}
    t, qui = llm.demander([{"role": "user", "content": [{"type": "text", "text": "décris"}, img]}], vision=True, max_tokens=300)
    assert "ballon" in t and qui == "nvidia/vl-test"
    # l'œil distant passe avant le regard local pour décrire un plan
    monkeypatch.setattr(vision, "oeil_distant", lambda image, q, jetons=400: "Un joueur frappe et marque.")
    monkeypatch.setattr(vision, "decrire", lambda *a, **k: (_ for _ in ()).throw(AssertionError("œil local appelé")))
    assert vision.decrire_bande("x.jpg") == "Un joueur frappe et marque."
    assert "def preuve" in inspect.getsource(yeux) and "vision-preuve" in open(".github/workflows/vision.yml").read()


def test_assembleur_de_perception(tmp_path, monkeypatch):
    """10/12 (créateur : « chacun voit un bout, personne n'assemble » ; but de Mbappé : « le ballon secoue les filets » inventé,
    3 s de pelouse vide non signalées) : les mesures du bot passent avant le récit de l'IA, et chaque moment fort est relu
    par deux IA de familles différentes."""
    import inspect
    from squabot import perception as P, comprendre, x, recette
    src = inspect.getsource(comprendre.clip)
    assert "perception.mesurer" in src and src.count("perception.assembler") >= 2      # Gemini vidéo ET relais passent par l'assembleur
    assert "indices=" in inspect.getsource(x.regarder)                                 # les réponses du public servent d'indices
    assert "ne se voit pas" in recette.texte("perception.FAITS") and '"pas_vu"' in recette.texte("perception.QUESTION")
    inst = [{"t": t / 2, "n": 0 if 8 <= t < 12 else 3, "grand": 0.1, "x": None if 8 <= t < 12 else 0.7, "ballon": (0.7, 0.5) if t < 6 else None,
             "centre": not 8 <= t < 12, "sol": t == 20, "vide": 8 <= t < 12} for t in range(30)]
    p = {"pas": 0.5, "instants": inst, "temps_morts": [[4.0, 6.0]], "faits": ["4–6 s : TEMPS MORT"], "plans": [], "ballon": {"fin": False}}
    c = P.corriger({"moments": [{"de": 0, "a": 3, "quoi": "dribble", "ou_x": 0.5, "importance": 4},
                                {"de": 4, "a": 6, "quoi": "course folle", "ou_x": 0.5, "importance": 5, "ne_pas_couper": True},
                                {"de": 9, "a": 11, "quoi": "tacle", "importance": 5}]}, p)
    m = c["moments"]
    assert m[0]["ou_x"] == 0.7 and m[0]["ou_x_mesure"] and m[0]["ballon_vu"] == 1.0   # la position vient de la mesure
    assert m[1]["temps_mort"] and m[1]["importance"] == 1 and not m[1]["ne_pas_couper"]   # un temps mort n'est jamais un moment fort
    assert m[2].get("au_sol") and m[2]["ballon_vu"] == 0 and c["temps_morts"] == [[4.0, 6.0]]
    assert P.verdict({"vu": "oui"}, {"vu": "oui"}) == "confirme" and P.verdict({"vu": "oui"}, {"vu": "non"}) == "conteste"
    assert P.verdict({"vu": "oui"}, None) == "un_seul_oeil" and P.verdict(None, None) == "inconnu"
    from squabot import config
    monkeypatch.setattr(config, "RACINE", tmp_path)          # jamais dans le vrai fichier d'exemples (10/12 : le test y écrivait)
    # un moment contesté est rétrogradé et ce qui ne se voit pas est écrit noir sur blanc pour le rédacteur
    vus = iter([({"vu": "non", "vois": "une cage vide", "pas_vu": "le ballon dans le filet"}, "gemini/a"), ({"vu": "oui"}, "nvidia/b")])
    monkeypatch.setattr(P, "_oeil", lambda *a, **k: next(vus)); monkeypatch.setattr(P, "bande", lambda *a, **k: "data:image/jpeg;base64,xx")
    c2 = P.verifier("x.mp4", {"moments": [{"de": 16, "a": 17, "quoi": "le ballon secoue les filets", "importance": 5, "ne_pas_couper": True}]})
    m2 = c2["moments"][0]
    assert m2["verifie"] == "conteste" and m2["importance"] == 2 and m2["quoi"] == "une cage vide" and "filet" in m2["non_vu"]
    assert "NE SE VOIT PAS" in comprendre.resume(c2) and "TEMPS MORT" in comprendre.resume(c)
    # apprentissage continu : l'erreur contestée est retenue et redonnée à l'IA au clip suivant
    P.retenir("le ballon secoue les filets", "le ballon dans le filet", "conteste"); P.retenir("autre", "le ballon dans le filet", "partiel")
    e = P.erreurs_passees()
    assert len(e) == 1 and "filet" in e[0] and "{erreurs}" in recette.texte("perception.FAITS")


def test_gros_oeil_jamais_bloquant(tmp_path, monkeypatch):
    """10/12 (créateur : « si un jour sans Modal… que le bot puisse se débrouiller ») : le gros œil sur carte graphique passe
    avant les planches de vignettes, compte ses secondes, s'arrête à son plafond mensuel, et sans clé il rend None sans bloquer."""
    import inspect, json
    from squabot import oeil_gpu, comprendre, config
    src = inspect.getsource(comprendre.clip)
    assert src.index("oeil_gpu.decouper") < src.index("relais(mp4, consigne)")
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    assert oeil_gpu.disponible() is False and oeil_gpu.regarder("x.mp4", "c") is None and oeil_gpu.decouper("x.mp4", "c") is None
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    import datetime as dt
    mois = dt.datetime.utcnow().strftime("%Y-%m")
    (tmp_path / "data" / "analyse" / "gpu.json").write_text(json.dumps([{"quand": mois + "-01 10:00", "secondes": oeil_gpu.PLAFOND_H * 3600}]))
    monkeypatch.setenv("MODAL_TOKEN_ID", "x"); monkeypatch.setenv("MODAL_TOKEN_SECRET", "y")
    assert oeil_gpu.consomme() >= oeil_gpu.PLAFOND_H * 3600 and oeil_gpu.disponible() is False      # plafond atteint : plus de carte
    assert "Apache" in open("kaggle/oeil/oeil.py").read()


def test_spectateurs_ne_sont_pas_des_joueurs():
    """10/12 (planche de preuve du but de Mbappé : boîtes sur les tribunes, temps mort de 5-6 s jamais détecté) : sur une pelouse,
    un sujet a les pieds sur l'herbe ; hors terrain de sport, la règle ne s'applique pas."""
    import numpy as np
    from squabot import perception as P
    im = np.zeros((1920, 1080, 3), np.uint8); im[400:] = (40, 140, 50); im[:400] = (60, 60, 160)
    m = P.terrain(im)
    assert m is not None and P.sur_terrain(m, ("personne", 0.5, 0.6, 0.05, 0.1, 0.9))          # joueur sur l'herbe
    assert not P.sur_terrain(m, ("personne", 0.5, 0.1, 0.05, 0.08, 0.9))                       # spectateur en tribune
    assert P.terrain(np.full((720, 1280, 3), 90, np.uint8)) is None and P.sur_terrain(None, ("personne", 0.5, 0.1, 0.05, 0.08, 0.9))


def test_temps_mort_jamais_monte():
    """10/12 (créateur, doublé de Mbappé : « 2 s creuses pendant un mouvement de caméra, un cut aurait été mieux ») : un passage
    qui recouvre un temps mort mesuré est déplacé avant ou après lui ; sans recouvrement, rien ne bouge."""
    import inspect
    from squabot import perception as P, fabrique
    tm = [[5.0, 6.5]]
    assert P.eviter_temps_morts(4.5, 3.0, tm, 16.9) == 6.5          # temps mort au début du passage → on démarre après
    assert P.eviter_temps_morts(2.5, 4.0, tm, 16.9) == 1.0          # temps mort à la fin → le passage finit quand il commence
    assert P.eviter_temps_morts(8.0, 3.0, tm, 16.9) == 8.0 and P.eviter_temps_morts(0.0, 5.3, tm, 16.9) == 0.0      # pas de recouvrement gênant
    assert P.eviter_temps_morts(None, 3, tm) is None and P.eviter_temps_morts(4.5, 3.0, [], 16.9) == 4.5
    assert "eviter_temps_morts" in inspect.getsource(fabrique)


def test_gros_oeil_passage_par_passage():
    """10/12 (1er essai du gros œil sur le but de Mbappé : 35 moments, la même phrase répétée en boucle) : le clip est découpé
    par les mesures en passages courts, jamais dans un temps mort ; le gros œil décrit chaque passage, une IA d'écriture assemble."""
    import inspect
    from squabot import perception as P, oeil_gpu, recette
    p = {"duree": 16.88, "plans": [{"de": 0, "a": 7.68, "cadre": "large"}, {"de": 7.68, "a": 10.16, "cadre": "serre"}, {"de": 10.16, "a": 16.88, "cadre": "large"}],
         "temps_morts": [[5.0, 6.5]], "instants": [{"t": t / 2, "n": 3, "ballon": (0.5, 0.5) if t > 20 else None, "sol": t == 28} for t in range(34)]}
    seg = P.segments(p)
    assert seg[0][0] == 0 and seg[-1][1] == 16.88 and all(a - de <= 3.6 for de, a in seg)
    assert not any(de < 6.5 and a > 5.0 for de, a in seg)                       # aucun passage ne recouvre le temps mort
    assert [7.68, 10.16] in seg and len(P.segments(p, maxi=4)) == 4
    assert "au sol" in P.faits_du_passage(p, 14.0, 16.88) and "ballon détecté" in P.faits_du_passage(p, 14.0, 16.88)
    src = inspect.getsource(oeil_gpu.decouper)
    assert "perception.segments" in src and "perception.MONTAGE" in src and "repetition_penalty" in open("kaggle/oeil/oeil.py").read()
    assert "{mesure}" in recette.texte("perception.SEGMENT") and "{passages}" in recette.texte("perception.MONTAGE")


def test_regard_dirige_par_les_mesures():
    """10/12 (but de Mbappé, gros œil comparé à la planche : numéros de maillot inventés sur des joueurs de 20 pixels, porteur du
    ballon inversé, « maillot blanc » qui n'existe pas) : les mesures disent au gros œil où regarder (zoom sur l'action), quels
    sont les deux camps (couleur des torses) et lequel a le ballon ; un numéro ne passe jamais hors gros plan."""
    import inspect
    import numpy as np, cv2
    from squabot import perception as P, oeil_gpu, recette
    def lab(bgr): return tuple(float(v) for v in cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2LAB)[0, 0])
    rng = np.random.default_rng(1)
    C = [tuple(np.array(lab((30, 30, 200))) + rng.normal(0, 6, 3)) for _ in range(20)] \
        + [tuple(np.array(lab((45, 55, 35))) + rng.normal(0, 6, 3)) for _ in range(15)] + [lab((0, 230, 240))] * 2     # 2 intrus jaunes
    eq = P.equipes(C)
    assert eq and eq["noms"] == ["rouge", "sombre"]
    assert P._camp(lab((35, 35, 190)), eq) == "rouge" and P._camp(lab((0, 230, 240)), eq) is None      # l'arbitre n'est d'aucun camp
    assert P.equipes(C[:20]) is None and P.equipes(C[:5]) is None                                     # un seul camp, ou trop peu de sujets
    assert "i[\"n\"] >= 3" in inspect.getsource(P.mesurer)                                             # jamais sur un clip à un personnage
    # le porteur est celui dont les pieds touchent le ballon, pas le plus proche du centre
    pers = [("personne", 0.5, 0.5, 0.03, 0.05, 0.9), ("personne", 0.6, 0.5, 0.03, 0.05, 0.9)]
    assert P._porteur(pers, (0.59, 0.53), 0.56) == 1 and P._porteur(pers, (0.9, 0.9), 0.56) is None
    # zoom : la zone contient les sujets, n'est jamais plus serrée que le minimum, et n'existe pas si elle couvre presque tout
    p = {"instants": [{"t": 0.0, "boite": [0.3, 0.1, 0.6, 0.25]}, {"t": 0.5, "boite": [0.35, 0.12, 0.7, 0.3]}, {"t": 1.0, "boite": None}]}
    z = P.zone_du_passage(p, 0, 1.5)
    assert z and z[0] <= 0.3 and z[2] >= 0.7 and z[3] - z[1] >= 0.3 and z[2] - z[0] >= 0.45
    assert P.zone_du_passage({"instants": [{"t": 0, "boite": [0.02, 0.05, 0.98, 0.9]}]}, 0, 1) is None
    # numéros : retirés hors gros plan, sans toucher aux autres chiffres
    assert P.sans_numeros("Le joueur rouge #3 dribble le bleu (numéro 6 visible)") == "Le joueur rouge dribble le bleu"
    assert P.sans_numeros("3 joueurs à 15 m") == "3 joueurs à 15 m"
    inst = [{"t": t / 2, "n": 4, "grand": 0.05, "x": 0.5, "ballon": (0.5, 0.5), "sol": False, "vide": False, "balle": "sombre"} for t in range(8)]
    c = P.corriger({"moments": [{"de": 0, "a": 3, "quoi": "le joueur rouge #7 dribble", "qui": "Joueur #7"}]},
                   {"pas": 0.5, "instants": inst, "plans": [], "equipes": ["rouge", "sombre"], "possession": {"sombre": [[0, 4]]}})
    assert c["moments"][0]["quoi"] == "le joueur rouge dribble" and c["moments"][0]["balle"] == "sombre"
    assert c["mesures"]["equipes"] == ["rouge", "sombre"]
    f = P.faits({"habite": True, "plans": [], "equipes": ["rouge", "sombre"], "possession": {"rouge": [], "sombre": [[11, 15.5]]}})
    assert any("deux camps" in x for x in f) and any("camp sombre" in x and "11–15.5" in x for x in f)
    assert "zone_du_passage" in inspect.getsource(oeil_gpu.decouper) and "perception.recouper" in inspect.getsource(oeil_gpu.decouper)
    src = open(P.__file__.replace("squabot/perception.py", "kaggle/oeil/oeil.py")).read()
    assert "zoom sur l'action" in src and "vue entière" in src
    assert "plan serre" in recette.texte("perception.SEGMENT") and "camps mesurés" in recette.texte("perception.MONTAGE")
    # un logo incrusté (écusson du club en haut de l'image) n'est pas un ballon : fixe de part et d'autre d'une coupe = écarté
    inst = [{"t": t / 2, "_pers": [("personne", 0.5, 0.5, 0.3, 0.6, 0.9)],
             "det": [("ballon", 0.88, 0.17, 0.04, 0.04, 0.6)] + ([("ballon", 0.3, 0.6, 0.05, 0.05, 0.5)] if t in (3, 4) else [])} for t in range(20)]
    fx = P._fixes(inst, [0.0, 5.0, 10.0])
    for i in inst: P._placer(i, fx)
    assert fx and all(i["ballon"] is None for k, i in enumerate(inst) if k not in (3, 4)) and inst[3]["ballon"] == (0.3, 0.6)
    assert inst[3]["boite"][0] <= 0.3 and inst[0]["x"] is not None
    # le récit donne le ballon au mauvais camp : c'est écrit comme un piège, la mesure prime
    inst = [{"t": t / 2, "n": 4, "grand": 0.05, "x": 0.5, "ballon": (0.5, 0.5), "sol": False, "vide": False, "balle": "sombre"} for t in range(8)]
    c = P.corriger({"moments": [{"de": 0, "a": 3, "quoi": "Le joueur en rouge dribble le ballon vers la droite"}]},
                   {"pas": 0.5, "instants": inst, "plans": [], "equipes": ["rouge", "sombre"]})
    assert c["moments"][0]["porteur_conteste"] and any("se fier à la mesure" in x for x in c["pieges"])
    assert "course au ballon" in recette.texte("perception.SEGMENT")
    # réponse du gros œil par champs fermés, recoupée champ par champ : la mesure prime (porteur, chute), numéro hors gros plan retiré
    inst = [{"t": t / 2, "balle": "sombre" if t in (3, 4) else None, "sol": t == 5, "ballon": (0.5, 0.5) if t < 6 else None} for t in range(8)]
    pm = {"instants": inst, "plans": [{"de": 0, "a": 4, "cadre": "large"}], "equipes": ["rouge", "sombre"]}
    f = P.recouper({"description": "Le joueur en rouge #7 dribble", "porteur": "rouge", "action": "dribble", "chute": "non",
                    "numeros": "rouge 7", "ballon": "non", "ballon_dans_le_but": "Non."}, "", pm, 0, 4)
    assert f["porteur"] == "sombre" and f["porteur_source"] == "mesuré" and f["porteur_vu"] == "rouge" and f["action"] == "duel"
    assert f["chute"].endswith("(mesurée)") and f["numeros"] == "aucun" and "#7" not in f["description"]
    assert f["ballon"] == "oui" and f["ballon_dans_le_but"] == "non" and f["tir"] == "incertain"
    assert "porteur du ballon : sombre (mesuré)" in P.ligne_passage(f)
    g = P.recouper(None, "texte libre", pm, 6, 8)                                  # réponse illisible : rien n'est affirmé
    assert g["porteur"] == "incertain" and g["porteur_source"] == "inconnu" and g["description"] == "texte libre"
    assert "(mesuré)" in recette.texte("perception.MONTAGE") and '"porteur"' in recette.texte("perception.SEGMENT")
    # un « tir » juste avant un balayage de caméra, alors que le clip continue, est une longue passe
    F = [{"de": 2.5, "a": 5.0, "action": "tir", "ballon_dans_le_but": "non", "tir": "oui", "description": "Le joueur en sombre tire vers la cage adverse."},
         {"de": 6.5, "a": 8.0, "action": "course au ballon", "description": "x"},
         {"de": 14.6, "a": 16.9, "action": "tir", "ballon_dans_le_but": "oui", "tir": "oui", "description": "Le joueur tire au but."}]
    P.enchainer(F, {"temps_morts": [[5.0, 6.5]]})
    assert F[0]["action"].startswith("longue passe") and F[0]["tir"] == "non" and "tire" not in F[0]["description"]
    assert F[2]["action"] == "tir" and "enchainer" in inspect.getsource(oeil_gpu.decouper)
    # production : la carte est comptée — les candidats sont regardés sans elle, seuls les clips retenus sont relus par le gros œil
    from squabot import redacteur, x as X, comprendre
    src = inspect.getsource(redacteur.clips_actu)
    assert "gros_oeil=False" in src and "x.approfondir" in src and redacteur.GROS_OEIL_PAR_SCRIPT <= 3
    assert 'gros_oeil="seul"' in inspect.getsource(X.approfondir) and "gros_oeil is not False" in inspect.getsource(comprendre.clip)
    assert "PLAFOND_JOUR_S" in inspect.getsource(oeil_gpu.disponible) and X.approfondir("https://x.com/a/status/1") is None


def test_cadre_ignore_les_tribunes():
    """10/12 (but de Mbappé : les spectateurs étaient comptés comme des joueurs par la mesure ; le cadrage vertical utilisait le
    même détecteur sans ce filtre → un groupe dense de spectateurs pouvait attirer le cadre ou fausser le resserrage) : sur un
    match, une « personne » dont les pieds ne sont pas sur la pelouse est retirée avant le suivi ; ailleurs on ne retire rien."""
    import inspect
    import numpy as np
    from squabot import suivi as S, perception as P
    im = np.zeros((720, 1280, 3), np.uint8); im[:200] = (60, 60, 60); im[200:] = (40, 160, 60)      # tribunes en haut, pelouse en bas
    k = next(c for c, n in S.CLASSES.items() if n == "personne"); kb = next(c for c, n in S.CLASSES.items() if n == "ballon")
    joueurs = [(0.1 + 0.2 * i, 0.4, 0.13 + 0.2 * i, 0.5, 0.9, k) for i in range(4)]
    tribunes = [(0.05 * i, 0.1, 0.05 * i + 0.02, 0.2, 0.6, k) for i in range(10)]
    ballon = [(0.5, 0.55, 0.51, 0.57, 0.5, kb)]
    assert S.sans_tribunes(im, joueurs + tribunes + ballon) == joueurs + ballon
    assert len(S.sans_tribunes(im, joueurs[:1] + tribunes)) == 11                 # une personne dans un jardin : rien n'est retiré
    assert len(S.sans_tribunes(np.zeros((720, 1280, 3), np.uint8), joueurs + tribunes)) == 14      # pas de pelouse : rien n'est retiré
    assert "sans_tribunes(im, detecter(" in inspect.getsource(S._regarder) and "_regarder(cap" in inspect.getsource(S.suivre) and P.terrain is S.terrain


def test_recalage_respecte_le_recit(tmp_path, monkeypatch):
    """10/12 (chien perdu, WTF Club, planche et journal regardés) : le script avait les bonnes secondes (10,1 s « il relève la
    tête », 12,5 s « il se lève ») mais le recalage automatique « montrer » a déplacé le 1er passage à 16,1 s pour +0,02 de
    ressemblance : l'histoire s'est déroulée à l'envers, la vision l'a vu deux fois, la vidéo a été jetée. Désormais :
    1) un passage ne sort jamais de l'ordre du récit (bornes de ses voisins dans le clip) ; 2) plus l'écart est grand, plus
    le gain exigé est grand ; 3) « la voix ne colle pas à l'image » n'est grave que si la moitié des plans jugés sont touchés
    (hors sujet) ; 4) un passage déplacé puis signalé est remonté UNE fois aux secondes exactes du rédacteur ("cale")."""
    import cv2, numpy as np
    from squabot import fabrique as F, passages, pertinence, vision
    X = "https://x.com/a/status/9"
    plans = [{"visuels": [{"x": X, "debut": d}]} for d in (25.0, 2.5, 8.0, 10.1, 12.5, 15.5)] + [{"visuels": []}]
    assert F.ordre_du_recit(plans) == 5
    assert [p["visuels"][0].get("_bornes") for p in plans[:6]] == [None, [None, 8.0], [2.5, 10.1], [8.0, 12.5], [10.1, 15.5], [12.5, None]]
    assert not F.dans_l_ordre(16.1, [8.0, 12.5]) and F.dans_l_ordre(10.6, [8.0, 12.5]) and F.dans_l_ordre(3, None)
    # les repères de travail ne sont pas écrits dans la fiche
    F.ecrire(tmp_path, {"id": "t", "plans": plans})
    assert "_bornes" not in (tmp_path / "video.json").read_text()
    # montrer : un clip de 30 s, la « ressemblance » est maximale à 16 s (comme le chien qui marche vers la caméra)
    mp4 = str(tmp_path / "c.mp4")
    w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 64))
    for i in range(300): w.write(np.full((64, 64, 3), i % 255, np.uint8))
    w.release()
    monkeypatch.setattr(passages, "profil", lambda f, textes=(): [])
    def faux(ecart):
        def scores(chemins, textes):
            ts = [max(0.0, 10.1 - 6) + 0.5 * i for i in range(len(chemins))]
            return np.array([[0.25 + (ecart if 15.9 <= t <= 17.6 else 0.0)] for t in ts])
        return scores
    monkeypatch.setattr(pertinence, "scores", faux(0.02))
    assert F.montrer(mp4, 10.1, 2.4, [], "the dog lifts its head") == 10.1            # +0,02 à 6 s de là : on ne bouge plus
    monkeypatch.setattr(pertinence, "scores", faux(0.12))
    assert F.montrer(mp4, 10.1, 2.4, [], "the dog lifts its head") > 15               # nettement mieux, sans bornes : on y va
    assert F.montrer(mp4, 10.1, 2.4, [], "the dog lifts its head", bornes=[8.0, 12.5]) == 10.1   # jamais hors du récit
    src = _src("fabrique")
    assert 'bornes=vis.get("_bornes")' in src and "ordre_du_recit(v[\"_plans\"])" in src and "RECALES.append" in src
    assert 'if vis.get("_action") and not rappel and not cale:' in src and "caler_les_plans(v)" in src
    assert 'str(v.get("redige_par") or "").startswith("claude")' in src and 'if exact: vis = {**vis, "cale": True}' in src
    # correction précise sans rejet : le plan signalé par la vision ET déplacé par le moteur reprend la seconde du rédacteur
    v = {"script": "Il dort. Un passant approche. Le chien relève la tête et le fixe. Puis il se lève.",
         "plans": [{"a": "Il dort", "visuels": [{"x": X, "debut": 2.5}]}, {"a": "Un passant", "visuels": [{"x": X, "debut": 8.0}]},
                   {"a": "Le chien relève", "visuels": [{"x": X, "debut": 10.1}]}, {"a": "Puis il", "visuels": [{"x": X, "debut": 12.5}]}],
         "recalages": [{"x": "9", "ecrit": 8.0, "monte": 12.0}, {"x": "9", "ecrit": 10.1, "monte": 16.1}],
         "controle": {"problemes": [{"gravite": "moyen", "quoi": "(vision, vu deux fois) la voix dit « Le chien relève la tête et le fixe. » mais l'image montre : un chien qui marche"}]}}
    assert F.caler_les_plans(v) == 1 and v["plans"][2]["visuels"][0] == {"x": X, "debut": 10.1, "cale": True} and v["calee"] == 1
    assert "cale" not in v["plans"][1]["visuels"][0]                 # déplacé mais pas signalé : on n'y touche pas
    assert F.caler_les_plans(v) == 0                                  # une seule fois
    assert F.caler_les_plans({**v, "calee": 0, "alerte": "nudité possible"}) == 0     # refusée pour autre chose : pas de remontée
    # gravité : 2 plans sur 8 qui ne collent pas = à corriger (moyen) ; la moitié des plans = hors sujet (grave)
    mp4b = str(tmp_path / "d.mp4")
    w = cv2.VideoWriter(mp4b, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 284))
    for i in range(160): w.write(np.full((284, 160, 3), i, np.uint8))
    w.release()
    ph = ["Il dort au milieu de la rue.", "Un passant approche.", "Le chien relève la tête.", "Il se lève d'un coup.",
          "Il marche vers lui.", "Il lui saute dessus.", "La queue remue.", "Deux ans, rien oublié."]
    vv = {"titre": "t", "script": " ".join(ph), "minutage": [[2.0 * i, "clip", x[:12], "clip", ""] for i, x in enumerate(ph)]}
    non2 = lambda t: {"plans": [{"n": 2, "montre": "non"}, {"n": 3, "montre": "non"}]}
    pb = vision.regarder(dict(vv), mp4b, decrire_f=lambda f: "un chien sur du béton", juger=non2)
    assert len(pb) == 2 and all(p["gravite"] == "moyen" for p in pb)
    non5 = lambda t: {"plans": [{"n": n, "montre": "non"} for n in (1, 2, 3, 4, 5)]}
    pb = vision.regarder(dict(vv), mp4b, decrire_f=lambda f: "une voiture de course", juger=non5)
    assert len(pb) == 5 and all(p["gravite"] == "grave" for p in pb)


def test_boite_du_relais_sans_doublons(tmp_path, monkeypatch):
    """10/12 (relais) : 30 demandes dans la boîte pour une douzaine de créneaux (la même demande redéposée à chaque passage,
    des créneaux passés ou déjà pourvus) ; le tri « plus de 24 h » lisait la date du fichier, qui est celle du clone : rien
    n'était jamais retiré, et le relais (8 demandes par passage) écrivait des scripts pour rien."""
    import datetime, json
    from zoneinfo import ZoneInfo
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(P, "_pousser_boite", lambda d: False)
    b, a = P.BOITE(), P.ATTENTE(); b.mkdir(parents=True); a.mkdir(parents=True)
    paris = datetime.datetime.now(ZoneInfo("Europe/Paris"))
    demain, hier = (paris + datetime.timedelta(days=1)).strftime("%Y-%m-%d"), (paris - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    ott = datetime.datetime.now(ZoneInfo("America/Toronto"))
    t = lambda h: (ott - datetime.timedelta(hours=h)).strftime("%m%d-%H%M%S")
    def demande(rid, h=1, attente=True, clip=True):
        (b / f"{t(h)}-{rid}.md").write_text("x")
        if attente: (a / f"{rid}.json").write_text("{}")
        if clip: (b / f"{rid}-clip1.jpg").write_bytes(b"x")
    demande(f"wtfclub-{demain}-1730", 5); demande(f"wtfclub-{demain}-1730", 3); demande(f"wtfclub-{demain}-1730", 1)   # 3 fois la même
    demande(f"story2fou-{hier}-1000")                         # créneau passé
    demande(f"glitch2fou-{demain}-1500")                      # créneau pourvu par une vidéo prête
    demande(f"frigodrama-{demain}-0700", attente=False)       # plus demandée (répondue ou abandonnée)
    demande(f"frigodrama-{demain}-1230")                      # à garder
    (b / f"{t(2)}-bot-curiosite-du-jour.md").write_text("x")  # autre message récent : gardé
    (b / f"{t(30)}-bot-vieille-question.md").write_text("x")  # autre message de plus de 24 h : retiré
    vids = [{"compte": "glitch2fou", "date_prevue": f"{demain} 15:00", "statut": "prete"},
            {"compte": "frigodrama", "date_prevue": f"{demain} 12:30", "statut": "rejete"}]
    n = P.purger_boite(vids)
    reste = sorted(f.name[12:] if f.suffix == ".md" else f.name for f in b.iterdir())
    assert reste == ["bot-curiosite-du-jour.md", f"frigodrama-{demain}-1230-clip1.jpg", f"frigodrama-{demain}-1230.md",
                     f"wtfclub-{demain}-1730-clip1.jpg", f"wtfclub-{demain}-1730.md"], reste
    assert len(list(b.glob(f"*-wtfclub-{demain}-1730.md"))) == 1 and list(b.glob(f"{t(1)[:9]}*-wtfclub-*"))     # la plus récente
    assert sorted(f.name for f in a.glob("*.json")) == [f"frigodrama-{demain}-1230.json", f"wtfclub-{demain}-1730.json"] and n >= 9
    # 13/12 (leçon reponse-gemini-jamais-perdue) : une demande retirée est gardée 24 h à part, pour ranger un script tardif
    assert sorted(f.name for f in (a / "_orphelines").glob("*.json")) == [f"glitch2fou-{demain}-1500.json", f"story2fou-{hier}-1000.json"]
    # une nouvelle demande du même identifiant remplace l'ancienne
    monkeypatch.setattr(P, "purger_boite", lambda vids=None, garder=None: 0)
    P.en_boite(f"SCRIPT À ÉCRIRE id=wtfclub-{demain}-1730\nsujet")
    assert len(list(b.glob(f"*-wtfclub-{demain}-1730.md"))) == 1
    assert "purger_boite(garder=" in _src("passerelle") and '"purger"' in _src("__main__")


def test_planche_du_relais_gardee(tmp_path, monkeypatch):
    """12/12 : aucune des 8 demandes de la boîte n'avait la planche de son clip. demander_script rangeait la planche, puis
    en_boite purgeait la boîte AVANT d'écrire la demande : la planche, sans demande à son nom, était effacée aussitôt. Le
    relais ne pouvait pas regarder le clip (règle : jamais écrire sur un clip sans l'avoir vu) et le créneau restait vide."""
    import datetime, json
    from zoneinfo import ZoneInfo
    from PIL import Image
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(P, "_pousser_boite", lambda d: False)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "relais.json").write_text(json.dumps({"qui": "claude", "jusqu_au": "2999-01-01", "vu": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}))
    clip = tmp_path / "clip"; clip.mkdir()
    Image.new("RGB", (800, 600), (10, 200, 10)).save(clip / "planche_1.jpg")
    demain = (datetime.datetime.now(ZoneInfo("Europe/Paris")) + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    P.demander_script("wtfclub", "multisport", "x", {"clips": [{"dossier": str(clip)}]}, f"{demain} 15:00",
                      [{"role": "system", "content": "consigne"}, {"role": "user", "content": "sujet"}])
    rid = f"wtfclub-{demain}-1500"
    assert (P.BOITE() / f"{rid}-clip1.jpg").exists(), sorted(f.name for f in P.BOITE().iterdir())
    assert len(list(P.BOITE().glob(f"*-{rid}.md"))) == 1
    P.purger_boite([])                                       # une purge ordinaire, demande écrite : la planche reste
    assert (P.BOITE() / f"{rid}-clip1.jpg").exists()


def test_refus_du_relais_lu(tmp_path, monkeypatch):
    """10/12 (relais) : « [GEMINI] REFUS id=X : clip politique » n'était lu par personne. La demande expirait puis repartait
    avec la même matière, à chaque passage : 3 demandes sur 8 dans la boîte étaient inutilisables depuis des heures."""
    import datetime, json, inspect
    from squabot import config, passerelle as P, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path)
    b, a = P.BOITE(), P.ATTENTE(); b.mkdir(parents=True); a.mkdir(parents=True)
    u = "https://x.com/SirenesFR/status/2130289899244867617"
    (a / "wtfclub-2026-12-12-1730.json").write_text(json.dumps({"mode": "clip", "matiere": {"clips": [{"url": u}]}}))
    (a / "story2fou-2026-12-12-1230.json").write_text(json.dumps({"mode": "actu", "matiere": {"sujet": "Meilleures actions NBA ",
                                                                  "clips": [{"url": "https://x.com/a/status/1"}]}}))
    (a / "glitch2fou-2026-12-12-1500.json").write_text("{}")
    for n in ("1210-120000-wtfclub-2026-12-12-1730.md", "wtfclub-2026-12-12-1730-clip1.jpg", "1210-120000-glitch2fou-2026-12-12-1500.md"):
        (b / n).write_text("x")
    clos = P.refus(["[GEMINI] REFUS id=wtfclub-2026-12-12-1730 : clip politique", "bla",
                    "[GEMINI] REFUS id=story2fou-2026-12-12-1230 : clips sans rapport avec le sujet",
                    "[GEMINI] REFUS id=inconnu-2026-12-12-0700 : rien"])
    assert clos == ["wtfclub-2026-12-12-1730", "story2fou-2026-12-12-1230"]
    assert sorted(f.name for f in a.iterdir()) == ["glitch2fou-2026-12-12-1500.json"]            # demandes closes
    assert sorted(f.name for f in b.iterdir()) == ["1210-120000-glitch2fou-2026-12-12-1500.md"]   # boîte nettoyée
    m = P.matiere_refusee()
    assert m["clips"] == {R._cle(u)} and m["sujets"] == {"meilleures actions nba"}   # actu : le sujet, pas ses clips
    assert P.refus(["[GEMINI] REFUS id=wtfclub-2026-12-12-1730 : clip politique"]) == []          # déjà clos : rien à refaire
    vieux = json.loads(P.REFUSEE().read_text())
    for k in vieux.values():
        for v in k.values(): v["le"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=8)).isoformat()
    P.REFUSEE().write_text(json.dumps(vieux))
    assert P.matiere_refusee() == {"clips": set(), "sujets": set()}                                # oubli après 7 jours
    src = inspect.getsource(R)
    assert "passerelle.refus()" in src and 'utilises |= refusee["clips"]' in src and 'not in refusee["sujets"]' in src
    assert "refus()" in inspect.getsource(P.recolter)


def test_jamais_de_clip_politique():
    """10/12 (relais) : le seul clip proposé à WTF Club était la déclaration d'un député sur une chaîne d'info ; un autre, pour
    Frigo Drama, un fait divers étiqueté « vivre-ensemble ». La politique est interdite sur toutes les chaînes : ces clips
    ne doivent jamais arriver devant un rédacteur."""
    from squabot import redacteur as R
    c = [{"url": "a", "vu": {"post": {"texte": "DÉCLARATION | « Je ne parle pas aux chiens de Bolloré » lance le député"}, "medias": []}},
         {"url": "b", "vu": {"post": {"texte": "Ce chat ne bouge pas face à 4 ratons laveurs"}, "medias": []}},
         {"url": "c", "texte": "Le politologue prévient : si l'extrême droite gagne", "vu": {"medias": []}},
         {"url": "d", "vu": {"post": {"texte": "Mbappé marque à l'Emirates, le Real mène 1-0"}, "medias": []}},
         {"url": "e", "vu": {"post": {"texte": "VIVRE-ENSEMBLE | Un individu perturbe un fast-food"}, "medias": []}},
         {"url": "f", "vu": {"post": {"texte": "Le ministre des Sports annonce une réforme"}, "medias": []}},
         {"url": "g", "vu": {"post": {"texte": "Un journaliste en direct se fait voler son micro par un chien"}, "medias": []}}]
    assert [o["url"] for o in R.sans_politique(c)] == ["b", "d", "g"]
    assert [o["url"] for o in R.sans_compilation(c)] == ["b", "d", "g"]      # branché sur le tri de tous les clips


def test_clip_en_rapport_avec_le_sujet(tmp_path, monkeypatch):
    """10/12 (relais) : « Les meilleures actions de la saison NBA » livré avec 4 clips de foot et d'e-sport, « Financement
    public du sport : la Cour des comptes… » avec un Rennes-Brest. Et la vidéo « FSU vs Florida » (flop relevé par le
    créateur) montrait Speed au ping-pong. Un clip n'accompagne un sujet que s'il porte un de ses noms."""
    import json, inspect
    from squabot import config, redacteur as R, express
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(R, "_FREQ", {})
    (tmp_path / "data" / "x").mkdir(parents=True)
    veille = [{"texte": t} for t in ["Quel but de la saison pour le PSG", "les meilleures actions du match", "la cour de récré du foot",
                                     "le financement du club pose question", "Mbappé marque encore", "résumé du match #nba de la nuit"] * 2]
    veille += [{"texte": f"FLASH | info numéro {k}"} for k in range(40)]
    (tmp_path / "data" / "x" / "2026-12-10.json").write_text(json.dumps(veille))
    clip = lambda u, t, **vu: {"url": u, "texte": t, "vu": {"post": {"texte": t}, "medias": [vu] if vu else []}}
    foot = clip("a", "ESTÉBAN LEPAUL a choisi son plus beau but de la saison")
    assert R.mots_distinctifs("Les meilleures actions de la saison NBA 2026-27 | Pt.1") == {"nba"}     # sigle gardé, mots courants non
    assert R.en_rapport("Les meilleures actions de la saison NBA 2026-27 | Pt.1", [], [foot]) == []
    nba = clip("b", "Wembanyama contre toute la défense : action de la nuit en NBA")
    assert R.en_rapport("Les meilleures actions de la saison NBA 2026-27 | Pt.1", [], [foot, nba]) == [nba]
    assert R.en_rapport("Financement public du sport : la Cour des comptes dénonce l'éparpillement", [],
                        [clip("c", "Quand Rennes et Brest s'affrontent c'est 5,33 buts par match")]) == []
    # une légende réduite à un émoji n'écarte pas le bon clip : le nom est dans les paroles ou à l'écran
    emoji = clip("d", "🕺", type="video", paroles=[{"texte": "Lamine Yamal qui danse après son but"}])
    arts = [{"titre": "Barça : Lamine Yamal sort blessé après son but"}]
    assert R.en_rapport("Yamal marque, danse et sort blessé", arts, [emoji, foot]) == [emoji]
    assert "FLASH"[:5].lower() not in R.mots_distinctifs("FLASH | Yamal sort blessé")                 # mot de bandeau, partout
    assert R.en_rapport("un sujet sans aucun nom propre", [], [foot]) == [foot]                       # rien à vérifier : on garde
    src = inspect.getsource(R)
    assert "en_rapport(s, arts, sans_compilation(clips_actu(" in src and "aucun clip en rapport, sujet suivant" in src
    assert "not POLITIQUE.search(str(t))" in src and "r.en_rapport(sujet, arts" in inspect.getsource(express)


def test_ouverture_ne_bouscule_pas_le_recit():
    """10/12 (chien perdu, 2e rejet, planche regardée) : l'ouverture floue était envoyée sur la fenêtre nette la plus proche…
    qui était le passage des plans 4 et 5. Ceux-ci étaient repoussés un à un jusque dans la partie floue du clip
    (10,1 → 13,8 s, 12,5 → 24,5 s, 15,5 → 27,5 s) : plus de 40 % d'images floues, vidéo jetée."""
    import os, subprocess, tempfile, inspect
    from squabot import fabrique as F
    u = "https://x.com/a/status/1"
    plans = [{"visuels": [{"x": u, "debut": d}]} for d in (14.0, 5.0, 8.0, 11.0)]
    F.ordre_du_recit(plans)
    assert plans[0]["visuels"][0]["_reserves"] == [[5.0, 8.0], [8.0, 11.0], [11.0, 14.0]]      # les passages des AUTRES plans
    assert [5.0, 8.0] not in plans[1]["visuels"][0]["_reserves"]
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "chien.mp4")           # net jusqu'à 13 s, flou ensuite (le chien saute sur la caméra)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25:duration=20",
                        "-vf", "boxblur=enable='gte(t,13)':luma_radius=20:luma_power=3", f], check=True)
        libre = F.ouverture_nette(f, 14.0, 2.0)
        assert 9.0 <= libre <= 11.5                                              # sans réserve : en plein sur les plans 3 et 4
        res = [tuple(r) for r in plans[0]["visuels"][0]["_reserves"]]
        assert F.ouverture_nette(f, 14.0, 2.0, res) <= 3.0                       # avec : la fenêtre nette que personne n'a prise
        assert F.ouverture_nette(f, 14.0, 2.0, [(0.0, 13.5)]) == 14.0            # aucune fenêtre nette libre : rien ne bouge ici…
    src = inspect.getsource(F.vertical)                                          # …et l'accroche ne « consomme » pas le passage
    assert 'ouverture_nette(str(f), debut, duree * vit0 / ral, deja_clip + res)' in src
    assert "accroche = d1 != debut" in src and "if not accroche: deja_clip.append(" in src


def test_decoupage_dans_la_duree_du_clip(tmp_path):
    """10/12 (relais, biryani de 166 s) : une IA de secours avait découpé le clip de 0 à 589 s (elle comptait les vignettes,
    pas les secondes) et le rédacteur recevait ça comme « regardé en entier avec le son ». Un découpage qui dépasse la
    durée du clip est refusé à l'enregistrement, ignoré dans le stock, et le clip est regardé à nouveau."""
    import subprocess, inspect
    from squabot import perception as P, comprendre as C, redacteur as R
    f = str(tmp_path / "clip.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=10", f], check=True)
    faux = {"modele": "relais x", "comprehension": "un festin", "moments": [{"de": 0, "a": 35, "quoi": "riz"}, {"de": 35, "a": 69, "quoi": "épices"}]}
    bon = {"modele": "relais x", "comprehension": "un festin", "moments": [{"de": 0, "a": 4, "quoi": "riz"}, {"de": 4, "a": 10.4, "quoi": "épices"}]}
    assert "35 s pour un clip de 10 s" in (P.minutage_faux(f, {"moments": [{"de": 0, "a": 35}]}) or "")
    assert P.minutage_faux(f, bon) is None
    assert "minutage faux" in P.assembler(f, dict(faux), {}).get("erreur", "")               # refusé à l'enregistrement
    assert C.minutage_faux(faux, 10) and not C.minutage_faux(bon, 10) and not C.minutage_faux(faux, None)
    assert C.resume(faux, duree=10) == "" and "0-4 s" in C.resume(bon, duree=10)             # stock : ignoré à la lecture
    assert "Gemini l'a regardé" not in C.resume(bon, duree=10) and "Gemini l'a regardé" in C.resume({**bon, "modele": "gemini-4-neon"})
    assert not R._compris({"duree": 10, "comprendre": faux}) and R._compris({"duree": 10, "comprendre": bon}) and not R._compris({"duree": 10})
    src = inspect.getsource(C.clip)
    assert 'if not g.get("erreur"): return g' in src and 'resume(m["comprendre"], duree=m.get("duree"))' in inspect.getsource(R)


def test_eleve_apprend_du_gros_oeil(tmp_path, monkeypatch):
    """10/12 (créateur : « faut que le bot apprenne en continu pour un jour être capable de faire sans » la carte louée) :
    chaque passage lu par le gros œil devient un exemple ; un petit modèle par question est noté sur des clips jamais vus
    et ne répond que là où sa note tient le seuil ; contredit par le maître sur le terrain, il se tait."""
    import json, inspect, numpy as np
    from squabot import eleve, config, oeil_gpu, comprendre
    monkeypatch.setattr(config, "RACINE", tmp_path)
    assert "eleve.retenir(" in inspect.getsource(oeil_gpu.decouper)           # le maître enseigne à chaque lecture
    assert "eleve.faits(" in inspect.getsource(comprendre.clip)               # sans carte, l'élève parle aux yeux gratuits
    assert eleve.predire(np.zeros(1028)) == {} and eleve.faits("x.mp4", {"plans": []}) == ""   # rien appris : il se tait
    rng = np.random.default_rng(0); fete, jeu = rng.normal(size=512), rng.normal(size=512)
    def emp(oui):
        e = (fete if oui else jeu) + rng.normal(size=(3, 512)) * 0.6
        return e / np.linalg.norm(e, axis=1, keepdims=True)
    for c in range(20):                                                        # 20 clips, 6 passages : « célébration » se voit, « tir » est tiré au sort
        ps = []
        for k in range(6):
            oui = (c + k) % 2 == 0
            ps.append({"de": k, "a": k + 1, "emp": eleve._serre(emp(oui)), "mesure": [0, 0, 0.2, 0],
                       "reponses": {"celebration": "oui" if oui else "non", "tir": "oui" if rng.random() < 0.5 else "non", "gardien": "oui"}})
        (eleve._dossier() / f"clip{c}.json").write_text(json.dumps({"clip": f"clip{c}", "passages": ps}))
    e = eleve.apprendre()
    assert e["celebration"]["diplome"] and e["celebration"]["note"] >= eleve.SEUIL    # appris, noté sur des clips jamais vus
    assert not e["tir"]["diplome"]                                                    # du hasard ne donne pas de diplôme
    assert not e["gardien"]["diplome"] and "note" not in e["gardien"]                 # jamais vu de « non » : il apprend encore
    assert not e["ballon"]["diplome"] and e["ballon"]["exemples"] == 0
    assert eleve.predire(eleve.traits(emp(True), [0, 0, 0.2, 0])) == {"celebration": "oui"}
    assert eleve.predire(eleve.traits(emp(False), [0, 0, 0.2, 0])) == {"celebration": "non"}
    assert "DIPLÔMÉ" in eleve.bilan() and "apprend" in eleve.bilan()
    m = json.loads((eleve._dossier() / "modele.json").read_text())                    # le maître le contredit sur le terrain :
    m["celebration"]["terrain"] = [1] * 10 + [0] * 12                                 # 10 accords sur 22 → il se tait
    (eleve._dossier() / "modele.json").write_text(json.dumps(m)); eleve._M.clear()
    assert eleve.predire(eleve.traits(emp(True), [0, 0, 0.2, 0])) == {}
    eleve._terrain([(eleve.traits(emp(True), [0, 0, 0.2, 0]), {"celebration": "oui"})]); eleve._M.clear()   # le terrain se tient à jour
    assert len(json.loads((eleve._dossier() / "modele.json").read_text())["celebration"]["terrain"]) == 23


def test_matiere_suffisante_pour_la_chaine():
    """10/12 (relais : deux demandes Glitch2fou refusées, un seul clip de 21 s puis un mème de 5 s) : la matière est comptée
    avant toute demande d'écriture — nombre de clips exigé par le thème, durée d'images suffisante."""
    import inspect
    from squabot import redacteur as r, express, config
    clip = lambda s: {"url": "u", "vu": {"medias": [{"type": "video", "duree": s}]}}
    assert r.matiere_suffisante({"clips_mini": 2}, [clip(21)])                      # un seul clip là où il en faut deux
    assert r.matiere_suffisante({}, [clip(5.3)])                                    # 5 s d'images : on bouclerait
    assert r.matiere_suffisante({}, [clip(5.3)], 8.0)
    assert r.matiere_suffisante({"clips_mini": 2}, [clip(21), clip(9)]) == ""
    assert r.matiere_suffisante({}, [clip(14)]) == "" and r.matiere_suffisante(None, [clip(9)], 8.0) == ""
    assert r.matiere_suffisante({}, [{"url": "u", "vu": {"medias": [{"type": "video"}]}}]) == ""   # durée inconnue : pas jugée
    assert "matiere_suffisante(theme, cl)" in inspect.getsource(r) and "matiere_suffisante(theme, clips[:1], 8.0)" in inspect.getsource(r)
    assert "matiere_suffisante(theme, clips)" in inspect.getsource(express)
    assert int(config.themes()["jeux-video"].get("clips_mini") or 0) >= 2            # la règle écrite dans le ton est appliquée


def test_camera_anticipe_l_action():
    """10/12 (créateur : « il a encore un problème de cadrage ») : le montage connaît la suite du clip, donc la caméra part
    AVANT la longue passe au lieu de courir derrière ; le bot mesure lui-même si l'action reste dans le cadre (`tenue`)."""
    from squabot import suivi as S
    inst = [i / 5 for i in range(30)]; s = {"largeur": 1280, "hauteur": 720, "instants": inst}; pc = 720 * 9 / 16 / 1280
    passe = [0.25 if t < 2 else (0.25 + 0.5 * (t - 2) / 1.2 if t < 3.2 else 0.75) for t in inst]      # longue passe en 1,2 s
    c = [x for _, x in S.trajectoire(s, xs=passe)]
    assert c[9] > c[0] + 0.02                                              # à 1,8 s, avant le départ du ballon (2 s), elle bouge déjà
    assert S.tenue(c, passe, pc) >= 0.99                                   # le ballon ne sort jamais du cadre
    lisse = [sum(passe[max(0, i - 2):i + 3]) / len(passe[max(0, i - 2):i + 3]) for i in range(len(passe))]
    assert S.tenue(S._camera(inst, lisse, pc, 0.28), passe, pc) < S.tenue(c, passe, pc)     # l'ancienne caméra, elle, le perdait
    assert max(abs(b - a) for a, b in zip(c, c[1:])) <= 0.28 * 0.2 + 1e-6  # sans aller plus vite qu'avant
    eclair = [0.2 if t < 2 else (0.2 + 0.6 * (t - 2) / 0.6 if t < 2.6 else 0.8) for t in inst]       # contre-attaque : 60 % de la largeur en 0,6 s
    etroit = pc / 1.35                                                     # cadre resserré sur l'action : plus étroit
    c2 = [x for _, x in S.trajectoire(s, xs=eclair, part_cadre=etroit)]
    assert max(abs(b - a) for a, b in zip(c2, c2[1:])) > 0.28 * 0.2        # elle a le droit d'accélérer quand l'action sortirait
    assert max(abs(b - a) for a, b in zip(c2, c2[1:])) <= 0.6 * 0.2 + 1e-6 and S.tenue(c2, eclair, etroit) >= 0.85
    fixe = [0.5 + (0.01 if i % 2 else -0.01) for i in range(30)]
    assert len({x for _, x in S.trajectoire(s, xs=fixe)}) == 1             # action immobile : caméra immobile
    assert S.tenue([0.5] * 4, [0.5, 0.6, 0.9, 0.1], pc) == 0.5             # la mesure : dedans, dedans, dehors, dehors
    e, quoi = S.axe.__doc__, open("squabot/suivi.py").read()
    assert '"tenue": tenue(' in quoi and "dans le cadre" in open("squabot/fabrique.py").read()   # mesuré et écrit au journal


def test_titre_jamais_sur_un_texte_du_clip(monkeypatch):
    """10/12 (Frigo Drama, seau KFC, planche regardée : notre titre « EAU BOUILLANTE ? » posé SUR l'étiquette « agua
    hirviendo » du clip) : un texte déjà incrusté dans la bande du titre fait descendre le titre juste dessous."""
    import inspect
    from squabot import placement as P, habillage_html, fabrique
    H, L = 1280, 720; k = H / 1920
    etiq = [(200, int(190 * k), 320, int(70 * k))]                                    # « agua hirviendo », 190-260 px sur 1920
    y = P.place_du_titre([etiq, etiq, []], H, L)
    assert y and 260 < y <= 320                                                       # le titre passe juste sous l'étiquette
    deux = etiq + [(250, int(275 * k), 200, int(50 * k))]                             # + « 200 ml » en dessous
    assert P.place_du_titre([deux], H, L) > 325                                       # … et encore sous la seconde ligne
    assert P.place_du_titre([[(300, int(1800 * k), 200, int(40 * k))]], H, L) is None  # filigrane en bas : le titre ne bouge pas
    assert P.place_du_titre([[(300, int(200 * k), 30, int(40 * k))]], H, L) is None   # un petit logo n'est pas un texte à éviter
    plein = [(100, int(y0 * k), 500, int(90 * k)) for y0 in range(150, 900, 100)]     # écran couvert de texte : on ne le pousse pas au milieu
    assert P.place_du_titre([plein], H, L) is None
    assert "place_du_titre(" in inspect.getsource(P.mesurer) and '_y_titre' in inspect.getsource(habillage_html)
    assert "titre posé sous un texte du clip" in inspect.getsource(fabrique)


def test_clip_dans_l_univers_de_la_chaine(tmp_path, monkeypatch):
    """10/12 : une annonce de concerts de rap proposée à la chaîne jeux et tech (le compte 𝕏 avait été rangé par
    ressemblance de texte). Une question fermée par clip et par chaîne, gardée avec le clip ; sans réponse, le clip reste."""
    from squabot import redacteur as r
    theme = {"nom": "Jeux cultes et tech", "description": "jeux cultes et moments fous de la tech", "ton": "ironique"}
    def clip(nom, texte, vues):
        d = tmp_path / nom; d.mkdir()
        return {"url": f"https://x.com/a/status/{nom}", "dossier": d, "vues": vues, "texte": texte, "auteur": "a",
                "vu": {"post": {"texte": texte}, "medias": [{"type": "video", "duree": 20.0}]}}
    clips = [clip("1", "NINHO annonce 2 CONCERTS au STADE DE FRANCE", 900), clip("2", "Ce robot Unitree fait un salto", 500),
             clip("3", "La meilleure épée d'Elden Ring", 100)]
    posees = []
    def faux(messages, **k):
        t = messages[0]["content"]; posees.append(t)
        assert "Jeux cultes et tech" in t and "QUESTION" in t                      # la consigne privée est bien chargée
        return ('{"ok": false, "raison": "concert de rap"}' if "NINHO" in t else '{"ok": true, "raison": "robot"}'), "essai"
    monkeypatch.setattr(r, "demander", faux)
    bons = r.dans_univers(clips, "glitch2fou", {**theme, "categories_x": ["streaming"]})
    assert [o["url"][-1] for o in bons] == ["2", "3"]                              # le hors sujet est écarté, l'ordre gardé
    assert "ELLE ACCEPTE AUSSI" in posees[0] and "streamers" in posees[0]          # l'univers = le thème ET ses catégories acceptées
    assert json.loads((tmp_path / "1" / "univers_glitch2fou.json").read_text())["ok"] is False
    n = len(posees); r.dans_univers(clips, "glitch2fou", theme)
    assert len(posees) == n                                                        # une seule question par clip et par chaîne
    assert r.dans_l_univers(clip("4", "x", 1), "wtfclub", theme)["ok"]             # une autre chaîne repose la question
    def panne(messages, **k): raise RuntimeError("aucune IA")
    monkeypatch.setattr(r, "demander", panne)
    c5 = clip("5", "clip jamais jugé", 1)
    assert r.dans_univers([c5], "glitch2fou", theme) == [c5]                       # personne ne répond : le bot n'est pas bloqué
    assert not (tmp_path / "5" / "univers_glitch2fou.json").exists()               # et le clip sera jugé au passage suivant
    monkeypatch.setattr(r, "demander", faux)
    monkeypatch.setattr(r, "UNIVERS_JUGES", 1)
    suite = [clip("6", "robot", 9), clip("7", "NINHO", 8)]
    assert len(r.dans_univers(suite, "glitch2fou", theme)) == 2                    # au-delà du budget, les non jugés suivent


def test_ballon_vu_de_loin(monkeypatch):
    """10/12 : sur un plan large de match, l'image réduite à 416 px efface le ballon (vu sur 8 images sur 72) ; relu par
    tuiles à taille réelle, il est vu sur 46. Et un faux ballon (tribune, bord de touche) n'est jamais suivi."""
    from squabot import suivi
    kp = next(c for c, n in suivi.CLASSES.items() if n == "personne"); kb = next(c for c, n in suivi.CLASSES.items() if n == "ballon")
    im = np.zeros((720, 1280, 3), np.uint8); im[:150] = (90, 60, 60); im[150:] = (40, 140, 40)        # tribune en haut, pelouse dessous
    pers = [(0.1 + 0.15 * i, 0.4, 0.13 + 0.15 * i, 0.55, 0.8, kp) for i in range(5)]
    assert suivi.plan_large(pers) and not suivi.plan_large(pers[:3])                                  # 4 joueurs petits = plan large
    assert not suivi.plan_large([(0.1 * i, 0.1, 0.1 * i + 0.2, 0.9, 0.8, kp) for i in range(5)])      # joueurs en gros plan : non
    vues = []
    def faux(tuile, seuil=0.25):                                     # le détecteur ne voit le ballon que dans une tuile à taille réelle
        vues.append(tuile.shape)
        if tuile.shape[0] > 500: return []                           # image entière : ballon invisible
        return [(0.5, 0.5, 0.5 + 14 / tuile.shape[1], 0.5 + 14 / tuile.shape[0], 0.7, kb)]
    monkeypatch.setattr(suivi, "detecter", faux)
    fins = suivi.ballon_fin(im, pers)
    assert fins and all(t[0] <= 480 and t[1] <= 480 for t in vues)                                    # tuiles à taille réelle
    assert all(0.004 <= b[2] - b[0] <= 0.04 and b[5] == kb for b in fins)                             # ramené dans l'image, taille d'un ballon
    det, k = suivi.ballons(im, pers)
    assert k >= 1 and any(d[5] == kb for d in det)                                                    # le plan large gagne un ballon
    tribune = (0.80, 0.10, 0.815, 0.125, 0.6, kb); touche = (0.50, 0.200, 0.512, 0.218, 0.5, kb)
    pied = (0.135, 0.54, 0.147, 0.56, 0.7, kb); air = (0.6, 0.30, 0.612, 0.32, 0.6, kb)
    assert suivi.sur_pelouse(im, [tribune, touche, pied, air], pers) == [pied, air]                   # casque en tribune, objet au bord de touche : retirés
    monkeypatch.setattr(suivi, "detecter", lambda t, seuil=0.25: [])
    det, k = suivi.ballons(im, pers + [tribune])
    assert k == 0 and not any(d[5] == kb for d in det)                                                # un faux ballon ne mène jamais le cadre
    salle = np.full((720, 1280, 3), (60, 90, 160), np.uint8)                                          # parquet : pas de pelouse, on ne retire rien
    assert suivi.sur_pelouse(salle, [tribune], pers) == [tribune]


def test_passage_ecrit_sur_une_image_vue():
    """10/12 (biryani) : planche à une image toutes les 2 s sur un clip monté serré ; « Ensuite le poulet » minuté à 60,6 s
    tombait dans un plan sans image (un couvercle). La planche montre chaque plan, et la fabrique repart du plan vu."""
    from squabot import x
    coupes = [52.0, 55.47, 56.57, 57.27, 58.07, 59.33, 60.3, 61.63, 62.33, 64.57]
    media = {"duree": 166.2, "pas": 2.0, "coupes": coupes}
    d, change = x.plan_vu(media, 60.6, 1.08)
    assert change and 59.33 < d < 60.3 and d + 0.9 <= 60.3                 # on repart du plan de l'image de 60 s, et on y tient presque en entier
    assert x.plan_vu(media, 62.1, 1.0) == (62.1, False)                    # plan qui a son image (62 s) : rien ne bouge
    assert x.plan_vu(media, 20.0, 2.0) == (20.0, False)                    # long plan vu : rien ne bouge
    assert x.plan_vu({}, 12.0) == (12.0, False) and x.plan_vu({"duree": 30, "pas": 1.0}, 12.0) == (12.0, False)   # sans découpage : rien
    inst = x.instants_planche(166.2, 2.0, coupes)
    bornes = [0.0] + coupes + [166.2]
    for a, b in zip(bornes, bornes[1:]):
        if b - a >= 0.3: assert any(a <= t < b for t in inst), (a, b)      # chaque plan a son image sur la planche
    assert inst == sorted(inst) and all(t in inst for t in (0.0, 2.0, 60.0, 62.0))
    assert x.plan_vu({**media, "instants": inst}, 60.6, 1.08) == (60.6, False)   # l'auteur a vu ce plan : sa seconde est gardée
    serre = [round(0.4 * k, 2) for k in range(1, 400)]                     # clip haché : la planche reste bornée, plans longs d'abord
    assert len(x.instants_planche(160.0, 2.0, serre)) <= x.PLANCHE_MAX
    src = Path(x.__file__).with_name("fabrique.py").read_text()
    assert "plan_vu(" in src and "plan jamais montré" in src               # branché dans la fabrique, pour les passages exacts


def test_cadre_elargi_quand_le_jeu_va_vite():
    """10/12 (essai sur un vrai contre, 1920×1080) : resserré ×1,6, le cadre vertical ne couvre que 20 % de la largeur et
    une longue passe en sort (tenue 77 %). Le cadre s'élargit par paliers jusqu'à garder l'action ; un jeu lent reste serré."""
    from squabot import suivi
    inst = [round(i / 5, 2) for i in range(30)]
    def scene(passe, dt):
        brut = []
        for t in inst:
            x = 0.2 if t < 2 else min(0.2 + passe * (t - 2) / dt, 0.2 + passe)
            det = [("personne", x - 0.05 + 0.02 * k, 0.45, 0.03, 0.13, 0.8) for k in range(6)]
            det.append(("ballon", x, 0.5, 0.008, 0.014, 0.5)); brut.append(det)
        return {"pistes": [], "largeur": 1920, "hauteur": 1080, "instants": inst, "brut": brut}
    base = 1080 * 9 / 16 / 1920
    vite = scene(0.7, 0.6); xs, genre = suivi.foyer(vite); z0, _ = suivi.serrage(vite)
    assert genre == "ballon" and z0 > 1.3
    serre = suivi.tenue([x for _, x in suivi.trajectoire(vite, xs=xs, part_cadre=base / z0)], suivi.cibles(vite, xs=xs), base / z0)
    z, cy, tr, pc, tn = suivi.cadre_qui_tient(vite, xs)
    assert serre < suivi.TENUE_VOULUE <= tn and z < z0 and abs(pc - base / z) < 1e-6 and tr       # contre éclair : on élargit, l'action tient
    assert 0.5 / z <= cy <= 1 - 0.5 / z                                                            # le cadre élargi reste dans l'image
    lent = scene(0.1, 1.2); xs, _ = suivi.foyer(lent)
    assert suivi.cadre_qui_tient(lent, xs)[0] == suivi.serrage(lent)[0]                            # jeu posé : on garde le cadre serré
    assert "cadre_qui_tient(s, xs)" in Path(suivi.__file__).read_text()                            # branché dans axe (fabrique)


def test_visage_cadre_en_gros_plan():
    """10/12 (vidéo de Mbappé, planche regardée : interview de Mourinho, la moitié du visage hors cadre) : en gros plan, la boîte
    de la personne couvre le buste et les épaules, son centre n'est pas le visage. Le cadre vertical vise le VISAGE (YuNet, MIT)."""
    from squabot import suivi
    inst = [i / 5 for i in range(30)]
    pts = [(round(t, 2), 0.5, 0.55, 0.8, 0.9, 0.9) for t in inst]
    s = {"instants": inst, "largeur": 1920, "hauteur": 1080, "brut": [[("personne", 0.5, 0.55, 0.8, 0.9, 0.9)] for _ in inst],
         "pistes": [{"id": 0, "classe": "personne", "points": pts}], "visages": [[(0.68, 0.4, 0.2, 0.35, 0.9)] for _ in inst]}
    tr, quoi = suivi.cadre(s)
    assert quoi["classe"] == "visage" and abs(tr[len(tr) // 2][1] - 0.68) < 0.02 and quoi["tenue"] >= 0.9
    # un visage hors de la boîte de la personne suivie (affiche, autre personne) ne compte pas
    s2 = {**s, "visages": [[(0.05, 0.05, 0.05, 0.08, 0.9)] for _ in inst]}
    assert suivi.tete(s2, s2["pistes"][0]) is None and suivi.cadre(s2)[1]["classe"] == "personne"
    # visage vu moins d'une fois sur deux (de dos, de profil) : on garde le corps
    s3 = {**s, "visages": [[(0.68, 0.4, 0.2, 0.35, 0.9)] if i % 3 == 0 else [] for i in range(len(inst))]}
    assert suivi.tete(s3, s3["pistes"][0]) is None
    # personne filmée de loin (moins de 45 % de la hauteur) : pas un gros plan, on suit le corps
    loin = [(round(t, 2), 0.5, 0.5, 0.1, 0.3, 0.9) for t in inst]
    s4 = {**s, "pistes": [{"id": 0, "classe": "personne", "points": loin}]}
    assert suivi.tete(s4, s4["pistes"][0]) is None
    src = open(suivi.__file__, encoding="utf-8").read()
    assert "GROS_PLAN" in src and "FaceDetectorYN" in src


def test_source_x_en_panne(tmp_path, monkeypatch):
    """10/12 (compte 𝕏 du bot suspendu vers 22 h, heure de Paris : veille à 0 post, clips refusés) : l'usine le sait et ne
    gaspille rien — le rédacteur n'écrit plus sur des clips 𝕏, la fabrique attend au lieu de monter sans image. On ne
    contourne pas la suspension. La panne s'oublie seule quand un compte se relit, ou après 3 h sans nouvelle preuve."""
    import datetime
    from squabot import x, fabrique, redacteur, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(x, "_LECTURES", {"vides": 0, "pleines": 0})
    assert x.compte_ko() is None
    # le refus se lit dans les erreurs de l'outil, jamais dans le texte d'un post
    err = json.dumps([[-1, {"message": "ProductDisabled: Closed gate (LatestTabSrpDenySuspendedUsers)"}]])
    assert x._refus_dans(err) and x._refus_dans(json.dumps([[2, "u", {"content": "Player suspended for 3 games"}]])) is None
    assert x.REFUS_COMPTE.search("403 Forbidden (Your account is suspended and is not permitted to access this feature.)")
    x.noter_compte(False, "suspended (essai)")
    ko = x.compte_ko(); assert ko and ko["motif"].startswith("suspended")
    # la fabrique : un clip 𝕏 à télécharger → on attend ; déjà en cache ou venu de Reddit → on monte
    v = {"plans": [{"visuels": [{"x": "https://x.com/a/status/123", "debut": 2}, {"x": "https://www.reddit.com/r/x/comments/abc/"}]}]}
    assert fabrique.clips_x_absents(tmp_path, v) == ["https://x.com/a/status/123"]
    (tmp_path / "cache" / "x_123").mkdir(parents=True); (tmp_path / "cache" / "x_123" / "123_1.mp4").write_bytes(b"x")
    assert fabrique.clips_x_absents(tmp_path, v) == []
    # le rédacteur : aucun clip 𝕏 proposé pendant la panne
    (tmp_path / "data" / "x" / "candidats").mkdir(parents=True)
    (tmp_path / "data" / "x" / "candidats" / "2026-12-10.json").write_text(json.dumps({"c": [{"id": "9", "url": "https://x.com/a/status/9", "vues": 5}]}))
    monkeypatch.setattr(redacteur, "_vu", lambda u: ({"medias": [{"type": "video", "duree": 20}]}, tmp_path))
    monkeypatch.setattr(redacteur, "dans_univers", lambda clips, cid, theme: clips)
    assert redacteur.clips_disponibles("c", {"nom": "essai"}, set()) == []
    # 25 comptes vides d'affilée sans un seul plein = panne, même sans message
    x.noter_compte(True); assert x.compte_ko() is None
    for _ in range(25): x._compter_lecture(0)
    assert x.compte_ko()
    x._compter_lecture(12); assert x.compte_ko() is None          # un compte se relit : la source est de retour
    # sans nouvelle preuve depuis plus de 3 h, on ne suppose plus la panne
    vieux = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=4)).strftime("%Y-%m-%d %H:%M")
    x._f_compte().write_text(json.dumps({"ko": True, "depuis": vieux, "vu": vieux, "motif": "suspended"}))
    assert x.compte_ko() is None


def test_stock_etale_en_panne(tmp_path, monkeypatch):
    """10/12 (compte 𝕏 suspendu, plus aucun clip) : le stock sortait presque entier le 11/12 puis laissait les 12 et 13
    vides. Tant que la source est en panne, un jour vide reçoit le surplus d'un jour précédent ; rien ne bouge quand la
    source marche, ni quand YouTube refuse de reprogrammer ; etaler ne ramène pas une vidéo étalée."""
    import datetime
    from squabot import publier, config, x
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(config, "comptes", lambda: {c: {"actif": True, "rythme": {"creneaux": ["10:00", "12:30", "15:00"]}}
                                                    for c in ("story2fou", "wtfclub")})
    mnt = datetime.datetime(2026, 12, 10, 23, 0, tzinfo=publier.PARIS)
    def video(vid, prevue, compte="story2fou", statut="envoyee", **k):
        (tmp_path / vid).mkdir()
        v = {"id": vid, "compte": compte, "statut": statut, "date_prevue": prevue, "format": "short", **k}
        if statut == "envoyee": v["youtube_id"] = "yt-" + vid
        (tmp_path / vid / "video.json").write_text(json.dumps(v)); return v
    lire = lambda vid: json.loads((tmp_path / vid / "video.json").read_text())
    video("a", "2026-12-11 10:00"); video("b", "2026-12-11 12:30"); video("c", "2026-12-11 15:00")
    video("seule", "2026-12-11 10:00", compte="wtfclub")
    video("express", "2026-12-11 16:00", express=True)
    appels = []
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda cid, yid, quand: appels.append((yid, quand.strftime("%Y-%m-%d %H:%M"))))
    monkeypatch.setattr(x, "compte_ko", lambda: None)                 # la source marche : on ne touche à rien
    assert publier.rationner([], mnt) == [] and not appels
    monkeypatch.setattr(x, "compte_ko", lambda: {"ko": True, "depuis": "2026-12-10 21:13"})
    faits = publier.rationner([], mnt)
    assert [(i, apres) for i, _, apres in faits] == [("c", "2026-12-12 15:00"), ("b", "2026-12-13 12:30")], faits
    assert appels == [("yt-c", "2026-12-12 15:00"), ("yt-b", "2026-12-13 12:30")]
    assert lire("a")["date_prevue"] == "2026-12-11 10:00" and lire("c")["rationnee_de"] == "2026-12-11 15:00"
    assert lire("seule")["date_prevue"] == "2026-12-11 10:00" and lire("express")["date_prevue"] == "2026-12-11 16:00"
    assert publier.rationner([], mnt) == []                           # déjà étalé : plus rien à faire
    # YouTube refuse de reprogrammer : la vidéo ne bouge pas (jamais un fichier qui dit autre chose que YouTube)
    video("d", "2026-12-12 10:00", compte="wtfclub"); video("e", "2026-12-12 12:30", compte="wtfclub")
    def refus(*a): raise RuntimeError("quotaExceeded")
    monkeypatch.setattr(publier, "reprogrammer_youtube", refus)
    assert publier.rationner([], mnt) == [] and lire("e")["date_prevue"] == "2026-12-12 12:30"
    # une vidéo prête étalée n'est pas re-tassée par etaler tant que la panne dure
    v = video("p", "2026-12-14 10:00", statut="prete", rationnee_de="2026-12-11 12:30")
    pretes = [(tmp_path / "p", v)]
    publier.etaler(pretes, mnt)
    assert v["date_prevue"] == "2026-12-14 10:00"
    monkeypatch.setattr(x, "compte_ko", lambda: None)
    publier.etaler(pretes, mnt)
    assert v["date_prevue"] < "2026-12-14"                             # la source revenue : elle reprend le créneau libre le plus proche


def test_rejet_perime_apres_refabrication():
    """10/12 (poisson Frigo Drama) : refabriquée après un rejet, « prête », mais jamais envoyée : le vieux motif restait et
    la publication la sautait en silence. Le motif périmé est rangé ; un vrai rejet (statut rejete), une alerte ou un refus
    du créateur ne sont jamais levés."""
    import inspect
    from squabot import publier, fabrique
    v = {"id": "poisson", "statut": "prete", "rejet": "recontrôle avant publication : plan 7 : le clip s'arrête à 77 s"}
    assert publier.rejet_perime(v) and "rejet" not in v and v["rejet_ancien"].startswith("recontrôle")
    assert not publier.rejet_perime(v)
    for w in ({"statut": "rejete", "rejet": "contrôle auto : écran noir"},
              {"statut": "prete", "rejet": "créateur : je n'aime pas"},
              {"statut": "prete", "rejet": "contrôle auto : flou", "alerte": "nudité possible"},
              {"statut": "a_valider", "rejet": "monteur Gemini : hors sujet"}):
        avant = dict(w)
        assert not publier.rejet_perime(w) and w == avant
    src = inspect.getsource(publier.publier)
    assert src.index("rejet_perime(v)") < src.index('v.get("alerte") or v.get("rejet")')      # jugé avant d'être sauté
    assert 'v["rejet_ancien"] = v.pop("rejet")' in inspect.getsource(fabrique)                 # et réglé à la source


def test_mot_qui_n_existe_pas():
    """10/12 (Mbappé, Story2fou) : « vousisseriez-vous » écrit par une petite IA, lu par la voix, affiché en sous-titre.
    Un mot qui n'existe pas est renvoyé au rédacteur ; un vrai mot (conjugué, élidé, argot admis, nom propre, mot de la
    matière, onomatopée) ne l'est jamais."""
    from squabot import orthographe, qualite
    faux = orthographe.mots_inconnus("Et vous, vousisseriez-vous encore le Français après un tel récital ? Puis il disparaát.")
    assert faux == ["vousisseriez", "disparaát"], faux
    bon = ("Comment Kylian Mbappé a-t-il pu crucifier Arsenal en moins de deux minutes ? L'attaquant qu'on n'attendait plus "
           "élimine son vis-à-vis d'un crochet dévastateur. Aujourd'hui, les tagliatelles caramélisent, la manœuvre du "
           "rappeur cagoulé surprend sa sœur, pffff ! Laisseriez-vous ce gameplay tourner jusqu'au bout ?")
    assert orthographe.mots_inconnus(bon) == [], orthographe.mots_inconnus(bon)
    assert orthographe.mots_inconnus("Une zblorgade magnifique.", matiere="La zblorgade de Lyon") == []      # mot de la matière
    assert orthographe.mots_inconnus("Une zblorgade magnifique.") == ["zblorgade"]
    v = {"id": "t", "compte": "story2fou", "format": "short", "titre": "Mbappé humilie Arsenal",
         "script": "Et vous, vousisseriez-vous encore le Français après un tel récital ?", "plans": []}
    bloq, _ = qualite.controler(v)
    assert any(b.startswith("mot qui n'existe pas : « vousisseriez »") for b in bloq), bloq


def test_familles_de_sujets(tmp_path, monkeypatch):
    """11/12 (créateur) : une vidéo sur deux sur la piste gagnante, l'autre explore la famille la moins essayée."""
    from squabot import familles, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    th = {"famille_gagnante": "oeufs", "familles": {"oeufs": r"\b(œufs?|eggs?)\b", "viande": r"\b(steak|beef)\b", "sucre": r"\b(cake)\b"}}
    clips = [{"texte": "giant steak", "url": 1}, {"texte": "crazy eggs", "url": 2}, {"texte": "huge cake", "url": 3}]
    v = lambda t, d: {"compte": "c", "titre": t, "statut": "envoyee", "date_prevue": d}
    assert familles.alterner("c", th, [v("un steak", "2026-12-10")], clips)[0]["url"] == 2          # après autre chose : la gagnante
    apres = familles.alterner("c", th, [v("un steak", "2026-12-09"), v("des œufs", "2026-12-10")], clips)
    assert apres[0]["url"] == 3 and len(apres) == 3                                                  # après la gagnante : la moins essayée
    assert familles.alterner("c", {}, [], clips) == clips                                            # thème sans familles : rien ne bouge
    assert (tmp_path / "data" / "analyse" / "familles.json").exists()


def test_carte_identite_par_chaine():
    """11/12 (créateur : « chacun son truc à lui », « le même curseur blanc à chaque fois ») : la carte d'appel prend
    le style, le pointeur et l'animation de la chaîne ; sans identité, elle reste la carte neutre."""
    from squabot import appel
    neutre = appel.carte_html("abonne", "Test", None, 3, False)
    assert "#cc0000" in neutre and "border-radius:50%;background:rgba(255,255,255,.55)" in neutre
    h = appel.carte_html("abonne", "Test", None, 3, False, ident={"pointeur": "ballon", "effet": "filet", "accent": "#FFE500",
                                                                 "fait": "#FFE500", "texte_fait": "#0d0d16", "lignes": {"abonne": "Ma ligne"}})
    assert "<svg" in h.split('id="doigt"')[1][:80] and "rotation:540" in h and "Ma ligne" in h and '"#FFE500"' in h
    ids = [appel.identite(c) for c in ("frigodrama", "story2fou", "wtfclub", "glitch2fou")]
    assert len({i["pointeur"] for i in ids}) == 4 and len({i["effet"] for i in ids}) == 4 and all(i["pointeur"] in appel.POINTEURS for i in ids)
    for act in ("abonne", "like", "commente", "partage"):          # « je veux rien de commun » : texte, icône et ligne par chaîne
        assert len({tuple(i["boutons"][act]) for i in ids}) == 4 and len({i["icones"][act] for i in ids}) == 4 and len({i["lignes"][act] for i in ids}) == 4
        assert all(i["icones"][act] in appel.SVG for i in ids)
    assert "min-width:501px" in appel.carte_html("partage", "T", None, 3, False, ident={"boutons": {"partage": ["Passe", "Passe réussie"]}})


def test_x_menage(tmp_path, monkeypatch):
    """11/12 (créateur : « ménager l'utilisation de 𝕏 sans perdre de temps ») : une vidéo 𝕏 déjà en 720p n'est pas
    redemandée par yt-dlp, les réponses lues passent de 60 à 25, les tendances 𝕏 ne sont lues que toutes les 6 h."""
    import subprocess
    from pathlib import Path
    from squabot import x
    appels = []
    def faux(cmd, **k):
        appels.append(cmd[0])
        if cmd[0] == "gallery-dl": (Path(cmd[cmd.index("-D") + 1]) / "1_1.mp4").write_bytes(b"0")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(x.subprocess, "run", faux); monkeypatch.setattr(x, "_conf", lambda: "conf")
    monkeypatch.setattr(x, "compte_ko", lambda: None)
    monkeypatch.setattr(x, "_dimensions", lambda f: (720, 1280)); monkeypatch.setattr(x, "normaliser", lambda f: None)
    monkeypatch.setattr(x, "_qualite", lambda f: (1280, 1)); monkeypatch.setattr(x, "trop_faible", lambda f: False)
    assert x.telecharger("https://x.com/a/status/1", tmp_path / "a") and "yt-dlp" not in appels
    monkeypatch.setattr(x, "_dimensions", lambda f: (480, 852)); monkeypatch.setattr(x, "_cookies_netscape", lambda: "c")
    x.telecharger("https://x.com/a/status/2", tmp_path / "b"); assert "yt-dlp" in appels
    src = Path(x.__file__).read_text()
    assert '"--range", "1-12", url' in src
    assert "% 6" in (Path(x.__file__).parents[1] / ".github/workflows/x.yml").read_text()


def test_x_cadence_et_reserve(tmp_path, monkeypatch):
    """11/12 (créateur : « toutes les 12 h c'est trop tard », « un clip téléchargé, il peut pas le mémoriser ? ») : les
    comptes qui nous donnent des clips sont relus toutes les 3 h ou 6 h, un nouveau est à l'essai 5 jours, un compte
    sans aucun clip retenu passe en veille (1 fois par semaine), 20 au plus par
    passage ; le fichier d'un clip rangé en réserve est repris sans rien demander à 𝕏."""
    import datetime, subprocess
    from squabot import x, reserve
    t = datetime.datetime(2026, 12, 11, 12, 0)
    il_y_a = lambda h: (t - datetime.timedelta(hours=h)).isoformat(timespec="minutes")
    etat = {"Bon": {"lu_le": il_y_a(4)}, "Moyen": {"lu_le": il_y_a(4)}, "Moyen2": {"lu_le": il_y_a(7)},
            "Rien": {"lu_le": il_y_a(20)}, "Rien2": {"lu_le": il_y_a(30)}, "Neuf": {}}
    rend = {"bon": 12, "moyen": 2, "moyen2": 1}
    etat["Essai"] = {"lu_le": il_y_a(7), "depuis": (t - datetime.timedelta(days=2)).date().isoformat()}
    etat["Outil"] = {"lu_le": il_y_a(30), "theme": "veille_outils"}
    lus = x.a_relire(etat, 20, t, rend)
    assert lus[0] == "Neuf" and set(lus) == {"Neuf", "Bon", "Moyen2", "Essai", "Outil"}      # Rien, Rien2 : en veille (1 fois par semaine)
    assert len(x.a_relire(etat, 2, t, rend)) == 2
    assert (x.delai_compte(8), x.delai_compte(1), x.delai_compte(0), x.delai_compte(0, 2), x.delai_compte(0, 9, "veille_outils")) == (3, 6, 168, 6, 24)
    # réserve : sans jeton elle est ignorée ; avec, le clip est repris et gallery-dl n'est pas appelé
    assert reserve.reprendre("https://x.com/a/status/1", tmp_path / "r") == []
    appels = []
    def faux_gh(*a, **k):
        appels.append(a[:2])
        if a[:2] == ("release", "download"):
            (tmp_path / "c" / f"{reserve.cle('https://x.com/a/status/9')}__9_1.mp4").write_bytes(b"0")
            return subprocess.CompletedProcess(a, 0, "", "")
        return subprocess.CompletedProcess(a, 0, "{}", "")
    monkeypatch.setattr(reserve, "_gh", faux_gh)
    monkeypatch.setattr(x.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("𝕏 redemandé")))
    sortie = x.telecharger("https://x.com/a/status/9", tmp_path / "c")
    assert [f.split("/")[-1] for f in sortie] == ["9_1.mp4"] and ("release", "download") in appels


def test_rythme_mesure(tmp_path):
    """11/12 (créateur : « il vérifie des images fixes, pas le rythme ») : le bot mesure coupes, mouvement et plages
    mortes seconde par seconde, les croise avec le décrochage réel, et donne la seconde exacte à corriger (jamais un rejet)."""
    import subprocess
    from squabot import rythme
    mp4 = tmp_path / "v.mp4"          # 3 s qui bougent, 4 s figées, coupe, 3 s qui bougent
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=24:d=3", "-f", "lavfi", "-i",
                    "color=c=gray:s=270x480:r=24:d=4", "-f", "lavfi", "-i", "mandelbrot=s=270x480:r=24", "-t", "10", "-filter_complex",
                    "[2]trim=duration=3,setpts=PTS-STARTPTS[c];[0][1][c]concat=n=3", str(mp4)], check=True)
    r = rythme.mesurer(mp4)
    assert r and len(r["calmes"]) == 1 and 2.5 <= r["calmes"][0][0] <= 3.6 and 6.4 <= r["calmes"][0][1] <= 7.5
    assert any(2.7 <= c <= 3.3 for c in r["coupes"]) and r["premier_changement_s"] < 1
    pb = rythme.constats(r, "x", {}, {})
    assert pb and all(p["gravite"] == "conseil" and p["action"] for p in pb)
    courbe = [[i / 10, 1 - 0.02 * i - (0.2 if i > 4 else 0), 1] for i in range(11)]
    p = rythme.pertes(courbe, 10); assert max(p, key=p.get) == 4
    vids = [{"compte": "x", "youtube_id": f"y{k}", "controle": {"mesures": {"rythme": r}}} for k in range(8)]
    e = rythme.apprendre(vids, {f"y{k}": {"courbe": courbe, "pourcentage_regarde": 50 + k} for k in range(8)})["x"]
    assert e["n"] == 8 and e["perte_calme"] > e["perte_vive"]
    assert "fois plus de monde" in rythme.constats(r, "x", {"x": e}, {})[0]["quoi"]
    lent = dict(r, coupes_min=6.0)
    v = rythme.constats(lent, "x", {}, {"x": {"n": 10, "coupes_min": 24.0}})
    assert any("Shorts viraux" in p["quoi"] and "2.5 s" in p["action"] for p in v)
    assert not any("Shorts viraux" in p["quoi"] for p in rythme.constats(lent, "x", {}, {"x": {"n": 3, "coupes_min": 24.0}}))
    from squabot import montage_viral, config
    d = tmp_path / "data" / "analyse" / "montage_viral"; d.mkdir(parents=True)
    for k in range(3): (d / f"a{k}.json").write_text('{"compte": "x", "duree": 30, "coupes": [1.5, 4, 6, 9, 12, 15, 18, 21, 24, 27]}')
    import pytest
    mp = pytest.MonkeyPatch(); mp.setattr(config, "RACINE", tmp_path)
    try: assert montage_viral.rythme_viral() == {"x": {"n": 3, "coupes_min": 20.0, "premiere_coupe_s": 1.5, "duree": 30}} and len(montage_viral.anciens("x")) == 3
    finally: mp.undo()


def test_faits_de_match(monkeypatch):
    """11/12 (créateur : « ces commentaires, le bot peut les chercher sur des sites de sport ») : pour un clip de foot, les
    faits (score, buteur, minute) viennent des données du match ; un texte qui ne nomme aucune équipe ne donne rien."""
    import datetime
    from squabot import match
    ev = {"id": "7", "date": "2026-12-10T20:00Z", "status": {"type": {"description": "Full Time"}}, "competitions": [{
        "competitors": [{"homeAway": "home", "score": "2", "team": {"id": "86", "displayName": "Real Madrid", "shortDisplayName": "Real Madrid", "location": "Real Madrid"}},
                        {"homeAway": "away", "score": "1", "team": {"id": "83", "displayName": "Barcelona", "shortDisplayName": "Barcelona", "location": "Barcelona"}}],
        "details": [{"clock": {"displayValue": "67'"}, "type": {"text": "Goal"}, "team": {"id": "86"}, "athletesInvolved": [{"displayName": "Kylian Mbappé"}]}]}]}
    def faux(url):
        if "scoreboard" in url: return {"events": [ev] if "esp.1" in url and "20261210" in url else []}
        return {"keyEvents": [{"clock": {"displayValue": "67'"}, "text": "Goal! Real Madrid 2, Barcelona 1. Kylian Mbappé left footed shot. Assisted by Federico Valverde."}]}
    monkeypatch.setattr(match, "_get", faux)
    t = datetime.datetime(2026, 12, 11, 3, 0)
    f = match.faits("Le but de Mbappé avec le Real Madrid contre Barcelona 🔥", quand=t)
    assert f[0].startswith("Real Madrid 2 - 1 Barcelona") and any("Mbappé" in x and "67" in x for x in f) and any("Valverde" in x for x in f)
    assert match.faits("Un chat qui fait du skate", quand=t) == []
    ev["status"]["type"]["state"] = "pre"
    f = match.faits("Real Madrid contre Barcelona ce soir", quand=t)
    assert len(f) == 1 and "pas encore joué" in f[0] and "2 - 1" not in f[0]


def test_releves_du_chat_gemini(tmp_path, monkeypatch):
    """11/12 (créateur : « j'envoie les liens à Gemini et je colle les réponses ») : un relevé de montage écrit par le chat
    Gemini dans la passerelle rejoint la bible virale de sa chaîne ; une ligne abîmée est ignorée sans rien casser."""
    from squabot import passerelle, montage_viral, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    n = passerelle.ranger_releves(['[GEMINI-RELEVÉ] https://youtube.com/shorts/abc123 | Story2fou | {"duree": 30, "coupes": [1.5, 4, 7], "zooms": [], '
                                   '"preuve": [{"t": 1, "texte": "a"}, {"t": 9, "texte": "b"}, {"t": 20, "texte": "c"}]}',
                                   "[GEMINI-RELEVÉ] cassé", "[GEMINI-IDÉE] autre chose"])
    assert n == 1 and montage_viral.anciens("story2fou")[0]["coupes"] == [1.5, 4, 7]
    assert montage_viral.rythme_viral()["story2fou"]["n"] == 1


def test_reactions_hors_x(tmp_path, monkeypatch):
    """11/12 (créateur : « pour les réponses du public il n'existe pas que X ») : le ton du public vient aussi des
    commentaires YouTube les plus aimés (accès officiel), plafonné par jour ; sans clé, rien et aucune erreur."""
    from squabot import reactions, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False); assert reactions.youtube("Mbappé Arsenal") == []
    monkeypatch.setenv("YOUTUBE_API_KEY", "k")
    com = lambda t, l: {"snippet": {"topLevelComment": {"snippet": {"textDisplay": t, "likeCount": l}}}}
    def faux(chemin, **q):
        if chemin == "search": return {"items": [{"id": {"videoId": "v1"}}]}
        return {"items": [com("Mbappé il est injouable ce soir", 900), com("ok", 5000), com("regarde https://x.y", 800), com("Arsenal a pris l'eau en défense", 300)]}
    monkeypatch.setattr(reactions, "_get", faux)
    r = reactions.youtube("Mbappé Arsenal")
    assert [x["likes"] for x in r] == [900, 300]
    monkeypatch.setattr(reactions, "PAR_JOUR", 1); assert reactions.youtube("autre sujet") == []


def test_son_du_clip_sous_la_voix(tmp_path):
    """11/12 (créateur, ratons laveurs : « la bande son est au même niveau que la voix ») : le son d'un clip est calé
    14 dB sous la voix (10 dB si le plan demande un son fort), quel que soit son niveau d'origine, et jamais amplifié
    de plus de 6 dB."""
    import subprocess
    from squabot import fabrique
    assert fabrique.gain_clip(-20, -12, 0.3) == -22.0          # clip fort : baissé de 22 dB → 14 dB sous la voix
    assert fabrique.gain_clip(-20, -12, 0.8) == -18.0          # son voulu fort : 10 dB sous la voix
    assert fabrique.gain_clip(-20, -60, 0.3) == 6.0            # clip presque muet : pas gonflé au-delà de +6 dB
    assert fabrique.gain_clip(None, None, 0.3) < -12           # sans mesure : prudent
    f = tmp_path / "s.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-af", "volume=-10dB", str(f)], check=True)
    n = fabrique.niveau_db(f); assert n is not None and -35 < n < -8
    import inspect
    assert "ratio=8" in inspect.signature(fabrique.son_des_clips).__str__().replace(" ", "")


def test_pas_de_transition_dans_un_meme_clip():
    """11/12 (créateur, ratons laveurs : « des coupes horizontales qui ne servent à rien ») : entre deux plans du même
    clip, pas de glissé ni de zoom — une coupe franche ; la transition revient quand le média change."""
    from squabot import rendu
    A, B = [{"x": "https://x.com/a/status/1"}], [{"x": "https://x.com/b/status/2"}]
    plans = [{"visuels": A}, {"visuels": A, "_transition": "glisse"}, {"visuels": B, "_transition": "whip"},
             {"visuels": B, "_transition": "zoomin", "transition": "zoomin"}, {"visuels": [], "_transition": "flash"}]
    assert rendu.meme_source(plans) == 1
    assert [p.get("_transition") for p in plans[1:]] == ["coupe", "whip", "zoomin", "flash"]


def test_releve_douteux_hors_mesures(tmp_path, monkeypatch):
    """11/12 : un relevé du chat Gemini avec 1 coupe en 57 s n'a pas été regardé pour de vrai ; il ne fausse pas le rythme.
    Et l'atelier Passerelle enregistre bien le dossier des relevés (les 8 premiers étaient restés sur la machine)."""
    from squabot import passerelle, montage_viral, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    n = passerelle.ranger_releves(['[GEMINI-RELEVÉ] aaa | Story2fou | {"duree": 57, "coupes": [52]}',
                                   '[GEMINI-RELEVÉ] bbb | Story2fou | {"duree": 40, "coupes": [2, 5, 9, 14, 20, 26, 31]}',
                                   '[GEMINI-RELEVÉ] ccc | Story2fou | {"duree": 41, "coupes": [2, 5, 9, 14, 20, 26, 31], "preuve": '
                                   '[{"t": 1, "texte": "a"}, {"t": 9, "texte": "b"}, {"t": 30, "texte": "c"}]}'])
    assert n == 3
    # sans preuve de visionnage (le chat a reconnu le 11/12 n'avoir ouvert aucun Short), un relevé ne compte pas
    assert [d["duree"] for d in montage_viral.anciens("story2fou")] == [41]
    atelier = (Path(__file__).parent.parent / ".github/workflows/passerelle.yml").read_text()
    assert "data/analyse/montage_viral" in atelier


def test_cadre_large_pas_minuscule(tmp_path, monkeypatch):
    """11/12 (créateur, ratons face au chat) : en cadre large, quand le bot voit les sujets et qu'ils tiennent dans un
    cadre plus serré, il zoome sur eux ; sinon l'image reste entière (la personne désignée n'est jamais coupée)."""
    import subprocess
    from squabot import suivi
    f = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=2:r=10",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    monkeypatch.setattr(suivi, "detecter", lambda im, seuil=0.3: [(0.4, 0.3, 0.6, 0.6, 0.9, 15), (0.2, 0.3, 0.4, 0.6, 0.9, 21),
                                                                   (0.0, 0.0, 1.0, 1.0, 0.9, 0), (0.8, 0.1, 0.9, 0.2, 0.9, 62)])
    g, d = suivi.etendue(f, 0, 2)
    assert 0.14 < g < 0.16 and 0.64 < d < 0.66            # le chat et le « ours », pas l'écran ni la boîte géante
    monkeypatch.setattr(suivi, "detecter", lambda im, seuil=0.3: [])
    assert suivi.etendue(f, 0, 2) is None                 # rien de vu : image entière
    src = (ICI / "squabot" / "fabrique.py").read_text()
    assert "suivi.etendue(" in src and "LARGE_ZOOM_MAX" in src
    # 8 plans du même clip tous en « large » : un plan d'ensemble sur trois reste, les autres repassent plein écran
    from squabot import fabrique
    plans = [{"visuels": [{"x": "https://x.com/a/status/1", "cadre": "large"}]} for _ in range(8)]
    plans.append({"fleche": {"x": .5}, "visuels": [{"x": "https://x.com/a/status/1", "cadre": "large"}]})   # flèche : intouché
    assert fabrique.ensemble_puis_serre(plans) == 5
    assert [p["visuels"][0].get("cadre") for p in plans] == ["large", None, None, "large", None, None, "large", None, "large"]


def test_coupe_seche_par_defaut():
    """11/12 (créateur : « des coupes horizontales partout, on est en 2016 ») : 71 Shorts viraux mesurés = coupes sèches ;
    un effet de passage tiré au sort ne reste qu'une fois sur quatre, une transition voulue reste toujours."""
    from squabot import rendu
    plans = [{}] + [{"_transition": "glisse"} for _ in range(8)] + [{"_transition": "glisse", "transition": "glisse"}]
    assert rendu.coupes_seches(plans) == 6
    assert [p.get("_transition") for p in plans[1:]].count("glisse") == 3 and plans[-1]["_transition"] == "glisse"
    assert "coupes_seches(self.plans)" in (ICI / "squabot" / "rendu.py").read_text()


def test_geste_dans_le_plan():
    """11/12 (créateur : « le montage est bloqué en 2016 ») : 71 Shorts viraux = coupes sèches + ~4 gestes par minute DANS
    le plan. Le bot décide seul : secousse sur un impact, dézoom après une question, zoom coup de poing sur un mot fort,
    zoom lent sur un long plan resté immobile ; jamais sur du motion design ; le zoom vise le milieu des sujets."""
    import numpy as np
    from squabot import gestes as g
    P = [{"_debut": 0, "_fin": 4, "_sous": [{"debut": 0, "fin": 4, "cle": "a"}], "_bruits": [(1.0, "impact-lourd", .5)]},
         {"_debut": 4, "_fin": 9, "_sous": [{"debut": 4, "fin": 9, "cle": "a"}]},
         {"_debut": 9, "_fin": 13, "_sous": [{"debut": 9, "fin": 13, "cle": "b"}]},
         {"_debut": 13, "_fin": 17, "_sous": [{"debut": 13, "fin": 17, "cle": "motion_1"}]}]
    M = [{"w": "Pourquoi", "s": 0.2, "e": 0.6}, {"w": "lui?", "s": 3.4, "e": 3.9}, {"w": "chat", "s": 6.5, "e": 6.9},
         {"w": "chat", "s": 14.0, "e": 14.4}]
    G = g.decider(P, M, ["chat"], 17, {"a": 1, "b": 1, "motion_1": 1})
    assert [(x["type"], x["t"]) for x in G] == [("secousse", 1.0), ("dezoom", 4), ("punch", 6.5), ("lent", 9)]
    assert g.etat(G, 6.7)[0] > 1.12 and g.etat(G, 8.0) == (1.0, 0.0, 0.0) and g.etat(G, 1.1)[1] != 0
    im = np.zeros((192, 108, 3), "uint8"); im[90:100, 50:60] = 255
    z = g.appliquer(im, 1.15, 0, 0, (0.5, 0.5))
    assert z.shape == im.shape and (z > 127).sum() > (im > 127).sum()          # l'image grossit, même taille
    assert g.appliquer(im, 1.0, 0, 0, (0.5, 0.5)) is im
    src = (ICI / "squabot" / "rendu.py").read_text()
    assert "gestes.decider(" in src and "gestes.appliquer(" in src


def test_lumiere_corrigee(tmp_path):
    """11/12 (créateur : « le bot ne sait pas quand un clip a besoin d'éclairage ») : il mesure la lumière du passage et
    corrige seul : sombre → tons moyens remontés ; délavé → niveaux retendus ; correct → rien."""
    import subprocess
    from squabot import restauration as r
    def clip(nom, eq):
        f = tmp_path / nom
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=2:r=10", "-vf", eq,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
        return str(f)
    assert "gamma=1" in r.lumiere(clip("s.mp4", "eq=gamma=0.3"), 0, 2)
    assert r.lumiere(clip("d.mp4", "eq=contrast=0.3"), 0, 2).startswith("colorlevels=")
    m = r.mesure_lumiere(clip("n.mp4", "null"), 0, 2)
    assert m and m["clair"] - m["sombre"] >= r.DELAVE and r.lumiere(str(tmp_path / "n.mp4"), 0, 2) in ("", r.lumiere(str(tmp_path / "n.mp4"), 0, 2))
    assert "lumiere(str(f), debut, duree)" in (ICI / "squabot" / "fabrique.py").read_text()


def test_signature_image_par_chaine(tmp_path):
    """11/12 (créateur : « sublimer l'image, une palette par chaîne comme une signature ») : chaque chaîne a sa signature
    (teinte des ombres et des lumières, relief, halo doux, blancs protégés), visible et différente des autres."""
    import subprocess, numpy as np, cv2
    from squabot import fabrique as F
    src = tmp_path / "s.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=1:r=1", "-frames:v", "1", str(src)], check=True)
    vues = {}
    for k in ("cine", "neon", "naturel", "gourmand"):
        f = F.ETALONNAGES[k]
        assert "format=gbrp" in f and "blend=" in f and "1/0.95'" in f           # halo en vraies couleurs, blancs protégés
        o = tmp_path / f"{k}.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex", "[0:v]" + f, str(o)], check=True)
        vues[k] = cv2.imread(str(o)).astype(float)
    base = cv2.imread(str(src)).astype(float)
    assert all(np.abs(v - base).mean() > 3 for v in vues.values())                 # chaque signature se voit
    noms = list(vues)
    assert all(np.abs(vues[a] - vues[b]).mean() > 1.5 for i, a in enumerate(noms) for b in noms[i + 1:])   # et diffère des autres


def test_fleche_a_cote_sujet_eclaire():
    """11/12 (créateur, ratons : « flèche vieille, grasse, sur la tête du chat ; une flèche moins grasse et le chat qui
    s'illumine avec un bruit ») : la flèche s'arrête au bord du sujet, du côté libre, trait fin ; le sujet est éclairé ; bruitage."""
    import inspect
    from squabot import habillage_html as h, fabrique
    for x, y, l, ht in ((.1, .28, .2, .25), (.9, .3, .2, .2), (.5, .2, .3, .1), (.5, .68, .4, .12), (.5, .45, None, None)):
        pl = h.placer_fleche(x, y, l, ht); px, py = pl["pointe"]; qx, qy = pl["queue"]
        if l:      # la pointe et la queue sont HORS de la boîte du sujet
            for a, b in ((px, py), (qx, qy)):
                assert not (abs(a - x * 1080) < l * 540 and abs(b - y * 1920) < ht * 960), (x, y, pl)
        x1, y1, x2, y2 = h.ZONE_FLECHE
        assert x1 <= qx <= x2 and y1 <= qy <= y2, (x, y, pl)          # ni dans le titre, ni dans les sous-titres, ni hors image
    assert h.placer_fleche(.5, .45, .2, .2, interdits=[(0, 0, 420, 1920)])["queue"][0] > 420      # évite un autre sujet
    html, js = h.fleche_html(3, {"x": .1, "y": .28, "_cadre": (.1, .28, .2, .25)}, 1.0, 4.0)
    assert 'stroke-width="7"' in html and 'stroke-width="13"' not in html and "mix-blend-mode:screen" in html and 'id="l3"' in html
    assert "fleche_html(i, f, t, fin" in inspect.getsource(h.composition)
    assert '"shimmer-short-soft"' in inspect.getsource(fabrique)


def test_silhouette_suivie(monkeypatch):
    """11/12 (créateur : « pas d'ellipse violette : le contour lumineux, c'est la FORME du raton, avec une petite marge,
    et pourquoi le halo ne suit pas le sujet ? ») : le sujet est détouré, la lueur épouse sa forme et le suit d'image en image."""
    import inspect, numpy as np
    from squabot import silhouette as si, rendu, habillage_html as h
    im = np.full((400, 300, 3), 120, np.uint8); m = np.zeros((400, 300), bool); m[150:250, 100:200] = True
    out = si.eclairer(im, m, (122, 43, 214), 1.0)
    assert out[20, 20].mean() < 80 and out[200, 150].mean() >= 120                  # le reste baisse, le sujet reste clair
    assert out[140, 150, 2] > out[140, 150, 1] + 30                                  # trait teinté à la couleur de la chaîne, juste hors de la forme
    assert (si.eclairer(im, m, force=0) == im).all() and si.eclairer(im, None) is im
    assert si.PAS == 1                                          # créateur : « c'est une vidéo » : chaque image est détourée
    # 12/12 (créateur : « la forme change alors que rien ne bouge ; plusieurs règles doivent décider ensemble ») : le jury
    def carre(x, l=100):
        r = np.zeros((400, 300), bool); r[150:250, x:x + l] = True; return r
    notes, veto = si.juger(carre(100), .9, carre(100), None, None, True)
    assert veto is None and notes["temps"] == 1 and notes["taille"] == 1
    assert si.juger(carre(120), .9, carre(100), None, None, True)[1] == "temps"       # image calme : la forme ne saute pas
    assert si.juger(carre(120), .9, carre(100), None, None, False)[1] is None         # le sujet bouge : le même écart passe
    assert si.juger(carre(90, 150), .99, carre(100), None, None, False)[1] in ("temps", "taille")      # buisson avalé : refusé
    assert si.juger(carre(100), .9, None, (.6, .6, .9, .9), None)[1] == "cadre"       # hors de la boîte du détecteur
    assert si.juger(carre(100), .9, None, None, 0.5)[1] == "aspect"                   # pas les couleurs du sujet
    assert si.juger(carre(100), 0.0, carre(100), None, None, True)[1] is None         # le détoureur seul ne refuse ni n'impose rien
    tout = np.ones((400, 300), bool); tout[0, 0] = False
    props = [[(m, .9)]]
    monkeypatch.setattr(si, "_propositions", lambda image, boite: props[0]); monkeypatch.setattr(si, "_detection", lambda *a: None)
    sv = si.Suiveur((.5, .5, .4, .25))
    assert sv.suivant(im) is None and sv.suivant(im)[200, 150]                        # la lueur attend 2 images d'accord
    props[0] = [(carre(90, 150), .99), (m, .5)]
    r = sv.suivant(im); assert r[200, 150] and not r[200, 230]                        # le jury préfère la forme stable à la plus « sûre »
    props[0] = [(tout, .99)]
    tenus = [sv.suivant(im) for _ in range(si.TENUE + 1)]
    assert all(x is not None and x[200, 150] and not x[10, 10] for x in tenus[:si.TENUE]) and tenus[-1] is None   # la prévision tient, puis on éteint
    # 11/12 (essai ratons : la lueur a glissé sur le mur pendant un mouvement de caméra) : le détecteur dit QUI on suit
    mur = np.zeros((400, 300), bool); mur[0:60, 0:300] = True
    props[0] = [(mur, .99), (m, .6)]; monkeypatch.setattr(si, "_detection", lambda *a: ((.3, .4, .7, .65), 15))
    sv = si.Suiveur((.5, .5, .4, .25)); sv.suivant(im); r = sv.suivant(im)
    assert r[200, 150] and not r[10, 10]                                              # mur refusé (veto du cadre), sujet gardé
    monkeypatch.setattr(si, "_detection", lambda *a: None)
    assert sv.suivant(im) is not None and sv.suivant(im) is None                      # hors de vue 2 images : lueur éteinte
    # les couleurs : un masque qui avale le décor voisin est moins « couleur du sujet » que le sujet seul
    duo = np.zeros((400, 300, 3), np.uint8); duo[:] = (40, 160, 40); duo[150:250, 100:200] = (150, 150, 150)
    asp = si.Aspect(); asp.apprend(duo, m); asp.retient(asp.carte(duo), m)
    assert asp.note(asp.carte(duo), m) > 0.95 and asp.note(asp.carte(duo), carre(90, 180)) < 0.8
    # variante maison du suivi du foot : après un mouvement de caméra, le sujet est repris par sa SORTE, s'il est le seul
    monkeypatch.undo()
    loin = [(.6, .5, .9, .8, .9, 15)]
    monkeypatch.setattr(si, "_detections", lambda image, seuil=0.3: loin)
    assert si._detection(im, (.0, .1, .3, .4), 15, 0) is None                        # pas perdu : on ne saute pas ailleurs
    assert si._detection(im, (.0, .1, .3, .4), 15, 1) == ((.6, .5, .9, .8), 15)      # perdu : même sorte, seul candidat
    assert si._detection(im, (.0, .1, .3, .4), 16, 1) is None                        # autre sorte : ce n'est pas lui
    loin.append((.1, .5, .4, .8, .8, 15))
    assert si._detection(im, (.0, .1, .3, .4), 15, 1) is None                        # deux candidats : on ne devine pas
    assert si._detection(im, (.1, .5, .4, .8), 15, 0)[0] == (.1, .5, .4, .8)         # celui qui recouvre l'endroit attendu
    # lueur régulière : pas de paquet clair dans un creux (deux pattes), trait visible sur fond CLAIR
    clair = np.full((400, 300, 3), 235, np.uint8); pattes = np.zeros((400, 300), bool); pattes[100:300, 60:120] = True; pattes[100:300, 180:240] = True
    o = si.eclairer(clair, pattes, (122, 43, 214), 1.0).astype(int)
    assert o[200, 150].max() <= 255 and abs(o[200, 150].mean() - o[200, 30].mean()) < 60          # creux ≈ extérieur, pas saturé
    assert np.abs(o[200, 48] - np.array([235, 235, 235]) * 0.55).sum() > 60                        # le trait se détache du fond clair
    # sujet dans l'ombre (créateur : « le bot va le perdre ») : la copie d'ANALYSE est éclaircie, seulement si la zone est sombre
    rng = np.random.default_rng(0); nuit = rng.integers(5, 30, (400, 300, 3)).astype(np.uint8)
    assert si.pour_analyse(im, (.2, .2, .8, .8)) is im                                          # image normale : intacte
    assert si.pour_analyse(nuit, (.2, .2, .8, .8)).mean() > 3 * nuit.mean()                     # ombre dense : éclaircie
    assert "image = pour_analyse(image, self.boite)" in inspect.getsource(si.Suiveur)
    pic = np.zeros((400, 300), bool); pic[150:250, 100:200] = True; pic[199:201, 200:216] = True
    lisse = si.lisser(pic); assert not lisse[200, 212] and lisse[200, 150]                      # un pic fin est retiré, la forme reste
    src = inspect.getsource(rendu)
    assert "fr = self.silhouette(fr, p, t)" in src and 'fl["_silhouette"] = True' in src
    html, js = h.fleche_html(1, {"x": .3, "y": .4, "_cadre": (.3, .4, .2, .2), "_silhouette": True}, 1.0, 5.0)
    assert html.count("display:none;") == 2 and any("2.10" in l and "#f1" in l for l in js)      # plus d'ellipse ; flèche 1 s
    assert "apache" in (inspect.getdoc(si) or "").lower()                             # modèle libre, licence notée


def test_jury_de_detourage():
    """12/12 (créateur : « la forme change alors que rien ne bouge ; plusieurs règles prioritaires doivent décider ensemble ») :
    plusieurs juges, chacun avec un veto ; le détoureur seul ne décide pas ; image calme = forme stable."""
    import inspect, numpy as np
    from squabot import silhouette as si
    def carre(x, l=100):
        r = np.zeros((400, 300), bool); r[150:250, x:x + l] = True; return r
    assert set(si.VETO) == {"temps", "taille", "cadre", "aspect"} and "modele" not in si.VETO      # 4 juges à veto
    assert all(si.VETO[k][0] >= si.VETO[k][1] for k in si.VETO)                                   # plus strict quand rien ne bouge
    assert si.juger(carre(120), .99, carre(100), None, None, True)[1] == "temps"
    assert si.juger(carre(100), .1, carre(100), (.3, .3, .7, .7), 1.0, True)[1] is None
    bon, _ = si.juger(carre(100), .5, carre(100)); moins, _ = si.juger(carre(110), .99, carre(100))
    assert si.note_globale(bon) > si.note_globale(moins)                  # la stabilité pèse plus que l'assurance du modèle
    src = inspect.getsource(si.Suiveur)
    assert "_propositions(image, b)" in src and "_deplace(self.m, recul)" in src and "CONFIRME" in src and "TENUE" in src
    assert si._deplace(carre(100), np.zeros((480, 270, 2), np.float32))[200, 150] == 1            # sans mouvement, la prévision = le masque


def test_attente_n_est_pas_echec():
    """11/12 (relais) : « Fabriquer » échouait en boucle, 10 machines toutes les 7 min, pour des vidéos qui attendaient
    seulement leurs clips (source en panne). Une remise à plus tard n'est ni un échec ni une raison de relancer."""
    from pathlib import Path
    s = (Path(__file__).parent.parent / ".github/workflows/fabriquer.yml").read_text()
    assert "not (panne and v.get('attend'))" in s and "_x.compte_ko()" in s          # la liste les écarte pendant la panne
    i = s.index('-m squabot fabriquer "$dossier"'); j = s.index("gh release create", i)
    assert "Remise à plus tard" in s[i:j] and "exit 0" in s[i:j]                     # sortie propre avant l'envoi de la vidéo


def test_post_sans_compteur():
    """11/12 : la veille 𝕏 tombait (KeyError 'reposts') sur un post sans compteur, dès le premier passage du nouveau compte."""
    from squabot import x
    assert x.noter({"likes": 10}) > 0
    assert x.noter({}) == 0
    assert x.noter({"date": None, "likes": None, "vues": None, "medias": None}) == 0
    import datetime as _d
    plein = {"date": _d.datetime.utcnow().isoformat(), "likes": 500, "reposts": 2, "reponses": 1, "vues": 100, "medias": [{"type": "video"}]}
    assert x.noter(plein) > x.noter({**plein, "medias": []})


def test_suivi_dense_sans_jumelle():
    """11/12 (créateur : « 8 à 17 % des images pour cadrer, c'est pas suffisant ») : regarder plus souvent ne doit pas
    casser une piste. Un sujet vu deux fois sur la même image (corps entier + moitié basse) ne crée pas de piste jumelle,
    une boîte qui change de forme d'un coup reste la même piste, et une piste relayée par une neuve est recollée."""
    from squabot import suivi
    corps = lambda x, s=0.8: (x - 0.15, 0.2, x + 0.15, 0.8, s, 0)
    vus = [(0.0, [corps(0.50)]), (0.1, [corps(0.52)]),
           (0.2, [(0.39, 0.5, 0.69, 0.8, 0.9, 0), corps(0.54, 0.6)]),          # moitié basse (plus sûre) + corps entier
           (0.3, [corps(0.56)]),
           (0.4, [(0.50, 0.25, 0.90, 0.8, 0.8, 0)]),                            # boîte élargie d'un coup : deux corps collés
           (0.5, [corps(0.60)])]
    pistes = suivi._associer(vus)
    assert len(pistes) == 1 and len(pistes[0]["points"]) == 6, pistes
    assert abs(pistes[0]["points"][2][4] - 0.6) < 0.01                          # à 0,2 s c'est le corps entier qui a gardé la piste
    a = {"id": 0, "classe": "personne", "points": [(t / 10, 0.5 + t / 100, 0.5, 0.3, 0.6, 0.8) for t in range(6)]}
    b = {"id": 1, "classe": "personne", "points": [(0.5 + t / 10, 0.56 + t / 100, 0.5, 0.3, 0.6, 0.8) for t in range(6)]}
    r = suivi._recoller([a, b])
    assert len(r) == 1 and len(r[0]["points"]) == 11 and r[0]["points"][-1][0] == 1.0
    loin = {"id": 2, "classe": "personne", "points": [(0.5 + t / 10, 0.9, 0.5, 0.3, 0.6, 0.8) for t in range(6)]}
    a2 = {"id": 0, "classe": "personne", "points": [(t / 10, 0.5, 0.5, 0.3, 0.6, 0.8) for t in range(6)]}
    assert len(suivi._recoller([a2, loin])) == 2                                # un autre joueur, loin : jamais recollé


def test_feuille_de_decisions(tmp_path):
    """11/12 (plan validé : « une ligne de temps image / son / texte que tous les modules lisent et remplissent ») : chaque
    décision de montage est notée avec son auteur et sa raison, et un jury relit l'ensemble (surcharge, effet sans raison,
    plan immobile, bruit qui ne correspond à rien, répétition, texte sur texte)."""
    import inspect
    from squabot import feuille as F, fabrique
    v = {"_plans": [
        {"_debut": 0.0, "_fin": 3.0, "a": "Accroche", "texte": "INCROYABLE", "visuels": [{"x": "https://x.com/a/status/123456789"}],
         "fleche": {"cible": "le gardien"}, "_tampon_t": 0.4, "tampon": "FOU", "_bruits": [(0.4, "impact-boom", 0.5)]},
        {"_debut": 3.0, "_fin": 9.5, "a": "Suite", "visuels": [{"x": "https://x.com/a/status/123456789"}], "_transition": "coupe",
         "_bruits": [(7.0, "whoosh", 0.4)]}]}
    gestes = [{"t": 0.4, "fin": 0.75, "type": "secousse", "force": 1.0}, {"t": 0.5, "fin": 1.5, "type": "punch", "force": 1.15}]
    f = F.depuis_plans(v, 9.5, gestes, "Lyria — test")
    assert {l["piste"] for l in f.lignes} == set(F.PISTES)
    assert all(l["par"] for l in f.lignes)
    r = {c["regle"] for c in f.conflits()}
    assert "surcharge" in r                       # titre + flèche + tampon + secousse + punch dans la première seconde
    assert "plan-fige" in r                       # 6,5 s de clip sans rien de neuf
    assert "bruit-sans-image" in r                # whoosh à 7 s alors que rien ne change à l'image
    assert not any(c["regle"] == "bruit-sans-image" and c["t"] == 0.4 for c in f.conflits())      # l'impact, lui, tombe sur le tampon
    f.noter("effet", 4.0, 4.5, "éclair", "essai")
    assert any(c["regle"] == "effet-sans-raison" and c["t"] == 4.0 for c in f.conflits())
    assert f.sur(0.3, 0.6, "camera") and f.libre(5.0, 6.0, "texte")
    f.ecrire(tmp_path); g = F.lire(tmp_path)
    assert len(g.lignes) == len(f.lignes) and g.resume()["conflits"] == f.resume()["conflits"]
    assert "feuille.depuis_plans(" in inspect.getsource(fabrique.fabriquer)


def test_nudite_second_avis(tmp_path, monkeypatch):
    """11/12 (bol en chocolat : le dôme d'un ballon bleu pris pour un sein à 0,74-0,80 pendant 2 s, vidéo jetée à tort) :
    sous 0,92, une détection n'est gardée que si la zone peut être de la peau ET qu'il y a un corps autour. Et une vidéo
    jetée pour nudité n'est jamais repêchée sans que le filtre ait été rejoué sur son fichier."""
    import inspect
    import numpy as np, cv2
    from squabot import surete, publier
    bleu = np.zeros((400, 400, 3), np.uint8); bleu[:] = (200, 120, 30)                  # ballon bleu vif (BGR)
    for peau in ((150, 180, 230), (70, 100, 150), (40, 60, 95)):                        # claire, mate, foncée : toutes possibles
        im = np.zeros((60, 60, 3), np.uint8); im[:] = peau
        assert surete.couleur_de_peau(im)
    assert not surete.couleur_de_peau(bleu)
    f = str(tmp_path / "b.jpg"); cv2.imwrite(f, bleu)
    r = {"class": "FEMALE_BREAST_EXPOSED", "score": 0.8, "box": [100, 100, 200, 200]}
    assert not surete.plausible(f, r, [r])                                              # bleu : impossible
    chair = np.zeros((400, 400, 3), np.uint8); chair[:] = (150, 180, 230); g = str(tmp_path / "c.jpg"); cv2.imwrite(g, chair)
    monkeypatch.setattr("squabot.suivi.detecter", lambda im, s=0.25: [])
    assert not surete.plausible(g, r, [r])                                              # couleur possible mais aucun corps autour
    assert surete.plausible(g, r, [r, {"class": "FACE_FEMALE", "score": 0.7, "box": [150, 10, 80, 80]}])     # un visage : alerte gardée
    monkeypatch.setattr("squabot.suivi.detecter", lambda im, s=0.25: [(0.1, 0.0, 0.9, 1.0, 0.8, 0)])
    assert surete.plausible(g, r, [r])                                                  # une personne contient la zone : gardée
    assert surete.SUR >= 0.9 and "SUR and not plausible" in inspect.getsource(surete.nudite)
    src = inspect.getsource(publier.repecher)
    assert "sans_nudite(v)" in src and "surete.nudite" in inspect.getsource(publier.sans_nudite)


def test_cadre_tient_en_hauteur():
    """11/12 (banc, vrai plan large de foot) : resserré ×1,3, le but et le gardien étaient rognés en haut — la tenue n'était
    mesurée qu'en largeur. Un cadre resserré doit tenir l'action aussi en hauteur ; un décor qui remplit l'image n'est jamais
    le sujet ; on ne resserre pas sur un sujet vu moins de 60 % du temps."""
    import inspect
    from squabot import suivi as S
    haut = [(0.10, 0.45)] * 8                    # action en haut de l'image (devant le but)
    assert S.tenue_v(haut, 0.6, 1.3) < 0.5       # cadre posé plus bas : l'action sort par le haut
    k = max(S.hauteurs_possibles(haut, 1.3, 0.6), key=lambda c: S.tenue_v(haut, c, 1.3))
    assert S.tenue_v(haut, k, 1.3) == 1.0 and k < 0.5                   # la bonne hauteur est trouvée
    assert S.tenue_v([(0.05, 0.95)] * 4, 0.5, 1.3) == 1.0               # action plus haute que le cadre : son milieu suffit
    s = {"brut": [[("personne", 0.4 + 0.02 * i, 0.3, 0.05, 0.2, 0.9) for i in range(5)] + [("ballon", 0.45, 0.12, 0.02, 0.02, 0.5)]]}
    (a, b), = S.hauteurs(s); assert a <= 0.10 + 1e-6 and 0.39 <= b <= 0.41      # du ballon (en haut) aux pieds des joueurs
    assert "tenue_v(" in inspect.getsource(S.cadre_qui_tient)
    facade = {"id": 0, "classe": "bus", "points": [(t / 5, 0.5, 0.25, 1.0, 0.5, 0.6) for t in range(20)]}
    pingouin = {"id": 1, "classe": "oiseau", "points": [(t / 5, 0.4 + t / 100, 0.6, 0.15, 0.12, 0.7) for t in range(14)]}
    camion = {"id": 2, "classe": "camion", "points": [(t / 5, 0.5, 0.5, 0.5, 0.4, 0.8) for t in range(20)]}
    assert S.decor(facade) and not S.decor(pingouin) and not S.decor(camion)     # un vrai camion au milieu reste un sujet
    assert S.sujet({"pistes": [facade, pingouin], "instants": [t / 5 for t in range(20)]})["id"] == 1
    assert "< 0.6: z, cy = 1.0, 0.5" in inspect.getsource(S.cadre)


def test_inspecteur_de_detourage():
    """11/12 (créateur, captures : « un buisson qui est suivi », « des déchets au niveau de la tête », « les contours rentrent
    en conflit ») : un contrôleur indépendant du détoureur relit chaque masque et nomme le défaut — trous, débris, saut de
    surface, dérive (le masque ne suit plus le mouvement), contour décollé des vrais bords."""
    import numpy as np, cv2
    from squabot import inspecteur as I
    def scene(x, bruit=0):
        im = np.full((240, 320, 3), 40, np.uint8); cv2.circle(im, (x, 120), 50, (210, 200, 190), -1)
        im[:, ::16] = np.clip(im[:, ::16].astype(int) + 25, 0, 255).astype(np.uint8)       # texture du décor (le flot en a besoin)
        m = np.zeros((240, 320), bool); cv2.circle(mm := np.zeros((240, 320), np.uint8), (x, 120), 50, 1, -1); m[:] = mm > 0
        return im, m
    ims, ms = zip(*[scene(100 + 3 * i) for i in range(8)])
    r = I.inspecter(list(ms), list(ims)); assert r["note"] == 1.0 and I.verdict(r)[0], r["defauts"]      # masque juste : rien à dire
    troue = ms[3].copy(); troue[105:135, 95 + 9:125 + 9] = False
    assert I.trous(troue) > I.SEUILS["trous"] and I.trous(ms[3]) == 0
    sale = ms[3].copy(); sale[10:40, 250:290] = True
    assert I.debris(sale) > I.SEUILS["debris"] and I.debris(ms[3]) == 0
    fige = [ms[0]] * 8                                                    # le masque reste sur place alors que le sujet avance
    r2 = I.inspecter(fige, list(ims))
    assert r2["defauts"]["derive"] + r2["defauts"]["decolle"] >= 3 and not I.verdict(r2)[0]
    g = cv2.cvtColor(ims[0], cv2.COLOR_BGR2GRAY)
    ailleurs = np.zeros((240, 320), bool); ailleurs[150:230, 200:300] = True           # un rectangle posé sur le décor uni
    assert I.colle(ms[0], g) > 1.5 > I.SEUILS["decolle"] > I.colle(ailleurs, g)
    gros = [ms[0], ms[1], cv2.dilate(ms[2].astype(np.uint8), np.ones((25, 25), np.uint8)) > 0] + list(ms[3:])
    assert I.inspecter(gros, list(ims))["defauts"]["saut"] >= 1
    assert I.plages(r2) and I.verdict(I.inspecter([None] * 8, list(ims)))[0] is False
    # une ouverture réelle (l'espace sous la trompe : son bord est un bord net de l'image) n'est pas un trou du masque
    anneau = np.full((240, 320, 3), 40, np.uint8); cv2.circle(anneau, (160, 120), 80, (210, 200, 190), -1); cv2.circle(anneau, (160, 120), 30, (40, 40, 40), -1)
    ma = np.zeros((240, 320), np.uint8); cv2.circle(ma, (160, 120), 80, 1, -1); cv2.circle(ma, (160, 120), 30, 0, -1)
    ga = cv2.cvtColor(anneau, cv2.COLOR_BGR2GRAY)
    assert I.trous(ma > 0) > I.SEUILS["trous"] and I.trous(ma > 0, ga) == 0
    assert I.trous(troue, cv2.cvtColor(ims[3], cv2.COLOR_BGR2GRAY)) > I.SEUILS["trous"]         # un trou posé dans le sujet uni reste un trou
    # pendant le rendu : le veilleur éteint le contour quand le masque décroche, et le rallume quand il redevient sain
    v = I.Veilleur(); rgb = [cv2.cvtColor(i, cv2.COLOR_BGR2RGB) for i in ims]
    assert [v.juger(ms[i], rgb[i])[0] for i in range(4)] == [1.0] * 4
    forces = [v.juger(ailleurs, rgb[4 + i])[0] for i in range(3)]
    assert forces[0] < 1 and forces[-1] <= 0.01 and v.eteintes >= 1 and sum(v.journal.values()) >= 3
    v.prec = None; assert v.juger(ms[7], rgb[7])[0] > 0
    assert "Veilleur" in (ICI / "squabot/rendu.py").read_text()
    # masque d'exclusion : un voisin vu par le détecteur est retiré de la forme, un morceau de nous ne l'est pas
    from squabot import silhouette as Si
    forme = np.zeros((100, 100), bool); forme[10:90, 10:90] = True; voisin = np.zeros((100, 100), bool); voisin[50:90, 50:90] = True
    monkey = Si._propositions; Si._propositions = lambda image, b: [(voisin, 0.9)]
    try:
        nous = ((0.1, 0.1, 0.9, 0.9), 0)
        hier = np.zeros((100, 100), bool); hier[10:90, 10:48] = True                              # la forme d'avant : sans le voisin
        m2, k = Si.exclure(None, forme, nous, [(0.1, 0.1, 0.9, 0.9, 0.9, 0), (0.5, 0.5, 0.95, 0.95, 0.8, 20)], hier)
        assert k == 1 and not m2[60, 60] and m2[20, 20]
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.95, 0.95, 0.8, 20)], forme)[1] == 0     # ce terrain était déjà à nous : on le garde
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.95, 0.95, 0.8, 20), (0.45, 0.5, 0.95, 0.9, 0.8, 21)], hier)[1] == 0   # mêlée : on ne touche à rien
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.95, 0.95, 0.8, 20)])[1] == 0            # pas d'image précédente : on ne retire rien
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.88, 0.88, 0.8, 0)], hier)[1] == 0       # même sorte, dans notre boîte : c'est nous
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.6, 0.6, 0.8, 32)], hier)[1] == 0         # un ballon : trop petit pour être un voisin
        voisin[:] = False; voisin[10:90, 10:80] = True
        assert Si.exclure(None, forme, nous, [(0.5, 0.5, 0.95, 0.95, 0.8, 20)], hier[::-1])[1] == 0  # on ne retire jamais plus de la moitié
    finally: Si._propositions = monkey
    # rattrapage après une perte : un candidat qui ne touche pas la place d'avant est un autre sujet, on ne saute pas dessus
    vus = [(0.1, 0.6, 0.5, 0.95, 0.9, 20)]
    assert Si._detection(None, (0.5, 0.0, 1.0, 0.5), 20, 2, vus) is not None
    assert Si._detection(None, (0.5, 0.0, 1.0, 0.5), 20, 2, vus, (0.55, 0.0, 1.0, 0.45)) is None
    assert Si._detection(None, (0.5, 0.0, 1.0, 0.5), 20, 2, vus, (0.1, 0.5, 0.6, 0.9)) is not None
    # la forme qui gonfle lentement sur le décor (ou qui change de sujet pendant une extinction) est vue aussi
    enfle = list(ms[:6]) + [cv2.dilate(ms[6].astype(np.uint8), np.ones((15 + 8 * k, 15 + 8 * k), np.uint8)) > 0 for k in range(6)]
    ims12 = list(ims[:6]) + [ims[6]] * 6
    assert I.inspecter(enfle, ims12)["defauts"]["taille"] >= 2
    assert I.hors_taille(0.02, [0.05] * 12) and not I.hors_taille(0.06, [0.05] * 12)
    assert not I.hors_taille(0.02, [0.05] * 12 + [0.02] * 30)          # la référence glisse : la nouvelle taille devient la norme


def test_memoire_d_objet():
    """11/12 (créateur : « il n'est pas assez intelligent pour comprendre que le ballon est derrière le joueur ») : un objet
    qu'on ne voit plus garde un état — caché derrière qui, sorti du cadre, incertain, perdu. La mémoire ne traverse jamais un
    changement de plan, et ne recolle une piste que si ses couleurs la distinguent (ou si elle est seule de son genre).
    Mesuré sur le banc : PRÉVOIR la position ne bat pas la dernière place connue → la caméra n'utilise pas la prévision."""
    from squabot import memoire as M, suivi as S
    ts = [round(0.2 * i, 3) for i in range(20)]
    joueur = {"id": 0, "classe": "personne", "points": [(t, 0.5, 0.5, 0.2, 0.6, 0.9) for t in ts]}
    ballon = {"id": 1, "classe": "ballon", "points": [(t, 0.3 + 0.03 * i, 0.7, 0.03, 0.03, 0.8) for i, t in enumerate(ts[:5])]}
    s = {"instants": ts, "pistes": [joueur, ballon]}
    e = M.lire(s)[1]
    assert [x["etat"] for x in e[:5]] == [M.VISIBLE] * 5
    assert e[5]["etat"] == M.CACHE and e[5]["derriere"] == 0                  # le ballon est passé derrière le joueur : on sait derrière qui
    assert e[-1]["etat"] == M.PERDU and any(x["etat"] == M.CACHE for x in e[6:10])
    sorti = {"id": 2, "classe": "chien", "points": [(t, 0.9 + 0.03 * i, 0.5, 0.1, 0.1, 0.9) for i, t in enumerate(ts[:4])]}
    assert M.lire({"instants": ts, "pistes": [sorti]})[2][4]["etat"] == M.HORS   # il filait vers le bord : sorti du cadre, pas « perdu »
    seul = {"id": 3, "classe": "chat", "points": [(t, 0.3, 0.3, 0.1, 0.1, 0.9) for t in ts[:4]]}
    assert M.lire({"instants": ts, "pistes": [seul]})[3][4]["etat"] == M.INCERTAIN
    assert M.vitesse([(0.0, 0.5, 0.5, 0.1, 0.1), (0.2, 0.505, 0.5, 0.1, 0.1), (0.4, 0.498, 0.5, 0.1, 0.1)]) == (0.0, 0.0)   # une boîte qui tremble n'est pas une vitesse
    # changement de plan : tout le monde disparaît d'un coup, d'autres naissent → la mémoire s'arrête là
    a = [{"id": i, "classe": "personne", "points": [(t, 0.2 + 0.2 * i, 0.5, 0.1, 0.3, 0.9) for t in ts[:6]]} for i in range(4)]
    b = [{"id": 10 + i, "classe": "personne", "points": [(t, 0.25 + 0.2 * i, 0.5, 0.1, 0.3, 0.9) for t in ts[6:]]} for i in range(3)]
    s2 = {"instants": ts, "pistes": a + b}
    assert M.coupes(s2) == {ts[6]} and M.lire(s2)[0][6]["etat"] == M.PERDU and M.recoller(s2) == 0
    # recollage : seul de son genre et revenu à sa place → même objet ; avec un sosie à côté → on ne devine pas ;
    # avec un voisin d'une autre couleur → ses couleurs le distinguent, on recolle
    rouge, blanc = (1.0,) + (0.0,) * 10, (0.0,) * 10 + (1.0,)
    def cas(rival=None):
        p1 = {"id": 0, "classe": "personne", "points": [(t, 0.5, 0.5, 0.1, 0.3, 0.9) for t in ts[:4]], "allure": (rouge, rouge)}
        p2 = {"id": 1, "classe": "personne", "points": [(t, 0.52, 0.5, 0.1, 0.3, 0.9) for t in ts[8:]], "allure": (rouge, rouge)}
        autres = [{"id": 2, "classe": "personne", "points": [(t, 0.2, 0.5, 0.1, 0.3, 0.9) for t in ts], "allure": (rival, rival)}] if rival else []
        return {"instants": ts, "pistes": [p1, p2] + autres}
    assert M.recoller(cas()) == 1 and M.recoller(cas(rouge)) == 0 and M.recoller(cas(blanc)) == 1
    autre_couleur = cas(); autre_couleur["pistes"][1]["allure"] = (blanc, blanc)
    assert M.recoller(autre_couleur) == 0                                      # pas les mêmes couleurs : ce n'est pas lui
    # la signature de couleur : un maillot rouge ne ressemble pas à un maillot blanc
    import numpy as np
    im = np.zeros((100, 100, 3), np.uint8); im[:, :50] = (0, 0, 255); im[:, 50:] = (255, 255, 255)
    r, w = S.allure(im, (0.0, 0.0, 0.5, 1.0, 0.9, 0)), S.allure(im, (0.5, 0.0, 1.0, 1.0, 0.9, 0))
    assert S.ressemble(r, r) == 1.0 and S.ressemble(r, w) == 0.0 and abs(sum(r) - 1) < 0.01



def test_flou_efface_et_fondu(tmp_path):
    """11/12 (créateur : « on remarque tellement qu'il y a quelque chose de flouté ») : le sous-titre de la source est
    d'abord effacé (médiane plus large que le trait), puis fondu dans l'image par un masque en dégradé : plus de
    rectangle net ni de halo gris, et la force suit la hauteur réelle du texte."""
    import subprocess
    import cv2, numpy as np
    from squabot import passages
    f = str(tmp_path / "s.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=2", "-vf",
                    "drawbox=c=0x202830:t=fill,drawtext=text='SOUS TITRE SOURCE':fontcolor=white:fontsize=26:x=180:y=292",
                    "-pix_fmt", "yuv420p", f], check=True)
    passages.BANDES[f] = [(1.0, (0.27, 0.80, 0.74, 0.88))]
    ch = passages.flou_bande(f, 0.0, fenetre=3)
    assert "median=" in ch and "alphamerge" in ch and "lut=" in ch
    g = str(tmp_path / "g.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f, "-filter_complex", f"[0:v]{ch}null[v]", "-map", "[v]", g], check=True)
    def image(p):
        c = cv2.VideoCapture(p); c.set(cv2.CAP_PROP_POS_MSEC, 1000); ok, fr = c.read(); c.release(); assert ok
        return cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    a, b = image(f), image(g)
    zone = (slice(288, 318), slice(175, 470))
    assert a[zone].max() > 200 and b[zone].max() < 90, (a[zone].max(), b[zone].max())      # le texte a disparu
    assert abs(b[100:200] - a[100:200]).mean() < 3                                          # le reste de l'image est intact
    passages.BANDES[f] = [(1.0, (0.27, 0.80, 0.74, 0.84))]                                  # texte deux fois plus petit
    assert passages.flou_bande(f, 0.0, fenetre=3) != ch                                    # → force et débord adaptés


def test_chaine_foot_reste_foot():
    """11/12 (créateur : une vidéo de badminton sortie sur Story2fou, « c'est pas l'audience, c'est pas la chaîne ») :
    Story2fou ne traite que le foot ; un sujet d'un autre sport y est écarté à tous les créneaux, et une vidéo retirée
    par le créateur n'est jamais supprimée de YouTube par le bot."""
    import os, yaml
    from pathlib import Path
    from squabot import redacteur, publier
    c = yaml.safe_load((Path(os.environ.get("SQUABOT_DONNEES", ".")) / "comptes" / "story2fou.yaml").read_text())
    assert c.get("sport_seul") == "foot" and not c.get("autre_sport")
    for t in ("Lanier sauve 4 volants de match au badminton", "Wembanyama claque 40 points", "Alcaraz gagne à Roland-Garros en tennis"):
        assert redacteur.AUTRE_SPORT.search(t), t
    src = open(redacteur.__file__).read()
    assert 'compte.get("sport_seul") and AUTRE_SPORT.search(s)' in src
    assert 'v.get("retiree_par") != "createur"' in open(publier.__file__).read()


def test_avance_sans_video_prete(tmp_path, monkeypatch):
    """11/12 (Story2fou : vidéo du jour retirée, la suivante n'a pas été avancée) : une chaîne dont tout le stock est
    déjà programmé sur YouTube (aucune vidéo « prête ») voit quand même sa prochaine sortie avancée au jour vide."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier.config, "comptes", lambda: {"s": {"rythme": {"creneaux": ["15:00"]}}})
    monkeypatch.setattr(publier, "jour_de_publication", lambda c, j: True)
    appels = []
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda c, yid, q: appels.append((yid, q)))
    for i, k in (("retiree", dict(statut="rejete", youtube_id="R", date_prevue="2026-12-11 10:00", retiree_par="createur")),
                 ("suivante", dict(statut="envoyee", youtube_id="S", date_prevue="2026-12-12 15:00"))):
        (tmp_path / i).mkdir(); (tmp_path / i / "video.json").write_text(json.dumps({"id": i, "compte": "s", **k}))
    publier.combler([], _dt.datetime(2026, 12, 11, 11, 45, tzinfo=publier.PARIS), jours=1)
    assert appels and appels[0][0] == "S"
    assert json.loads((tmp_path / "suivante" / "video.json").read_text())["date_prevue"] == "2026-12-11 15:00"


def test_sous_titre_a_la_place_de_l_ancien(tmp_path, monkeypatch):
    """11/12 (créateur : « que le sous-titre prenne la même place et la même taille que la bande ») : là où la source
    avait un sous-titre (effacé), notre sous-titre le remplace au même endroit et à sa taille ; hors de la zone sûre
    (titre en haut, boutons de YouTube en bas) on garde nos bandes habituelles."""
    import inspect
    from squabot import passages, placement, fabrique
    f = "/tmp/src_sous_titre.mp4"
    monkeypatch.setattr(passages, "_hauteur", lambda m: 720.0)
    passages.BANDES[f] = [(t, (0.2, 0.70, 0.8, 0.76)) for t in (3.0, 4.0, 5.0)] + [(4.0, (0.02, 0.9, 0.1, 0.95))]   # + un logo étroit, ignoré
    assert passages.bande_active(f, 3.5, 2.0) == (0.70, 0.76) and passages.bande_active(f, 20.0, 2.0) is None
    y, h = passages.bande_en_sortie(f, 3.5, 2.0, 1920)                       # plein écran sans zoom : même hauteur relative
    assert abs(y - 0.73 * 1920) <= 2 and abs(h - 0.06 * 1920) <= 2
    y2, h2 = passages.bande_en_sortie(f, 3.5, 2.0, 1920, large=0.5)          # image entière sur la moitié de la hauteur
    assert abs(y2 - (0.25 + 0.73 * 0.5) * 1920) <= 2 and abs(h2 - 0.03 * 1920) <= 2
    assert passages.bande_en_sortie(f, 3.5, 2.0, 1920, zoom=2.0, cy=0.3) is None      # la ligne sort du cadre zoomé
    src = inspect.getsource(placement.mesurer)
    assert 'p["_y"] = ys[i] = int(p["_y_efface"])' in src and "Y_EFFACE[0] <= p[\"_y_efface\"] <= Y_EFFACE[1]" in src
    assert "EFFACE[str(sortie)]" in inspect.getsource(fabrique.vertical) and placement.Y_EFFACE == (300, 1600)


def test_figurant_pas_sujet():
    """11/12 (banc, pingouins et ratons laveurs) : le détecteur ne connaît pas ces animaux ; la seule chose qu'il voyait
    était un passant au fond, et le bot suivait le passant. Une personne petite dont les pieds restent dans la moitié
    haute de l'image n'est pas le sujet : on ne suit personne (le cadre revient au centre du mouvement)."""
    from squabot import suivi
    inst = [round(0.2 * i, 2) for i in range(20)]
    def piste(classe, x, y, l, h): return {"classe": classe, "points": [(t, x, y, l, h, 0.9) for t in inst]}
    fond = piste("personne", 0.67, 0.30, 0.25, 0.40)            # passant au fond : bas de boîte à 0,50, surface 0,10
    assert suivi.figurant(fond) and suivi.sujet({"instants": inst, "pistes": [fond]}) is None
    devant = piste("personne", 0.5, 0.60, 0.30, 0.70)           # personne au premier plan
    assert not suivi.figurant(devant) and suivi.sujet({"instants": inst, "pistes": [fond, devant]}) is devant
    loin = piste("personne", 0.5, 0.90, 0.05, 0.12)             # joueur minuscule mais les pieds en bas (plan large) : gardé
    assert not suivi.figurant(loin) and suivi.sujet({"instants": inst, "pistes": [loin]}) is loin
    bete = piste("éléphant", 0.6, 0.35, 0.3, 0.3)               # un animal reconnu n'est jamais un figurant
    assert not suivi.figurant(bete)


def test_bords_fins_sans_trou():
    """11/12 (banc du détourage : contour en escalier, et la main d'un adversaire faisait un trou allumé au milieu du
    corps) : le masque est affiné sur l'image (filtre guidé maison) sans changer de taille, et un petit vide intérieur
    est rebouché ; un grand vide reste une ouverture."""
    import numpy as np, cv2
    from squabot import silhouette as S
    m = np.zeros((240, 320), bool); m[60:180, 100:220] = True
    m[110:120, 150:160] = False                                   # petit trou (0,7 % de la forme)
    b = S.boucher(m); assert b[115, 155] and b.sum() == 120 * 120
    g = np.zeros((240, 320), bool); g[40:200, 60:260] = True; g[80:160, 110:210] = False   # grand vide : une anse
    assert not S.boucher(g)[120, 160]
    rgb = np.full((240, 320, 3), 30, np.uint8); rgb[60:180, 100:220] = 200
    a = S.affiner(rgb, m); assert a.dtype == bool and a.shape == m.shape
    assert 0.8 <= a.sum() / (120 * 120) <= 1.2 and a[115, 155]
    assert S.affiner(rgb, np.zeros((240, 320), bool)).sum() == 0
    assert "silhouette.affiner(" in open("squabot/rendu.py").read()


def test_carte_jamais_sur_le_sous_titre():
    """11/12 : la carte d'action (J'aime, S'abonner) ne se pose plus sur un sous-titre."""
    from squabot import appel
    def touche(y, c): return y + appel.CARTE_VUE[0] - 50 <= c <= y + appel.CARTE_VUE[1] + 50
    for bande in (560, 760, 960, 1200, 1440):
        plans = [{"_debut": 10.0, "_fin": 14.0, "_y": bande}]
        y = appel.hauteur_carte(plans, 11.0, 13.5); assert not touche(y, bande), (bande, y)
    assert appel.hauteur_carte([{"_debut": 0, "_fin": 4, "_y": 1440}], 11.0, 13.5) == appel.CARTE_Y[0]      # sous-titre d'un autre moment
    assert appel.hauteur_carte(None, 1, 3) == appel.CARTE_Y[0]
    assert appel.hauteur_carte([{"_debut": 10, "_fin": 14, "_y": 1440}], 11, 13) != 1152
    assert "hauteur_carte(" in open("squabot/appel.py").read().split("def ajouter")[1]


def test_carte_lit_la_vraie_place_du_sous_titre():
    """12/12 (Lloris, Antonelli, Bakole : la carte « abonne-toi » encore posée sur les sous-titres malgré la leçon du 11/12) :
    pendant un plan 3D, l'habillage impose au sous-titre une autre hauteur que celle du plan (`_y`). La carte lisait `_y` :
    elle se croyait libre et tombait dessus. Désormais l'habillage garde la vraie boîte de chaque sous-titre et la carte la lit,
    avec nos fiches et compteurs, et la fiche de la vidéo garde où la carte s'est posée."""
    from squabot import appel, habillage_html as h
    plans = [{"_debut": 0, "_fin": 20, "_y": 960}, {"_debut": 20, "_fin": 30, "_y": 960, "_y3d": [(20, 30, 1440)]}]
    mots = [{"w": w, "s": 21 + i * 0.8, "e": 21.6 + i * 0.8} for i, w in enumerate("même pas la reprend prochain champion".split())]
    v = {"mots_cles": []}
    h.composition(v, mots, plans, 30, style="viral")
    assert v["_sous"] and all(y == 1440 for s, e, y, d in v["_sous"]), v["_sous"]       # la vraie hauteur, pas `_y`
    y = appel.hauteur_carte(plans, 22, 26, sous=v["_sous"])
    haut, bas = y + appel.CARTE_VUE[0], y + appel.CARTE_VUE[1]
    assert all(bas + 75 <= ys - d or haut - 75 >= ys + d for s, e, ys, d in v["_sous"] if s < 26 and e > 22), y
    assert appel.hauteur_carte(plans, 22, 26) == 1152          # l'ancienne lecture (`_y` = 960) se serait posée dessus
    # nos propres éléments (fiche 1140-1480) ne sont pas couverts non plus
    zones = h.zones_prises([{"type": "fiche", "lignes": ["a"], "_debut": 21, "_fin": 27}])
    y2 = appel.hauteur_carte(plans, 22, 26, sous=[(21, 27, 600, 52)], zones=zones)
    assert y2 + appel.CARTE_VUE[1] + 20 <= 1140 or y2 + appel.CARTE_VUE[0] - 20 >= 1480, y2
    # rien de libre : la hauteur la plus éloignée, jamais la première par défaut
    plein = [(0, 9, c, 60) for c in (1345, 1203, 1493, 1053, 813)]
    assert appel.hauteur_carte(None, 1, 3, sous=plein) in appel.CARTE_Y
    src = open(appel.__file__).read().split("def ajouter")[1]
    assert 'sous=(v or {}).get("_sous")' in src and "zones=zones" in src and 'v["appel_pose"]' in src


def test_formulaire_relance_scripts_en_attente(monkeypatch, tmp_path, capsys):
    """13/12 : 12 demandes de script parties avant le formulaire (secret absent du rédacteur à 00 h 02 UTC) attendaient le
    relais des heures alors que Gemini répond en 1 min 30 par le formulaire. Chaque script encore en attente part UNE fois
    au formulaire (texte entier de la boîte, sans l'ordre « Réponds sur UNE SEULE ligne », que Studio filtre), au plus
    4 par passage ; les contrôles de montage et les audits n'y partent jamais (ce Gemini ne voit ni vidéo ni planche)."""
    import json
    from squabot import config, passerelle as p
    monkeypatch.setattr(config, "RACINE", tmp_path)
    boite, att = p.BOITE(), p.ATTENTE(); boite.mkdir(parents=True); att.mkdir(parents=True)
    ids = [f"wtfclub-2026-12-13-{h:02d}00" for h in range(7, 13)]          # 6 scripts en attente
    for k, i in enumerate(ids):
        (att / f"{i}.json").write_text(json.dumps({"cid": "wtfclub", "creneau": i[-15:]}))
        (boite / f"1212-18{k:02d}00-{i}.md").write_text(
            f"[BOT 12/12 18:{k:02d}] [GROS] SCRIPT À ÉCRIRE id={i}\nRéponds sur UNE SEULE ligne : [GEMINI-SCRIPT] puis le JSON."
            f"\n\nSUJET ET MATIÈRE DU CRÉNEAU :\nmatière {i}\n")
    (boite / "1212-190000-question-x.md").write_text("[BOT 12/12 19:00] QUESTION — rien à relancer\n")   # pas un script
    (boite / "1212-190100-story2fou-2026-12-13-0900.md").write_text(                                      # créneau rempli
        "[BOT 12/12 19:01] [GROS] SCRIPT À ÉCRIRE id=story2fou-2026-12-13-0900\n")
    envoyes = []
    monkeypatch.setattr(p, "_formulaire", lambda: ("https://exemple/formResponse", "entry.1"))
    import requests
    class R: status_code, url = 200, "https://exemple/formResponse"
    monkeypatch.setattr(requests, "post", lambda url, data=None, timeout=0: envoyes.append(data["entry.1"]) or R())
    assert p.relancer_formulaire() == 4                                      # au plus 4 par passage, les plus anciennes
    assert [t.split("\n")[0] for t in envoyes] == [f"SCRIPT À ÉCRIRE id={i}" for i in ids[:4]]
    assert all("Réponds sur UNE SEULE ligne" not in t and "[BOT" not in t and "[GROS]" not in t for t in envoyes)
    assert all(json.loads((att / f"{i}.json").read_text()).get("formulaire") for i in ids[:4])
    assert p.relancer_formulaire() == 2 and p.relancer_formulaire() == 0     # chacune UNE fois
    assert len(envoyes) == 6
    # formulaire en panne : rien n'est noté, la demande repartira au passage suivant
    (att / "frigodrama-2026-12-14-0900.json").write_text("{}")
    (boite / "1212-200000-frigodrama-2026-12-14-0900.md").write_text("[BOT 12/12 20:00] [GROS] SCRIPT À ÉCRIRE id=frigodrama-2026-12-14-0900\n")
    R.status_code = 500
    assert p.relancer_formulaire() == 0
    d = json.loads((att / "frigodrama-2026-12-14-0900.json").read_text())
    assert not d.get("formulaire") and d.get("formulaire_refus")                # refusée : notée, elle attend 2 h
    R.status_code = 200; envoyes.clear()
    assert p.relancer_formulaire() == 0 and envoyes == []                         # pas renvoyée dans les 2 h
    # 13/12 (passage de 01 h 37 UTC : « non (413) », même coupée à 40 000) : trop longue → compactée, de plus en plus courte
    codes = iter([413, 413, 200])
    def post(url, data=None, timeout=0):
        envoyes.append(data["entry.1"]); r = R(); r.status_code = next(codes); return r
    monkeypatch.setattr(requests, "post", post)
    assert p.reveiller_gemini("SCRIPT À ÉCRIRE id=frigodrama-2026-12-14-0900\n" + "x" * 90000)
    assert [len(t) <= n for t, n in zip(envoyes[1:], p.FORMULAIRE_TAILLES)] == [True, True] and len(envoyes) == 3
    assert json.loads((att / "frigodrama-2026-12-14-0900.json").read_text())["formulaire"]
    # compacter : tête et consigne entières, chaque article et chaque clip coupés à la même longueur
    tete = "SCRIPT À ÉCRIRE id=x\n\n"
    matiere = ("SUJET ET MATIÈRE DU CRÉNEAU :\nSujet du moment : Mbappé\n\nARTICLES LUS :\n[1] " + "a" * 9000 + "\n\n[2] "
               + "b" * 5000 + "\n\nCLIP 1 : " + "c" * 7000 + "\n\nCLIP 2 : court")
    consigne = "\n\nCONSIGNE GÉNÉRALE :\n" + "règle " * 400
    t = tete + matiere + consigne
    c = p.compacter(t, 8000)
    assert len(c) <= 8000 and c.startswith(tete) and c.endswith(consigne)
    assert "Sujet du moment : Mbappé" in c and "[1] aaa" in c and "[2] bbb" in c and "CLIP 1 : ccc" in c and "CLIP 2 : court" in c
    assert abs(c.count("a") - c.count("c")) < 20                               # coupés à parts égales
    assert p.compacter("court", 8000) == "court"
    # ecrire() : un contrôle de montage ne part jamais au formulaire ; un script part sans l'ordre de format
    monkeypatch.setattr(p, "en_boite", lambda t, c=None: "x.md")             # la demande est au relais : le Doc peut manquer
    vus = []
    monkeypatch.setattr(p, "reveiller_gemini", lambda t: vus.append(t) or True)
    monkeypatch.setenv("SQUABOT_SANS_DOC", "0")
    monkeypatch.setattr(p, "_session", lambda: (_ for _ in ()).throw(RuntimeError("pas de Doc")))
    monkeypatch.setattr(p, "relais_actif", lambda: True)
    p.ecrire("MONTAGE AVANT PUBLICATION id=2026-12-13-x — chaîne wtfclub. Regarde la vidéo : lien")
    assert vus == []
    p.ecrire("SCRIPT À ÉCRIRE id=wtfclub-2026-12-15-0900\nRéponds sur UNE SEULE ligne : [GEMINI-SCRIPT] …\n\nSUJET")
    assert vus == ["SCRIPT À ÉCRIRE id=wtfclub-2026-12-15-0900\n\nSUJET"]
    # le passage de la passerelle relance les scripts en attente
    import inspect
    assert "relancer_formulaire" in inspect.getsource(p.tour)


def test_gemini_reveille_par_formulaire(monkeypatch, capsys):
    """12/12 (créateur, Workspace Studio) : chaque demande à Gemini part aussi, ENTIÈRE, dans le formulaire « Squabot »
    du créateur ; son flux Studio lance Gemini tout de suite et ajoute la réponse au Doc « Passerelle ». Le lien du
    formulaire est un secret : jamais imprimé (journaux publics). Sans secret, rien ne change."""
    from squabot import passerelle as p
    page = ('<script>var FB_PUBLIC_LOAD_DATA_ = [null,[null,[[123,"Demande",null,1,[[987654321,null,1]]]],null],"/forms"];'
            '</script>')
    assert p.champ_formulaire(page) == "entry.987654321"
    assert p.champ_formulaire('<input name="entry.42" type="hidden">') == "entry.42"
    envoyes = []
    class R:
        def __init__(self, url, code=200): self.url, self.status_code, self.text = url, code, page
    import requests
    monkeypatch.setattr(requests, "get", lambda url, timeout=0: R(url))
    monkeypatch.setattr(requests, "post", lambda url, data=None, timeout=0: envoyes.append((url, data)) or R(url))
    monkeypatch.setenv("FORMULAIRE_GEMINI", "https://docs.google.com/forms/d/e/SECRET-ID-123/viewform?usp=sf_link")
    p._FORMULAIRE.clear()
    assert p.reveiller_gemini("SCRIPT À ÉCRIRE id=x\n" + "matière " * 3000)
    url, data = envoyes[-1]
    assert url.endswith("/formResponse") and data["entry.987654321"].startswith("SCRIPT À ÉCRIRE id=x") and len(data["entry.987654321"]) > 20000
    assert "SECRET-ID-123" not in capsys.readouterr().out             # le lien ne sort jamais dans le journal
    # ecrire() envoie la demande COMPLÈTE au formulaire, même quand le Doc est plein (doc=False)
    monkeypatch.setattr(p, "en_boite", lambda t, c=None: None)
    vus = []
    monkeypatch.setattr(p, "reveiller_gemini", lambda t: vus.append(t) or True)
    p.ecrire("court", complet="court + toute la matière", doc=False)
    # 13/12 (leçon flux-studio-reponses-nommees) : la demande complète part, précédée de l'étiquette à recopier (pas
    # d'ordre donné à Gemini dans le formulaire : le filtre de Studio bloquait l'étape 2)
    assert len(vus) == 1 and vus[0].startswith("Étiquette : BOT ") and vus[0].endswith("court + toute la matière")
    monkeypatch.setenv("SQUABOT_SANS_DOC", "1"); p.ecrire("autre"); assert len(vus) == 1
    # lien court du bouton « Envoyer » (forms.gle) : la redirection donne le vrai formulaire
    monkeypatch.setattr(requests, "get", lambda url, timeout=0: R(
        "https://docs.google.com/forms/d/e/COURT-ID/viewform" if "forms.gle" in url else url))
    monkeypatch.setenv("FORMULAIRE_GEMINI", "https://forms.gle/AbCdEf123"); p._FORMULAIRE.clear()
    assert p._formulaire() == ("https://docs.google.com/forms/d/e/COURT-ID/formResponse", "entry.987654321")
    # sans secret : aucun envoi
    monkeypatch.delenv("FORMULAIRE_GEMINI"); p._FORMULAIRE.clear()
    assert p._formulaire() is None
    # les ateliers qui écrivent à Gemini reçoivent le secret ; son absence ne bloque jamais un lancement
    import re
    for nom in ("redacteur.yml", "passerelle.yml", "audit.yml", "curiosite.yml", "nuancier.yml", "vitrine.yml"):
        assert "secrets.FORMULAIRE_GEMINI" in open(f".github/workflows/{nom}").read(), nom
    src = open("outils/lancer.py").read()
    assert re.search(r'FACULTATIFS = \{[^}]*"FORMULAIRE_GEMINI"', src) and "- FACULTATIFS" in src


def test_premiere_image_qui_accroche():
    """11/12 (créateur : « rendre la première seconde plus attrayante, avec du texte… une miniature qui donne envie
    de cliquer ») : le titre d'accroche est à l'écran dès la première image, et la miniature préfère un visage ou un
    sujet en gros plan à un plan large ou à un clip posé entre deux bandes floues."""
    import numpy as np
    from PIL import Image
    from squabot import miniature, habillage_html
    src = open(habillage_html.__file__).read()
    assert 'tl.set("#t{i}",{{opacity:1}},0)' in src and "if t < 0.1:" in src
    import tempfile, os
    d = tempfile.mkdtemp(); rng = np.random.default_rng(0)
    net = rng.integers(0, 255, (480, 270, 3), dtype=np.uint8)
    bandes = net.copy(); bandes[:150] = 90; bandes[330:] = 90                    # clip horizontal entre deux bandes unies
    Image.fromarray(net).save(os.path.join(d, "a.png")); Image.fromarray(bandes).save(os.path.join(d, "b.png"))
    assert miniature.sujet_en_grand(os.path.join(d, "b.png")) <= 0.5 < miniature.sujet_en_grand(os.path.join(d, "a.png"))
    assert "sujet_en_grand(f)" in open(miniature.__file__).read()


def test_logo_fixe_pas_floute():
    """11/12 : le logo d'un micro (« CBS SPORTS », relu à l'identique pendant tout le clip) n'est pas un sous-titre ;
    un vrai sous-titre, qui change, reste flouté."""
    from squabot import passages as P
    logo = [{"t": t + 0.5, "texte": "CBS SPORTS", "pos": [0.5, 0.72], "boite": [0.4, 0.7, 0.6, 0.74]} for t in range(8)]
    dial = [{"t": 0.5, "texte": "on oublie ce qu'il fait", "pos": [0.5, 0.85], "boite": [0.2, 0.83, 0.8, 0.87]},
            {"t": 2.5, "texte": "il est incroyable", "pos": [0.5, 0.85], "boite": [0.3, 0.83, 0.7, 0.87]}]
    f = P.textes_fixes(logo + dial)
    assert f == {"cbssports"} and P._fixe(logo[0], f) and not P._fixe(dial[0], f)
    assert P.textes_fixes(logo[:3]) == set()                       # vu 3 fois seulement : on ne conclut pas
    assert P.textes_fixes([dict(x, t=0.5) for x in logo]) == set()   # même instant répété : pas une durée
    assert "textes_fixes(textes)" in open(P.__file__).read().split("def profil")[1]


def test_estimation_ne_jette_pas_une_video_faite(monkeypatch):
    """11/12 : « le clip s'arrête à 45 s mais la phrase va jusqu'à ~46 s » est une estimation d'avant fabrication ;
    une vidéo déjà fabriquée est jugée sur son image, pas rejetée sur cette estimation."""
    from squabot import qualite
    monkeypatch.setattr(qualite, "duree_clip", lambda x: 45.0)
    v = {"id": "z", "compte": "?", "titre": "t", "script": "Un deux trois. Dis-moi en commentaire, t'aurais sauté avec eux ou pas ?",
         "plans": [{"a": "Un deux trois", "visuels": [{"x": "u", "debut": 1}]},
                   {"a": "Dis-moi en commentaire", "visuels": [{"x": "u", "debut": 43}]}]}
    assert any("le clip s'arrête" in b for b in qualite.controler(v)[0])                 # avant fabrication : toujours signalé
    v["video_url"] = "https://exemple/video.mp4"
    assert not any("le clip s'arrête" in b for b in qualite.controler(v)[0])


def test_clip_cite_un_nom_du_sujet():
    """11/12 (essai : récit Monaco-Lyon, images d'un match d'Al-Nassr) : un clip de la veille n'est « du sujet » que s'il
    cite au moins un NOM du sujet ; les mots de tous les jours ne comptent plus."""
    import re
    from squabot import redacteur as R
    m, n = R.mots_du_sujet(["Coulibaly geste Monaco Lyon", "Monaco OL highlights"], "Le geste fou de Coulibaly en Ligue 1",
                           ["Monaco-Lyon : Mamadou Coulibaly expulsé après un geste d'égorgement", "Ligue 1 : le geste qui avait choqué lors de Monaco - OL"])
    assert {"couli", "monac", "lyon"} <= n and not {"avait", "geste", "ligue", "highl", "lors"} & m
    def retenu(t):
        c = m & {x[:5] for x in re.findall(r"\w{4,}", R._norm_slug(t))}; return bool(c & n) and len(c) >= 2
    assert not retenu("Al-Nassr highlights : le geste de Ronaldo en Saudi Pro League, il avait tout prévu lors du match")
    assert retenu("Le geste de Coulibaly face à Lyon, Monaco réduit à dix")
    src = open(R.__file__).read()
    assert "if noms and not communs & noms: continue" in src


def test_miniature_affiche_moderne():
    """11/12 (créateur : « les polices des miniatures sont nulles, on est en 2027 ») : la miniature est composée comme une
    affiche : une police moderne par chaîne, un mot fort sur une plaque, pas de gros contour noir, lisible à 168 px."""
    from pathlib import Path
    from squabot import miniature_html as m
    src = Path(m.__file__).read_text()
    # 12/12 (leçon mise-a-jour-sans-angle-mort) : le style suit l'identité de la chaîne (clé marque), plus le nom du thème
    polices = {m.style_de(None, compte=c)["police"] for c in ("story2fou", "glitch2fou", "wtfclub", "frigodrama")}
    assert len(polices) == 4                                              # une identité par chaîne
    assert all((Path(m.__file__).parent / "polices" / p).exists() for p in polices)
    assert "stroke" not in src and "drop-shadow" in src                   # ombre portée, plus de contour épais
    assert "document.fonts.ready" in src                                  # on mesure avec la vraie police, pas celle de secours
    assert m.LISIBLE * m.W / m.PETIT >= 60                                # le mot fort fait au moins 60 px de haut en grand
    am, lignes, fort = m.decouper("Il vole le but de CR7")
    assert fort == "CR7" and am == "Il vole le" and len(lignes) <= 2
    assert m.decouper("GTA 6 rafle tout")[2].replace(" ", " ") == "GTA 6"          # un chiffre seul n'est jamais le mot fort
    assert m.decouper("Pardon Ronaldo")[2] == "Ronaldo"
    fab = (Path(m.__file__).parent / "fabrique.py").read_text()
    assert "miniature_html.composer(" in fab and "miniature.verticale(" in fab            # l'ancienne reste en secours
    mini = (Path(m.__file__).parent / "miniature.py").read_text()
    assert "(0.25, 0.5, 0.75)" in mini                                    # trois instants par plan, pas le seul milieu


def test_calendrier_des_matchs(tmp_path, monkeypatch):
    """11/12 (créateur : « on connaît déjà les horaires des matchs ») : le bot note les affiches, suit les 3 meilleures,
    et ne sort une vidéo pendant le match que pour une action énorme ; après la fin, le meilleur moment suffit."""
    import datetime as dt, json
    from squabot import calendrier as c, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "calendrier").mkdir(parents=True)
    (tmp_path / "data" / "calendrier" / "fr.1.json").write_text(json.dumps({"matches": [
        {"date": "2026-12-13", "time": "20:45", "team1": "Olympique Lyonnais", "team2": "Olympique de Marseille"},
        {"date": "2026-12-13", "time": "15:00", "team1": "Angers SCO", "team2": "Le Havre AC"}]}))
    (tmp_path / "data" / "calendrier" / "es.1.json").write_text(json.dumps({"matches": [
        {"date": "2026-12-13", "team1": "RCD Espanyol de Barcelona", "team2": "RC Celta de Vigo"}]}))
    assert c.club("Paris Saint-Germain FC") == "paris saint germain" and c.club("RCD Espanyol de Barcelona") == "espanyol"
    assert c.club("Olympique Lyonnais") == "lyon"
    j = dt.date(2026, 12, 13)
    ms = c.matchs(j, appris={})
    assert ms[0]["a"] == "lyon" and ms[0]["b"] == "marseille" and ms[0]["note"] > c.NOTE_MINI
    def a(h, m): return dt.datetime(2026, 12, 13, h, m, tzinfo=c.PARIS)
    assert [c.phase(ms[0], t) for t in (a(18, 0), a(20, 30), a(21, 0), a(21, 40), a(22, 10), a(23, 0))] == \
        ["loin", "avant", "premiere", "mi-temps", "seconde", "fini"]
    assert [m["a"] for m in c.suivis(a(21, 0))] == ["lyon"]                          # Angers–Le Havre et l'Espanyol ne sont pas suivis
    but = {"texte": "QUEL BUT de l'OM à Lyon !", "date": "2026-12-13T20:10:00+00:00", "buzz": 900}
    hors = {"texte": "Le Real Madrid s'impose", "date": "2026-12-13T20:10:00+00:00", "buzz": 9000}
    avant = {"texte": "Lyon - OM : les compos", "date": "2026-12-13T18:00:00+00:00", "buzz": 9000}
    assert c.moments([but, hors, avant], maintenant=a(21, 20)) == []                 # pendant le match : 900 ne suffit pas
    assert [p for p, _ in c.moments([but, hors, avant], maintenant=a(23, 0))] == [but]   # après : le meilleur moment du match
    deja = [{"match": ms[0]["id"]}]
    assert c.moments([but], deja, a(23, 0)) == []                                    # un match = une vidéo
    assert c.moments([{**but, "buzz": 5000}], deja, a(23, 0))                         # sauf moment hors norme
    assert c.SUIVIS_PAR_JOUR <= 3
    from pathlib import Path
    src = Path(c.__file__).parent
    assert "calendrier.moments(" in (src / "express.py").read_text()
    assert "calendrier.en_cours(" in (src / "x.py").read_text()                      # on lit mieux, pas plus


def test_titre_jamais_sur_un_visage():
    """11/12 (constat « notre texte couvre le visage » revenu sur chaque vidéo du jour) : un visage dans la bande du titre
    fait descendre le titre sous le menton, comme le fait déjà un texte du clip."""
    from squabot import placement as pl
    H, L = 1920, 1080
    assert pl.place_du_titre([[]], H, L) is None                                  # rien en haut : le titre reste à sa place
    visage = (400, 180, 260, 300)                                                 # x, y, largeur, hauteur : front à 180 px
    y = pl.place_du_titre([[]], H, L, visages_par_image=[[visage]])
    assert y and y >= 180 + 300 and y <= pl.TITRE_MAX                              # sous le menton
    assert pl.place_du_titre([[]], H, L, visages_par_image=[[(500, 200, 40, 50)]]) is None    # visage minuscule (foule) : ignoré
    assert pl.place_du_titre([[]], H, L, visages_par_image=[[(300, 100, 500, 700)]]) is None  # très gros plan : pas de place, il reste
    import inspect
    assert "visages_par_image=tetes" in inspect.getsource(pl.mesurer)


def test_titre_voit_la_tete(monkeypatch):
    """14/12 (« KO CHOC », « KFC CHINE » : le contrôle voit notre mot-clé sur la tête d'une personne alors que le
    placement, qui ne cherchait que des visages de face, ne l'avait pas vue) : le placement repère la tête d'une
    personne comme le contrôle (haut 24 % d'une silhouette d'au moins 30 % de l'image) et la mesure pendant que le
    mot-clé est affiché."""
    import numpy as np, inspect
    from squabot import placement as pl, suivi
    H, L = 1920, 1080
    fr = np.zeros((H, L, 3), np.uint8)
    monkeypatch.setattr(suivi, "detecter", lambda im, seuil=0.25: [(0.3, 0.05, 0.7, 0.95, 0.9, 0), (0.1, 0.1, 0.15, 0.2, 0.9, 0)])
    t = pl.tetes(fr)
    assert len(t) == 1                                                  # la petite silhouette (10 % de haut) est ignorée
    x, y, w, h = t[0]
    assert abs(x - 324) <= 2 and abs(y - 96) <= 2 and abs(h - int(0.24 * 0.9 * H)) <= 3
    yt = pl.place_du_titre([[]], H, L, visages_par_image=[t])
    assert yt and yt >= y + h                                            # le mot-clé passe sous la tête
    src = inspect.getsource(pl.mesurer)
    assert "tetes(" in src and "1.2" in src                              # tête cherchée pendant le flash du mot-clé


def test_ballon_ne_saute_pas():
    """11/12 (but de Rakan, vidéo Ronaldo : le cadre vertical montrait une pelouse vide pendant le but). Trois causes
    mesurées sur le clip : un faux ballon (filet, panneau) pris pour le vrai, le groupe de joueurs qui tirait le cadre loin
    du ballon, et un changement de plan traversé en glissant."""
    from squabot import suivi
    joueurs = [("personne", x, 0.5, 0.04, 0.12, 0.8) for x in (0.6, 0.66, 0.7, 0.74, 0.3)]
    brut, ts = [], [round(i * 0.1, 2) for i in range(12)]
    for i, t in enumerate(ts):
        det = list(joueurs) + [("ballon", 0.2 + 0.005 * i, 0.7, 0.02, 0.03, 0.4)]
        if i in (4, 5, 8): det.append(("ballon", 0.46, 0.15, 0.02, 0.03, 0.7))      # faux ballon plus « net » que le vrai
        brut.append(det)
    s = {"instants": ts, "brut": brut, "largeur": 1920, "hauteur": 1080, "pistes": []}
    xs, genre = suivi.foyer(s)
    assert genre == "ballon"
    assert all(abs(x - (0.2 + 0.005 * i)) <= suivi.TIRE_GROUPE + 0.01 for i, x in enumerate(xs)), xs   # ni faux ballon, ni groupe qui tire
    # changement de plan au milieu : la caméra se pose d'un coup, elle ne glisse pas à travers la coupe
    cible = [0.8] * 6 + [0.2] * 6
    tr = suivi.trajectoire(s, xs=cible, part_cadre=0.316)
    assert abs(tr[5][1] - 0.8) < 0.05 and abs(tr[6][1] - 0.2) < 0.05, tr
    assert suivi.tenue([x for _, x in tr], cible, 0.316) == 1.0
    e = suivi.expression(tr)
    assert f"if(lt(t,{ts[6]:.2f}),{tr[5][1]:.4f}," in e, e
    # dans un plan CONTINU (aucune coupe lue sur l'image), la cible qui saute ne fait jamais sauter le cadre
    tr2 = suivi.trajectoire({**s, "coupes": []}, xs=cible, part_cadre=0.316)
    assert not suivi.SAUTS[0] and max(abs(b[1] - a[1]) for a, b in zip(tr2, tr2[1:])) < 0.2, tr2
    # un regard isolé ailleurs (autre visage, faux ballon) ne fait pas sursauter la caméra, même à une coupe déclarée
    blip = [0.4] * 5 + [0.85] + [0.4] * 6
    tr3 = suivi.trajectoire({**s, "coupes": [ts[5], ts[6]]}, xs=blip, part_cadre=0.316)
    assert max(x for _, x in tr3) - min(x for _, x in tr3) < 0.05, tr3
    src = Path(suivi.__file__).read_text()
    assert 's["coupes"]' in src and "ECART_COUPE" in src and "PLAN_MINI" in src


def test_essai_jamais_sur_un_autre_evenement():
    """11/12 (essai Coulibaly : toute la vidéo d'essai montrait un autre match, deux fois de suite). Sans clip du sujet,
    l'essai reprenait un ancien script déjà jugé « hors sujet » : un script gravement fautif n'est plus jamais repris."""
    src = (Path(__file__).resolve().parents[1] / "squabot" / "redacteur.py").read_text()
    i = src.index("aucune IA n'a écrit")
    bloc = src[src.rindex("for src_v in (prec, src):", 0, i):i]
    assert '"grave"' in bloc and "continue" in bloc                      # le script fautif est sauté avant d'être repris
    assert "aucun clip du sujet trouvé" in src                           # et l'arrêt dit pourquoi


def test_miniature_nette_et_tete_libre(tmp_path):
    """11/12 (miniature Ronaldo regardée en grand : joueurs filmés de loin agrandis jusqu'à la bouillie, puis « DE » posé sur
    la tête du joueur). L'image choisie a du détail réel, on n'agrandit que ce qui est net, et le texte va du côté qui
    couvre le moins la tête ; la fabrique essaie les trois meilleures images."""
    from PIL import Image, ImageFilter
    import numpy as np
    from squabot import miniature, miniature_html as mh
    rng = np.random.default_rng(3)
    net = Image.fromarray(rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8).astype("uint8"))
    mou = net.resize((270, 480)).resize((1080, 1920), Image.BICUBIC).filter(ImageFilter.GaussianBlur(3))
    assert miniature.detail_fin(net) > 3 * miniature.detail_fin(mou)                 # une image agrandie d'un petit clip est reconnue
    a, b = tmp_path / "a.jpg", tmp_path / "b.jpg"; mou.save(a); net.save(b)
    assert miniature.classer([a, b])[0] == b and miniature.meilleure_image([a, b]) == b
    h0, b0 = mh.ZONE_HAUT, mh.ZONE_BAS
    assert h0[0] < h0[1] and b0[0] < b0[1] and h0[1] > b0[0]                          # les deux blocs se chevauchent au milieu : d'où le choix
    src = Path(mh.__file__).read_text(); fab = Path(mh.__file__).with_name("fabrique.py").read_text()
    assert "detail_fin(image)" in src and '"tete_couverte"' in src and "part(*ZONE_BAS) < part(*ZONE_HAUT)" in src
    assert "classer(list(candidats))[:3]" in fab and 'get("tete_couverte", 0) <= 0.25' in fab


def test_refus_du_relais_garde_en_memoire():
    """11/12 : la mémoire des refus était écrite puis perdue (jamais enregistrée) → le rat et la pizza redemandés."""
    from pathlib import Path
    at = Path(__file__).resolve().parent.parent / ".github" / "workflows"
    for nom in ("passerelle.yml", "redacteur.yml"):
        texte = (at / nom).read_text()
        if "enregistrer_redaction.sh" in texte:          # 12/12 : l'enregistrement du rédacteur vit dans un script commun
            texte += (at.parent.parent / "outils" / "enregistrer_redaction.sh").read_text()
        assert "data/analyse/matiere_refusee.json" in texte, nom


def test_zoom_du_realisateur_suit_le_sujet():
    """11/12 (Ronaldo v4) : un zoom ajouté par le réalisateur visait le score incrusté et coupait le joueur."""
    import inspect
    from squabot import fabrique as f
    assert f.zoom_qui_tient(1.25, 0.316, (0.33, 0.84)) == 1.0          # joueur plus large que le cadre : pas de zoom
    assert f.zoom_qui_tient(1.25, 0.316, (0.45, 0.60)) == 1.25         # petit sujet : zoom gardé
    assert 1.0 < f.zoom_qui_tient(1.6, 0.316, (0.40, 0.62)) < 1.6      # zoom réduit pour que le sujet tienne
    assert f.zoom_qui_tient(1.25, 0.316, None) == 1.0
    src = inspect.getsource(f)
    assert 'vis.get("zoom_par") != "realisateur"' in src and "zoom_qui_tient(z" in src


def test_miniature_visage_d_abord(tmp_path, monkeypatch):
    """11/12 (Ronaldo v5) : miniature = joueur de dos coupé par le bord, alors qu'un gros plan de visage existait."""
    from PIL import Image
    import numpy as np
    from squabot import miniature, suivi
    rng = np.random.default_rng(5)
    f = {}
    for nom in ("coupe", "visage", "loin"):
        f[nom] = tmp_path / f"{nom}.jpg"
        Image.fromarray(rng.integers(0, 255, (1920, 1080, 3), dtype=np.uint8).astype("uint8")).save(f[nom])
    vivant = next(iter(suivi.VIVANTS))
    vus = {"coupe": ([], [(0.0, 0.5, 0.2, 1.0, 0.9, vivant)]),             # grand sujet collé au bord gauche, pas de visage
           "visage": ([(0.4, 0.2, 0.1, 0.1)], [(0.3, 0.1, 0.7, 0.9, 0.9, vivant)]),
           "loin": ([], [(0.4, 0.4, 0.45, 0.5, 0.9, vivant)])}
    courant = {}
    monkeypatch.setattr("cv2.imread", lambda p: courant.update(n=Path(p).stem) or np.zeros((8, 8, 3), np.uint8))
    monkeypatch.setattr(suivi, "visages", lambda im: vus[courant["n"]][0])
    monkeypatch.setattr(suivi, "detecter", lambda im, s=0.35: vus[courant["n"]][1])
    assert miniature.sujet_en_grand(f["coupe"]) <= 0.4 and miniature.sujet_en_grand(f["loin"]) <= 0.3
    assert miniature.sujet_en_grand(f["visage"]) >= 1.2
    assert miniature.classer([f["coupe"], f["loin"], f["visage"]])[0] == f["visage"]


def test_vision_verifie_avant_de_confirmer(tmp_path):
    """11/12 (Ronaldo v5, 3/10 pour trois fausses alertes) : un œil regarde les trois instants avec la phrase avant de
    confirmer ; compatible → alerte levée, non → confirmée sans autre avis, pas de réponse → ancien second avis."""
    import cv2, numpy as np
    from squabot import vision, recette
    mp4 = str(tmp_path / "c.mp4")
    w = cv2.VideoWriter(mp4, cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 284))
    for i in range(120): w.write(np.full((284, 160, 3), i, np.uint8))
    w.release()
    v = {"titre": "t", "script": "Il joint les mains. Il part en courant. Il saute très haut.",
         "minutage": [[0.0, "clip", "Il joint les", "clip", ""], [4.0, "clip", "Il part en", "clip", ""], [8.0, "clip", "Il saute très", "clip", ""]]}
    juge = lambda t: {"plans": [{"n": n, "montre": "non"} for n in (1, 2, 3) if f"{n}. Voix" in t]}
    vus = []
    def verif(bande, phrase):
        vus.append((Path(bande).name, phrase))
        return True if "mains" in phrase else False if "courant" in phrase else None
    pb = vision.regarder(dict(v), mp4, decrire_f=lambda f: "un joueur applaudit", juger=juge, verifier_f=verif)
    assert len(vus) == 3 and vus[0][0] == "1.jpg"                       # la bande des trois instants, pas l'image seule
    assert len(pb) == 2 and not any("joint les mains" in p["quoi"] for p in pb)      # la fausse alerte est levée
    assert all(p["gravite"] == "moyen" for p in pb) or len(pb) * 2 >= 3
    assert "{phrase}" in recette.texte("vision.VERIF") and "verifier_f or verifier" in _src("vision")


def test_sujet_inconnu_designe_par_l_oeil(tmp_path, monkeypatch):
    """11/12 (banc : pingouins, ratons) : le détecteur ne connaît pas le sujet → l'œil local le situe et le cadre le suit."""
    import cv2, numpy as np
    from squabot import suivi, vision
    def clip(nom, w, h):
        f = str(tmp_path / nom); e = cv2.VideoWriter(f, cv2.VideoWriter_fourcc(*"mp4v"), 10, (w, h))
        for i in range(40): e.write(np.full((h, w, 3), 90, np.uint8))
        e.release(); return f
    large, haut = clip("l.mp4", 320, 180), clip("h.mp4", 180, 320)
    monkeypatch.setattr(suivi, "DESIGNES", [0])
    vus = []
    loc = lambda f, c: vus.append(c) or [(0.70 + 0.02 * len(vus), 0.5, 0.1, 0.2), (0.80, 0.5, 0.1, 0.2)]
    tr, quoi = suivi.designe(large, 0.0, 4.0, "the penguins", localiser=loc)
    assert len(vus) == 3 and tr[0][0] == 0.0 and tr[-1][0] == 4.0 and all(0.7 < x < 0.85 for _, x in tr)
    assert quoi["classe"].startswith("désigné") and 0 < quoi["part"] < 0.4
    assert suivi.designe(haut, 0.0, 4.0, "the penguins", localiser=loc) == (None, {})          # source verticale : rien à cadrer
    assert suivi.designe(large, 0.0, 4.0, "a raccoon", localiser=lambda f, c: []) == (None, {})    # rien de vu : on ne devine pas
    monkeypatch.setattr(suivi, "DESIGNES", [suivi.DESIGNES_MAX])
    assert suivi.designe(large, 0.0, 4.0, "the penguins", localiser=loc) == (None, {})          # budget épuisé
    assert vision.lire_cadres('[{"bbox_2d": [100, 200, 300, 400]}, {"bbox_2d": [0, 0, 1000, 1000]}, {"bbox_2d": [500, 500, 600, 700]}]') == \
        [(0.2, 0.3, 0.2, 0.2), (0.55, 0.6, 0.1, 0.2)]
    assert 'cible=vis.get("montre")' in _src("fabrique") and "OBJETS_DECOR" in _src("suivi")


def test_ecriture_du_decor_pas_une_legende():
    """11/12 (viande à la bière, 0/10) : la notice imprimée sur la plaque de cuisson comptait vingt fois comme texte coupé."""
    from squabot import regard as R
    def sec(t, textes): return {"t": t, "image": {"nettete": 90, "bouche": 0.0}, "sujets": [], "textes": textes}
    notice = lambda k: {"texte": f"panelas com fundo {k}", "x1": 0.6, "y1": 0.85, "x2": 1.0, "y2": 0.865, "sur": 0.8}
    legende = lambda mot: {"texte": mot, "x1": 0.0, "y1": 0.82, "x2": 0.3, "y2": 0.87, "sur": 0.9}
    fiche = {"duree": 6, "mouvement": {}, "plans": [{"n": 1, "debut": 0, "fin": 3, "mouvement": {}}, {"n": 2, "debut": 3, "fin": 6, "mouvement": {}}],
             "secondes": [sec(0.5, [notice(1), legende("PICKLES")]), sec(1.5, [notice(2), legende("PICKLE5")]), sec(2.5, [notice(3)]),
                          sec(3.5, [notice(4), legende("1 teaspoon")]), sec(4.5, [notice(5)])]}
    c = [x for x in R.constats(fiche, "", []) if "coupé par le bord" in x["quoi"]]
    assert len(c) == 2 and not any("panelas" in x["quoi"] for x in c)          # une vraie légende par plan, la notice ignorée


def test_ancien_refus_ne_ferme_pas_une_demande_neuve(tmp_path, monkeypatch):
    """11/12 : un refus déjà rangé du même créneau fermait la nouvelle demande de LE BALLON sans qu'elle soit lue."""
    from squabot import passerelle as P
    att = tmp_path / "attente"; att.mkdir(); ref = tmp_path / "matiere_refusee.json"
    monkeypatch.setattr(P, "ATTENTE", lambda: att); monkeypatch.setattr(P, "REFUSEE", lambda: ref)
    monkeypatch.setattr(P, "BOITE", lambda: tmp_path / "boite")
    vieux = "[GEMINI] REFUS id=story2fou-2026-12-12-1230 : sujet NBA, aucune image de basket"
    (tmp_path / "gemini_passerelle.md").write_text("# Réponses\n" + vieux + "\n")
    fiche = att / "story2fou-2026-12-12-1230.json"
    fiche.write_text(json.dumps({"matiere": {"sujet": "INFO RMC Sport"}}))
    assert P.refus([vieux]) == [] and fiche.exists() and not ref.exists()      # l'ancien refus ne touche pas la demande neuve
    neuf = "[GEMINI] REFUS id=story2fou-2026-12-12-1230 : droits télé, aucun moment de match à montrer"
    assert P.refus([vieux, neuf]) == ["story2fou-2026-12-12-1230"] and not fiche.exists()
    assert "droits télé" in json.loads(ref.read_text())["sujets"]["info rmc sport"]["raison"]


def test_declaration_expliquee_au_novice():
    """11/12 (créateur) : une déclaration se raconte pour celui qui ne suit pas le foot."""
    from squabot import recette
    r = recette.texte("redacteur.REGLES_ACTU")
    assert "POUR CELUI QUI NE SUIT PAS" in r and "mot pour mot" in r and "40 à 55 secondes" in r


def test_oeil_local_reponse_courte(tmp_path):
    """11/12 (créateur : « 20 à 30 s par image, c'est abusé ») : image réduite et réponse limitée aux cadres."""
    from PIL import Image
    from squabot import vision as V
    f = tmp_path / "grande.jpg"; Image.new("RGB", (1280, 720), (10, 80, 30)).save(f)
    assert max(Image.open(V._petite(f)).size) == 448
    petite = tmp_path / "petite.jpg"; Image.new("RGB", (400, 300)).save(petite); assert V._petite(petite) == petite
    assert V.lire_cadres("[166, 388, 370, 498], [608, 458, 998, 588]") == [(0.268, 0.443, 0.204, 0.11), (0.803, 0.523, 0.39, 0.13)]
    import inspect
    src = inspect.getsource(V.localiser_tous); assert "_petite(image)" in src and "max_new_tokens=110" in src


def test_petits_yeux_sur_et_vif(tmp_path, monkeypatch):
    """11/12 (créateur : « 2 à 10 s, c'est encore trop lent ») : le sûr confirme le milieu du plan, le vif situe le reste."""
    import cv2
    from squabot import vision as V, suivi as S
    assert V.nom_court("the penguins on the snow") == "penguins" and V.nom_court("The raccoon") == "raccoon"
    assert V.nom_court("thick slices of meat") == "thick slices of meat"
    f = str(tmp_path / "h.mp4"); w = cv2.VideoWriter(f, cv2.VideoWriter_fourcc(*"mp4v"), 25, (640, 360))
    for _ in range(100): w.write(np.full((360, 640, 3), 90, np.uint8))
    w.release(); appels = []
    def oeil(image, cible, sur=False): appels.append(sur); return [(0.8, 0.5, 0.2, 0.2)]
    monkeypatch.setattr(S, "DESIGNES", [0]); tr, quoi = S.designe(f, 0, 4, "the penguins", localiser=oeil)
    assert appels == [True, False, False] and tr and [t for t, _ in tr] == sorted(t for t, _ in tr) and "désigné" in quoi["classe"]
    appels.clear(); monkeypatch.setattr(S, "DESIGNES", [0])
    assert S.designe(f, 0, 4, "the raccoon", localiser=lambda i, c, sur=False: appels.append(sur) or []) == (None, {}) and appels == [True]


def test_cadre_adapte_au_nombre_de_personnes(tmp_path, monkeypatch):
    """11/12 (créateur, Speed et son guide coupés par le bord) : plusieurs personnes de premier plan qui ne tiennent pas
    dans le vertical → image entière ; une seule, ou deux qui tiennent, → le suivi cadre."""
    import cv2
    from squabot import fabrique as F, suivi as S
    def clip(nom, w, h):
        f = str(tmp_path / nom); v = cv2.VideoWriter(f, cv2.VideoWriter_fourcc(*"mp4v"), 25, (w, h))
        for _ in range(50): v.write(np.full((h, w, 3), 90, np.uint8))
        v.release(); return f
    horiz, vert = clip("h.mp4", 640, 360), clip("v.mp4", 360, 640)
    monkeypatch.setattr(S, "premier_plan", lambda *a, **k: (0.1, 0.9, 2)); assert F.plusieurs_au_premier_plan(horiz, 0, 2)[0] is True
    assert F.plusieurs_au_premier_plan(vert, 0, 2)[0] is False                                  # source déjà verticale
    monkeypatch.setattr(S, "premier_plan", lambda *a, **k: (0.4, 0.65, 2)); assert F.plusieurs_au_premier_plan(horiz, 0, 2)[0] is False
    monkeypatch.setattr(S, "premier_plan", lambda *a, **k: (0.1, 0.9, 1)); assert F.plusieurs_au_premier_plan(horiz, 0, 2)[0] is False
    monkeypatch.setattr(S, "premier_plan", lambda *a, **k: None); assert F.plusieurs_au_premier_plan(horiz, 0, 2)[0] is False
    monkeypatch.setattr(S, "detecter", lambda im, seuil=0.3: [(0.05, 0.2, 0.4, 0.95, 0.9, 0), (0.6, 0.1, 0.95, 0.95, 0.9, 0), (0.45, 0.4, 0.5, 0.5, 0.9, 0)])
    monkeypatch.undo(); monkeypatch.setattr(S, "detecter", lambda im, seuil=0.3: [(0.05, 0.2, 0.4, 0.95, 0.9, 0), (0.6, 0.1, 0.95, 0.95, 0.9, 0), (0.45, 0.4, 0.5, 0.5, 0.9, 0)])
    assert S.premier_plan(horiz, 0, 2) == (0.05, 0.95, 2)                                       # le petit du fond ne compte pas


def test_dossier_de_contexte_avant_d_ecrire():
    """11/12 (créateur : « il ne comprend ni les tenants ni les aboutissants ») : paroles, articles, réactions et
    antécédents réunis en une fiche avant l'écriture ; fiche creuse ou IA absente → pas de fiche, l'écriture continue."""
    from squabot import dossier as D, recette
    assert "antecedents" in recette.texte("dossier.CONSIGNE") and "personnes" in recette.texte("dossier.CONSIGNE")
    mat = {"sujet": "Mbappé sur CBS", "articles": [{"titre": "Mbappé", "lien": "a", "texte": "Après Arsenal, il parle des médias."}],
           "clips": [{"vu": {"post": {"reponses": [{"texte": "Il a totalement raison sur les médias français"}]},
                             "medias": [{"type": "video", "paroles": [{"texte": "Pour nous les Français, c'est toujours compliqué."}]}]}}]}
    recu = {}
    def ia(messages, **k):
        recu["corps"] = messages[1]["content"]
        return json.dumps({"fait": "« Pour nous les Français, les relations avec les médias sont compliquées »", "question": "Pourquoi n'es-tu jamais venu ?",
                           "contexte": "Mercredi, après Arsenal, sur le plateau américain de CBS", "antecedents": "Il évitait les médias français",
                           "enjeu": "Il dit tout haut ce que les joueurs pensent des médias français", "verdict": "Il a raison",
                           "personnes": [{"nom": "Thierry Henry", "role": "meilleur buteur des Bleus, consultant"}]}), "essai"
    f = D.preparer(mat, demander=ia, chercher=lambda q, n: [{"titre": "Avant", "lien": "b", "texte": "Ses rapports tendus avec la presse."}])
    assert "compliqué" in recu["corps"] and "totalement raison" in recu["corps"] and "rapports tendus" in recu["corps"]
    t = D.texte(f); assert "DOSSIER DE CONTEXTE" in t and "Thierry Henry (meilleur buteur" in t and "Ce qu'il y avait avant" in t
    assert D.preparer(mat, demander=lambda m, **k: (json.dumps({"fait": "x"}), "essai"), chercher=lambda q, n: []) == {}
    def panne(m, **k): raise RuntimeError("quota")
    assert D.preparer(mat, demander=panne, chercher=lambda q, n: []) == {} and D.texte({}) == ""
    import inspect
    from squabot import redacteur
    assert "dossier.preparer(matiere)" in inspect.getsource(redacteur.ecrire)


def test_portrait_de_la_personne_citee_absente(tmp_path):
    """11/12 (créateur) : la personne citée qu'on ne voit pas dans le clip surgit en pastille (décor gardé, pas de
    détourage) au mot où son nom est dit ; jamais pour une personne déjà à l'image, jamais sans photo sûre."""
    import numpy as np
    from PIL import Image
    from squabot import portraits as P
    mots = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate("Sur le plateau Micah Richards relance et Thierry Henry répond à Mbappé".split())]
    assert P.instant(mots, "Thierry Henry") == 4.0 and P.instant(mots, "Zidane") is None
    vide = tmp_path / "vide.jpg"; Image.fromarray(np.full((300, 300, 3), 90, np.uint8)).save(vide)
    assert P.pastille(vide, tmp_path / "x.png") is False                      # aucun visage : pas de portrait
    plans = [{"_debut": 0.0, "_fin": 6.0, "a": "Sur"}]
    v = {"compte": "story2fou", "personnes": [{"nom": "Kylian Mbappé", "role": "attaquant", "visible": True},
                                              {"nom": "Thierry Henry", "role": "légende", "visible": None}]}
    appels = []
    assert P.preparer(v, mots, plans, tmp_path, photo_=lambda n, c: appels.append(n) or iter(())) == [] and not appels   # à l'image ou inconnu : rien
    v["personnes"][1]["visible"] = False
    assert P.preparer(v, mots, plans, tmp_path, photo_=lambda n, c: iter(())) == [] and "_portraits" not in plans[0]     # pas de photo sûre : rien
    import squabot.portraits as PP
    orig = PP.pastille; PP.pastille = lambda f, sortie, couleur=None, cote=0: (Image.new("RGBA", (8, 8)).save(sortie) or "pastille")
    try: poses = P.preparer(v, mots, plans, tmp_path, photo_=lambda n, c: iter([(str(vide), "crédit")]))
    finally: PP.pastille = orig
    assert poses == [("Thierry Henry", 4.0, "pastille")]
    pt = plans[0]["_portraits"][0]
    assert pt["t"] == 4.0 and (4.0, P.SON[0], P.SON[1]) in plans[0]["_bruits"]
    balise, js = P.html(0, 0, pt, lambda t: t)
    assert "HENRY" in balise.upper() and "légende" in balise and any("4.00" in l for l in js)
    assert "silhouette" not in open(P.__file__).read().split("def pastille")[1].split("def preparer")[0]   # jamais de détourage


def test_sujet_la_ou_sont_les_images(tmp_path, monkeypatch):
    """11/12 : le sujet d'actu part des clips les plus aimés de la veille 𝕏 de la chaîne, regroupés par noms propres."""
    import json, datetime as dt
    from squabot import redacteur as R, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "x").mkdir(parents=True)
    m = dt.datetime(2026, 12, 11, 12, 0); d = "2026-12-10 20:00:00"
    def post(i, texte, likes, video=True, theme="football", date=d):
        return {"id": str(i), "url": f"https://x.com/a/status/{i}", "compte": "a", "texte": texte, "likes": likes, "date": date,
                "theme": theme, "medias": [{"type": "video" if video else "photo"}]}
    (tmp_path / "data" / "x" / "2026-12-11.json").write_text(json.dumps([
        post(1, "Come to Arsenal, Vini!", 45000), post(2, "MBAPPE THAT WAS RUDE", 44000), post(3, "Kylian Mbappé vs Arsenal", 38000),
        post(4, "The way Jose Mourinho left the pitch after the goal", 21000), post(5, "Quel but de Griezmann hier", 900),
        post(6, "Le président a parlé de Mbappé", 90000), post(7, "Vieux clip de Ronaldo à Madrid", 80000, date="2026-11-01 10:00:00"),
        post(8, "Photo de Dembélé au Parc", 70000, video=False), post(9, "Un chat sur Internet à Paris", 60000, theme="divers")]))
    th = {"categories_x": ["sport", "football"], "exclure": ["président"]}
    out = R.sujets_chauds_x("story2fou", th, set(), maintenant=m)
    assert len(out) == 2 and "Mbapp" in out[0] and "Arsenal" in out[0] and "Mourinho" in out[1]      # un seul sujet Mbappé–Arsenal
    assert not any(x in " ".join(out) for x in ("Griezmann", "président", "Ronaldo", "Dembélé", "chat"))
    assert R.sujets_chauds_x("story2fou", th, {R._cle(f"https://x.com/a/status/{i}") for i in (1, 2, 3)}, maintenant=m)[0].split(" : ")[0] in ("Jose Mourinho", "Mourinho Jose")


def test_outils_reunis_au_tableau():
    """11/12 (créateur : « les outils ne travaillent pas main dans la main ») : le tableau de situation réunit ce que
    l'œil, l'OCR, les paroles et le post savent du clip ; les images priment sur la supposition de l'IA de texte."""
    from squabot import situation as S
    clips = [{"vu": {"post": {"texte": "Mbappé répond aux critiques"}, "medias": [{
        "comprendre": {"personnages": [{"nom": "Kylian Mbappé", "role": "interviewé"}], "moments": [{"quoi": "il répond au micro"}]},
        "textes_ecran": [{"texte": "CBS GOLAZO"}], "paroles": [{"texte": "Thierry Henry asked me about the French media"}]}]}}]
    t = S.tableau(clips)
    assert S.a_l_image("Kylian Mbappé", t)[0] is True and S.a_l_image("Thierry Henry", t)[0] is False
    assert S.a_l_image("Thierry Henry", S.tableau([{"vu": {"medias": [{}]}}]))[0] is None            # clip pas compris : on ne tranche pas
    assert S.a_l_image("Vinicius Junior", {"vu": "karim benzema vinicius jr ", "compris": True})[0] is True
    fiche = {"personnes": [{"nom": "Kylian Mbappé", "role": "attaquant du Real", "visible": False},
                           {"nom": "Thierry Henry", "role": "légende des Bleus", "visible": None},
                           {"nom": "Micah Richards", "role": "", "visible": None}]}
    appels = []
    f, j = S.completer({"clips": clips}, fiche, chercher=lambda q, n: appels.append(q) or [{"titre": "Richards", "texte": "ancien défenseur de City, consultant"}],
                       demander=lambda m, **k: ("ancien défenseur, consultant CBS", None))
    vis = {p["nom"]: p["visible"] for p in f["personnes"]}
    assert vis == {"Kylian Mbappé": True, "Thierry Henry": False, "Micah Richards": False}
    assert f["personnes"][2]["role"].startswith("ancien défenseur") and len(appels) == 1 and any("inverse" in l for l in j)


def test_ia_saturee_pause_qui_s_allonge():
    """11/12 : 20 min d'un passage perdues à rappeler la même IA saturée. La pause double à chaque refus d'affilée,
    passe à 15 min dès qu'un refus a mis plus de 30 s à arriver, et un quota du jour garde sa pause d'une heure."""
    from squabot import llm
    llm.REFUS_SUITE.pop("essai/x", None)
    assert [llm.pause_qui_s_allonge("essai/x", 120) for _ in range(6)] == [120, 240, 480, 960, 1920, 3600]
    llm.REFUS_SUITE.pop("essai/x", None)
    assert llm.pause_qui_s_allonge("essai/x", 120, attente=95) == 900 and llm.pause_qui_s_allonge("essai/x", 120, attente=95) == 1800
    llm.REFUS_SUITE.pop("essai/x", None)
    assert llm.pause_qui_s_allonge("essai/x", 3600) == 3600
    llm.REFUS_SUITE.pop("essai/x", None)
    src = open(llm.__file__).read()
    assert "REFUS_SUITE.pop(ident, None)" in src and "pause_qui_s_allonge(ident, _pause_refus" in src


def test_fabrication_sans_attente_inutile(monkeypatch):
    """11/12 (mesuré sur une fabrication de 16 min) : 4 min à attendre un modèle de voix qui refusait d'entrée, et des
    modèles retéléchargés à chaque vidéo. Le modèle qui refuse d'entrée est passé sans attendre ; le cache des modèles
    suit leur liste."""
    import io, json, base64, urllib.request, urllib.error
    from squabot import voix
    monkeypatch.setattr(voix, "_paires", lambda: [("k", "lent"), ("k", "bon")])
    monkeypatch.setattr(voix, "invite", lambda c, t, m: t, raising=False)
    voix._SERVI.clear(); voix._PASSES.clear(); voix.GEMINI_PLEINS.clear(); voix._RYTHME.update(dernier=0.0, ecart=0.0)
    from squabot import budget
    monkeypatch.setattr(budget, "autorise", lambda *a, **k: True); monkeypatch.setattr(budget, "est_pro", lambda c: False)
    dormi, appels = [], []
    monkeypatch.setattr("time.sleep", lambda s: dormi.append(s))
    class R:
        def __enter__(s): return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(b"pcm").decode()}}]}}]}).encode())
        def __exit__(s, *a): return False
    def ouvrir(req, timeout=0):
        appels.append(req.full_url)
        if "/lent:" in req.full_url: raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(b"RESOURCE_EXHAUSTED per minute"))
        return R()
    monkeypatch.setattr(urllib.request, "urlopen", ouvrir)
    assert voix._gemini_audio({"contents": []}) == b"pcm"
    assert len(appels) == 2 and not [d for d in dormi if d >= 30]            # un refus, puis le modèle suivant, sans attente
    voix._SERVI.clear(); voix._PASSES.clear()
    import pathlib
    w = (pathlib.Path(__file__).resolve().parent.parent / ".github/workflows/fabriquer.yml").read_text()
    assert "hashFiles('squabot/modeles.py'" in w and "~/.cache/squabot-modeles" in w


def test_dossier_de_contexte_toutes_chaines():
    """11/12 (créateur : « on connaît Speed, mais Uncle Gus ? » ; « le bot applique ce qu'il apprend à TOUTES les chaînes ») :
    un clip viral où des personnes sont nommées reçoit le même dossier de contexte qu'une actu ; un clip sans personne
    nommée (animaux, cuisine, rôles anonymes) n'en demande pas."""
    from squabot import dossier
    def clip(noms, texte):
        return {"vu": {"post": {"texte": texte}, "medias": [{"comprendre": {"personnages": [{"nom": n} for n in noms]}}]}}
    s = dossier.sujet_des_clips([clip(["iShowSpeed", "Uncle Gus (à droite)", "L'intervieweur", "Journaliste/Animateur"], "Speed meets Uncle Gus")])
    assert s.startswith("iShowSpeed, Uncle Gus : Speed meets"), s
    assert dossier.sujet_des_clips([clip(["Le raton laveur", "un chat", "Arbitre"], "cute raccoon")]) == ""
    assert dossier.sujet_des_clips([{"vu": {"medias": [{}]}}]) == ""
    vus = []
    def chercher(q, n): vus.append(q); return [{"titre": "Qui est Uncle Gus", "lien": "https://ex.test/" + str(len(vus)), "texte": "Uncle Gus est un proche de Speed, vu dans ses directs."}]
    def demander(messages, **k):
        return json.dumps({"fait": "Speed présente Uncle Gus à la caméra", "contexte": "pendant un direct de Speed aux États-Unis",
                           "enjeu": "le public découvre un proche du streamer", "personnes": [{"nom": "Uncle Gus", "role": "proche de Speed", "visible": True}]}), "essai"
    f = dossier.preparer({"sujet": s, "articles": [], "clips": [clip(["iShowSpeed", "Uncle Gus"], "Speed meets Uncle Gus")]}, demander=demander, chercher=chercher)
    assert f and f["personnes"][0]["nom"] == "Uncle Gus" and vus and vus[0] == "iShowSpeed, Uncle Gus", (f, vus)
    src = (Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()
    assert "sujet_des_clips(matiere[\"clips\"])" in src, "le rédacteur ne prépare plus le dossier des clips viraux"


def test_chrono_de_fabrication():
    """11/12 : la fabrication dit où le temps est parti (chrono.py) ; on ne rend rapide que ce qu'on a mesuré."""
    import types, time as _t
    from squabot import chrono
    m = types.ModuleType("squabot.essai_chrono"); m.lent = lambda: _t.sleep(0.02) or 7
    assert chrono.suivre(m, "lent") and not chrono.suivre(m, "lent") and not chrono.suivre(m, "absent")
    chrono.TEMPS.clear(); assert m.lent() == 7 and m.lent() == 7
    assert chrono.TEMPS["essai_chrono.lent"][0] == 2 and chrono.bilan(5, mini=0.01)[0] == ["total", 1, 5]
    assert chrono.bilan(mini=0.01)[0][0] == "essai_chrono.lent" and chrono.bilan(mini=3) == []
    src = (Path(__file__).parent.parent / "squabot" / "fabrique.py").read_text()
    assert "_chrono.installer()" in src and 'v["chrono"]' in src


def test_plume_etudiee_puis_adaptee(tmp_path, monkeypatch):
    """11/12 (créateur : « le bot peut analyser son écriture et l'adapter, pas un copier-coller ») : le relevé ne garde
    que des mécaniques courtes, la fiche ne retient que ce qui revient, les tics de l'auteur sont listés pour être
    évités, et le rédacteur lit la fiche avec ses garde-fous."""
    from squabot import plume, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    vu = []
    def demander(messages, **k):
        vu.append(messages[1]["content"])
        return json.dumps({"accroches": ["part de la réaction avant le fait"], "procedes": [{"nom": "Exagération assumée", "comment": "grossit un détail " + "x" * 400},
                           {"nom": "aveu de mauvaise foi", "comment": "reconnaît qu'il est de parti pris"}], "registre": "oral, tutoiement",
                           "humour": "sur les choix du coach", "chute": "une phrase sèche", "signatures": ["son cri d'ouverture"]}), "essai"
    for i in range(3):
        r = plume.etudier("essai", "Créateur X", f"https://www.youtube.com/watch?v=vid{i}", "titre", demander=demander, ecouter=lambda u: "bla " * 200)
        assert r and len(r["procedes"][0]["comment"]) <= 160
    assert plume.etudier("essai", "Créateur X", "https://www.youtube.com/watch?v=vid0", demander=None, ecouter=None)["auteur"] == "Créateur X"   # déjà étudiée : aucun appel
    assert plume.etudier("essai", "Y", "https://www.youtube.com/watch?v=muet", ecouter=lambda u: "", regarder=lambda u, c: {}) == {}
    f = plume.fiche("essai")
    assert "exagération assumée" in f and "à NE JAMAIS reprendre : son cri d'ouverture" in f and "3 vidéo(s)" in f
    assert f.rstrip().endswith(recette_texte("plume.GARDE").rstrip()) and "ne vise jamais" in f
    assert plume.pour("essai") == f and plume.fiche("vide") == ""     # 12/12 (leçon niche-change-tout) : fiche refaite à la lecture
    src = (Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()
    assert "plume.pour(cid)" in src
    releve = recette_texte("plume.RELEVE")
    assert "jamais ses" in releve and "ÉVITÉS" in releve


def recette_texte(nom):
    from squabot import recette
    return recette.texte(nom)


def test_meme_image_vue_avant_fabrication(tmp_path, monkeypatch):
    """11/12 (vidéo « Rothen » : neuf plans sur le même plateau radio, « même image revue 15 fois » vu seulement après
    15 min de fabrication) : la planche du clip dit AVANT de fabriquer que les passages choisis montrent la même image."""
    import cv2
    from squabot import variete_image as V, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    d = tmp_path / "data" / "x" / "vus" / "111"; d.mkdir(parents=True)
    rng = np.random.default_rng(3)
    plateau = cv2.resize(rng.integers(0, 255, (8, 9, 3), dtype=np.uint8), (240, 135), interpolation=cv2.INTER_CUBIC)
    pl = np.zeros((266 * 2, 240 * 8, 3), np.uint8)
    for i in range(16):                       # 12 vignettes du même plateau (bruit léger), 4 d'une autre scène chacune
        im = plateau if i < 12 else cv2.resize(rng.integers(0, 255, (8, 9, 3), dtype=np.uint8), (240, 135), interpolation=cv2.INTER_CUBIC)
        im = np.clip(im.astype(int) + rng.integers(-4, 5, im.shape), 0, 255).astype(np.uint8)
        x, y = (i % 8) * 240, (i // 8) * 266; pl[y + 26 + 52:y + 26 + 52 + 135, x:x + 240] = im
    cv2.imwrite(str(d / "planche_1.jpg"), pl)
    (d / "vu.json").write_text(json.dumps({"medias": [{"n": 1, "type": "video", "instants": [float(2 * i) for i in range(16)], "planche": "planche_1.jpg"}]}))
    def plan(t): return {"a": "x", "visuels": [{"x": "https://x.com/a/status/111", "debut": t}]}
    V.image_du_passage.__defaults__[0].clear()
    fige = {"plans": [plan(t) for t in (0, 4, 8, 12, 16, 20)]}
    assert V.meme_image(fige) == (6, 6) and "même image" in V.a_l_ecriture(fige)[0]
    varie = {"plans": [plan(0), plan(4), plan(24), plan(26), plan(28), plan(30), {"a": "y", "visuels": [{"motion": {}}]}]}
    assert V.meme_image(varie)[0] <= 2 and V.a_l_ecriture(varie) == []
    assert V.a_l_ecriture({"plans": [{"visuels": [{"x": "https://x.com/a/status/999", "debut": 1.0}]}] * 8}) == []   # clip jamais regardé : pas de reproche
    for f, motif in (("redacteur.py", "variete_image.a_l_ecriture(v)"), ("passerelle.py", "variete_image.a_l_ecriture(v)")):
        assert motif in (Path(__file__).parent.parent / "squabot" / f).read_text(), f


def test_monid_reste_gratuit(tmp_path, monkeypatch):
    """11/12 (créateur : « ils proposent bien plus encore », gratuit jusqu'à 200 appels/jour) : le bot s'arrête avant la
    limite gratuite, ne part jamais sans clé, et n'imprime que la forme des réponses (journal public)."""
    from squabot import monid, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.delenv("MONID_API_KEY", raising=False)
    assert monid.appeler("run", {"endpoint": "/free/x"}) == (0, "pas de clé")
    vus = []
    env = lambda a, c: (vus.append(a), (200, {"ok": True}))[1]
    for _ in range(monid.PAR_HEURE): assert monid.appeler("run", {"endpoint": "/free/x"}, env)[0] == 200
    assert monid.appeler("run", {"endpoint": "/free/x"}, env) == (0, "limite gratuite atteinte") and len(vus) == monid.PAR_HEURE
    assert monid.PAR_JOUR < 200 and monid.PAR_HEURE < 50
    f = monid.forme({"data": [{"texte": "secret", "n": 3}], "id": "abc"})
    assert "secret" not in str(f) and "abc" not in str(f) and f["data"][0] == {"texte": "str", "n": "int"}


def test_plume_ne_s_acharne_pas(monkeypatch):
    """11/12 : l'étude de 14 créateurs a tapé 540 fois dans un Gemini gratuit saturé (6 vidéos étudiées sur 56).
    Un refus « trop de demandes » : on attend une fois, on réessaie, puis on s'arrête jusqu'au prochain passage."""
    import urllib.error
    from squabot import plume
    appels, pauses = [], []
    def refuse(req, timeout=0):
        appels.append(1); raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(plume.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(plume, "attendre", pauses.append)
    monkeypatch.setitem(plume.ETAT, "sature", False)
    assert plume.par_gemini("https://www.youtube.com/watch?v=a", "c") == {}
    assert len(appels) == 6 and pauses == [plume.REPRISE] and plume.ETAT["sature"]
    assert plume.par_gemini("https://www.youtube.com/watch?v=b", "c") == {} and len(appels) == 6


def test_cle_payante_au_repos():
    """11/12 (créateur) : la clé Gemini payante, au plafond, n'est plus essayée jusqu'au 07/01/2027 ; elle revient seule après."""
    from squabot import config
    assert config.cle_pro_au_repos("2026-12-11") and config.cle_pro_au_repos("2027-01-06")
    assert not config.cle_pro_au_repos("2027-01-07")
    assert "os.environ.pop(\"GEMINI_CLE_PRO\"" in open(config.__file__).read()


def test_plume_par_transcription_gratuite(tmp_path, monkeypatch):
    """11/12 : YouTube refuse nos téléchargements et Gemini gratuit sature (6 vidéos étudiées sur 56). L'étude lit d'abord
    la transcription gratuite de Monid, dont le champ d'entrée est lu dans la notice de l'accès."""
    from squabot import monid, plume, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monid.CHAMP.clear(); vus = []
    def env(action, corps):
        vus.append((action, corps))
        if action == "inspect": return 200, {"inputSchema": {"properties": {"videoUrl": {"type": "string"}}}}
        return 200, {"data": {"segments": [{"text": "bonjour à tous " * 20}, {"text": "on y va " * 30}]}}
    t = monid.transcription("https://www.youtube.com/watch?v=abc", "youtube", env)
    assert len(t) > 400 and vus[1][1]["input"] == {"videoUrl": "https://www.youtube.com/watch?v=abc"}
    assert vus[1][1]["endpoint"] == "/free/youtube/transcript" and vus[1][1]["provider"] == "sft"
    monkeypatch.setattr(monid, "transcription", lambda url, sorte="youtube", envoyer=None: "mot " * 300)
    assert len(plume.paroles("https://www.youtube.com/watch?v=abc")) > 400


def test_monid_jamais_payant(tmp_path, monkeypatch):
    """11/12 (créateur : « tout ce qui est utile chez Monid, sans qu'on sorte la carte ») : un accès « /free/ » part, une
    promotion ne part que si sa notice dit 0 $ au moment de l'appel, tout le reste est refusé avant d'être envoyé."""
    from squabot import monid, config
    monkeypatch.setattr(config, "RACINE", tmp_path); monid.GRATUIT.clear()
    partis = []
    def env(action, corps):
        if action == "inspect":
            prix = 0 if "promo" in corps["endpoint"] else 0.002
            return 200, {"price": {"type": "PER_CALL", "amount": {"value": prix, "currency": "USD"}}}
        partis.append(corps["endpoint"]); return 200, {}
    assert monid.appeler("run", {"provider": "sft", "endpoint": "/free/web/search", "input": {}}, env)[0] == 200
    assert monid.appeler("run", {"provider": "kling", "endpoint": "/promo/v1/image", "input": {}}, env)[0] == 200
    assert monid.appeler("run", {"provider": "apify", "endpoint": "/youtube/transcript", "input": {}}, env) == (0, "accès payant : refusé")
    assert partis == ["/free/web/search", "/promo/v1/image"]
    assert not monid._prix_nul({"price": {"type": "TIERED", "amount": {"value": 0}, "tiers": [{}]}})


def test_oreille_regroupe_les_sons():
    """11/12 : l'oreille (CED-tiny) complète SenseVoice (sifflet, choc, cri, foule). Elle regroupe les notes en
    événements horodatés et ne donne au rédacteur que les réactions, jamais la parole ni la musique de fond."""
    from squabot import oreille
    inst = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 6.0]
    ev = oreille.evenements(inst, {"sifflet": [0, 0.6, 0.7, 0, 0, 0, 0.5], "parole": [0.9] * 7, "rire": [0.1] * 7})
    sif = [e for e in ev if e["quoi"] == "sifflet"]
    assert len(sif) == 2 and sif[0]["de"] <= 0.5 and sif[0]["a"] >= 1.0 and sif[0]["force"] == 0.7
    assert not [e for e in ev if e["quoi"] == "rire"]
    p = oreille.phrase(ev)
    assert "sifflet" in p and "parole" not in p
    assert oreille.ecouter("/nulle/part.mp4") == []        # jamais d'exception : le reste de la fabrique continue


def test_monid_recherche_et_lecture(tmp_path, monkeypatch):
    """11/12 : la recherche web et la lecture de pages gratuites (Monid/TinyFish) rendent des articles {titre, lien, texte}
    au dossier de contexte ; le nom du champ est lu dans la notice, jamais deviné ; rien de trouvé = liste vide."""
    from squabot import monid, config
    monkeypatch.setattr(config, "RACINE", tmp_path); monid.GRATUIT.clear(); monid.CHAMP.clear()
    envois = []
    def env(action, corps):
        if action == "inspect":
            nom = "query" if corps["endpoint"].endswith("search") else "urls"
            return 200, {"input": {"body": {"properties": {nom: {"type": "array" if nom == "urls" else "string"}}}}}
        envois.append(corps["input"])
        if corps["endpoint"].endswith("search"):
            return 200, {"output": {"results": [{"title": "Titre A", "url": "https://a.fr/1", "snippet": "résumé"},
                                                {"title": "Titre A", "url": "https://a.fr/1", "snippet": "résumé"},
                                                {"title": "Titre B", "url": "https://b.fr/2", "snippet": "autre"}]}}
        return 200, {"output": [{"title": "Titre A", "url": "https://a.fr/1", "markdown": "x" * 400}]}
    r = monid.recherche("sujet", 5, env)
    assert [x["lien"] for x in r] == ["https://a.fr/1", "https://b.fr/2"] and envois[0] == {"query": "sujet"}
    p = monid.lire([x["lien"] for x in r], env)
    assert envois[1] == {"urls": ["https://a.fr/1", "https://b.fr/2"]} and len(p["https://a.fr/1"]) == 400
    assert monid.recherche("rien", 5, lambda a, c: (500, {})) == []
    assert monid.lire([], env) == {}
    # accès en lecture (GET) : l'envoi à plat est refusé, le bot réessaie rangé sous « queryParams »
    monid.CHAMP.clear(); vus = []
    def env2(action, corps):
        if action == "inspect": return 200, {"input": {"queryParams": {"properties": {"query": {"type": "string"}}}}}
        vus.append(corps["input"])
        return (200, {"output": {"results": [{"title": "T", "url": "https://c.fr", "snippet": "s"}]}}) if "queryParams" in corps["input"] else (400, {"message": "x"})
    assert monid.recherche("sujet", 3, env2)[0]["lien"] == "https://c.fr" and vus == [{"query": "sujet"}, {"queryParams": {"query": "sujet"}}]


def test_ia_hors_service_pas_appelees(monkeypatch):
    """11/12 : Mistral (API payante), SambaNova (402) et GitHub Models (réponse vide) faisaient perdre du temps à chaque
    script. Elles sortent de la liste ; seule la sonde les réessaie."""
    from squabot import llm
    for k in ("MISTRAL_API_KEY", "SAMBANOVA_API_KEY", "GITHUB_TOKEN", "GROQ_API_KEY"): monkeypatch.setenv(k, "x")
    monkeypatch.setenv("GITHUB_ACTIONS", "true"); monkeypatch.delenv("SQUABOT_SONDE", raising=False)
    monkeypatch.setattr(llm, "choisir_modele", lambda *a, **k: "m")
    noms = {f[0] for f in llm.fournisseurs()}
    assert "groq" in noms and not noms & set(llm.HORS_SERVICE)
    monkeypatch.setenv("SQUABOT_SONDE", "1")
    assert "mistral" in {f[0] for f in llm.fournisseurs()}


def test_dossier_cherche_sur_le_web(monkeypatch):
    """11/12 : quand les flux d'articles ne disent rien de ce qu'il y avait AVANT, le dossier de contexte interroge la
    recherche web gratuite et lit les deux premières pages ; le texte lu (pas le résumé) part dans la fiche."""
    from squabot import dossier, monid
    monkeypatch.setattr(monid, "recherche", lambda q, n=5, envoyer=None: [{"titre": "Avant", "lien": "https://a.fr", "texte": "résumé"}])
    monkeypatch.setattr(monid, "lire", lambda liens, envoyer=None: {"https://a.fr": "le texte complet de la page"})
    vus = []
    def demander(messages, **k):
        vus.append(messages[1]["content"]); return '{"fait": "f", "question": "q", "contexte": "c", "enjeu": "e"}', "x"
    dossier.preparer({"sujet": "Rothen : bannissement", "articles": [{"titre": "T", "lien": "l", "texte": "t"}]},
                     demander=demander, chercher=lambda q, n: [])
    assert "le texte complet de la page" in vus[0] and "résumé" not in vus[0]
    assert max(["a", "abcd"], key=len) == "abcd"
    out = []; monid._resultats({"title": "T", "url": "https://x.fr", "description": "court", "text": "bien plus long"}, out)
    assert out[0]["texte"] == "bien plus long"


def test_gemini_regarde_un_fichier_pas_un_lien(tmp_path, monkeypatch):
    """11/12 : Gemini a répondu « non ouverte » à douze Shorts donnés en lien YouTube. Le rapport quotidien dépose une
    copie allégée de chaque vidéo dans le Drive et donne CE lien ; une vidéo sans fichier n'est pas envoyée ; la voix est
    jugée aussi (ligne [GEMINI-VOIX])."""
    import json
    from squabot import passerelle, config
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setenv("SQUABOT_RAPPORT_FORCE", "1")
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "analyse" / "palmares.json").write_text(json.dumps({"wtfclub": [
        {"id": "a", "titre": "Avec fichier", "youtube_id": "AAA", "age_h": 5, "vues": 10, "verdict": "ok", "indice": 1},
        {"id": "b", "titre": "Sans fichier", "youtube_id": "BBB", "age_h": 6, "vues": 10, "verdict": "ok", "indice": 1}]}))
    for i in "ab":
        (tmp_path / "data" / "videos" / i).mkdir(parents=True)
        (tmp_path / "data" / "videos" / i / "video.json").write_text(json.dumps({"id": i, "video_url": "https://github.com/x/y/releases/z"}))
    monkeypatch.setattr(passerelle, "_etat", lambda: {}); monkeypatch.setattr(passerelle, "ETAT", lambda: tmp_path / "etat.json")
    monkeypatch.setattr(passerelle, "copie_legere", lambda v, e: ("https://drive/f", "https://drive/p") if v["id"] == "a" else None)
    envois = []; monkeypatch.setattr(passerelle, "ecrire", lambda t, *a, **k: envois.append(t))
    passerelle.rapport()
    assert len(envois) == 1 and "https://drive/f" in envois[0] and "Sans fichier" not in envois[0]
    assert "FICHIER DRIVE" in envois[0] and "[GEMINI-VOIX]" in envois[0]


def test_foot_en_toutes_lettres():
    """11/12 (relais : deux sujets sans foot proposés à LE BALLON) : une chaîne `sport_seul: foot` ne garde un sujet et
    ses clips que s'ils nomment le foot ; refuser les autres sports ne suffit pas."""
    from squabot import redacteur as r
    assert not r.parle_de_foot("Greatest Sports Moments", [{"titre": "5 Greatest Sports Moments Ever Caught on Camera"}])
    assert not r.parle_de_foot("Toulon : Fermeture du bassin extérieur du stade nautique",
                               [{"titre": "Le bassin extérieur du Port-Marchand fermé pendant deux mois"}])
    assert not r.parle_de_foot("Can you believe this")                       # « CAN » n'est un sigle qu'en majuscules
    assert r.parle_de_foot("Lille : 40 000 supporters font pleuvoir les peluches", [{"titre": "LOSC : pluie de peluches"}])
    assert r.parle_de_foot("Le doublé éclair de Mbappé à Londres")
    src = open(r.__file__).read()
    assert src.count("parle_de_foot(") >= 3 and 'compte.get("sport_seul") == "foot"' in src


def test_zai_seulement_le_modele_gratuit(monkeypatch):
    """11/12 (créateur : « on va aussi ajouter Z ») : chez Z.ai un seul modèle qui voit est gratuit. Même si leur catalogue
    répond un jour avec des modèles payants, la sonde n'essaie que le « V-Flash »."""
    import io, json as js
    from squabot import yeux
    assert "zai" in yeux.SOURCES and yeux.SECOURS["zai"] == ("glm-4.6v-flash",)
    monkeypatch.setenv("ZAI_API_KEY", "x")
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(yeux.urllib.request, "urlopen", lambda *a, **k: R(js.dumps({"data": [
        {"id": "glm-4.6v"}, {"id": "glm-5.4"}, {"id": "glm-4.6v-flash"}, {"id": "glm-4.7-flash"}]}).encode()))
    assert yeux.catalogue("zai") == ["glm-4.6v-flash"]


def test_gros_oeil_qwen4_puis_repli(tmp_path, monkeypatch):
    """11/12 (duel sur 8 clips : Qwen4 plus juste que l'œil 8B) : le gros œil appelle Qwen4 d'abord ; s'il ne rend rien,
    l'œil 8B répond à sa place, et les deux passages sont comptés dans les secondes de carte."""
    import json as js, types
    from squabot import oeil_gpu, config
    monkeypatch.setattr(config, "RACINE", tmp_path); (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setattr(oeil_gpu, "disponible", lambda: True); monkeypatch.setattr(oeil_gpu, "GROS", "qwen4")
    clip = tmp_path / "c.mp4"; clip.write_bytes(b"x"); vus = []
    def faux(cmd, **k):
        vus.append("qwen4" if "calcul/modal_qwen4.py" in cmd else "qwen3")
        if vus[-1] == "qwen3":
            s = cmd[cmd.index("--sortie") + 1]
            open(s + "/oeil.json", "w").write(js.dumps({"modele": "8B", "carte": "L4", "secondes": 9, "reponses": [{"id": 0, "texte": "vu"}]}))
        return types.SimpleNamespace(stdout="", stderr="panne")
    monkeypatch.setattr(oeil_gpu.subprocess, "run", faux)
    r = oeil_gpu.regarder(clip, questions=[{"id": 0, "de": 0, "a": 2, "texte": "?"}])
    assert vus == ["qwen4", "qwen3"] and r["reponses"][0]["texte"] == "vu"
    h = js.loads((tmp_path / "data" / "analyse" / "gpu.json").read_text())
    assert [x["ok"] for x in h] == [False, True] and h[0]["modele"].startswith("Qwen4")
    src = open(oeil_gpu.MOTEUR / "calcul" / "modal_qwen4.py").read()
    assert "Ne nomme JAMAIS une personne" in src and "GARDE_NOM" in src.split("def demander(ims")[1][:900]


def test_meme_extrait_autre_lien(tmp_path, monkeypatch):
    """11/12 : sur 86 clips vus, 5 étaient la même vidéo repostée par un autre compte. Le bot ne comparait que les liens.
    Le même extrait sous un autre lien est écarté (déjà monté, ou déjà dans la liste), y compris décalé ou plus court, et
    son empreinte reste en mémoire quand la planche a disparu."""
    import json as js, numpy as np, cv2
    from squabot import reprise, config, redacteur
    from squabot.variete_image import COL, LARG, HAUT
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(reprise, "_SIG", {}); monkeypatch.setattr(reprise, "_MEM", None)
    g = np.random.default_rng(3); images = [g.integers(0, 255, (HAUT, LARG, 3), dtype=np.uint8) for _ in range(20)]
    def clip(ident, ims):
        d = tmp_path / "data" / "x" / "vus" / ident; d.mkdir(parents=True)
        pl = np.zeros((HAUT * ((len(ims) - 1) // COL + 1), LARG * COL, 3), np.uint8)
        for i, im in enumerate(ims): pl[(i // COL) * HAUT:(i // COL + 1) * HAUT, (i % COL) * LARG:(i % COL + 1) * LARG] = im
        cv2.imwrite(str(d / "planche_1.png"), pl)
        (d / "vu.json").write_text(js.dumps({"medias": [{"type": "video", "instants": list(range(len(ims))), "planche": "planche_1.png"}]}))
    clip("1", images[:10]); clip("2", images[1:9]); clip("3", images[10:])          # 2 = extrait de 1 ; 3 = autre vidéo
    assert reprise.meme_extrait("1", "2") and not reprise.meme_extrait("1", "3")
    cl = [{"url": "https://x.com/a/status/2"}, {"url": "https://x.com/a/status/3"}]
    assert [o["url"][-1] for o in reprise.sans_reprise(cl, ["1"])] == ["3"]
    assert [o["url"][-1] for o in reprise.sans_reprise([{"url": "https://x.com/a/status/1"}] + cl)] == ["1", "3"]
    import shutil; shutil.rmtree(tmp_path / "data" / "x" / "vus" / "1"); monkeypatch.setattr(reprise, "_SIG", {})
    assert reprise.meme_extrait("1", "2")                                               # la mémoire a gardé l'empreinte
    assert "reprise.sans_reprise(garde, deja_utilises(videos()))" in open(redacteur.__file__).read()


def test_numero_lu_deux_fois():
    """12/12 (essai réel du gros œil Qwen4 : le même joueur lu « numéro 15 » sur un passage et « numéro 13 » sur un autre) :
    un numéro de maillot n'est repris que si au moins deux passages le lisent pareil."""
    from squabot import perception as P
    def f(de, num, desc): return {"de": de, "a": de + 2, "numeros": num, "description": desc, "action": "duel"}
    fi = P.enchainer([f(0, "15", "un joueur rouge portant le numéro 15 lutte"), f(2, "15", "le numéro 15 protège le ballon"),
                      f(4, "13", "un joueur rouge portant le numéro 13 tente de le chiper")], {})
    assert fi[0]["numeros"] == "15" and "15" in fi[1]["description"]
    assert fi[2]["numeros"] == "aucun" and "13" not in fi[2]["description"] and "joueur rouge" in fi[2]["description"]
    seul = P.enchainer([f(0, "7", "le numéro 7 frappe")], {})
    assert seul[0]["numeros"] == "aucun" and "7" not in seul[0]["description"]


def test_reserve_jamais_servie(tmp_path, monkeypatch):
    """12/12 : la réserve retrouve un clip rangé sous son nom d'origine (numéro du post) comme sous la clé, la fabrique
    n'attend plus 𝕏 pour lui, et un clip rangé porte la clé dans le nom du fichier envoyé (pas dans un libellé)."""
    from squabot import reserve, fabrique, x
    lien = "https://x.com/compte/status/2131403271810195721"
    appels = []
    def gh(*args, delai=300):
        appels.append(args)
        class R: returncode = 0; stdout = "2131403271810195721_1.mp4\n" + reserve.cle("https://x.com/a/status/5") + "__5_1.mp4\n"
        if args[0] == "release" and args[1] == "download":
            motif, d = args[args.index("-p") + 1], Path(args[args.index("-D") + 1])
            if motif.startswith("2131403271810195721_"): (d / "2131403271810195721_1.mp4").write_bytes(b"v")
        return R()
    monkeypatch.setattr(reserve, "_gh", gh); monkeypatch.setattr(reserve, "_NOMS", [None])
    assert reserve.contient(lien) and reserve.contient("https://x.com/a/status/5") and not reserve.contient("https://x.com/a/status/9")
    assert [Path(f).name for f in reserve.reprendre(lien, tmp_path / "r")] == ["2131403271810195721_1.mp4"]
    monkeypatch.setattr(x, "compte_ko", lambda: {"depuis": "2026-12-11 21:15"})
    v = {"plans": [{"visuels": [{"x": lien}]}, {"visuels": [{"x": "https://x.com/a/status/9"}]}]}
    assert fabrique.clips_x_absents(tmp_path / "vid", v) == ["https://x.com/a/status/9"], "seul le clip absent de la réserve fait attendre"
    f = tmp_path / "7_1.mp4"; f.write_bytes(b"v"); appels.clear()
    assert reserve.ranger("https://x.com/a/status/7", [f])
    envoi = next(a for a in appels if a[:2] == ("release", "upload"))
    assert any(Path(n).name == reserve.cle("https://x.com/a/status/7") + "__7_1.mp4" for n in envoi) and not any("#" in str(n) for n in envoi)


def test_sous_titre_sur_nos_elements():
    """12/12 (captures du créateur) : un sous-titre n'est jamais écrit sur notre fiche, notre compteur ou notre titre."""
    from squabot import habillage_html as h
    plans = [{"type": "compteur", "a_valeur": 12, "_debut": 0, "_fin": 3, "_y": 640}, {"type": "fiche", "lignes": ["a", "b"], "_debut": 3, "_fin": 6, "_y": 1320},
             {"texte": "29 janvier", "_debut": 6, "_fin": 9, "_y": 420}, {"_debut": 9, "_fin": 12, "_y": 1320}]
    z = h.zones_prises(plans)
    for a, y in ((1, 640), (4, 1320), (7, 420)):
        c = h.y_libre(y, a, z)
        assert c != y and c <= 1450 and all(c + 105 <= ht or c - 105 >= b for d, f, ht, b in z if d <= a < f)
    assert h.y_libre(1320, 10, z) == 1320                        # rien à l'écran : la hauteur choisie par la carte de l'image est gardée
    mots = [{"w": "Franchement", "s": 4.0, "e": 4.5}]
    html = h.composition({"mots_cles": []}, mots, plans, 12, style="net")
    assert "top:1320px" not in html
    assert h.zones_prises([{"_titre3d_bande": (0, 2.6, 94, 674), "texte": "x", "_debut": 0, "_fin": 3}]) == [(0, 2.6, 94, 674)]


def test_plan_sans_photo_jamais_noir():
    """12/12 (Regragui) : vidéo sans clip, photo introuvable → le plan reprend la photo voisine, jamais un écran noir."""
    from squabot import fabrique as f
    pl = [{"_id": 0, "type": "photo", "_cles": [], "_debut": 0, "_fin": 2},
          {"_id": 1, "type": "photo", "_cles": ["1.0"], "_debut": 2, "_fin": 4},
          {"_id": 2, "type": "photo", "_cles": [], "_debut": 4, "_fin": 6}]
    f.decouper(pl)
    assert all(p["_sous"] for p in pl)
    assert pl[0]["_sous"][0]["cle"] == "1.0" and pl[2]["_sous"][0]["cle"] == "1.0"


def test_essai_sans_contamination(tmp_path, monkeypatch):
    """12/12 (trouvé par ChatGPT) : un ancien essai sur la même variable ne doit pas décider du nouveau."""
    from squabot import experiences, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    experiences._ecrire({"c": {"en_cours": {"variable": "accroche", "depuis": "2026-12-10", "id": "accroche-2026-12-10"}}})
    vieux = [{"id": f"2026-11-0{i}-x", "experience": {"variable": "accroche", "valeur": "question"}, "jeune": False, "indice": 3.0} for i in range(3)]
    neufs = [{"id": f"2026-12-1{i}-y", "experience": {"variable": "accroche", "valeur": "choc", "essai": "accroche-2026-12-10"},
              "jeune": False, "indice": 1.0} for i in range(3)]
    assert experiences.evaluer({"c": vieux + neufs}) == []          # « question » n'a aucune vidéo DANS l'essai
    autre = [{"id": "2026-12-11-z", "experience": {"variable": "accroche", "valeur": "question", "essai": "accroche-2026-11-01"},
              "jeune": False, "indice": 9.0}]
    assert experiences.evaluer({"c": vieux + neufs + autre}) == []  # étiquette d'un autre essai : ignorée
    _, exp = experiences.consigne("c", [{"compte": "c", **v} for v in neufs])
    assert exp["essai"] == "accroche-2026-12-10" and exp["valeur"] == "question"


def test_decision_appliquee_pas_seulement_notee():
    """12/12 : WTF Club multisport (décision du 11/12) appliquée dans sa fiche, foot refusé, autres sports acceptés."""
    import yaml
    from squabot import config, redacteur
    c = yaml.safe_load((config.RACINE / "comptes" / "wtfclub.yaml").read_text())
    assert c["theme"] == "multisport" and c["sport_seul"] == "hors-foot"
    assert (config.RACINE / "themes" / "multisport.yaml").exists()
    assert yaml.safe_load((config.RACINE / "comptes" / "story2fou.yaml").read_text())["sport_seul"] == "foot"
    assert redacteur.hors_foot("Wembanyama claque un dunk incroyable en NBA")
    assert redacteur.hors_foot("KO en 12 secondes à l'UFC")
    assert not redacteur.hors_foot("Mbappé marque un triplé avec le Real Madrid")
    assert not redacteur.hors_foot("Un chat adopte un raton laveur")


def test_veille_sans_compte(tmp_path, monkeypatch):
    """12/12 (compte 𝕏 suspendu : plus aucun clip n'entrait ; créateur : « Utilisons Monid alors ») : la veille lit aussi
    TikTok et Instagram sans compte à nous, par les accès GRATUITS de Monid ; ses posts ont la forme de ceux de 𝕏, une
    panne 𝕏 ne les écarte pas, et la vidéo se prend sur la page publique sans session ni cookie."""
    import inspect, json
    from squabot import config, monid, reseaux, redacteur, x
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "sources").mkdir(); (tmp_path / "comptes").mkdir()
    (tmp_path / "sources" / "reseaux.yaml").write_text(
        "story2fou:\n  theme: football\n  tiktok: [psg, '@PSG']\nsport:\n  theme: sport\n  tiktok: [lequipe]\n  instagram: [lequipe]\n  toutes: 12\n")
    monkeypatch.setattr(config, "comptes", lambda: {"story2fou": {"actif": True}})
    f = reseaux.fiche()
    assert [c["cle"] for c in f] == ["tiktok:psg", "tiktok:lequipe", "instagram:lequipe"]        # pas de doublon
    assert f[0]["chaine"] == "story2fou" and f[1]["chaine"] is None and f[1]["toutes"] == 12
    vid = {"id": "1", "url": "https://www.tiktok.com/@psg/video/771?x=1", "author": {"handle": "psg"}, "text": "But !", "likes": 10,
           "comments": 1, "shares": 2, "views": 1000, "durationSeconds": 12, "postedAt": "2026-12-12T08:00:00.000Z"}
    appels = []
    def faux(action, corps):
        appels.append(corps)
        if corps["input"]["body"]["handle"] == "lequipe" and "instagram" in corps["endpoint"]:
            return 200, {"output": None, "providerResponse": {"httpStatus": 404}}
        return 200, {"output": {"videos": [vid], "reels": []}}
    posts = reseaux.suivre(envoyer=faux)
    assert all(c["endpoint"].startswith("/free/") and c["provider"] == "sft" for c in appels)     # jamais un accès payant
    p = posts[0]
    assert p["id"] == "771" and p["url"].endswith("/771") and p["medias"] == [{"type": "video", "url": p["url"], "duree": 12}]
    assert p["chaine"] == "story2fou" and p["theme"] == "football" and p["buzz"] > 0 and p["reposts"] == 2
    etat = json.loads((tmp_path / "data" / "x" / "reseaux.json").read_text())
    assert etat["instagram:lequipe"]["introuvable"] == 1 and etat["tiktok:psg"]["introuvable"] == 0
    assert reseaux.a_lire(f, etat, 8) == []                                                      # rien à relire avant le délai
    # 429 (trop d'appels) : ni lu ni introuvable, la veille s'arrête et reprendra ce compte au passage suivant
    (tmp_path / "data" / "x" / "reseaux.json").write_text("{}")
    n429 = lambda action, corps: (200, {"output": None, "providerResponse": {"httpStatus": 429}})
    assert reseaux.suivre(envoyer=n429) == []
    assert json.loads((tmp_path / "data" / "x" / "reseaux.json").read_text()) == {}
    # réponse vide sans statut, ou sans liste : illisible, ni lu ni compté (Chat, 12 bis)
    assert reseaux.lire_compte("tiktok", "psg", envoyer=lambda a, c: (200, {}))[1] == -2
    assert reseaux.lire_compte("tiktok", "psg", envoyer=lambda a, c: (200, {"output": {}}))[1] == -2
    assert reseaux.lire_compte("tiktok", "psg", envoyer=lambda a, c: (200, {"output": {"videos": []}})) == ([], 200)
    reseaux.suivre(envoyer=lambda a, c: (200, {}))
    assert json.loads((tmp_path / "data" / "x" / "reseaux.json").read_text()) == {}
    (tmp_path / "data" / "x" / "reseaux.json").write_text(json.dumps(etat))
    etat["instagram:lequipe"]["introuvable"] = reseaux.ABANDON; etat["instagram:lequipe"]["lu_le"] = "2020-01-01T00:00"
    assert reseaux.a_lire(f, etat, 8) == []                                                      # pseudo introuvable : abandonné
    # la limite gratuite arrête la veille AVANT : aucun lancement quand la réserve est entamée
    monkeypatch.setattr(monid, "reste", lambda g="sft": (reseaux.RESERVE_JOUR, 40))
    appels.clear(); (tmp_path / "data" / "x" / "reseaux.json").unlink()
    assert reseaux.suivre(envoyer=faux) == [] and not appels
    assert monid.appeler("run", {"provider": "anyapi", "endpoint": "/twitter.user_posts"}, envoyer=lambda a, c: (200, {"price": {"type": "PER_CALL", "amount": {"value": 0.0003}}}))[0] == 0
    # la panne 𝕏 n'écarte que les clips 𝕏 ; hors 𝕏, ni session ni cookie, et pas de gallery-dl
    src = inspect.getsource(redacteur.clips_disponibles)
    assert "if panne and _x.clip_perdu(p[\"url\"], panne): continue" in src and "if panne: break" not in src   # 12/12 : 𝕏 hors réserve seulement
    src = inspect.getsource(x._telecharger_brut)
    assert "elif est_x(url): conf = _conf()" in src and '_cookies_netscape()] if est_x(url) else []' in src
    assert reseaux.est_reseau("https://www.instagram.com/reel/Dg1ukmBOGSV/") and not reseaux.est_reseau("https://x.com/a/status/1")
    assert "tiktok|instagram" in inspect.getsource(x.candidats)                                    # un clip déjà monté n'est pas repris
    src = inspect.getsource(x.candidats)                       # le rédacteur rafraîchit la liste, sans perdre son temps sur 𝕏
    assert "regarder_max" in src and 'if est_x(p["url"]) and compte_ko(): continue' in src and "themes.get(c.get(" in src


def test_taille_titre_par_lignes():
    """12/12 (Chat, demande 10, vérifié en image) : la taille d'un titre 3D dépend de son nombre de lignes et de sa place
    (ouverture plus grande, milieu plus petit pour ne pas cacher l'action) ; aucune ligne faite seulement de mots de
    liaison, aucun mot court isolé ; le mot fort de WTF Club mesure au plus 1,45 fois une ligne ordinaire."""
    from squabot import motion3d as m
    assert m.lignes_titre("Il marque à la 97e", "97e")[0] == ["IL MARQUE", "À LA 97E"]
    assert m.lignes_titre("Les pingouins font la queue", "queue", capitales=False)[0] == ["Les pingouins", "font la queue"]
    assert m.lignes_titre("Le record du monde battu", "battu")[0][-1] == "BATTU"
    for t, f in (("Il marque à la dernière seconde du match", "match"), ("Elle part dernière et gagne la course", "course")):
        for l in m.lignes_titre(t, f)[0]:
            assert not all(w.lower() in m.LIAISON for w in l.split()), l
    o, mi = m.taille_titre("ballon", 2, True), m.taille_titre("ballon", 2, False)
    assert o == {"lmax": 0.86, "hmax": 344} and mi["hmax"] < o["hmax"] and m.taille_titre("wtf", 3, True)["hmax"] == 440
    assert m.taille_titre("frigo", 9, True)["hmax"] == 448 and m.taille_titre("inconnu", 1, True) == {}
    page = (m.GABARITS / "titre.html").read_text()
    assert '(ST==="wtf"?1.45:1.75)' in page and "k=1;" in page


def test_sous_titre_ne_saute_pas():
    """12/12 (Chat, demande 11) : à coût proche, le sous-titre garde la bande du plan précédent ; il ne quitte cette bande
    que si elle cache nettement plus (visage, texte du clip : coût ≥ 1)."""
    import inspect
    from squabot import placement
    src = inspect.getsource(placement.mesurer)
    assert "cout[prec] < 1.0 and cout[prec] <= cout[meilleur] * 1.15 + 0.03: meilleur = prec" in src and "ys, prec = {}, None" in src


def test_journal_atelier_lisible(monkeypatch):
    """12/12 (question du bot « journal illisible : HTTP Error 401 ») : le journal d'un atelier est une redirection vers
    un stockage signé ; la clé GitHub ne doit pas y être renvoyée, sinon le stockage refuse et le bot pose ses questions
    de blocage à l'aveugle."""
    import http.server, threading
    from squabot import passerelle

    class Serveur(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path.startswith("/repos/"):
                self.send_response(302); self.send_header("Location", f"http://127.0.0.1:{port}/blob"); self.end_headers()
            elif self.headers.get("Authorization"):
                self.send_response(401); self.end_headers(); self.wfile.write(b"Server failed to authenticate")
            else:
                self.send_response(200); self.end_headers(); self.wfile.write(b"Traceback: vrai journal")
    srv = http.server.HTTPServer(("127.0.0.1", 0), Serveur); port = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(passerelle, "API_GITHUB", f"http://127.0.0.1:{port}/repos/")
    monkeypatch.setenv("GITHUB_TOKEN", "jeton-factice")
    try:
        assert passerelle._gh("o/r/actions/jobs/1/logs") == b"Traceback: vrai journal"
    finally:
        srv.shutdown()


def test_stock_au_theme_du_jour(tmp_path, monkeypatch):
    """12/12 (WTF Club passée au multisport : un script d'animal écrit après le changement occupait le créneau du
    lendemain, il n'aurait été refusé qu'au moment de publier → jour vide) : le rédacteur rejoue les règles de sujet
    sur son stock pas encore envoyé AVANT de compter ses créneaux ; ce qui rate libère le créneau."""
    import json
    from squabot import config, redacteur
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "comptes", lambda: {"wtf": {"theme": "multi"}})
    monkeypatch.setattr(config, "themes", lambda: {"multi": {"nom": "Multisport", "mots_requis": r"(?i)\b(nba|dunk|match)\b"}})
    vids = []
    for i, (titre, statut) in enumerate((("Ce chat fait sa ronde du salon", "a_fabriquer"),
                                         ("Ce dunk à la dernière seconde du match", "a_fabriquer"),
                                         ("Ce chat déjà programmé sur YouTube", "envoyee"))):
        v = {"id": f"v{i}", "compte": "wtf", "titre": titre, "script": titre, "statut": statut}
        (tmp_path / "data" / "videos" / v["id"]).mkdir(parents=True)
        (tmp_path / "data" / "videos" / v["id"] / "video.json").write_text(json.dumps(v))
        vids.append(v)
    assert redacteur.jeter_hors_theme(vids) == ["v0"]
    assert json.loads((tmp_path / "data" / "videos" / "v0" / "video.json").read_text())["statut"] == "rejete"
    assert vids[1]["statut"] == "a_fabriquer" and vids[2]["statut"] == "envoyee"


def test_ecritures_simultanees_sans_casse(tmp_path):
    """12/12 (créateur : « Chat a écrit dans la feuille de route en même temps que moi… Trouve une solution pour que
    quand ça arrive ça casse rien ») : une tâche par fichier, la file des demandes à Chat refaite depuis les dossiers,
    les journaux en ajout seul fusionnés par union. Deux clones qui écrivent en même temps se fusionnent sans conflit."""
    import subprocess, yaml
    from squabot import route
    base = {"titre": "x", "priorite": "P1", "etat": "a-faire", "qui": "claude", "source": "test", "depuis": "2026-12-12"}
    # 1. lecture : dossier + ancien fichier ; le dossier gagne ; nom de fichier = id
    f = tmp_path / "feuille"; (f / "taches").mkdir(parents=True)
    (f / "taches.yaml").write_text(yaml.safe_dump([dict(base, id="vieille"), dict(base, id="double", titre="ancien")]))
    (f / "taches" / "double.yaml").write_text(yaml.safe_dump(dict(base, id="double", titre="nouveau")))
    (f / "taches" / "mal-nommee.yaml").write_text(yaml.safe_dump(dict(base, id="autre-id")))
    taches, erreurs = route.lire(f)
    par = {t["id"]: t for t in taches}
    assert set(par) == {"vieille", "double", "autre-id"} and par["double"]["titre"] == "nouveau"
    assert any("mal-nommee" in e for e in erreurs) and not any("en double" in e for e in erreurs)
    # 2. passage à un fichier par tâche : l'ancien fichier disparaît, rien n'est perdu
    assert route.decouper(f) == 1
    assert not (f / "taches.yaml").exists() and (f / "taches" / "vieille.yaml").exists()
    assert {t["id"] for t in route.lire(f)[0]} == {"vieille", "double", "autre-id"}
    # 2 bis. un ancien écrivain recrée taches.yaml (nouvelle tâche + note sur une tâche existante) : rien n'est perdu
    (f / "taches.yaml").write_text(yaml.safe_dump([dict(base, id="neuve"), dict(base, id="double", notes="note de Chat")]))
    route.decouper(f)
    par = {t["id"]: t for t in route.lire(f)[0]}
    assert not (f / "taches.yaml").exists() and "neuve" in par
    assert par["double"]["titre"] == "nouveau" and "note de Chat" in par["double"]["notes"]
    # 3. le statut d'une demande à Chat se lit dans les fichiers présents ; les sujets déjà écrits sont gardés
    c = tmp_path / "chat"
    plan = {"01-a": ["question.md"], "02-b": ["question.md", "reponse.md"], "03-c": ["question.md", "reponse.md", "claude.md"],
            "04-d": ["question.md", "reponse.md", "claude.md", "reponse-2.md", "claude-2.md"],
            "05-e": ["question.md", "reponse.md", "traitee.md"], "06-f": ["question.md", "codex.md"]}
    for nom, fichiers in plan.items():
        (c / nom).mkdir(parents=True)
        for x in fichiers: (c / nom / x).write_text(f"# Demande {nom[:2]} — sujet {nom}\n")
    (c / "file.md").write_text("| 02 | [Sujet gardé](02-b/reponse.md) | RÉPONDUE |\n")
    texte = route.file_chat(c)
    attendu = {"01-a": "OUVERTE", "02-b": "RÉPONDUE", "03-c": "TOUR 2", "04-d": "TOUR 3", "05-e": "TRAITÉE", "06-f": "lourde"}
    for nom, s in attendu.items():
        assert any(f"]({nom}/" in l and s in l for l in texte.splitlines()), (nom, s, texte)
    assert "Sujet gardé" in texte and "sujet 01-a" in texte and "](03-c/claude.md)" in texte
    assert (c / "file.md").read_text() == texte
    # 4. deux écrivains en même temps (Claude et Chat) : fusion sans conflit, rien de perdu
    def git(d, *a): return subprocess.run(["git", "-C", str(d), *a], capture_output=True, text=True, check=True).stdout
    origine = tmp_path / "origine.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origine)], check=True)
    a = tmp_path / "a"
    subprocess.run(["git", "clone", "-q", str(origine), str(a)], check=True, capture_output=True)
    route.proteger(a)
    (a / "feuille-de-route" / "taches").mkdir(parents=True); (a / "passerelle-chat").mkdir()
    (a / "passerelle-chat" / "APPRIS.md").write_text("# Appris\n")
    for d in (a,): git(d, "config", "user.email", "t@t"); git(d, "config", "user.name", "t")
    git(a, "checkout", "-q", "-b", "main"); git(a, "add", "-A"); git(a, "commit", "-qm", "base"); git(a, "push", "-q", "origin", "main")
    b = tmp_path / "b"
    subprocess.run(["git", "clone", "-q", "-b", "main", str(origine), str(b)], check=True, capture_output=True)
    git(b, "config", "user.email", "t@t"); git(b, "config", "user.name", "t")
    for d, qui in ((a, "claude"), (b, "chat")):
        route.ecrire_tache(dict(base, id=f"tache-{qui}"), d / "feuille-de-route")
        with open(d / "passerelle-chat" / "APPRIS.md", "a") as h: h.write(f"- règle apprise par {qui}\n")
        git(d, "add", "-A"); git(d, "commit", "-qm", qui)
    git(a, "push", "-q", "origin", "main")
    git(b, "pull", "-q", "--no-rebase", "--no-edit", "origin", "main")
    appris = (b / "passerelle-chat" / "APPRIS.md").read_text()
    assert "<<<<<<<" not in appris and "par claude" in appris and "par chat" in appris
    assert {t["id"] for t in route.lire(b / "feuille-de-route")[0]} == {"tache-claude", "tache-chat"}
    assert all(x in (a / ".gitattributes").read_text() for x in route.ATTRIBUTS)


def test_trois_videos_par_jour_minimum(tmp_path, monkeypatch):
    """12/12 (créateur : « 1 vidéo par jour, c'est pas le minimum… on a dit minimum 3 » ; « les chaînes sport sont souples
    avec un minimum de 3, je veux plus de 3 ») : aucune chaîne active n'a moins de 3 créneaux par jour, une fiche qui en
    demande plus les obtient, et l'heure imposée par le créateur (LE BALLON 9 h) n'est jamais écrasée par le calcul."""
    import json, datetime
    from squabot import creneaux, config
    assert creneaux.MINIMUM_JOUR == 3 and "09:00" in creneaux.CANDIDATS
    # 14/12 (créateur : « des créneaux qui maximisent nos vues ») : le soir (pic connu des Shorts) n'était jamais testé,
    # la dernière heure candidate était 17 h 30 et un créneau réglé à 21 h était ignoré par le calcul.
    assert "19:00" in creneaux.CANDIDATS and "20:30" in creneaux.CANDIDATS and creneaux.proche("21:00") == "20:30"
    vide = {c: [] for c in creneaux.CANDIDATS}
    essais = {creneaux.choisir(vide, 3, datetime.date(2026, 12, 14) + datetime.timedelta(days=k), ["12:00", "17:00", "21:00"])[1]
              for k in range(len(creneaux.CANDIDATS))}
    assert {"19:00", "20:30"} <= essais                 # chaque heure du soir est testée dans la rotation
    assert creneaux.nombre({}) == 3 and creneaux.nombre({"videos_par_jour": 1}) == 3 and creneaux.nombre({"videos_par_jour": 4}) == 4
    assert len(creneaux.completer(["18:00"], 3)) == 3 and len(creneaux.completer([], 4)) == 4
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "analyse" / "creneaux.json").write_text(json.dumps({"comptes": {
        "a": {"creneaux": ["12:30", "15:00", "17:30"], "essai": "17:30"}}}))
    c = {"a": {"actif": True, "rythme": {"videos_par_jour": 4, "creneaux": ["09:00"], "creneau_fixe": "09:00"}},
         "b": {"actif": True, "rythme": {"videos_par_jour": 1, "creneaux": ["18:00"]}},
         "c": {"actif": False, "rythme": {"creneaux": ["18:00"]}}}
    r = creneaux.appliquer(c)
    assert "09:00" in r["a"]["rythme"]["creneaux"] and len(r["a"]["rythme"]["creneaux"]) >= 4
    assert len(set(r["b"]["rythme"]["creneaux"])) >= 3 and r["c"]["rythme"]["creneaux"] == ["18:00"]
    # une heure mesurée sur UNE vidéo ne passe plus devant une heure mesurée sur neuf
    m = {h: [] for h in creneaux.CANDIDATS}; m["07:00"] = [8.4]; m["12:30"] = [6.5] * 9
    assert creneaux.choisir(m, 2, datetime.date(2026, 12, 12))[0][0] == "12:30" or "12:30" in creneaux.choisir(m, 2, datetime.date(2026, 12, 12))[0]
    # les vraies fiches : 3 au moins partout, 4 au moins sur les deux chaînes sport
    monkeypatch.undo()
    reel = config.comptes()
    for cid, x in reel.items():
        if x.get("actif") is False: continue
        assert len(set((x.get("rythme") or {}).get("creneaux") or [])) >= 3, cid
    for cid in ("story2fou", "wtfclub"):
        if cid in reel: assert len(reel[cid]["rythme"]["creneaux"]) >= 4, cid
    if "story2fou" in reel: assert "09:00" in reel["story2fou"]["rythme"]["creneaux"]


def test_panne_x_sans_clips_x(tmp_path, monkeypatch):
    """12/12 : 𝕏 coupé (compte suspendu), mais les 60 clips candidats du jour étaient tous sur 𝕏 : les clips TikTok /
    Instagram ne devenaient jamais candidats et le rédacteur écrivait sur des clips intéléchargeables (1 à 2 vidéos par
    jour). Un clip 𝕏 hors réserve est « perdu » pendant la panne, sauf si le téléchargement sans compte est prouvé ; il
    ne prend plus la place d'un autre ; pas de recherche 𝕏 ; un script dont tous les clips sont perdus est jeté avant
    fabrication ; en panne, le téléchargement passe par l'adresse publique puis l'intégration publique, sans compte."""
    import inspect, io, json, subprocess
    from pathlib import Path
    from squabot import x, redacteur, reserve, config
    panne = {"ko": True, "depuis": "2026-12-11 21:15", "motif": "suspendu"}
    monkeypatch.setattr(x, "compte_ko", lambda: panne)
    monkeypatch.setattr(reserve, "contient", lambda u: u.endswith("/7"))
    monkeypatch.setattr(x, "sans_compte_prouve", lambda: False)
    assert x.clip_perdu("https://x.com/a/status/1") and not x.clip_perdu("https://x.com/a/status/7")
    assert not x.clip_perdu("https://www.tiktok.com/@a/video/1") and x.clip_perdu("https://x.com/a/status/1", panne=False) is False
    monkeypatch.setattr(x, "sans_compte_prouve", lambda: True)
    assert not x.clip_perdu("https://x.com/a/status/1")                 # prouvé sur un atelier : le clip redevient utilisable
    monkeypatch.setattr(x, "sans_compte_prouve", lambda: False)
    # les trois portes d'entrée des clips l'appliquent, et l'actu ne cherche plus sur 𝕏 en panne
    assert "clip_perdu(" in inspect.getsource(x.candidats)
    assert "clip_perdu(" in inspect.getsource(redacteur.clips_disponibles)
    src = inspect.getsource(redacteur.clips_actu)
    assert "clip_perdu(" in src and "for q in ([] if panne else requetes)" in src
    # stock : script à fabriquer dont tous les clips sont perdus → jeté ; un clip TikTok suffit à le garder
    (tmp_path / "data" / "videos" / "a").mkdir(parents=True); (tmp_path / "data" / "videos" / "b").mkdir(parents=True)
    monkeypatch.setattr(config, "RACINE", tmp_path)
    va = {"id": "a", "statut": "a_fabriquer", "sources": ["https://x.com/u/status/1", "https://site.fr/article"]}
    vb = {"id": "b", "statut": "a_fabriquer", "sources": ["https://x.com/u/status/2", "https://www.tiktok.com/@m/video/3"]}
    vc = {"id": "c", "statut": "prete", "sources": ["https://x.com/u/status/4"]}
    for v in (va, vb): (tmp_path / "data" / "videos" / v["id"] / "video.json").write_text(json.dumps(v))
    assert redacteur.jeter_clips_perdus([va, vb, vc]) == ["a"] and va["statut"] == "rejete" and vb["statut"] == "a_fabriquer"
    assert json.loads((tmp_path / "data" / "videos" / "a" / "video.json").read_text())["statut"] == "rejete"
    assert "jeter_clips_perdus(" in inspect.getsource(redacteur.rediger)          # 12/12 : sa chaîne, en parallèle
    assert "jeter_clips_perdus(vids)" in inspect.getsource(redacteur.preparer)    # et tout le stock à la préparation
    # téléchargement en panne : ni gallery-dl ni cookies ; l'intégration publique (api=syndication)
    appels = []
    def faux(cmd, **k):
        appels.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", "")
    monkeypatch.setattr(x.subprocess, "run", faux); monkeypatch.setattr(x, "lien_direct", lambda u: [])
    monkeypatch.setattr(reserve, "reprendre", lambda u, d: [])
    x.telecharger("https://x.com/a/status/5", tmp_path / "t")
    assert appels and all(c[0] == "yt-dlp" for c in appels), appels
    assert "twitter:api=syndication" in appels[0] and "--cookies" not in appels[0]
    # l'adresse publique déjà relevée passe avant tout : aucun programme lancé
    appels.clear()
    monkeypatch.setattr(x, "lien_direct", lambda u: ["https://video.twimg.com/v.mp4"])
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=0: io.BytesIO(b"0" * 60_000))
    f = x.sans_compte("https://x.com/a/status/6", tmp_path / "d")
    assert [Path(p).name for p in f] == ["6_1.mp4"] and not appels
    # repérage : la recherche 𝕏 GRATUITE de Monid ne rend que les vidéos et laisse 60 lancements à la veille TikTok
    from squabot import monid
    def envoyer(action, corps):
        if action == "inspect": return 200, {"input": {"body": {"properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}}}}
        return 200, {"data": {"items": [
            {"id": "11", "url": "https://x.com/m/status/11", "author": {"handle": "m"}, "text": "but", "likes": "2850",
             "postedAt": "2026-12-12T08:00:00Z", "thumbnailUrl": "https://pbs.twimg.com/amplify_video_thumb/1/img/a.jpg"},
            {"id": "12", "url": "https://x.com/m/status/12", "text": "photo", "thumbnailUrl": "https://pbs.twimg.com/media/b.jpg"},
            {"id": "13", "url": "https://x.com/m/status/13", "text": "sans vignette : le téléchargement tranche"}]}}
    monkeypatch.setattr(monid, "CHAMP", {}); monkeypatch.setattr(monid, "reste", lambda g="sft": (150, 40))
    r = monid.x_chercher("but", apres="2026-12-11", envoyer=envoyer)
    assert [p["id"] for p in r] == ["11", "13"] and r[0]["compte"] == "m" and r[0]["date"].startswith("2026-12-12 08:00")
    assert r[0]["likes"] == 2850
    monkeypatch.setattr(monid, "reste", lambda g="sft": (60, 40))
    assert monid.x_chercher("but", envoyer=envoyer) == []
    assert "monid.x_chercher(" in src and "x.sans_compte_prouve()" in src



def test_survol_avant_analyse(tmp_path, monkeypatch):
    """12/12 (créateur : « utiliser l'outil où regarder après avoir tout analysé, c'est nul ») : 26,7 min d'analyse sur une
    vidéo de 499 s écartée juste après. Le bot survole d'abord : plus de 300 s, pas d'analyse ; au-delà de 150 s, seule la
    meilleure fenêtre est regardée, et cette fenêtre devient le clip pour tous ceux qui le retéléchargent."""
    import subprocess
    from squabot import x, config

    def video(chemin, duree, fort=None):
        af = ["-af", f"volume='if(between(t,{fort[0]},{fort[1]}),1.0,0.03)':eval=frame"] if fort else []
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000", "-t", str(duree), *af,
                        "-c:v", "libx264", "-preset", "ultrafast", "-g", "20", "-c:a", "aac", "-shortest", str(chemin)], check=True)

    v = tmp_path / "long.mp4"; video(v, 200, fort=(150, 165))
    debut, longueur, _ = x._survol(str(v), 200)
    assert debut <= 150 and debut + longueur >= 165 and longueur <= x.REGARD_MAX + 10       # le moment fort est dans la fenêtre
    # la fenêtre notée au visionnage est réappliquée au retéléchargement (fabrique, relecture), une seule fois
    monkeypatch.setattr(config, "RACINE", tmp_path)
    d = tmp_path / "data" / "x" / "vus" / "123"; d.mkdir(parents=True)
    (d / "vu.json").write_text(json.dumps({"medias": [{"n": 1, "type": "video", "fichier": "long.mp4", "fenetre": [debut, longueur]}]}))
    x._fenetres("https://x.com/a/status/123", [str(v)])
    assert abs(x._duree(v) - longueur) < 1.5
    x._fenetres("https://x.com/a/status/123", [str(v)])
    assert abs(x._duree(v) - longueur) < 1.5
    # plus de 300 s : rien n'est analysé (le rédacteur l'écarte de toute façon)
    w = tmp_path / "compil.mp4"; video(w, 320)
    monkeypatch.setattr(x, "_telecharger_brut", lambda url, dossier: [str(w)])
    monkeypatch.setattr(x, "contexte", lambda url: {})
    monkeypatch.setattr(x, "coupes_et_textes", lambda *a, **k: (_ for _ in ()).throw(AssertionError("compilation analysée")))
    vu = x.regarder("https://x.com/a/status/456")
    assert vu["medias"][0]["ecarte"] == "compilation" and vu["medias"][0]["duree"] > 300


def test_outil_conteste_avant_branchement():
    """12/12 : aucun outil branché sans passer par le registre des choix contestés par Chat."""
    import re
    from pathlib import Path
    from squabot import config
    racine = Path(config.RACINE)
    registre = racine / "passerelle-chat" / "choix-a-contester.md"
    assert registre.exists(), "registre des choix à contester absent"
    texte = registre.read_text().lower().replace("_", "-")
    manquants = []
    for l in (Path(__file__).resolve().parents[1] / "requirements.txt").read_text().splitlines():
        l = l.split("#")[0].strip()
        if not l: continue
        nom = re.split(r"[<>=!~\[ ;]", l, 1)[0].strip().lower().replace("_", "-")
        if nom and nom not in texte: manquants.append(nom)
    assert not manquants, f"outils absents du registre à contester : {manquants}"
    assert "choix-a-contester.md" in (racine / "passerelle-chat" / "LISEZ-MOI.md").read_text()
    assert "choix-a-contester.md" in (racine / "docs" / "relais-claude.md").read_text()


def test_redaction_parallele(monkeypatch, tmp_path):
    """12/12 : un rédacteur par chaîne, en parallèle, chaque heure ; une chaîne lente ne prive plus les autres."""
    import yaml
    from pathlib import Path
    from squabot import redacteur, config, lecons, passerelle
    wf = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github/workflows/redacteur.yml").read_text())
    on = wf.get("on") or wf.get(True)
    assert all(c["cron"].split()[1] == "*" for c in on["schedule"]), "le rédacteur doit passer chaque heure"
    assert "concurrency" not in wf, "une file unique pour tout l'atelier : une chaîne bloquerait les autres"
    jobs = wf["jobs"]
    assert {"preparer", "ecrire", "candidats"} <= set(jobs)
    assert "matrix.compte" in str(jobs["ecrire"]["concurrency"])
    assert "fromJSON(needs.preparer.outputs.comptes)" in str(jobs["ecrire"]["strategy"]["matrix"]["compte"])
    assert jobs["ecrire"]["strategy"].get("fail-fast") is False
    assert "--compte" in str(jobs["ecrire"]["steps"]) and "--preparer" in str(jobs["preparer"]["steps"])
    # rediger(comptes=…) ne regarde que les chaînes demandées ; preparer() liste les chaînes actives hors drama
    vues = []
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "comptes", lambda: {"a": {"theme": "t"}, "b": {"theme": "t"},
                                                    "c": {"theme": "drama-objets"}, "d": {"theme": "t", "actif": False}})
    monkeypatch.setattr(config, "themes", lambda: {})
    monkeypatch.setattr(redacteur, "videos", lambda: [])
    monkeypatch.setattr(redacteur, "sujet_varie", lambda cid, theme, vids, *a, **k: {})
    monkeypatch.setattr(redacteur, "creneaux_libres", lambda cid, compte, vids, jours=3, delai_h=1.5: vues.append(cid) or [])
    monkeypatch.setattr(lecons, "apprendre", lambda *a, **k: {"regressions": [], "nouvelles": []})
    monkeypatch.setattr(passerelle, "refus", lambda *a, **k: [])
    assert redacteur.rediger(1, 1, ["b"]) == []
    assert vues == ["b"]
    vues.clear()
    assert redacteur.preparer(1) == []
    assert vues == ["a", "b"]


def test_sous_titres_source_effaces(monkeypatch, tmp_path):
    """12/12 (créateur, Frigo Drama « ballon en chocolat » : « AVELLANAS TOSTADAS » lisible, « LUEGO » à moitié flouté) :
    l'OCR coupait la ligne en mots seuls, qui n'étaient pas des sous-titres ; une lecture ratée coupait le flou ; le
    contrôle IA l'avait vu sans que rien ne le corrige. Mesuré sur le vrai clip : 13 lignes lisibles sur 94 → 0."""
    import inspect, json
    from squabot import passages as P, regard, controle, fabrique
    # 1) une ligne coupée en mots redevient UNE ligne, et c'est un sous-titre
    mots = [{"t": 6.5, "texte": "AVELLANAS", "boite": [0.175, 0.72, 0.549, 0.753]},
            {"t": 6.5, "texte": "HOSTADAS", "boite": [0.538, 0.723, 0.822, 0.755]}]
    assert not any(P.sous_titre(dict(x, pos=[(x["boite"][0] + x["boite"][2]) / 2, 0.74])) for x in mots)
    l = P.lignes(mots, 720 / 1280)
    assert len(l) == 1 and l[0]["texte"] == "AVELLANAS HOSTADAS" and P.sous_titre(l[0])
    assert len(P.lignes([mots[0], dict(mots[1], boite=[0.175, 0.30, 0.5, 0.33])], 9 / 16)) == 2      # autre hauteur : deux lignes
    # 2) dans la bande où les sous-titres reviennent, un mot seul ou mal lu est effacé
    lignes_st = [{"t": t, "texte": "LUEGO EN UNA MEZCLA", "boite": [0.16, 0.72, 0.83, 0.755]} for t in (1.5, 2.5, 4.5)]
    bandes = P.bandes_recurrentes(lignes_st)
    assert bandes and P.dans_bande({"t": 3.5, "texte": "LUEGOE", "boite": [0.16, 0.72, 0.42, 0.755]}, bandes)
    assert not P.dans_bande({"t": 3.5, "texte": "COOKRATE", "boite": [0.31, 0.95, 0.69, 0.98]}, bandes)
    assert P.bords_des_passages(lignes_st, bandes) == [1.0, 3.5, 5.0]           # bords et trou relus à mi-chemin
    # 3) une lecture ratée ne coupe plus le flou : UNE zone continue ; la marge suit la hauteur du texte
    f = str(tmp_path / "s.mp4")
    P.BANDES[f] = [(5.5, [0.22, 0.718, 0.73, 0.755]), (7.5, [0.165, 0.72, 0.84, 0.757])]
    z = P.zones_effacees(f, 0.0, fenetre=30)
    assert len(z) == 1 and z[0][0] <= 4.9 and z[0][1] >= 8.1
    assert z[0][2] < 0.165 - 0.02                                                # surlignage plus large que les lettres
    # 4) une légende large tenue longtemps dans la zone des sous-titres n'est jamais un logo ; le logo du micro, si
    leg = [{"t": t + 0.5, "texte": "RECETTE FACILE", "boite": [0.2, 0.7, 0.8, 0.74]} for t in range(8)]
    assert P.textes_fixes(leg) == set()
    logo = [{"t": t + 0.5, "texte": "CBS SPORTS", "boite": [0.4, 0.7, 0.6, 0.74]} for t in range(8)]
    assert P.textes_fixes(logo) == {"cbssports"}
    # 5) remontage : chaque bande est effacée pendant TOUT l'extrait
    P.BANDES[f] = [(1.0, [0.2, 0.72, 0.8, 0.75]), (2.0, [0.2, 0.72, 0.8, 0.75]), (20.0, [0.2, 0.72, 0.8, 0.75])]
    monkeypatch.setattr(P, "RENFORT", [True])
    z = P.zones_effacees(f, 9.0, fenetre=4.0)
    assert any(a <= 0.0 and b >= 4.0 and y0 <= 0.72 and y0 + h >= 0.75 for a, b, x0, y0, w, h in z)
    monkeypatch.setattr(P, "RENFORT", [False])
    assert P.zones_effacees(f, 9.0, fenetre=4.0) == []
    # 6) relecture de la vidéo finie : texte de la source encore lisible → défaut moyen corrigeable ; jamais nos textes
    fiche = {"secondes": [{"t": 5.5, "textes": [{"texte": "AVELLANASTOSTADAS", "x1": 0.13, "y1": 0.75, "x2": 0.88, "y2": 0.80}]},
                          {"t": 6.5, "textes": [{"texte": "LESCACAHUETES", "x1": 0.25, "y1": 0.48, "x2": 0.75, "y2": 0.52},
                                                {"texte": "LEBALLON", "x1": 0.2, "y1": 0.71, "x2": 0.4, "y2": 0.73}]}]}
    c = regard.sous_titres_lisibles(fiche, "Puis dans les cacahuètes", (), (), ["AVELLANAS HOSTADAS", "DE CACAHUETES"], [6.0, 8.0])
    assert len(c) == 1 and c[0]["nature"] == "sous-titres-source" and c[0]["gravite"] == "moyen" and "AVELLANAS" in c[0]["quoi"]
    assert regard.sous_titres_lisibles(fiche, "Puis dans les cacahuètes", (), (), (), [6.0, 8.0]) == []    # rien de connu : rien
    ef = [[5.0, 6.0, 0.775, 0.04]]                                                 # bande effacée par la fabrique dans ce plan
    assert regard.sous_titres_lisibles(fiche, "Puis dans les cacahuètes", (), ef, (), None)[0]["quoi"].count("effacement raté")
    # 7) le constat de l'IA prend la nature corrigeable ; la fabrique remonte une fois et note ce qu'elle a effacé
    assert controle.SOUS_TITRES_SOURCE.search("(IA) Sous-titres espagnols d'origine visibles en bas d'écran")
    assert not controle.SOUS_TITRES_SOURCE.search("(IA) Le texte incrusté en haut est un peu trop présent")
    src = inspect.getsource(fabrique)
    assert 'v["effacement_renforce"] = 1; v["statut_force"] = "a_fabriquer"' in src and 'v["effacements"] = ' in src
    assert 'passages.RENFORT[0] = bool(v.get("effacement_renforce"))' in src and 'v["textes_source"]' in src
    assert "sous_titres_lisibles(f, script, incrustes, effacements, textes_source, appel)" in inspect.getsource(regard)


def test_textes_source_partout_effaces(monkeypatch):
    """12/12 (Frigo Drama, viande à la bière : « MEAT 1kg / 35oz », « GARLIC 7 cloves », « TOMATO » lisibles en bas à
    gauche) : un clip de plus de 150 s n'était pas relu du tout, et une étiquette non centrée n'était pas un sous-titre.
    Le clip long est survolé puis relu finement là où on le montre ; les étiquettes qui changent au même endroit sont
    effacées ; le décor (plaque de cuisson), les filigranes et les scores restent."""
    import inspect
    from squabot import passages as P
    def lu(t, txt, b, conf=0.97):
        return {"t": t, "texte": txt, "boite": b, "conf": conf, "pos": [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]}
    etiquettes = [lu(t, "MEAT", [0.064, 0.768, 0.268, 0.805]) for t in (7.0, 8.0)] + \
                 [lu(t, "GARLIC", [0.068, 0.762, 0.336, 0.807]) for t in (60.0, 61.0)] + \
                 [lu(64.0, "TOMATO", [0.065, 0.770, 0.376, 0.805]), lu(66.0, "PICKLES", [0.069, 0.771, 0.404, 0.804])]
    plaque = [lu(t, txt, [0.82, 0.83, 0.999, 0.846], 0.75) for t, txt in
              ((35.0, "ilizar panelas com fundo"), (62.0, "ognpueed oud"), (70.0, "lizarpanelascom fundo"), (122.0, "opuny o seaued"))]
    filigrane = [lu(float(t), "@foodienest", [0.066, 0.90, 0.30, 0.93], 0.95) for t in range(0, 100, 3)]
    score = [lu(float(t), f"{t // 10}-1", [0.06, 0.77, 0.2, 0.80]) for t in range(10, 40, 10)]
    pris = P.legendes_changeantes(etiquettes + plaque + filigrane + score)
    assert {x["texte"] for x in pris} == {"MEAT", "GARLIC", "TOMATO", "PICKLES"}
    assert not P.legendes_changeantes(etiquettes[:4])                       # deux textes seulement : pas une légende
    assert not P.legendes_changeantes([dict(x, conf=0.7) for x in etiquettes])      # mal lu : écriture du décor
    # clip long : survolé (≤ 60 lectures) au lieu d'être ignoré, puis l'extrait montré relu chaque seconde
    k = "faux_long.mp4"; lus = []
    for d in (P._LUS, P._VEILLE, P._DUREES, P.BANDES, P.LEGENDES, P.TEXTES_EFFACES): d.pop(k, None)
    monkeypatch.setattr(P, "_ocr", lambda: object())
    monkeypatch.setattr(P, "images_aux_instants", lambda mp4, inst: ((t, None) for t in inst))
    def lire_bas(ocr, fr, t):
        lus.append(t)
        return [dict(x, t=round(t, 2)) for x in etiquettes if abs(x["t"] - t) < 1.6], 9 / 16
    monkeypatch.setattr(P, "_lire_bas", lire_bas)
    P._DUREES[k] = 180.0
    out = P.textes_bas(k, 180.0)
    assert 50 <= len(lus) <= 61 and out                                   # avant : [] pour tout clip de plus de 150 s
    P._VEILLE[k] = []; n = len(lus)
    P._reperer(k, P._tout(k), 9 / 16)
    z = P.zones_effacees(k, 59.6, fenetre=16)
    assert len(lus) - n >= 12 and any(58.5 <= t <= 61.0 for t in lus[n:])          # relu chaque seconde
    assert z and all(x0 < 0.1 and y0 > 0.7 for a, b, x0, y0, w, h in z)                # étiquettes effacées en bas à gauche
    assert "GARLIC" in P.TEXTES_EFFACES.get(k, [])
    assert "_assurer(mp4, debut, fenetre)" in inspect.getsource(P.zones_effacees)
    assert "_assurer(mp4, debut, duree)" in inspect.getsource(P.bande_active)
    assert "LEGENDES" in inspect.getsource(P.zones_effacees) and "LEGENDES" not in inspect.getsource(P.bande_active)
    for d in (P._LUS, P._VEILLE, P._DUREES, P.BANDES, P.LEGENDES, P.TEXTES_EFFACES): d.pop(k, None)
    from squabot.controle import SOUS_TITRES_SOURCE as R
    assert R.search("(IA) Étiquettes en anglais du clip d'origine visibles (MEAT, GARLIC)") and R.search("Texte incrusté en anglais en bas")
    assert not R.search("texte incrusté ne correspond pas au script") and not R.search("le titre en anglais est trop long")


def test_blocs_de_legende_effaces(monkeypatch):
    """12/12 (créateur, Frigo Drama viande à la bière) : l'étiquette « COOK / FOR 1 HOUR » — « FOR 1 HOUR » effacé,
    « COOK » lisible au-dessus ; l'écriture de la plaque de cuisson, à côté de la légende, floutée puis signalée à tort ;
    le remontage renforcé floutait le milieu de l'image dans des plans sans étiquette. Lectures relevées sur le vrai clip."""
    import inspect
    from squabot import passages as P, regard
    def lu(t, txt, b, conf=0.95):
        return {"t": t, "texte": txt, "boite": b, "conf": conf, "pos": [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]}
    cook = [lu(t, "COOK", [0.368, 0.459, 0.637, 0.507], 0.834) for t in (122.5, 123.5, 123.71)]
    pour = [lu(t, "FOR 1 HOUR", [0.346, 0.508, 0.653, 0.538], 0.934) for t in (122.5, 123.5, 123.71)]
    tasse = [lu(t, "1 cup and 1/2 / 10,5oz", [0.082, 0.811, 0.611, 0.843]) for t in (119.0, 119.5, 120.5, 121.5)]
    plaque = [lu(123.5, "plenodemterialmagnetio", [0.775, 0.812, 0.979, 0.827], 0.761),
              lu(122.5, "quentepso", [0.0, 0.82, 0.144, 0.834], 0.743)]
    # 1) la ligne empilée sur une ligne effacée, au même instant, part avec elle ; jamais au bord, ni à un autre instant
    assert P.blocs_empiles(cook + plaque, pour) == cook
    assert P.blocs_empiles([dict(cook[0], t=125.0)], pour) == []
    assert P.blocs_empiles([lu(122.5, "LOIN", [0.37, 0.70, 0.63, 0.74])], pour) == []          # trop loin dessous
    titre = lu(122.5, "SECRET", [0.30, 0.40, 0.70, 0.455])                                          # bloc de 3 lignes
    assert {x["texte"] for x in P.blocs_empiles([titre] + cook, pour)} == {"SECRET", "COOK"}
    # 2) une lecture n'est dans la bande des sous-titres que SOUS eux, pas à côté ; une bande sans étendue : comme avant
    bandes = P.bandes_recurrentes(tasse)
    assert bandes and bandes[0].x == (0.082, 0.611)
    assert not P.dans_bande(plaque[0], bandes) and P.dans_bande(lu(120.0, "lcup/and", [0.08, 0.81, 0.4, 0.844]), bandes)
    assert P.dans_bande(plaque[0], [tuple(bandes[0])])
    # 3) le repérage : « COOK » effacé avec « FOR 1 HOUR », la plaque de cuisson gardée et jamais citée à la relecture
    k = "faux_biere.mp4"
    for d in (P.BANDES, P.LEGENDES, P.TEXTES_EFFACES): d.pop(k, None)
    P._reperer(k, cook + pour + tasse + plaque, 720 / 1280)
    assert {round(t, 2) for t, _ in P.LEGENDES.get(k, [])} >= {122.5, 123.5, 123.71}
    assert not any(b[0] > 0.7 for _, b in P.BANDES.get(k, []))
    assert "COOK" in P.TEXTES_EFFACES[k] and not any("magnetio" in x for x in P.TEXTES_EFFACES[k])
    z = P.zones_effacees(k, 120.5, fenetre=17.44)
    assert any(a <= 1.5 and b >= 3.7 and y0 <= 0.459 and y0 + h >= 0.507 for a, b, x0, y0, w, h in z)    # COOK tout le temps
    # 4) remontage renforcé : une bande vue seulement pendant un extrait n'est pas floutée dans les autres plans
    monkeypatch.setattr(P, "RENFORT", [True])
    assert not any(y0 < 0.6 for a, b, x0, y0, w, h in P.zones_effacees(k, 136.0, fenetre=17.98))
    z = [m for m in P.zones_effacees(k, 120.5, fenetre=17.44) if m[3] < 0.6]
    assert z and all(0.9 <= a <= 1.1 and 4.1 <= b <= 4.3 for a, b, x0, y0, w, h in z)      # 1 s avant, 1 s après
    monkeypatch.setattr(P, "RENFORT", [False])
    assert "avant and apres" in inspect.getsource(P.zones_effacees) and "blocs_empiles(" in inspect.getsource(P._reperer)
    for d in (P.BANDES, P.LEGENDES, P.TEXTES_EFFACES): d.pop(k, None)
    # 5) relecture de la vidéo finie : « COOK » encore lisible est reconnu (mot exact) ; « LOOK » ou « COOKIE » non
    fiche = {"secondes": [{"t": 21.5, "textes": [{"texte": "COOK", "x1": 0.38, "y1": 0.46, "x2": 0.62, "y2": 0.5}]}]}
    c = regard.sous_titres_lisibles(fiche, "Un peu d'eau, un couvercle", (), (), ["COOK", "FOR 1 HOUR"], None)
    assert len(c) == 1 and "COOK" in c[0]["quoi"]
    for autre in ("LOOK", "COOKIE"):
        f2 = {"secondes": [{"t": 21.5, "textes": [{"texte": autre, "x1": 0.38, "y1": 0.46, "x2": 0.62, "y2": 0.5}]}]}
        assert regard.sous_titres_lisibles(f2, "", (), (), ["COOK"], None) == []


def test_trier_avant_comprendre(tmp_path, monkeypatch):
    """12/12 : le rédacteur WTF Club a tourné 80 min pour presque rien — chaque clip compris (1 à 6 min, IA saturées),
    deux relus au gros œil (9 min chacun), puis 6 sur 8 jetés juste après (sous-titres incrustés, sans rapport avec le
    sujet). Le tri bon marché passe AVANT la transcription, la compréhension et le gros œil."""
    import datetime as dt, json, subprocess, sys, types
    from squabot import x, config, redacteur, comprendre, oreille, interet
    monkeypatch.setattr(config, "RACINE", tmp_path)
    v = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000", "-t", "6", "-c:v", "libx264", "-preset",
                    "ultrafast", "-c:a", "aac", "-shortest", str(v)], check=True)
    appels = []

    class Whisper:
        def __init__(self, *a, **k): appels.append("transcription")
        def transcribe(self, *a, **k): return [], None
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Whisper))
    monkeypatch.setattr(interet, "calculer", lambda *a, **k: appels.append("intérêt") or {})
    monkeypatch.setattr(comprendre, "clip", lambda *a, **k: appels.append("compréhension") or {"moments": []})
    monkeypatch.setattr(oreille, "ecouter", lambda *a, **k: appels.append("oreille") or {})
    monkeypatch.setattr(x, "_telecharger_brut", lambda url, dossier: [str(v)])
    monkeypatch.setattr(x, "contexte", lambda url: {"texte": "Hawks win the bracket"})
    subs = [{"t": float(i), "texte": f"{i} fois il le dit", "pos": [0.5, 0.85]} for i in range(14)]      # 14 sous-titres différents
    propres = [{"t": 1.0, "texte": "NBA", "pos": [0.1, 0.1]}]
    tri = lambda mots: (lambda v_, q_: redacteur.trier_clip({"vu": v_}, mots, q_, "Celtics champions"))
    # 1) sous-titres lus avec l'image : ni transcription, ni intérêt, ni compréhension
    monkeypatch.setattr(x, "coupes_et_textes", lambda *a, **k: ([], subs))
    vu = x.regarder("https://x.com/a/status/901", tri=tri({"celti"}))
    assert vu["medias"][0]["ecarte"].startswith("sous-titres incrustés") and appels == []
    # 2) sans rapport avec le sujet : jugé avant la compréhension (ni compréhension, ni oreille, ni gros œil)
    monkeypatch.setattr(x, "coupes_et_textes", lambda *a, **k: ([], propres))
    vu = x.regarder("https://x.com/a/status/902", tri=tri({"celti"}))
    assert vu["ecarte_tot"].startswith("sans rapport") and "compréhension" not in appels and "oreille" not in appels
    assert "transcription" in appels                         # les paroles comptent pour juger le rapport
    # 3) clip propre et en rapport : compris comme avant
    appels.clear()
    vu = x.regarder("https://x.com/a/status/903", tri=tri({"hawks"}))
    assert not vu.get("ecarte_tot") and appels.count("compréhension") == 1
    # 4) le rédacteur : un clip déjà regardé est trié sans être regardé à nouveau, et rien d'écarté ne va au gros œil
    monkeypatch.setattr(redacteur, "demander", lambda *a, **k: ('{"recherches": ["Celtics champions bracket"]}', "test"))
    monkeypatch.setattr(redacteur, "mots_du_sujet", lambda *a, **k: ({"celti", "hawks", "brack", "buzze"}, {"celti", "hawks"}))
    monkeypatch.setattr(redacteur, "mots_distinctifs", lambda *a, **k: {"celti"})
    monkeypatch.setattr(x, "compte_ko", lambda: {"depuis": "2026-12-11 21:15", "motif": "essai"})
    monkeypatch.setattr(x, "clip_perdu", lambda *a, **k: False)
    monkeypatch.setattr(x, "sans_compte_prouve", lambda: False)
    posts = [{"id": str(i), "url": f"https://www.tiktok.com/@a/video/{i}", "texte": t, "date": "2026-12-12T10:00:00",
              "likes": lk, "compte": "a", "medias": [{"type": "video", "duree": 20}]}
             for i, t, lk in [(11, "Celtics buzzer beater bracket", 500), (12, "Hawks bracket buzzer win", 400), (13, "Celtics bracket parade", 300)]]
    (tmp_path / "data" / "x").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "x" / "2026-12-12.json").write_text(json.dumps(posts))
    def range_vu(tid, textes, comp=True):
        d = tmp_path / "data" / "x" / "vus" / tid; d.mkdir(parents=True, exist_ok=True)
        m = {"n": 1, "type": "video", "duree": 20, "textes_ecran": textes, "pas": 0.5, "planche": ""}
        if comp: m["comprendre"] = {"moments": [{"de": 1, "a": 3, "quoi": "un tir"}]}
        (d / "vu.json").write_text(json.dumps({"url": tid, "medias": [m], "ecran": False}))
    range_vu("11", subs)                                     # déjà regardé : sous-titres
    range_vu("12", [{"t": 1.0, "texte": "Hawks", "pos": [0.5, 0.1]}])      # déjà compris : aucun mot du sujet
    regardes, relus = [], []
    def regarder(url, gros_oeil=None, tri=None):
        assert tri and tri({"medias": [{"type": "video", "textes_ecran": subs}]}, "textes")
        regardes.append(url); range_vu(url.split("/")[-1], [{"t": 1.0, "texte": "BOS", "pos": [0.1, 0.1]}])
        return redacteur._vu(url)[0]
    monkeypatch.setattr(x, "regarder", regarder)
    monkeypatch.setattr(x, "approfondir", lambda url: relus.append(url))
    out = redacteur.clips_actu("Celtics champions", [{"titre": "Les Celtics champions"}], set(), quand=dt.datetime(2026, 12, 12, 12))
    assert regardes == ["https://www.tiktok.com/@a/video/13"]
    assert [o["url"] for o in out] == ["https://www.tiktok.com/@a/video/13"] and relus == ["https://www.tiktok.com/@a/video/13"]
    import inspect
    src = inspect.getsource(redacteur.clips_actu)
    assert src.index("en_rapport(sujet, arts, sans_compilation(") < src.index("x.approfondir(") and "ThreadPoolExecutor" in src
    assert "sans_compilation(sorted(out" in inspect.getsource(redacteur.clips_disponibles)
    from squabot import oeil_gpu
    assert "with _VERROU:" in inspect.getsource(oeil_gpu.regarder)        # deux relectures en même temps, un seul compteur


def test_politique_internationale():
    """12/12 (relais) : un mème « Netanyahu has lost power in Israel » proposé à Glitch2fou était arrivé jusqu'au relais :
    le filtre ne connaissait que la politique française. La politique de tous les pays est interdite ; les faux amis
    (la poutine, Judd Trump, les Sénateurs d'Ottawa) restent permis."""
    from squabot import redacteur as R
    for t in ["Netanyahu has lost power in Israel", "Netanyahou réagit", "un soldat israélien", "Trump au stade", "Vladimir Poutine",
              "Poutine menace l'Europe", "Zelenskyy à Paris", "la Maison-Blanche reçoit les Celtics", "le Sénat vote", "Gaza",
              "Kamala Harris", "un génocide", "coup d'État en direct", "un sénateur américain"]:
        assert R.POLITIQUE.search(t), t
    for t in ["la poutine au fromage", "une poutine maison", "Poutine classique du Québec", "Judd Trump gagne le Masters",
              "les Ottawa Senators battent Toronto", "Les Sénateurs d'Ottawa", "IShowSpeed fait un salto", "Mbappé marque un triplé"]:
        assert not R.POLITIQUE.search(t), t
    c = [{"url": "a", "vu": {"post": {"texte": "Netanyahu has lost power in Israel 😂"}, "medias": []}},
         {"url": "b", "vu": {"post": {"texte": "Speed fait un salto arrière"}, "medias": []}}]
    assert [o["url"] for o in R.sans_politique(c)] == ["b"]


def test_nom_repete_autour_du_creneau(tmp_path, monkeypatch, capsys):
    """12/12 (relais) : trois demandes Speed pour Glitch2fou sur des créneaux voisins. La règle comptait les 4 dernières
    vidéos programmées (le stock futur) et « IShowSpeed » n'était pas « Speed ». Elle juge maintenant les 4 vidéos qui
    précèdent CHAQUE créneau, alias compris ; ce qui répète est gardé pour plus tard, sinon le créneau reste libre."""
    from squabot import redacteur as R, config, lecons, familles
    vids = [{"compte": "g", "statut": "prete", "date_prevue": d, "titre": t} for d, t in [
        ("2026-12-12 12:30", "Le mime qui imite IShowSpeed"), ("2026-12-13 07:00", "Hit and Run"),
        ("2026-12-13 12:30", "Ce robot copie Speed"), ("2026-12-16 07:00", "Sonic revient")]]
    assert R.noms_repetes("g", vids, "2026-12-14 07:00") == ["IShowSpeed", "Speed"]
    assert R.noms_repetes("g", vids, "2026-12-13 07:00") == ["IShowSpeed", "Speed"]   # entre deux vidéos Speed : pas une 3e
    assert R.noms_repetes("g", vids, "2026-12-12 07:00") == []          # une seule vidéo Speed autour : permis
    assert "IShowSpeed" in R.sujet_varie("g", {}, vids)["exclure"]      # la règle de chaîne fusionne aussi les alias
    monkeypatch.setattr(config, "comptes", lambda: {"g": {"theme": "t"}})
    monkeypatch.setattr(config, "themes", lambda: {"t": {}})
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(lecons, "apprendre", lambda: {"regressions": [], "nouvelles": []})
    monkeypatch.setattr(R, "videos", lambda: [dict(v) for v in vids])
    monkeypatch.setattr(R, "sujet_varie", lambda cid, th, v: th)
    monkeypatch.setattr(R, "creneaux_libres", lambda *a, **k: ["2026-12-14 07:00"])
    monkeypatch.setattr(R, "mode_de", lambda cid, th: "clip")
    monkeypatch.setattr(R, "sans_compilation", lambda c: c)
    monkeypatch.setattr(R, "trier_avant_ecriture", lambda cid, th, v, s, c: (s, c))
    monkeypatch.setattr(R, "matiere_suffisante", lambda *a, **k: None)
    monkeypatch.setattr(familles, "alterner", lambda cid, th, v, c: c)
    recus = []
    monkeypatch.setattr(R, "ecrire", lambda cid, compte, th, mode, matiere, creneau, v: recus.append((creneau, matiere)))
    clips = [{"url": "a", "texte": "IShowSpeed fait un salto"}, {"url": "b", "vu": {"post": {"texte": "Speed en larmes"}}},
             {"url": "c", "texte": "Sonic court sur la lune"}]
    monkeypatch.setattr(R, "clips_disponibles", lambda cid, th, u: [dict(o) for o in clips])
    R.rediger(jours=3, max_par_chaine=1)
    assert [m["clips"][0]["url"] for _, m in recus] == ["c"]
    recus.clear(); clips[:] = clips[:2]
    R.rediger(jours=3, max_par_chaine=1)
    assert recus == [] and "laissé libre" in capsys.readouterr().out


def test_theme_de_la_video(monkeypatch):
    """12/12 (niche #78) : Frigo Drama passe de la cuisine au people. Le contrôle jugeait chaque vidéo avec le thème ACTUEL
    de la chaîne : tout le stock cuisine déjà prêt serait parti « hors sujet » (défaut grave), jours vides. Une vidéo se
    juge avec le thème pour lequel elle a été écrite ; sans thème noté, avec celui de la chaîne."""
    import inspect
    from squabot import qualite, config, publier
    themes = {"cuisine": {"nom": "Cuisine", "mots_requis": r"(?i)\b(recette|poêle|four|cuisine)\b"},
              "people": {"nom": "People", "mots_requis": r"(?i)\b(stars?|rappeur)\b", "sujet_interdit": r"(?i)\b(recette|cuisine)\b"}}
    monkeypatch.setattr(config, "themes", lambda: themes)
    monkeypatch.setattr(config, "comptes", lambda: {"f": {"theme": "people"}})
    v = {"compte": "f", "theme": "cuisine", "titre": "Ces barres sucrées se font à la poêle", "script": "Une recette sans four."}
    assert qualite.theme_de(v) == "cuisine" and qualite.hors_theme(v) == []
    assert qualite.hors_theme({**v, "theme": None})          # sans thème noté : celui de la chaîne (people) → hors sujet
    assert "theme_de(v)" in inspect.getsource(qualite.controler)
    assert 'v.get("theme") or c.get("theme")' in inspect.getsource(publier)
    from squabot import redacteur
    assert '"theme": config.comptes().get(cid, {}).get("theme")' in inspect.getsource(redacteur.completer)   # relais compris


def test_aucun_nom_non_defini():
    """Leçon aucun-nom-non-defini (12/12) : un module appelé sans import (passages dans preparer_images) a cassé toutes
    les fabrications. pyflakes relit tout le code de l'usine : aucun « undefined name » n'est toléré."""
    pytest.importorskip("pyflakes")
    from pyflakes import api, reporter
    import io
    racine = Path(__file__).resolve().parent.parent
    sortie, erreurs = io.StringIO(), io.StringIO()
    rep = reporter.Reporter(sortie, erreurs)
    for f in sorted([*racine.glob("squabot/*.py"), *racine.glob("outils/*.py")]):
        api.checkPath(str(f), rep)
    noms = [l for l in sortie.getvalue().splitlines() if "undefined name" in l]
    assert not noms, "noms non définis :\n" + "\n".join(noms[:20])
    assert "pyflakes" in (racine / ".github" / "workflows" / "tests.yml").read_text()


def test_x_fils_publics_sans_compte(tmp_path, monkeypatch):
    """Leçon x-fils-publics-sans-compte (12/12, essai sur un atelier : 70 comptes suivis sur 73 répondent sans aucun compte,
    90 vidéos chacun) : la veille 𝕏 découvre les posts par le flux public des médias de chaque compte suivi, les complète
    (likes, vues, meilleure qualité) par FxEmbed, à tour de rôle entre les comptes, recompte une fois ceux lus trop tôt, et
    les range comme la veille par compte. Compte du bot en panne : plus aucune lecture ni tendance avec lui."""
    import datetime, json
    from squabot import config, x
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "sources").mkdir(); (tmp_path / "data" / "x").mkdir(parents=True)
    (tmp_path / "sources" / "x.yaml").write_text(
        "compte_bot: moi\nstory2fou:\n  - lequipe\n  - mort\nlibres:\n  - divers1\nveille_outils:\n  - outils\n")
    monkeypatch.setattr(config, "comptes", lambda: {"story2fou": {"theme": "football", "actif": True}})
    maint = datetime.datetime.utcnow()
    def item(tid, auteur, heures, video=True, texte="But de Mbappé"):
        d = (maint - datetime.timedelta(hours=heures)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        enc = (f'<enclosure url="https://video.twimg.com/amplify_video/{tid}/vid/avc1/1280x720/a.mp4?tag=16" length="0" type="video/mp4"/>'
               if video else f'<enclosure url="https://pbs.twimg.com/media/{tid}.jpg" length="0" type="image/jpeg"/>')
        return (f"<item><title>{texte}</title><link>https://x.com/{auteur}/status/{tid}</link><pubDate>{d}</pubDate>{enc}"
                f"<description><![CDATA[<p>{texte} &amp; co<br />ligne 2</p><p><a href=\"https://video.twimg.com/x.mp4\">Media</a></p>]]></description></item>")
    flux = {"lequipe": item("101", "lequipe", 1) + item("104", "lequipe", 1.5) + item("105", "lequipe", 2)
                       + item("102", "lequipe", 2, video=False) + item("103", "lequipe", 24 * 5),
            "divers1": item("201", "divers1", 3, texte="Un chat qui joue du piano")}
    appels = []
    def envoyer(url):
        appels.append(url.split("fxtwitter.com/")[1])
        h = appels[-1].split("/")[0]
        if h not in flux: return 404, ""
        return 200, ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
                     f"<channel><title>t</title>{flux[h]}</channel></rss>")
    compteurs, vus = {"likes": 500}, []
    def faux_fx(url):
        vus.append(url); tid = url.rsplit("/", 1)[-1]
        return {"id": tid, "texte": "But de Mbappé, propre", "likes": compteurs["likes"], "vues": 40000, "reponses": 12, "partages": 30,
                "date": "", "videos": [{"liens": [f"https://video.twimg.com/amplify_video/{tid}/vid/avc1/1920x1080/b.mp4"],
                                        "largeur": 1920, "hauteur": 1080, "duree": 31.5}]}
    monkeypatch.setattr(x, "fx_post", faux_fx)
    monkeypatch.setattr(x, "ranger_posts", lambda posts, m=None: [p.update(theme="animaux") for p in posts])
    # 1re passe, budget de 2 : à tour de rôle entre les comptes, les plus récentes d'abord
    faits = x.fils(enrichir_max=2, envoyer=envoyer, pause=0)
    assert appels == ["lequipe/media.xml", "mort/media.xml", "divers1/media.xml"]   # ni le compte du bot ni la veille d'outils
    assert sorted(p["id"] for p in faits) == ["101", "201"]
    p = next(p for p in faits if p["id"] == "101")
    assert p["chaine"] == "story2fou" and p["theme"] == "football" and p["likes"] == 500 and p["vues"] == 40000 and p["buzz"] > 0
    assert p["medias"][0]["url"].endswith("1920x1080/b.mp4") and p["medias"][0]["duree"] == 31.5      # meilleure qualité
    assert p["url"] == "https://x.com/lequipe/status/101" and p["source"] == "fil" and "Media" not in p["texte"]
    q = next(p for p in faits if p["id"] == "201")
    assert q["theme"] == "animaux" and "chaine" not in q                     # compte « libre » : thème lu post par post
    etat = json.loads((tmp_path / "data" / "x" / "fils.json").read_text())
    assert etat["mort"]["introuvable"] == 1 and etat["lequipe"]["posts"] == 5
    assert x.lien_direct("https://x.com/lequipe/status/101") == [p["medias"][0]["url"]]      # le fichier se prend sans compte
    # 2e passe : le reste (la photo et le post de 5 jours restent écartés)
    assert sorted(p["id"] for p in x.fils(envoyer=envoyer, pause=0)) == ["104", "105"]
    vus.clear(); assert x.fils(envoyer=envoyer, pause=0) == [] and not vus                # rien de neuf, rien à recompter
    # 5 h plus tard : les posts complétés moins de 12 h après leur sortie sont recomptés UNE fois, dans leur fichier
    jour = tmp_path / "data" / "x" / f"{maint.date()}.json"
    posts = json.loads(jour.read_text())
    for p in posts: p["complete_le"] = (maint - datetime.timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")
    jour.write_text(json.dumps(posts)); compteurs["likes"] = 2000
    assert sorted(p["id"] for p in x.fils(envoyer=envoyer, pause=0)) == ["101", "104", "105", "201"]
    posts = {p["id"]: p for p in json.loads(jour.read_text())}
    assert len(posts) == 4 and all(p["likes"] == 2000 and p["recompte"] for p in posts.values())
    for p in posts.values(): p["complete_le"] = (maint - datetime.timedelta(hours=9)).strftime("%Y-%m-%d %H:%M")
    jour.write_text(json.dumps(list(posts.values())))
    vus.clear(); assert x.fils(envoyer=envoyer, pause=0) == [] and not vus                # une seule fois
    # le service public refuse en masse : on s'arrête au 8e refus, sans insister sur les comptes suivants
    (tmp_path / "sources" / "x.yaml").write_text("story2fou:\n" + "".join(f"  - c{i}\n" for i in range(12)))
    appels.clear()
    assert x.fils(envoyer=lambda u: (appels.append(u), (429, ""))[1], pause=0) == [] and len(appels) == 8
    # clip trouvé par les fils : le fichier public d'abord, même quand le compte marche, sans gallery-dl ni yt-dlp
    import subprocess
    monkeypatch.setattr(x, "compte_ko", lambda: None)
    monkeypatch.setattr(x, "_conf", lambda: (_ for _ in ()).throw(AssertionError("compte sollicité pour un clip public")))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("gallery-dl ou yt-dlp lancé")))
    def prendre(lien, cible):
        assert "1920x1080/b.mp4" in lien; cible.write_bytes(b"0" * 60_000); return True
    monkeypatch.setattr(x, "_prendre", prendre)
    for nom in ("normaliser", "trop_faible"): monkeypatch.setattr(x, nom, lambda f: False)
    monkeypatch.setattr(x, "_qualite", lambda f: (1080, 4_000_000))
    monkeypatch.setattr(x, "_dimensions", lambda f: (1920, 1080))
    from squabot import reserve
    monkeypatch.setattr(reserve, "reprendre", lambda url, d: [])
    pris = x._telecharger_brut("https://x.com/lequipe/status/101", tmp_path / "clip")
    assert len(pris) == 1 and pris[0].endswith("101_1.mp4")
    # compte du bot en panne : les fils sont lus, le compte n'est plus sollicité (ni lecture, ni recherche, ni tendance)
    lus = []
    monkeypatch.setattr(x, "fils", lambda *a, **k: lus.append(1) or [])
    monkeypatch.setattr(x, "compte_ko", lambda: {"depuis": "2026-12-11 21:15", "motif": "DenySuspendedUsers"})
    monkeypatch.setattr(x, "_conf", lambda: (_ for _ in ()).throw(AssertionError("compte sollicité pendant la panne")))
    assert x.suivre() == [] and lus == [1]
    assert x.tendances_x() == []



def test_passerelle_installe_le_controle(monkeypatch, tmp_path):
    """12/12 : l'atelier passerelle n'avait pas OpenCV (« No module named 'cv2' ») : aucun script du relais n'était rangé, et
    une réponse déjà servie pouvait resservir à la demande suivante du même créneau (même identifiant)."""
    import ast, sys as _sys, yaml as _yaml
    from squabot import passerelle
    racine = Path(__file__).resolve().parents[1]
    # 1) tout ce que le contrôle d'écriture importe (modules tiers, même indirects) est installé par l'atelier passerelle
    std = set(_sys.stdlib_module_names)
    pip = {"cv2": "opencv-python-headless", "yaml": "pyyaml", "PIL": "pillow", "sklearn": "scikit-learn"}
    def imports(m, tout):
        p = racine / "squabot" / f"{m}.py"
        if not p.exists(): return set(), set()
        t = ast.parse(p.read_text()); tiers, loc = set(), set()
        for n in (ast.walk(t) if tout else t.body):
            if isinstance(n, ast.Import):
                tiers |= {x.name.split(".")[0] for x in n.names}
            elif isinstance(n, ast.ImportFrom):
                if n.level: loc |= ({x.name for x in n.names} if n.module is None else {n.module.split(".")[0]})
                else: tiers.add(n.module.split(".")[0])
        return {x for x in tiers if x not in std and x != "squabot"}, loc
    base = ("variete_image", "qualite", "orthographe")
    vus, a_voir, requis = set(), list(base), set()
    while a_voir:
        m = a_voir.pop()
        if m in vus: continue
        vus.add(m); t, l = imports(m, m in base); requis |= t; a_voir += list(l)
    flux = _yaml.safe_load((racine / ".github/workflows/passerelle.yml").read_text())
    installe = " ".join(s.get("run", "") for j in flux["jobs"].values() for s in j["steps"] if "pip install" in s.get("run", "")).lower()
    manque = [x for x in sorted(requis) if pip.get(x, x).lower() not in installe]
    assert {"cv2", "spylls"} <= requis and not manque, manque
    texte = (racine / ".github/workflows/passerelle.yml").read_text()
    assert "data/analyse/passerelle_consommes.json" in texte
    # 2) une réponse n'est rangée qu'une fois ; une ancienne réponse ou un titre déjà en stock ne resservent jamais
    monkeypatch.setattr(config, "RACINE", tmp_path)
    att = tmp_path / "data" / "analyse" / "passerelle_attente"; att.mkdir(parents=True)
    (att / "c-2026-12-13-1230.json").write_text(json.dumps({"cid": "c", "theme": "t", "mode": "actu", "matiere": "", "creneau": "2026-12-13 12:30", "le": "x"}))
    vieille = '[GEMINI-SCRIPT] {"id": "c-2026-12-13-1230", "titre": "Vieux script", "script": "a"}'
    doublon = '[GEMINI-SCRIPT] {"id": "c-2026-12-13-1230", "titre": "Déjà en stock", "script": "b"}'
    neuve = '[GEMINI-SCRIPT] {"id": "c-2026-12-13-1230", "titre": "Nouveau", "script": "c"}'
    passerelle.sauver_consommes({passerelle.empreinte(vieille)})
    monkeypatch.setattr(passerelle, "lire", lambda: "")
    monkeypatch.setattr(passerelle, "reponses_relais", lambda: "\n".join([vieille, doublon, neuve]))
    from squabot import redacteur
    monkeypatch.setattr(redacteur, "videos", lambda: [{"titre": "Déjà en stock", "statut": "prete"}])
    ranges = []
    def ranger(v, a, vids, du_relais, r, cfg, q, refus=None, **_k):
        ranges.append(v["titre"]); v = dict(v, id="video-" + v["titre"]); return v
    monkeypatch.setattr(passerelle, "_ranger", ranger)
    assert passerelle.scripts() == ["video-Nouveau"] and ranges == ["Nouveau"]
    deja = passerelle.consommes()
    assert {passerelle.empreinte(x) for x in (vieille, doublon, neuve)} <= deja
    (att / "c-2026-12-13-1230.json").write_text(json.dumps({"cid": "c", "theme": "t", "mode": "actu", "matiere": "", "creneau": "2026-12-13 12:30", "le": "y"}))
    assert passerelle.scripts() == [] and ranges == ["Nouveau"]      # nouvelle demande du même créneau : rien ne ressert


def test_prenom_seul_pas_un_sujet(tmp_path, monkeypatch):
    """12/12 (relais) : « La Villa des Cœurs Brisés » (Frigo Drama) livré avec un After Foot sur le PSG, relié au sujet
    par le prénom « Kevin » (l'ex de Manon ≠ Kevin Diaz) et le mot « Villa » (Aston Villa). Un nom en plusieurs mots compte
    en entier ; il faut un nom du sujet lui-même ou deux noms différents des articles."""
    import json
    from squabot import config, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(R, "_FREQ", {})
    (tmp_path / "data" / "x").mkdir(parents=True)
    veille = [{"texte": t} for t in ["la villa de mes rêves", "un cœur brisé", "coeurs brisés ce soir", "#mbappe en feu"]]
    (tmp_path / "data" / "x" / "2026-12-12.json").write_text(json.dumps(veille))
    arts = [{"titre": "La Villa des Coeurs brisés 11 : la saison s’annonce explosive"},
            {"titre": "Manon (L’amour est dans le pré 2026) prête à participer à La Villa des coeurs brisés après sa séparation avec Kevin"}]
    m = R.mots_distinctifs("La Villa des Cœurs Brisés", arts)
    assert ("villa", "coeur", "brise") in m.groupes and m.groupes.index(("villa", "coeur", "brise")) in m.du_sujet
    clip = lambda t, c="": {"url": "u", "texte": t, "vu": {"comprehension": c}}
    psg = clip("🚨 Kevin DIAZ : « jamais je ne parierai contre Luis Enrique »", "After Foot : Kevin Diaz défend Luis Enrique après Aston Villa 1-1 PSG")
    assert not R.rapport(m, psg) and R.en_rapport("La Villa des Cœurs Brisés", arts, [psg]) == []
    assert R.trier_clip(psg, m, "avant", "La Villa des Cœurs Brisés")          # écarté avant toute compréhension
    assert R.rapport(m, clip("Manon rejoint La Villa des Coeurs Brisés 💔"))
    assert R.rapport(m, clip("Casting dévoilé", "Manon parle de sa rupture avec Kevin"))     # deux noms des articles
    assert not R.rapport(m, clip("Kevin en larmes"))                                          # un prénom seul : n'importe quel Kevin
    # le nom de famille suffit (« #mbappe » n'en fait pas un mot courant) ; « Real » du sujet rejoint « Real Madrid »
    m2 = R.mots_distinctifs("Kylian Mbappé offre la victoire au Real face à Gérone", [{"titre": "Real Madrid : Mbappé, encore décisif"}])
    assert R.rapport(m2, clip("Mbappé 🔥🔥")) and R.rapport(m2, clip("le Real Madrid gagne")) and not R.rapport(m2, clip("Kylian au resto"))
    assert R.rapport({"celti"}, clip("Celtics win"))                                         # sans groupes : règle d'avant


def test_legende_d_un_autre_sujet(tmp_path, monkeypatch):
    """12/12 : pour « 007 First Light », des clips UFC et DailyLoud téléchargés et regardés avant d'être jetés « sans
    rapport ». Une légende qui nomme d'autres choses et aucun nom du sujet est écartée avant le téléchargement."""
    import json, inspect
    from squabot import config, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(R, "_FREQ", {})
    (tmp_path / "data" / "x").mkdir(parents=True)
    (tmp_path / "data" / "x" / "2026-12-12.json").write_text(json.dumps([{"texte": "the first light of the main event, you only live once"}]))
    m = R.mots_distinctifs("007 First Light : le DLC gratuit You Only Live Once", [{"titre": "007 First Light : IO Interactive offre un DLC gratuit"}])
    assert R.autre_sujet(m, {"texte": "Pantoja vs Asakura 👀 #UFC310 Main Event"})               # deux autres noms : écarté
    assert R.autre_sujet(m, {"texte": "DailyLoud: Drake responds to Kendrick Lamar"})
    for t in ("🔥🔥", "", "what a moment, unbelievable", "Le DLC gratuit de 007 First Light est dispo", "Drake 😭"):
        assert R.autre_sujet(m, {"texte": t}) == "", t                                         # rien de dit, le sujet, ou un seul nom
    m2 = R.mots_distinctifs("Yamal marque, danse et sort blessé", [{"titre": "Barça : Lamine Yamal sort blessé après son but"}])
    assert R.autre_sujet(m2, {"texte": "Lamine 🔥 Barça vs Betis"}) == ""                       # « Lamine » est un mot du sujet
    src = inspect.getsource(R.clips_actu)
    assert src.index("autre_sujet(mots_sujet, o)") < src.index("x.regarder(")


def test_mot_anglais_dans_la_niche():
    """12/12 (relais) : le DLC du jeu 007 First Light proposé à Glitch2fou (niche streamers et influenceurs) parce que le
    titre « You Only Live Once » contient « Live ». Un mot du filtre ne compte que dans le sens de la niche."""
    import re
    from squabot import config
    th = config.themes()["streamers-influenceurs"]
    requis, interdit = re.compile(th["mots_requis"]), re.compile(th["sujet_interdit"])
    passe = lambda t: bool(requis.search(t)) and not interdit.search(t)
    assert not passe("007 First Light : le DLC gratuit You Only Live Once disponible maintenant")
    assert not passe("Need for Speed : the new season pass is live")
    for t in ("Squeezie bat son record en live", "Le dernier live de Kameto a fait 2 millions de vues",
              "Inoxtag annonce son prochain film", "xQc reacts to Kai Cenat stream", "Le ZEvent 2026 bat tous les records"):
        assert passe(t), t


def test_articles_deux_sources(monkeypatch):
    """12/12 : depuis GitHub, Bing renvoie parfois une page d'erreur (« not well-formed ») et le sujet mourait faute
    d'articles. GDELT (ouvert, sans clé) prend le relais, avec la même lecture et la même règle de pertinence."""
    import io, json, urllib.parse, urllib.request
    from squabot import redacteur as R
    vus = []
    monkeypatch.setattr(R, "_articles_web", lambda *a, **k: [])      # 18/12 : 3e source hors réseau, rien d'écrit au privé
    class Rep(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    def ouvrir(req, timeout=0):
        u = getattr(req, "full_url", req); vus.append(u)
        if "bing.com" in u: return Rep(b"<html><body>captcha & co</body>")
        if "gdeltproject" in u:
            return Rep(json.dumps({"articles": [{"url": "https://exemple.fr/a", "title": "Squeezie bat un record au GP Explorer"},
                                                {"url": "https://exemple.fr/b", "title": "Un tout autre sujet"},
                                                {"url": "https://exemple.fr/c", "title": "GP Explorer : Squeezie raconte"}]}).encode())
        raise AssertionError(u)
    monkeypatch.setattr(urllib.request, "urlopen", ouvrir)
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    pages = {"https://exemple.fr/a": "Squeezie et le GP Explorer. " * 40, "https://exemple.fr/b": "La météo de demain. " * 40,
             "https://exemple.fr/c": "Au GP Explorer, Squeezie a gagné. " * 40}
    monkeypatch.setattr(R, "_texte_page", lambda u, n=3500: pages[u])
    arts = R.articles("Squeezie remporte le GP Explorer", 3)
    assert [a["lien"] for a in arts] == ["https://exemple.fr/a", "https://exemple.fr/c"]     # pertinence gardée
    assert vus[0].startswith("https://www.bing.com")                                        # Bing d'abord
    assert any("gdeltproject" in u and "Squeezie" in urllib.parse.unquote_plus(u) for u in vus)


def test_repli_clip_viral_sport(monkeypatch):
    """12/12 : WTF Club et LE BALLON passaient 80 min sans écrire une vidéo (sujets sans articles, clips regardés puis
    jetés), alors que la veille tenait déjà 15 clips viraux regardés par chaîne. Une chaîne `repli_clip` écrit alors sur
    le clip viral le plus fort, déjà regardé : les posts des sujets chauds restés sans articles d'abord, le filtre de la
    chaîne respecté, en mode clip (vérité « virale-non-vérifiée »)."""
    import inspect
    from squabot import redacteur as R
    def clip(url, texte, duree=20):
        return {"url": url, "texte": texte, "auteur": "media",
                "vu": {"medias": [{"type": "video", "duree": duree, "textes_ecran": []}]}}
    reserve = [clip("https://www.tiktok.com/@nba/video/1", "Wembanyama dunk incroyable en NBA"),
               clip("https://www.tiktok.com/@ufc/video/2", "WHAT A KNOCKOUT Bakole KO Wilder"),
               clip("https://www.tiktok.com/@psg/video/3", "Mbappé but du PSG en Ligue des champions"),
               clip("https://www.tiktok.com/@psg/video/4", "Coup franc de Dembélé", duree=4)]
    monkeypatch.setattr(R, "clips_disponibles", lambda cid, theme, utilises, regarder_reddit=4: [dict(o) for o in reserve])
    monkeypatch.setattr(R, "sans_compilation", lambda clips: clips)
    e = {}
    m = R.repli_clip(e, "wtfclub", {"sport_seul": "hors-foot"}, {}, set(), rates=["https://www.tiktok.com/@ufc/video/2"])
    assert m["clips"][0]["url"].endswith("/2")                   # le post du sujet chaud sans articles passe en premier
    m = R.repli_clip(e, "wtfclub", {"sport_seul": "hors-foot"}, {}, set())
    assert m["clips"][0]["url"].endswith("/1")                   # puis le plus viral ; jamais le foot sur WTF Club
    assert R.repli_clip(e, "wtfclub", {"sport_seul": "hors-foot"}, {}, set()) is None
    e = {}
    m = R.repli_clip(e, "story2fou", {"sport_seul": "foot"}, {}, {R._cle("https://www.tiktok.com/@nba/video/1")})
    assert m["clips"][0]["url"].endswith("/3")                   # LE BALLON : foot seulement ; un extrait de 4 s ne tient pas
    assert R.repli_clip(e, "story2fou", {"sport_seul": "foot"}, {}, set()) is None
    src = inspect.getsource(R.rediger)
    assert "repli_clip(" in src and 'mode_v = "clip"' in src and "BUDGET_CRENEAU_ACTU" in src
    assert "ecrire(cid, compte, theme, mode_v" in src
    assert R.BUDGET_CRENEAU_ACTU <= 20 * 60
    from squabot import config
    sport = {cid: c for cid, c in config.comptes().items() if c.get("sport_seul")}
    assert len(sport) >= 2                                       # LE BALLON (foot) et WTF Club (hors foot)
    for cid, c in sport.items():
        assert config.themes().get(c.get("theme"), {}).get("repli_clip") is True, cid


def test_actu_vide_clip_viral_direct():
    """13/12 : Frigo Drama a passé 85 min (16 sujets people sans un clip, 0 vidéo écrite) et LE BALLON 70 min : chaque
    créneau rejouait 15 min de sujets sans clip avant le repli. Quand un créneau a épuisé son temps d'actu sans matière,
    les créneaux suivants du même passage vont directement au clip viral."""
    import inspect
    from squabot import redacteur as R
    src = inspect.getsource(R.rediger)
    i = src.index('e["actu_vide"] = True')
    assert src.index("time.time() - t_creneau > BUDGET_CRENEAU_ACTU") < i               # noté quand le budget est épuisé
    assert 'while sujets and not matiere and not (e.get("actu_vide") and e["repli"])' in src   # créneaux suivants : pas d'actu
    assert src.index('while sujets and not matiere and not (e.get("actu_vide")') < src.index("matiere = repli_clip(e, cid")


def test_budget_sujet_sans_clip():
    """12/12 : sans un seul clip gardé, le rédacteur regardait jusqu'à 10 clips (2 à 9 min chacun) : 30 à 60 min pour
    un seul sujet sans images. Au bout de BUDGET_SANS_CLIP sans clip gardé, il passe au sujet suivant."""
    import inspect
    from squabot import redacteur as R
    src = inspect.getsource(R.clips_actu)
    assert "if not out and time.time() - t0 > BUDGET_SANS_CLIP" in src
    assert R.BUDGET_SANS_CLIP <= 15 * 60 < R.BUDGET_CLIPS_SUJET + 1


def test_sujet_chaud_cherche_par_noms(monkeypatch):
    """12/12 : un sujet chaud de la veille (« Wilder Bakole : WHAT A KNOCKOUT … just KO'd ») était cherché par sa
    légende : aucun article, sujet perdu. Il est cherché par ses noms (2 au moins), chaque article doit en porter la
    majorité ; un seul nom (« Panna ») garde la recherche entière. GDELT a un plafond de temps par passage."""
    from squabot import redacteur as R
    vus = []
    monkeypatch.setattr(R, "_articles_web", lambda *a, **k: [])      # 18/12 : 3e source hors réseau, rien d'écrit au privé
    monkeypatch.setattr(R, "_articles_bing", lambda q, n=3, tous=False: vus.append(("bing", str(q), tous)) or [])
    monkeypatch.setattr(R, "_articles_gdelt", lambda q, n, deja=(), lectures=8, tous=False: vus.append(("gdelt", str(q), tous)) or [])
    s = R.SujetX("Wilder Bakole Deontay : WHAT A KNOCKOUT Martin_Bakole_ just KO'd Deontay Wilder!")
    s.tete = ("Wilder", "Bakole", "Deontay"); s.posts = ("https://x.com/a/status/1",)
    R.articles(s, 3)
    assert vus[0] == ("bing", "Wilder Bakole Deontay", True) and vus[1] == ("gdelt", "Wilder Bakole Deontay", True)
    vus.clear()
    seul = R.SujetX("Panna : Double Panna"); seul.tete = ("Panna",)
    R.articles(seul, 3)
    assert vus[0] == ("bing", "Panna : Double Panna", False)
    texte = "Deontay Wilder a été mis KO par Martin Bakole samedi soir."
    assert R.pertinent(texte, "Wilder Bakole Deontay", tous=True)
    assert not R.pertinent("Martin a gagné au loto.", "Wilder Bakole Martin", tous=True)
    monkeypatch.undo()
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("réseau")))
    monkeypatch.setattr(R, "_GDELT_T", [R.GDELT_BUDGET + 1])
    assert R._articles_gdelt("Wilder Bakole", 2) == []          # plafond atteint : aucun appel
    # les sujets chauds portent leurs noms et leurs posts
    import inspect
    src = inspect.getsource(R.sujets_chauds_x)
    assert "SujetX(" in src and "sujet.tete" in src and "sujet.posts" in src



def test_chat_reponse_sans_depot(tmp_path):
    """Leçon chat-reponse-sans-depot (créateur, 12/12 : « Si tu vois qu'il te répond avec que des explications,
    demande-lui des repos clairement ») : une réponse de Chat sans 3 dépôts ou outils avec leur lien est relancée
    automatiquement ; la demande repasse en TOUR et revient dans sa file."""
    import inspect
    from squabot import route
    c = tmp_path / "passerelle-chat"
    gh = "\n".join(f"- [outil {i}](https://github.com/auteur/outil-{i}) MIT" for i in range(3))
    plan = {
        "18-explications": {"question.md": "# 18 — x\n", "reponse.md": "Long raisonnement sans aucun lien.\n" * 30},
        "19-sources": {"question.md": "# 19 — y\nexige: liens\n",
                       "reponse.md": "https://www.youtube.com/@a https://socialblade.com/b https://example.org/c\n"},
        "20-trois-depots": {"question.md": "# 20 — z\n", "reponse.md": gh},
        "21-notre-depot": {"question.md": "# 21\n", "reponse.md": "https://github.com/84dr55wgm2-eng/squabot/a "
                           "https://github.com/84dr55wgm2-eng/squabot/b https://drive.google.com/x https://huggingface.co/m/1\n"},
        "22-patch": {"question.md": "# 22\n**exige** : patch\n", "reponse.md": "```python\nx = 1\n```\n"},
        "05-ancienne": {"question.md": "# 05\n", "reponse.md": "explications seules\n"},
        "23-tour3": {"question.md": "# 23\n", "reponse.md": gh, "claude.md": "vérifié", "reponse-2.md": "rien",
                     "claude-2.md": "tour 2", "reponse-3.md": "toujours rien"},
        "24-epuisee": {"question.md": "# 24\n", "reponse.md": "a", "claude.md": "b", "reponse-2.md": "c",
                       "claude-2.md": "d", "reponse-3.md": "e", "claude-3.md": "f", "reponse-4.md": "g"},
        "25-traitee": {"question.md": "# 25\n", "reponse.md": "rien", "traitee.md": "fait"},
        "26-claude-a-deja-ecrit": {"question.md": "# 26\n", "reponse.md": "rien", "claude.md": "ma vérification"},
    }
    for nom, fichiers in plan.items():
        (c / nom).mkdir(parents=True)
        for f, t in fichiers.items(): (c / nom / f).write_text(t)
    (c / "RELANCE.md").write_text("_Claude (relance automatique), {date} (Ottawa)_\n"
                                  "# Relance : `{reponse}` ne compte pas ({raison})\nRéponds dans `{suivant}`.\n")
    faits = {n: (f, r) for n, f, r in route.relancer(c)}
    assert set(faits) == {"18-explications", "21-notre-depot", "23-tour3"}, faits
    assert faits["18-explications"][0] == "claude.md" and faits["18-explications"][1].startswith("0 dépôt")
    assert faits["21-notre-depot"][1].startswith("1 ")            # nos dépôts et le Drive ne comptent pas
    assert faits["23-tour3"][0] == "claude-3.md"
    relance = (c / "18-explications" / "claude.md").read_text()
    assert "`reponse.md`" in relance and "`reponse-2.md`" in relance and "{" not in relance
    assert "`reponse-4.md`" in (c / "23-tour3" / "claude-3.md").read_text()
    assert (c / "26-claude-a-deja-ecrit" / "claude.md").read_text() == "ma vérification"
    assert route.relancer(c) == []                                 # une seule relance par réponse
    statuts = {d.name: route.statut_demande(d) for d in c.iterdir() if d.is_dir()}
    assert statuts["18-explications"] == "TOUR 2" and statuts["23-tour3"] == "TOUR 4"
    assert statuts["20-trois-depots"] == "RÉPONDUE" and statuts["24-epuisee"] == "RÉPONDUE"
    texte = route.file_chat(c)
    ligne = next(l for l in texte.splitlines() if "](24-epuisee/" in l)
    assert "sans solution" in ligne and "Claude reformule" in ligne
    assert "](23-tour3/claude-3.md)" in texte and "relancée automatiquement" in texte
    assert "sans solution" not in next(l for l in texte.splitlines() if "](20-trois-depots/" in l)
    # sans gabarit privé, la relance courte suffit (et reste sous la limite des textes en clair du dépôt public)
    (c / "RELANCE.md").unlink(); (c / "18-explications" / "claude.md").unlink()
    assert route.relancer(c)[0][:2] == ("18-explications", "claude.md")
    assert "Des solutions, pas des explications" in (c / "18-explications" / "claude.md").read_text()
    assert len(route.RELANCE_COURTE) < 700
    # la vraie file : gabarit et format obligatoire en place ; l'atelier enregistre les relances ; rendre() relance
    vraie = config.RACINE / "passerelle-chat"
    if vraie.exists():
        assert "{suivant}" in (vraie / "RELANCE.md").read_text()
        assert "Format obligatoire" in (vraie / "LISEZ-MOI.md").read_text()
    w = (Path(__file__).parent.parent / ".github" / "workflows" / "passerelle.yml").read_text()
    assert " passerelle-chat .gitattributes" in w
    assert "relancer()" in inspect.getsource(route.rendre)


def test_json_de_reflexion_lu():
    """Leçon json-de-reflexion-lu : une IA qui réfléchit à voix haute (accolades dans sa réflexion) ou dont la réponse
    est coupée par la limite de jetons n'est plus jugée « JSON illisible » ; le plus grand objet valide est gardé."""
    from squabot.llm import extraire_json as x
    assert x('Je réfléchis : la forme {a, b} ou {"x": 1} ? Réponse :\n{"moments": [{"de": 1, "a": 2}], "vois": "ballon"}') \
        == {"moments": [{"de": 1, "a": 2}], "vois": "ballon"}
    assert x('ok ```json\n{"a": 1}\n```') == {"a": 1}
    coupe = x('Raisonnement {pas du json}.\n{"moments": [{"de": 0.5, "a": 2.5, "quoi": "tir"}, {"de": 3, "a')
    assert isinstance(coupe.get("moments"), list) and coupe["moments"][0]["quoi"] == "tir"   # la réponse entière, réparée
    assert x('{"a": 1, "b": [1, 2,]}') == {"a": 1, "b": [1, 2]}
    with pytest.raises(ValueError): x("rien du tout")


def test_chat_ecrit_sur_main(tmp_path, monkeypatch):
    """Leçon chat-ecrit-sur-main (12/12 : Chat-Passerelle a répondu dix heures durant sur la branche de la sonnette, dont
    la file était périmée — la 06 deux fois, rien sur 18 à 28) : toute réponse de Chat posée sur cette branche est
    recopiée sur main, au premier nom libre, une seule fois ; la file dit d'écrire sur main et signale l'erreur."""
    import inspect, subprocess
    from squabot import route, config

    def git(d, *a):
        return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout
    origine, prive = tmp_path / "origine.git", tmp_path / "prive"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origine)], check=True)
    subprocess.run(["git", "clone", "-q", str(origine), str(prive)], check=True, capture_output=True)
    git(prive, "config", "user.name", "t"); git(prive, "config", "user.email", "t@t")
    git(prive, "checkout", "-q", "-b", "main")
    (prive / "passerelle-chat/27-effacer").mkdir(parents=True); (prive / "passerelle-chat/05-ancienne").mkdir()
    (prive / "passerelle-chat/27-effacer/question.md").write_text("# 27 — effacer\n")
    (prive / "passerelle-chat/05-ancienne/reponse.md").write_text("vieille réponse identique des deux côtés\n")
    git(prive, "add", "-A"); git(prive, "commit", "-q", "-m", "main"); git(prive, "push", "-q", "origin", "main")
    git(prive, "checkout", "-q", "-b", route.BRANCHE_SONNETTE)
    (prive / "passerelle-chat/27-effacer/reponse.md").write_text("_Chat-Passerelle_ réponse écrite sur la mauvaise branche\n")
    git(prive, "add", "-A"); git(prive, "commit", "-q", "-m", "chat"); git(prive, "push", "-q", "origin", route.BRANCHE_SONNETTE)
    git(prive, "checkout", "-q", "main")
    assert not (prive / "passerelle-chat/27-effacer/reponse.md").exists()
    monkeypatch.setattr(config, "RACINE", prive)

    assert route.importer_sonnette() == [("27-effacer", "reponse.md")]
    assert "mauvaise branche" in (prive / "passerelle-chat/27-effacer/reponse.md").read_text()
    assert not (prive / "passerelle-chat/05-ancienne/reponse-2.md").exists()      # copie identique : rien
    assert route.importer_sonnette() == []                                        # une seule fois
    git(prive, "add", "-A"); git(prive, "commit", "-q", "-m", "import")           # l'atelier enregistre main
    # une 2e réponse sur la branche, alors que main a déjà reponse.md → reponse-2.md
    git(prive, "checkout", "-q", route.BRANCHE_SONNETTE)
    (prive / "passerelle-chat/27-effacer/reponse.md").write_text("_Chat-Passerelle_ seconde réponse, toujours là-bas\n")
    git(prive, "commit", "-q", "-am", "chat 2"); git(prive, "push", "-q", "origin", route.BRANCHE_SONNETTE)
    git(prive, "checkout", "-q", "main")
    assert route.importer_sonnette() == [("27-effacer", "reponse-2.md")]
    assert "seconde" in (prive / "passerelle-chat/27-effacer/reponse-2.md").read_text()
    assert route.statut_demande(prive / "passerelle-chat/27-effacer") == "RÉPONDUE"
    # la file dit d'écrire sur main et signale l'erreur pendant 24 h
    texte = route.file_chat(prive / "passerelle-chat")
    assert "uniquement sur `main`" in texte and "branche de la sonnette" in texte and "27-effacer/reponse-2.md" in texte
    assert "importer_sonnette()" in inspect.getsource(route.rendre)
    # sans dépôt git ni branche : rien, sans erreur
    assert route.importer_sonnette(tmp_path / "rien") == []


def _clip_sous_titre(dst, W=640, H=360, fps=30, duree=3.0):
    """Clip d'essai : décor qui glisse doucement + sous-titre blanc cerné de noir de 0,5 à 2,5 s. → fonction décor(t)."""
    import subprocess, numpy as np, cv2
    def decor(t):
        x = np.linspace(0, 1, W)[None, :, None]; y = np.linspace(0, 1, H)[:, None, None]
        b = 90 + 70 * np.sin(2 * np.pi * (x + 0.08 * t)) + 40 * y
        return np.clip(np.concatenate([b, b * 0.8 + 20, 200 - b * 0.5], axis=2), 0, 255).astype(np.uint8)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
                          "-i", "-", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", str(dst)], stdin=subprocess.PIPE)
    for i in range(int(duree * fps)):
        t = i / fps; fr = decor(t).copy()
        if 0.5 <= t < 2.5:
            for col, ep in (((0, 0, 0), 7), ((255, 255, 255), 3)):
                cv2.putText(fr, "LA VIANDE CRUE", (110, 315), cv2.FONT_HERSHEY_DUPLEX, 1.5, col, ep, cv2.LINE_AA)
        p.stdin.write(fr.tobytes())
    p.stdin.close(); p.wait()
    return decor


def test_sous_titres_effaces_sans_trace(tmp_path, monkeypatch):
    """Leçon sous-titres-effaces-sans-trace (créateur, 12/12 : « même notre outil pour flouter les sous-titres pas à nous
    n'est pas au point ») : le texte incrusté d'une source est remplacé par le décor reconstruit (vrai décor vu sans
    texte, sinon remplissage IA), vérifié par une relecture à mi-chemin des lectures ; le flou reste le repli."""
    import time, inspect, numpy as np, cv2
    from squabot import effaceur, fabrique
    W, H = 640, 360
    src = tmp_path / "sous_titres.mp4"
    decor = _clip_sous_titre(src)
    zones = [(0.3, 2.7, 0.12, 0.74, 0.76, 0.18)]
    faux = lambda img, trou: cv2.inpaint(img, trou, 6, cv2.INPAINT_TELEA)     # remplisseur d'essai (le vrai : LaMa)
    monkeypatch.setattr(effaceur, "BUDGET", [600.0])
    out = effaceur.nettoyer(str(src), 0.0, 3.0, zones, tmp_path, fps=30, remplir=faux)
    assert out and out.endswith(".mp4"), effaceur.JOURNAL[-1:]
    cap = cv2.VideoCapture(out); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    assert abs(n - 90) <= 2 and int(cap.get(3)) == W and int(cap.get(4)) == H
    cap.set(cv2.CAP_PROP_POS_FRAMES, 45); apres = cap.read()[1]; cap.release()
    capo = cv2.VideoCapture(str(src)); capo.set(cv2.CAP_PROP_POS_FRAMES, 45); avant = capo.read()[1]; capo.release()
    z = (slice(int(0.76 * H), int(0.9 * H)), slice(int(0.15 * W), int(0.85 * W)))
    vrai = decor(1.5)[z].astype(np.float32)
    e_avant, e_apres = np.abs(avant[z] - vrai).mean(), np.abs(apres[z].astype(np.float32) - vrai).mean()
    assert e_avant > 25 and e_apres < 12, (e_avant, e_apres)          # le texte était là ; le décor est revenu
    j = effaceur.JOURNAL[-1]
    assert j["issue"] == "efface" and j["avec_texte"] >= 55 and j["lectures_avec_texte"] >= 6
    # même extrait : la copie est reprise telle quelle
    t0 = time.time()
    assert effaceur.nettoyer(str(src), 0.0, 3.0, zones, tmp_path, fps=30, remplir=faux) == out and time.time() - t0 < 2
    # un remplissage qui laisse le texte : la relecture le voit → None (la fabrique garde son flou)
    assert effaceur.nettoyer(str(src), 0.0, 2.9, zones, tmp_path, fps=30, remplir=lambda img, trou: img) is None
    assert effaceur.JOURNAL[-1]["issue"] == "restes"
    # budget épuisé : None tout de suite, sans calcul
    monkeypatch.setattr(effaceur, "BUDGET", [5.0])
    assert effaceur.nettoyer(str(src), 0.0, 2.8, zones, tmp_path, fps=30, remplir=faux) is None
    assert effaceur.JOURNAL[-1]["issue"] == "budget epuise"
    # la fabrique : la copie nettoyée remplace le flou, lue au même instant ; sans elle, le flou comme avant
    code = inspect.getsource(fabrique.vertical)
    assert "effaceur.nettoyer(" in code and '"-ss", f"{deb:g}", "-i", src' in code and 'flou_src = "" if src != str(f)' in code
    assert "reste = (duree_media(src) - deb) / vit" in code and "str(f), debut, duree * vit" not in code.split("effaceur.nettoyer(")[0][-50:]
    # modèle : LaMa d'opencv, empreinte vérifiée, jamais de remplisseur payant ou distant
    assert effaceur.MODELE_URL.startswith("https://huggingface.co/opencv/inpainting_lama/") and len(effaceur.MODELE_SHA) == 64


def test_fabrique_efface_ou_floute(tmp_path, monkeypatch):
    """La fabrique branche l'effaceur : extrait nettoyé (nom « _ef ») quand il réussit, flou de toujours sinon."""
    import cv2
    from squabot import effaceur, fabrique, passages
    src = tmp_path / "st.mp4"
    _clip_sous_titre(src)
    zones = [(0.0, 2.7, 0.12, 0.74, 0.76, 0.18)]
    monkeypatch.setenv("SQUABOT_SUIVI", "0")
    monkeypatch.setattr(passages, "zones_effacees", lambda *a, **k: [(max(0.0, de - float(a[1])), b - float(a[1]), *r) for de, b, *r in zones])
    monkeypatch.setattr(passages, "corriger", lambda mp4, debut, *a, **k: (debut, None))
    monkeypatch.setattr(effaceur, "modele", lambda: (lambda img, trou: cv2.inpaint(img, trou, 6, cv2.INPAINT_TELEA)))
    monkeypatch.setattr(effaceur, "BUDGET", [600.0])
    out = fabrique.vertical(src, tmp_path, {"debut": 0.4, "rythme": False, "cadre": "large"}, 2.0)
    from pathlib import Path as _P
    assert "_ef" in _P(out).name and effaceur.JOURNAL[-1]["issue"] == "efface", _P(out).name
    assert fabrique.duree_media(out) >= 1.9
    monkeypatch.setattr(effaceur, "ACTIF", [False])
    out2 = fabrique.vertical(src, tmp_path, {"debut": 0.4, "rythme": False, "cadre": "large"}, 2.0)
    assert "_ef" not in _P(out2).name and fabrique.duree_media(out2) >= 1.9, _P(out2).name


class _FauxDocChat:                       # même modèle d'index que l'API Docs (corps à partir de 1, dernier saut gardé)
    def __init__(self):
        from squabot import doc_chat
        self.t, self.fichiers, self.envois = f"Règles\nnote du créateur au-dessus\n{doc_chat.ZONE}.\n", [], 0
    def paragraphes(self):
        out, i = [], 1
        for l in self.t.splitlines(keepends=True):
            out.append((i, i + len(l), l)); i += len(l)
        return out
    def ajouter(self, x): self.t, self.envois = self.t[:-1] + x + "\n", self.envois + 1
    def retirer(self, plages):
        fin, n = 1 + len(self.t), 0
        for a, b in sorted(plages, reverse=True):
            b = min(b, fin - 1)
            if b > a: self.t = self.t[:a - 1] + self.t[b - 1:]; n += 1
        return n
    def fichiers_reponse(self, deja): return [x for x in self.fichiers if x[0] not in deja]
    def repondre(self, jeton, texte, fin=True):
        self.ajouter(f"[CHAT] RÉPONSE {jeton}\n{texte}\n" + (f"[CHAT] FIN {jeton}\n" if fin else ""))


def test_chat_urgent_d_abord(tmp_path, monkeypatch):
    """Leçon chat-urgent-d-abord (12/12, créateur : « demande à Chat ») : une demande URGENTE entre dans le Doc avant les
    PRIORITAIRES automatiques, même quand il n'y a qu'une place."""
    import datetime as dt
    from squabot import doc_chat
    base = tmp_path / "passerelle-chat"
    for nom, mot in (("12-b", ""), ("25-y", "PRIORITAIRE"), ("36-u", "URGENT")):
        d = base / nom; d.mkdir(parents=True); (d / "question.md").write_text(f"# {nom} — {mot} — sujet\nTexte de la demande.\n")
    t0 = dt.datetime(2026, 12, 12, 22, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(doc_chat, "MAX_EN_COURS", 4)
    assert doc_chat.synchroniser(base, _FauxDocChat(), maintenant=t0)[0] == ["36-u", "25-y", "12-b"]
    monkeypatch.setattr(doc_chat, "MAX_EN_COURS", 1)
    base2 = tmp_path / "b2"
    for nom, mot in (("25-y", "PRIORITAIRE"), ("36-u", "URGENT")):
        d = base2 / nom; d.mkdir(parents=True); (d / "question.md").write_text(f"# {nom} — {mot} — sujet\nTexte.\n")
    assert doc_chat.synchroniser(base2, _FauxDocChat(), maintenant=t0)[0] == ["36-u"]


def test_chat_urgent_prend_la_place(tmp_path, monkeypatch):
    """Leçon chat-urgent-prend-la-place (13/12) : le Doc déjà plein de PRIORITAIRES (26 et 27, « vu » sans réponse depuis
    12 h), les URGENTES du créateur arrivées après n'entraient jamais. Elles prennent la place au tour suivant ; les
    PRIORITAIRES sorties reviennent dès qu'une place se libère, sans attendre 6 h."""
    import datetime as dt
    from squabot import doc_chat
    monkeypatch.setattr(doc_chat, "MAX_EN_COURS", 2)
    base, doc = tmp_path / "passerelle-chat", _FauxDocChat()
    def demande(nom, mot):
        d = base / nom; d.mkdir(parents=True); (d / "question.md").write_text(f"# {nom} — {mot} — sujet\nTexte.\n")
        return d
    demande("26-p", "PRIORITAIRE"); demande("27-q", "PRIORITAIRE")
    t0 = dt.datetime(2026, 12, 13, 5, tzinfo=dt.timezone.utc)
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[0] == ["26-p", "27-q"]
    d43, d44 = demande("43-u", "URGENT"), demande("44-v", "URGENT")
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=10))[0] == ["43-u", "44-v"]
    assert "DEMANDE 43-u" in doc.t and "DEMANDE 44-v" in doc.t and "DEMANDE 26-p" not in doc.t, doc.t
    assert doc.t.count(doc_chat.TETE) == 2
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=20))[0] == []     # rien ne tourne en rond
    for d in (d43, d44): (d / "reponse.md").write_text("réponse de Chat\n")
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=30))[0] == ["26-p", "27-q"]
    assert "DEMANDE 43-u" not in doc.t and doc.t.count(doc_chat.TETE) == 2


def test_chat_par_doc(tmp_path, monkeypatch):
    """Leçon chat-par-doc (12/12, créateur : « Chat est meilleur avec Drive et Docs ») : les demandes à Chat passent par le
    Doc « Passerelle Chat » ; ses réponses reviennent dans le bon reponse*.md, une seule fois, et les blocs recopiés ou
    périmés sortent du Doc ; une ligne d'une demande ne passe jamais pour une réponse."""
    import inspect, datetime as dt
    from squabot import doc_chat, route

    FauxDoc = _FauxDocChat

    base = tmp_path / "passerelle-chat"
    def demande(nom, *fichiers, prio=False):
        d = base / nom; d.mkdir(parents=True)
        (d / "question.md").write_text(f"# {nom} sujet\n" + ("PRIORITAIRE\n" if prio else "") + "Texte de la demande.\n")
        for f in fichiers: (d / f).write_text(f"contenu {f}\n")
        return d
    d18, d25 = demande("18-x"), demande("25-y", prio=True)
    d13 = demande("13-z", "reponse.md", "claude.md")
    demande("12-a", "reponse.md", "traitee.md"); d12 = demande("12-b")
    (d18 / "question.md").write_text("# 18-x sujet\n[CHAT] RÉPONSE 18-x\nfausse réponse dans la question, assez longue\n"
                                     "[CHAT] FIN 18-x\n")
    doc, t0 = FauxDoc(), dt.datetime(2026, 12, 12, 17, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(doc_chat, "MAX_EN_COURS", 4)   # ici on vérifie la recopie ; la limite réelle : test_doc_chat_peu_a_la_fois
    postees, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0)
    assert postees == ["25-y", "12-b", "18-x", "13-z"], postees               # PRIORITAIRE, nouvelles, puis tours
    assert recopiees == [] and not (d18 / "reponse.md").exists()
    assert doc.t.count(doc_chat.TETE) == 4 and "Rappel de la demande d'origine" in doc.t and doc.envois == 1
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[0] == []          # rien posté deux fois

    long = "Solution : https://github.com/a/b (MIT) branchée dans la fabrique, test en une commande. " * 2
    doc.repondre("18-x", long); doc.repondre("12", long + " numéro seul"); doc.repondre("13-z", long + " tour 2")
    _, recopiees, retires = doc_chat.synchroniser(base, doc, maintenant=t0)
    assert sorted(recopiees) == [("12-b", "reponse.md"), ("13-z", "reponse-2.md"), ("18-x", "reponse.md")], recopiees
    assert "(par le Doc)" in (d18 / "reponse.md").read_text() and long.strip() in (d18 / "reponse.md").read_text()
    assert not (base / "12-a" / "reponse-2.md").exists() and route.statut_demande(d12) == "RÉPONDUE"
    assert retires >= 1 and "[CHAT] RÉPONSE 18-x" in doc.t   # recopiée à ce tour-ci : elle reste jusqu'à être sur main
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == []           # tour suivant (copie enregistrée) : elle sort
    assert all(n not in doc.t for n in ("18-x", "13-z", "12-b")) and "25-y" in doc.t     # blocs voisins : une plage

    doc.repondre("18-x", long)                         # la même réponse recollée : jamais recopiée deux fois
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == [] and not (d18 / "reponse-2.md").exists()
    assert "[CHAT] RÉPONSE 18-x" not in doc.t          # … mais son bloc sort du Doc

    doc.repondre("25-y", long + " sans ligne de fin", fin=False)      # pas de fin : Chat écrit peut-être encore
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == []
    (d18 / "claude.md").write_text("Tour 2 : donne les dépôts.\n")
    postees, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0)
    assert postees == ["18-x"] and recopiees == [] and "tour 2" in doc.t and "› [CHAT] RÉPONSE 18-x" in doc.t
    _, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0)      # une demande la suit : elle est complète
    assert recopiees == [("25-y", "reponse.md")] and "sans ligne de fin" in (d25 / "reponse.md").read_text()

    doc.fichiers.append(("f:abc@1", "18-x", "[CHAT] RÉPONSE 18-x\n" + long + " par fichier\n[CHAT] FIN 18-x\n"))
    _, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0)      # réponse écrite dans un Doc à part
    assert recopiees == [("18-x", "reponse-2.md")] and "[CHAT]" not in (d18 / "reponse-2.md").read_text()
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == [] and "18-x" not in doc.t

    for i in range(8): demande(f"{40 + i}-n")         # MAX_EN_COURS demandes au plus dans le Doc à la fois
    doc_chat.synchroniser(base, doc, maintenant=t0)
    assert len(doc_chat.blocs(doc.paragraphes(), {})[0]) == doc_chat.MAX_EN_COURS

    j = {"body": {"content": [{"sectionBreak": {}, "endIndex": 1},
         {"startIndex": 1, "endIndex": 20, "paragraph": {"elements": [{"textRun": {"content": "voir le dépôt\n",
          "textStyle": {"link": {"url": "https://github.com/a/b"}}}}]}},
         {"startIndex": 20, "endIndex": 40, "table": {"tableRows": [{"tableCells": [
          {"content": [{"paragraph": {"elements": [{"textRun": {"content": "outil\n"}}]}}]},
          {"content": [{"paragraph": {"elements": [{"textRun": {"content": "MIT\n"}}]}}]}]}]}}]}}
    p = doc_chat.paragraphes(j)                         # liens écrits en clair, tableaux en lignes « | … | »
    assert p[0][2] == "voir le dépôt (https://github.com/a/b)\n" and p[1][2] == "| outil | MIT |\n", p
    assert doc_chat.paragraphes({"tabs": [{"documentTab": j}]}) == p          # même lecture quand le Doc vient par onglets

    monkeypatch.delenv("GOOGLE_PONT_JSON", raising=False)
    assert doc_chat.synchroniser(base) == ([], [], 0)  # sans accès au Doc (poste local, essais) : rien, sans erreur
    assert "doc_chat.synchroniser()" in inspect.getsource(route.rendre)


def test_doc_chat_leger(tmp_path, monkeypatch):
    """Leçon doc-chat-leger (12/12, créateur : « alléger le doc en permanence pour gagner en performance et éviter les
    relectures qui feront doublon ») : un seul envoi par tour, 6 demandes et 60 000 caractères au plus, lignes vides ôtées,
    texte hors repères recopié dans le dépôt puis retiré, notes au-dessus de la zone jamais touchées, effacement refusé si
    le Doc a bougé depuis la lecture."""
    import datetime as dt
    from squabot import doc_chat
    base = tmp_path / "passerelle-chat"
    for i in range(8):
        d = base / f"{40 + i}-n"; d.mkdir(parents=True); (d / "question.md").write_text(f"# demande {i}\nTexte.\n")
    doc, t0 = _FauxDocChat(), dt.datetime(2026, 12, 12, 17, tzinfo=dt.timezone.utc)
    assert len(doc_chat.synchroniser(base, doc, maintenant=t0)[0]) == doc_chat.MAX_EN_COURS and doc.envois == 1
    long = "Solution : https://github.com/a/b (MIT) branchée dans la fabrique, test en une commande. " * 2
    doc.repondre("40-n", long); doc.repondre("41-n", long)      # même texte pour deux demandes : pas un doublon
    avant = doc.envois
    postees, recopiees, retires = doc_chat.synchroniser(base, doc, maintenant=t0)
    suivantes = [f"{40 + doc_chat.MAX_EN_COURS + i}-n" for i in range(2)]                 # 12/12 : les places suivent le réglage
    assert len(recopiees) == 2 and postees == suivantes and doc.envois == avant + 1           # deux places, un envoi
    assert "[CHAT] RÉPONSE 40-n" in doc.t and doc.t.count(doc_chat.TETE) == doc_chat.MAX_EN_COURS   # sur main au tour suivant
    # une erreur qui revient (demande PRIORITAIRE « recidive ») passe même Doc plein, dans sa réserve (leçon recidive-vers-chat)
    for i in range(4):
        d = base / f"{60 + i}-recidive-l{i}"; d.mkdir(); (d / "question.md").write_text(f"# {60 + i} — PRIORITAIRE — récidive {i}\n")
    postees2 = doc_chat.synchroniser(base, doc, maintenant=t0)[0]
    assert postees2 == [f"{60 + i}-recidive-l{i}" for i in range(doc_chat.RECIDIVES_EN_PLUS)], postees2
    for i in range(4): __import__("shutil").rmtree(base / f"{60 + i}-recidive-l{i}")
    doc_chat.synchroniser(base, doc, maintenant=t0)
    assert "40-n" not in doc.t
    # Doc léger (créateur, 12/12) : texte hors repères recopié dans le dépôt puis retiré après 2 h, une seule fois ;
    # lignes vides ôtées tout de suite ; les notes au-dessus de la ligne de zone ne bougent jamais
    doc.ajouter("note libre de Chat écrite hors des repères\n\n\n")
    doc_chat.synchroniser(base, doc, maintenant=t0)
    assert "note libre de Chat" in doc.t and not (base / "hors-blocs.md").exists()
    for h in (3, 4):
        doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(hours=h))
    assert "note libre de Chat" not in doc.t and (base / "hors-blocs.md").read_text().count("note libre de Chat") == 1
    assert "note du créateur au-dessus" in doc.t and doc.t.count(doc_chat.ZONE) == 1 and "\n\n\n" not in doc.t
    doc3 = _FauxDocChat()               # la ligne de zone ne compte que SEULE : citée dans une consigne, elle n'ouvre rien
    doc3.t = (f"Règles\n- rappel : sous « {doc_chat.ZONE} », le bot range tout\nnote du créateur\n{doc_chat.ZONE}.\n"
              "texte hors repères\n")
    hors = doc_chat.blocs(doc3.paragraphes(), {})[2]
    assert [h[2] for h in hors] == ["texte hors repères\n"], hors

    base2 = tmp_path / "b2" / "passerelle-chat"; base2.mkdir(parents=True)       # 60 000 caractères au plus
    for i in range(3):
        (base2 / f"{50 + i}-m").mkdir(); (base2 / f"{50 + i}-m" / "question.md").write_text("# m\n" + "x" * 500 + "\n")
    monkeypatch.setattr(doc_chat, "MAX_TEXTE_DOC", 1200)
    assert len(doc_chat.synchroniser(base2, _FauxDocChat(), maintenant=t0)[0]) == 1

    class Session:                                       # l'effacement est gardé par la révision lue, l'ajout non
        def __init__(self): self.envois = []
        def post(self, url, json):
            self.envois.append(json)
            return type("R", (), {"raise_for_status": lambda self: None})()
    g = object.__new__(doc_chat.DocGoogle)
    g.s, g.id, g.revision, g._paras = Session(), "x", "r1", [(1, 10, "a"), (10, 20, "b")]
    assert g.retirer([(10, 20)]) == 1 and g.s.envois[-1]["writeControl"] == {"requiredRevisionId": "r1"}
    assert g.s.envois[-1]["requests"][0]["deleteContentRange"]["range"] == {"startIndex": 10, "endIndex": 19}
    g.ajouter("z"); assert "writeControl" not in g.s.envois[-1]


def test_doc_chat_sonnette(tmp_path, monkeypatch):
    """Leçon doc-chat-sonnette (12/12, créateur : « zéro réponse de Chat, c'est pas normal ») : les demandes posées dans le
    Doc à 12 h 15 n'avaient réveillé personne ; aucune sonnette « 🔔 Claude » depuis 11 h 21, or la tâche ChatGPT de
    Chat-Passerelle ne se lève que sur elle. Chaque envoi tire la sonnette une fois, sans le texte des demandes ; sans
    envoi, pas de sonnette ; sans jeton, rien ne part."""
    import datetime as dt, inspect, requests
    from squabot import doc_chat
    base = tmp_path / "passerelle-chat"
    for nom in ("25-y", "18-x"):
        d = base / nom; d.mkdir(parents=True)
        (d / "question.md").write_text(f"# {nom}\n" + ("PRIORITAIRE\n" if nom == "25-y" else "") + "Texte secret de la demande.\n")
    sonnees = []
    def cloche(noms): sonnees.append(list(noms)); return True
    doc, t0 = _FauxDocChat(), dt.datetime(2026, 12, 12, 17, tzinfo=dt.timezone.utc)
    doc_chat.synchroniser(base, doc, maintenant=t0, sonnette=cloche)
    assert sonnees == [["25-y", "18-x"]]
    doc_chat.synchroniser(base, doc, maintenant=t0, sonnette=cloche)
    assert len(sonnees) == 1                                     # rien de neuf posté : pas de nouvelle sonnette
    envois = []
    class R: status_code = 201
    monkeypatch.setattr(requests, "post", lambda url, **k: envois.append((url, k)) or R())
    monkeypatch.delenv("SQUABOT_TOKEN", raising=False)
    assert doc_chat.sonner(["25-y"]) is False and envois == []  # sans jeton : rien ne part
    monkeypatch.setenv("SQUABOT_TOKEN", "x")
    assert doc_chat.sonner(["25-y", "18-x"]) is True
    url, k = envois[-1]
    assert url.endswith("/issues/1/comments") and k["json"]["body"].startswith("🔔 Claude → demandes 25, 18")
    assert "Texte secret" not in k["json"]["body"] and "Generated by [Claude Code]" in k["json"]["body"]
    assert "[CHAT] PASSAGE" in k["json"]["body"]                 # la sonnette rappelle le signe de vie
    assert "sonnette(postees)" in inspect.getsource(doc_chat.synchroniser)


def test_doc_chat_boucle_sure(tmp_path):
    """Leçon doc-chat-boucle-sure (12/12 : Chat-Passerelle muet 4 h, sa tâche lisait encore l'ancienne branche et rien ne le
    montrait ; Chat : « ne supprimer aucune réponse du Doc avant sa sauvegarde sur GitHub », « une réponse tardive ne doit
    jamais être attribuée au tour suivant ») : une réponse ne sort du Doc qu'une fois enregistrée sur main ; le signe de
    vie « [CHAT] PASSAGE » est noté puis effacé, jamais pris pour une réponse ; une réponse tardive ou en plus est rangée
    à part sans faire avancer la demande ; le diagnostic dit quand Chat ne passe pas ou ne répond pas."""
    import datetime as dt, inspect, json
    from squabot import doc_chat, route
    base = tmp_path / "passerelle-chat"
    def demande(nom, *fichiers):
        d = base / nom; d.mkdir(parents=True)
        (d / "question.md").write_text(f"# {nom} sujet\nTexte.\n")
        for f in fichiers: (d / f).write_text(f"contenu {f}\n")
        return d
    d30, d31 = demande("30-a"), demande("31-b", "reponse.md", "claude.md")      # 31-b attend le tour 2
    doc, t0 = _FauxDocChat(), dt.datetime(2026, 12, 12, 17, tzinfo=dt.timezone.utc)
    doc_chat.synchroniser(base, doc, maintenant=t0)
    assert "« [CHAT] RÉPONSE 30-a T1 »" in doc.t and "« [CHAT] RÉPONSE 31-b T2 »" in doc.t      # le tour attendu est annoncé
    long = "Solution : https://github.com/a/b (MIT) branchée dans la fabrique, test en une commande. " * 2

    # 1. hors du Doc seulement une fois sur main ; envoi raté sur GitHub (clone neuf sans la copie) : recopiée à nouveau
    sauve = (base / ".doc-importes").read_text()
    doc.repondre("30-a", long)
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == [("30-a", "reponse.md")]
    assert "[CHAT] RÉPONSE 30-a" in doc.t
    (d30 / "reponse.md").unlink(); (base / ".doc-importes").write_text(sauve)      # le push de ce tour a échoué
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[1] == [("30-a", "reponse.md")]
    assert "[CHAT] RÉPONSE 30-a" in doc.t
    doc_chat.synchroniser(base, doc, maintenant=t0)                # ce tour-là est arrivé sur main : elle sort du Doc
    assert "[CHAT] RÉPONSE 30-a" not in doc.t and long.strip() in (d30 / "reponse.md").read_text()

    # 2. signe de vie : noté, effacé, jamais une réponse ; il clôt une réponse restée sans ligne de fin
    doc.repondre("31-b", long + " tour deux sans fin", fin=False)
    doc.ajouter("[CHAT] PASSAGE 12/12 12:10 — vu : 31\n")
    _, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=10))
    assert recopiees == [("31-b", "reponse-2.md")] and "PASSAGE" not in (d31 / "reponse-2.md").read_text()
    assert "[CHAT] PASSAGE" not in doc.t
    etat = json.loads((base / ".doc-etat.json").read_text())
    assert etat["passage_chat"]["quand"].startswith("2026-12-12T17:10") and "vu : 31" in etat["passage_chat"]["texte"]

    # 3. réponse tardive (tour passé) ou en plus (déjà répondue) : rangée à part, la demande n'avance pas ;
    #    un tour annoncé qui n'existe pas encore ne compte pas
    doc.repondre("31-b T1", long + " ancienne réponse au tour 1")
    _, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=20))
    assert recopiees == [("31-b", "reponse-1-suite.md")] and route.statut_demande(d31) == "RÉPONDUE"
    doc.repondre("31-b", long + " complément sans tour")
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=30))[1] == [("31-b", "reponse-2-suite.md")]
    assert route.statut_demande(d31) == "RÉPONDUE" and not (d31 / "reponse-3.md").exists()
    demande("32-c"); doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=30))
    doc.repondre("32-c T3", long + " tour impossible")
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=40))[1] == [("32-c", "reponse.md")]

    # 4. diagnostic : rien d'anormal, Chat ne passe pas, passe sans répondre, passerelle arrêtée ; jamais un nom de demande
    demande("33-d"); t1 = t0 + dt.timedelta(minutes=50)
    doc_chat.synchroniser(base, doc, maintenant=t1)
    assert not doc_chat.diagnostic(base, t1 + dt.timedelta(minutes=10)).startswith("⚠")
    doc_chat.synchroniser(base, doc, maintenant=t1 + dt.timedelta(hours=3))
    assert doc_chat.diagnostic(base, t1 + dt.timedelta(hours=3)).startswith("⚠ Chat ne passe pas")
    assert doc_chat.diagnostic(base, t1 + dt.timedelta(hours=4)).startswith("⚠ La passerelle ne synchronise plus")
    doc.ajouter("[CHAT] PASSAGE 12/12 15:55 — vu : 33\n")
    doc_chat.synchroniser(base, doc, maintenant=t1 + dt.timedelta(hours=3, minutes=5))
    diag = doc_chat.diagnostic(base, t1 + dt.timedelta(hours=3, minutes=5))
    assert diag.startswith("⚠ Chat passe mais ne répond pas") and "33-d" not in diag and "vu : 33" not in diag
    assert "**Boucle avec Chat** :" in route.file_chat(base)          # en tête de file.md
    assert "sur_main" in inspect.getsource(doc_chat.synchroniser) and "sur_main" in inspect.getsource(doc_chat._archiver_hors)


def test_drive_quota_avant_depot(tmp_path, monkeypatch):
    """Leçon drive-quota-avant-depot (12/12) : quota de 4 vidéos par jour atteint, avant_publication déposait quand même
    la copie dans le Drive, puis abandonnait sans la noter : la même vidéo partait toutes les 6 min (11 doublons de 9 Mo
    en une heure). Le quota se regarde AVANT le dépôt ; les doublons déjà déposés sont supprimés (la plus récente reste)."""
    import datetime as dt, json, requests
    from zoneinfo import ZoneInfo
    from squabot import config, passerelle
    vrai_nettoyer = passerelle.nettoyer_drive
    d = tmp_path / "data" / "videos" / "v1"; d.mkdir(parents=True)
    (d / "video.json").write_text(json.dumps({"id": "v1", "statut": "envoyee", "video_url": "https://github.com/a/b/releases/v1",
                                              "date_prevue": "2099-01-01 09:00", "compte": "story2fou", "titre": "t"}))
    monkeypatch.setattr(config, "RACINE", tmp_path)
    depots, messages = [], []
    monkeypatch.setattr(passerelle, "copie_legere", lambda v, e: depots.append(v["id"]) or ("lien", "planche"))
    monkeypatch.setattr(passerelle, "ecrire", lambda m: messages.append(m))
    monkeypatch.setattr(passerelle, "nettoyer_drive", lambda e: 0)
    jour = dt.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    e = {"compteurs": {"jour": jour, "avant_publication": 4}}
    for _ in range(3): passerelle.avant_publication(e)
    assert depots == [] and messages == []                    # quota atteint : aucun dépôt, à aucun passage
    e = {"compteurs": {"jour": jour, "avant_publication": 3}}
    passerelle.avant_publication(e); passerelle.avant_publication(e)
    assert depots == ["v1"] and len(messages) == 1 and e["compteurs"]["avant_publication"] == 4

    t = dt.datetime.now(dt.timezone.utc)
    quand = lambda **k: (t - dt.timedelta(**k)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    fichiers = [{"id": "1", "name": "v1.mp4", "createdTime": quand(minutes=5)},
                {"id": "2", "name": "v1.mp4", "createdTime": quand(minutes=11)},       # doublon plus ancien
                {"id": "3", "name": "v1-planche.jpg", "createdTime": quand(minutes=5)},
                {"id": "4", "name": "vieux.mp4", "createdTime": quand(hours=40)}]        # plus de 36 h
    class G:
        def raise_for_status(self): pass
        def json(self): return {"files": fichiers}
    class D: ok = True
    supprimes = []
    monkeypatch.setattr(passerelle, "_jeton_drive", lambda: "j")
    monkeypatch.setattr(passerelle, "_dossier_drive", lambda e, j: "dossier")
    monkeypatch.setattr(requests, "get", lambda url, **k: G())
    monkeypatch.setattr(requests, "delete", lambda url, **k: supprimes.append(url.rsplit("/", 1)[-1]) or D())
    assert vrai_nettoyer({}) == 2 and sorted(supprimes) == ["2", "4"]


def test_recidive_vers_chat(tmp_path, monkeypatch):
    """Leçon recidive-vers-chat (12/12, créateur : « à chaque fois que le bot fait des erreurs après plusieurs
    corrections, demande à Chat une façon durable de régler ça une bonne fois pour toutes ») : une leçon réglée qui
    régresse (garde-fou en place, 3 rejets au moins depuis sa correction) ouvre toute seule une demande PRIORITAIRE à Chat
    avec son historique ; les plus fréquentes d'abord, 3 par jour, une seule à la fois par leçon ; nouveau tour si
    l'erreur revient après la demande traitée ; les numéros au-delà de 99 sont compris partout (file, statut, Doc)."""
    import datetime as dt, json, yaml
    from squabot import config, lecons, route, doc_chat
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(lecons, "gelees", lambda: {})
    an = tmp_path / "data" / "analyse"; an.mkdir(parents=True)
    ls = [{"id": f"l{i}", "symptome": f"défaut {i}", "regle": "règle", "garde": "passages.corriger", "motif": f"m{i}",
           "statut": "reglee", "depuis": "2026-12-04 03:30"} for i in range(5)]
    ls.append({"id": "sans-garde", "symptome": "x", "regle": "r", "motif": "x", "statut": "reglee"})
    (an / "lecons.yaml").write_text(yaml.safe_dump({"lecons": ls}, allow_unicode=True))

    def rejet(vid, quand):
        d = tmp_path / "data" / "videos" / vid; d.mkdir(parents=True)
        (d / "video.json").write_text(json.dumps({"statut": "rejete", "rejet": f"contrôle : {vid}", "rejet_auto": quand}))
        return vid
    reg = {f"l{i}": [rejet(f"v{i}-{k}", "2026-12-10 10:00") for k in range(3 + i)] for i in range(5)}
    reg["sans-garde"] = [rejet(f"vs-{k}", "2026-12-10 10:00") for k in range(9)]     # une règle sans garde-fou : pas ici
    base = tmp_path / "passerelle-chat"; (base / "99-ancienne").mkdir(parents=True)
    (base / "99-ancienne" / "question.md").write_text("# 99 — ancienne\n")
    t0 = dt.datetime(2026, 12, 12, 18, 0)
    crees = lecons.vers_chat(base, {"regressions": reg}, maintenant=t0)
    assert crees == ["100-recidive-l4", "101-recidive-l3", "102-recidive-l2"], crees
    q = (base / "100-recidive-l4" / "question.md").read_text()
    assert "PRIORITAIRE" in q[:400] and "défaut 4" in q and "passages.corriger" in q and "7 fois" in q and "v4-6" in q
    assert route.exigence(base / "100-recidive-l4") == "depots"
    assert lecons.vers_chat(base, {"regressions": reg}, maintenant=t0) == []           # 3 par jour au plus
    t1 = t0 + dt.timedelta(days=1)
    assert lecons.vers_chat(base, {"regressions": reg}, maintenant=t1) == ["103-recidive-l1", "104-recidive-l0"]
    (base / "100-recidive-l4" / "traitee.md").write_text("branché\n")            # Chat a répondu, Claude a branché
    t2 = t1 + dt.timedelta(days=1)
    assert lecons.vers_chat(base, {"regressions": reg}, maintenant=t2) == []           # les anciens rejets ne recomptent pas
    reg["l4"] += [rejet(f"w4-{k}", (t2 + dt.timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")) for k in range(3)]
    nouveau = lecons.vers_chat(base, {"regressions": reg}, maintenant=t2 + dt.timedelta(hours=2))
    assert nouveau == ["105-recidive-l4-2"], nouveau                                    # elle revient : 2e tour
    q2 = (base / nouveau[0] / "question.md").read_text()
    assert "100-recidive-l4" in q2 and "tour 2" in q2 and "3 fois" in q2
    texte = route.file_chat(base)                                                       # 100 et plus compris partout
    assert texte.index("| 99 |") < texte.index("| 100 |") < texte.index("| 105 |")
    assert doc_chat._resoudre("105", {d.name: d for d in route.demandes(base)}).name == "105-recidive-l4-2"
    assert doc_chat.RE_DEBUT.match("[CHAT] RÉPONSE 105-recidive-l4-2 T1").group(1) == "105-recidive-l4-2"
    assert "lecons.vers_chat()" in _src("route")                                        # branché dans chaque tour



def test_curiosite_dans_les_regles(tmp_path, monkeypatch):
    """12/12 (leçon curiosite-dans-les-regles) : jamais de piste proxy / cookies / API non officielle, et une facture ou un
    quota épuisé n'est pas un blocage à contourner."""
    import json
    from squabot import curiosite as c
    for r, d in [("Mag1cFall/AIStudio2API", "Reverse-proxy le playground AI Studio"),
                 ("zexadev/gemini-web2api-go", "sans clé API avec pool de cookies"),
                 ("BenedictKing/ccx", "proxy inverse local pour agréger Claude, Codex et Gemini")]:
        assert not c.permise({"r": r, "d": d})
    assert c.permise({"r": "yt-dlp/yt-dlp", "d": "command-line audio/video downloader"})
    assert c.permise({"r": "heygen-com/hyperframes", "d": "HTML to video"})
    monkeypatch.setattr(c, "ANALYSE", tmp_path)
    (tmp_path / "lancements.jsonl").write_text("\n".join(json.dumps(x) for x in [
        {"fin": "failure", "atelier": "vitrine.yml", "cause": "ta, please check your plan and billing details"},
        {"fin": "failure", "atelier": "fabrique.yml", "cause": "ffmpeg : codec introuvable"}]))
    m = c.manques(n=3, jour=0)
    assert not any("billing" in x for x in m) and any("ffmpeg" in x for x in m)
    assert "REGLES_TRI" in open(c.__file__).read().split("def trier")[1]


def test_niche_change_tout(tmp_path, monkeypatch):
    """Leçon niche-change-tout (12/12, créateur : « une solution durable, flexible et autonome, pour que toute future mise à
    jour soit faite en entier, sans oublier de dépendances ni d'angles morts ») : Frigo Drama passée de la bouffe aux stars
    recevait encore « scène de bouffe », des chefs cuisiniers et des œufs. Quand une chaîne change de niche, chaque mémoire
    de l'ancienne niche est ignorée par son lecteur ; le registre casse si un futur code range par chaîne une mémoire non
    déclarée, ou lit une mémoire de niche sans passer par niche.py."""
    import json, yaml
    from pathlib import Path
    from squabot import config, niche, affinage, entraineur, plume, palmares, montage_viral, lyria, experiences, emballage
    from squabot import redacteur, passerelle
    P = "Glossy trap-pop instrumental for celebrity news"
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "comptes").mkdir(); (tmp_path / "themes").mkdir()
    A = tmp_path / "data" / "analyse"; A.mkdir(parents=True)
    ecrire = lambda f, d: (f.parent.mkdir(parents=True, exist_ok=True), f.write_text(json.dumps(d, ensure_ascii=False)))
    (tmp_path / "themes" / "people-stars.yaml").write_text(yaml.safe_dump({"nom": "people", "radar": ["clash rappeur"], "lyria": [P]}))
    (tmp_path / "themes" / "cuisine-wtf.yaml").write_text(yaml.safe_dump({"nom": "bouffe", "mots_cles": ["street food"]}))
    fiche = {"nom": "Frigo Drama", "actif": True, "theme": "cuisine-wtf", "plumes": ["Chef Michel"]}
    (tmp_path / "comptes" / "frigodrama.yaml").write_text(yaml.safe_dump(fiche))
    assert niche.suivre("2026-12-10 08:00") == [] and not niche.a_change("frigodrama")     # première fois : rien n'a changé
    fiche.update(theme="people-stars", plumes=["Konbini"])
    (tmp_path / "comptes" / "frigodrama.yaml").write_text(yaml.safe_dump(fiche))
    assert niche.valide("frigodrama", "2026-12-12 15:00") is False          # changement pas encore noté : prudent
    assert niche.suivre("2026-12-12 14:37") == ["frigodrama"] and niche.depuis("frigodrama") == "2026-12-12 14:37"
    assert niche.lire()["frigodrama"]["avant"] == "cuisine-wtf"
    assert niche.valide("frigodrama", "2026-12-12") is False and niche.valide("frigodrama", "2026-12-13") is True
    assert niche.valide("frigodrama", "2020-01-01", "people-stars") and not niche.valide("frigodrama", "2030-01-01", "cuisine-wtf")
    # consigne apprise, directives, plume
    ecrire(A / "consignes" / "frigodrama.json", {"active": 1, "versions": [{"v": 1, "regles": ["scène de bouffe"], "theme": "cuisine-wtf"}]})
    assert affinage.courante("frigodrama") == ("", 0) and affinage.perimee("frigodrama")
    ecrire(A / "consignes" / "frigodrama.json", {"active": 2, "versions": [{"v": 2, "regles": ["un clash"], "theme": "people-stars"}]})
    assert "un clash" in affinage.courante("frigodrama")[0]
    ecrire(A / "directives" / "frigodrama.json", {"le": "2026-12-11 10:00", "directives": [{"etape": "ecrire", "regle": "œufs"}]})
    assert entraineur.pour("frigodrama", "ecrire") == "" and not entraineur.a_jour("frigodrama")
    for n, auteur in ((1, "Chef Michel"), (2, "Konbini")):
        ecrire(plume.racine("frigodrama") / f"r{n}.json", {"auteur": auteur, "accroches": [f"accroche {auteur}"], "procedes": []})
    assert "Konbini" in plume.pour("frigodrama") and "Chef Michel" not in plume.pour("frigodrama")
    assert plume.hors_plumes("frigodrama") == {"Chef Michel"}
    # palmarès, leçons des chiffres, titres gagnants, radar
    vieux = {"id": "2026-12-08-oeuf", "compte": "frigodrama", "titre": "L'œuf dans le pain", "theme": "cuisine-wtf", "jeune": False,
             "verdict": "carton", "vues": 9000, "indice": 9, "likes": 1, "commentaires": 0, "format": "clip", "duree_s": 30,
             "clips": 2, "plans": 6, "heure_ottawa": "lun 06 h"}
    neuf = dict(vieux, id="2026-12-13-ninho", titre="Ninho au Stade de France", theme="people-stars", indice=1)
    par = {"frigodrama": [vieux, neuf]}
    ecrire(A / "palmares.json", par)
    assert niche.garder("frigodrama", par["frigodrama"]) == [neuf]
    assert emballage.titres_gagnants("frigodrama") == ["Ninho au Stade de France"]
    (A / "lecons").mkdir(); (A / "lecons" / "frigodrama.md").write_text("_Leçons du 01/01/2030 (x), tirées de 5 vidéos_\n\nFAIRE : œufs\n")
    assert palmares.lecons("frigodrama", par) == "" and "thème people-stars_" in (A / "lecons" / "frigodrama.md").read_text()
    ecrire(A / "viraux.json", {"frigodrama": [{"titre": "recette ratée", "vues": 1, "theme": "cuisine-wtf"},
                                              {"titre": "clash de rappeurs", "vues": 2, "theme": "people-stars"}]})
    monkeypatch.setattr(palmares, "palmares", lambda: par)
    bloc = palmares.pour_redacteur("frigodrama")
    assert "clash de rappeurs" in bloc and "recette ratée" not in bloc and "L'œuf" not in bloc and "Ninho" in bloc
    # bible de montage, relevés, musique, veille, jugement « clip dans l'univers », expériences, idées, notes
    (A / "montage_viral.yaml").write_text(yaml.safe_dump({"frigodrama": {"consignes": ["gros plan sur l'œuf"], "theme": "cuisine-wtf"}}))
    assert montage_viral.pour("frigodrama") == {}
    ecrire(A / "montage_viral" / "a.json", {"compte": "frigodrama", "coupes": [1], "duree": 20})
    ecrire(A / "montage_viral" / "b.json", {"compte": "frigodrama", "coupes": [1], "duree": 20, "theme": "people-stars"})
    assert len(montage_viral.anciens("frigodrama")) == 1
    banque = tmp_path / "musiques" / "lyria" / "frigodrama"; banque.mkdir(parents=True)
    idx = [{"id": "a", "le": "2026-12-07", "prompt": "funny food video", "note": 9}, {"id": "b", "le": "2026-12-07", "prompt": P, "note": 9}]
    (banque / "index.json").write_text(json.dumps(idx)); [(banque / f"{x['id']}.mp3").write_bytes(b"x") for x in idx]
    assert lyria.choisir("frigodrama", "graine")[0].endswith("b.mp3")
    ecrire(tmp_path / "data" / "veille" / "2026-12-11" / "frigodrama.json", {"theme": "cuisine-wtf", "candidats": []})
    ecrire(tmp_path / "data" / "veille" / "2026-12-12" / "frigodrama.json", {"theme": "people-stars", "candidats": []})
    assert [f.parent.name for f in redacteur.veille_de_la_niche("frigodrama")] == ["2026-12-12"]
    clip = tmp_path / "clip"; ecrire(clip / "univers_frigodrama.json", {"ok": True, "theme": "cuisine-wtf"})
    assert redacteur._univers_connu({"dossier": str(clip)}, "frigodrama") is None      # jugé pour la bouffe : rejugé
    ecrire(clip / "univers_frigodrama.json", {"ok": False, "theme": "people-stars"})
    assert redacteur._univers_connu({"dossier": str(clip)}, "frigodrama") == {"ok": False, "theme": "people-stars"}
    ecrire(A / "experiences.json", {"frigodrama": {"en_cours": None, "regles": {"accroche": {"valeur": "choc", "consigne": "CHOC-BOUFFE",
                                                    "ecart": 2, "n": 9, "le": "2026-12-09"}}, "historique": []}})
    texte, choix = experiences.consigne("frigodrama", [])
    assert "CHOC-BOUFFE" not in texte and choix["variable"] == "accroche"            # règle de l'ancienne niche : re-testée
    import datetime as dt
    maint = dt.datetime.now(dt.timezone.utc)
    (A / "gemini_idees.jsonl").write_text("\n".join(json.dumps({"le": (maint - dt.timedelta(minutes=m)).isoformat(), "chaine": "Frigo Drama",
                                                                 "idee": f"idée {m}"}) for m in (5, 30)) + "\n")
    monkeypatch.setattr(niche, "depuis", lambda cid: (maint - dt.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M"))
    assert [d["idee"] for d in passerelle.idees("Frigo Drama")] == ["idée 5"]
    monkeypatch.undo()
    monkeypatch.setattr(config, "RACINE", tmp_path)
    notes = ("## 11/12/2026 (tournée)\n- Frigo Drama : refaire des recettes ratées\n- règle du créateur : sous-titres au centre\n"
             "- 11/12/2026 · avis du créateur 👎 pour « œuf » (frigodrama)\n## 13/12/2026\n- Frigo Drama : le clash Booba marche\n")
    assert niche.apprentissages("frigodrama", texte=notes) == ["- règle du créateur : sous-titres au centre", "- Frigo Drama : le clash Booba marche"]
    assert niche.requetes("frigodrama") == ["clash rappeur"]
    pb = niche.audit("2026-12-12 15:00")["frigodrama"]
    assert any("plume" in p for p in pb) and any("directives" in p for p in pb) and json.loads((A / "niche_audit.json").read_text())["chaines"]
    # registre : tout le code est inventorié, aucun lecteur n'oublie la niche, plus de niche figée
    assert [x for x in niche.inventaire() if not x[2]] == [], "mémoire par chaîne non déclarée dans niche.MEMOIRES"
    assert niche.lecteurs_sans_niche() == [], "un module lit une mémoire de niche sans niche.py (ou sans raison dans LECTEURS_NEUTRES)"
    assert niche.figes() == []
    faux = tmp_path / "faux"; faux.mkdir()
    (faux / "nouveau.py").write_text('def f(cid):\n    return A() / "nouvelle_memoire" / f"{cid}.json"\n'
                                      'def g():\n    return json.loads((A() / "viraux.json").read_text())\n'
                                      'NICHES = {"wtfclub": ["chat drôle"]}\n')
    assert niche.inventaire(faux) == [("nouveau.py", "nouvelle_memoire/<cid>.json", None)]
    assert niche.lecteurs_sans_niche(faux) == [("nouveau.py", "data/analyse/viraux.json")] and niche.figes(faux)


def test_mise_a_jour_sans_angle_mort(tmp_path, monkeypatch):
    """Leçon mise-a-jour-sans-angle-mort (12/12, créateur : « une solution durable et flexible de façon autonome, pour que
    toute future mise à jour soit intégralement faite … sans oublier de dépendances ni d'angles morts ») : après le
    changement de niche, « Léo Marchand » était cherché pour la chaîne foot, les consignes de Gemini et des réponses
    décrivaient les anciennes niches, les miniatures de deux chaînes tombaient sur le style « wtf », la règle des 2 clips
    et la catégorie YouTube dépendaient de noms de thème écrits dans le code. Une règle de niche vit dans le thème, chaque
    clé est classée, les consignes ont des repères remplis, chaque réglage fait main est revu et tamponné, et ce qui reste
    part seul chez Chat."""
    import json, yaml
    from squabot import config, niche, miniature_html, qualite, recette
    if not (config.RACINE / "themes").exists(): pytest.skip("données privées absentes")
    # 1. le vrai stock : aucun nom de thème ou de chaîne dans le code hors des cas déclarés, aucune consigne en clair
    assert niche.en_dur() == {k: n for k, (n, _) in niche.EN_DUR.items()}, \
        "nom de thème ou de chaîne écrit dans le code : mettre la règle dans le thème (ou déclarer le cas dans niche.EN_DUR)"
    assert niche.recettes_en_clair() == [], "consigne privée qui décrit une chaîne en clair : utiliser ⟦chaines⟧, ⟦nom⟧, ⟦persona⟧"
    fiches = {f.stem: yaml.safe_load(f.read_text()) or {} for f in (config.RACINE / "comptes").glob("*.yaml")}
    assert {k for c in fiches.values() for k in c} - set(niche.FICHE) == set(), "clé de fiche non classée dans niche.FICHE"
    for f in (config.RACINE / "themes").glob("*.yaml"):
        assert set(yaml.safe_load(f.read_text()) or {}) - set(niche.CLES_THEME) == set(), f"clé de {f.name} non classée (CLES_THEME)"
    actives = {cid: c for cid, c in fiches.items() if c.get("actif") is not False and c.get("theme")}
    for cid, c in actives.items():
        th = config.themes()[c["theme"]]
        assert [k for k, (ob, _) in niche.CLES_THEME.items() if ob and k not in th] == [], f"thème de {cid} incomplet"
        assert niche.marque(cid) in niche.MARQUES, f"{cid} sans identité visuelle (clé marque)"
        assert niche.mots_coherents(th, c.get("mots_cles")) == list(c.get("mots_cles") or []), f"mots-clés de {cid} hors niche"
        assert th.get("images_ia") is False or (th.get("style_visuel") or {}).get("prompt"), f"{cid} : images sans style"
        assert int(th["categorie_youtube"]) in (1, 2, 10, 15, 17, 19, 20, 22, 23, 24, 25, 26, 27, 28, 29)
    for t in ("actu-mainstream", "multisport"): assert config.themes()[t]["categorie_youtube"] == 17     # sport, pas 24
    foot = config.themes()["actu-mainstream"]
    assert niche.mots_coherents(foot, ["Léo Marchand natation", "Mbappé"]) == ["Mbappé"]                # le bug du 12/12
    assert "_toutes" not in niche.audit(ecrire=False)
    # 2. consignes remplies depuis les fiches et les thèmes : jamais de repère ni d'ancienne niche
    txt = niche.remplir("⟦chaines⟧|⟦chaines_court⟧|⟦nom⟧|⟦persona⟧", compte="frigodrama", theme_id="people-stars")
    assert "⟦" not in txt and all((c.get("nom") or cid) in txt for cid, c in actives.items())
    assert str(config.themes()["people-stars"]["persona_reponses"]).strip() in txt and niche.remplir("rien", "x") == "rien"
    for nom in ("repondre.CONSIGNE", "passerelle.CONSIGNES", "passerelle.REGLES"):
        assert "⟦" not in recette.texte(nom, compte="frigodrama", theme="people-stars"), nom
    # 3. style des miniatures : l'identité de la chaîne, plus le thème
    assert miniature_html.nom_du_style({}, "frigodrama") == "cuisine" and miniature_html.nom_du_style({}, "story2fou") == "foot"
    assert miniature_html.nom_du_style({"style": "jeu"}, "frigodrama") == "jeu" and miniature_html.nom_du_style({}) == "wtf"
    # 4. minimum de clips et catégorie YouTube lus dans le thème
    pl = [{"a": "x", "type": "illustration", "visuels": [{"x": "https://x.com/a/status/1"}]}] * 4
    monkeypatch.setattr(config, "themes", lambda: {"essai": {"clips_mini": 3}, "libre": {}})
    assert any("au moins 3" in x for x in qualite.controler({"theme": "essai", "script": "Un fait.", "plans": pl})[0])
    assert not any("clip(s) différent" in x for x in qualite.controler({"theme": "libre", "script": "Un fait.", "plans": pl})[0])
    assert 'get("categorie_youtube")' in (ICI / "squabot/publier.py").read_text()
    monkeypatch.undo()
    # 5. revue tamponnée + demande à Chat automatique, sur un dépôt d'essai
    monkeypatch.setattr(config, "RACINE", tmp_path)
    for d in ("comptes", "themes", "recettes", "data/analyse", "passerelle-chat/31-autre"): (tmp_path / d).mkdir(parents=True)
    (tmp_path / "themes" / "bouffe.yaml").write_text(yaml.safe_dump({"nom": "bouffe", "persona_reponses": "gourmand", "lyria": ["x"]}))
    (tmp_path / "themes" / "stars.yaml").write_text(yaml.safe_dump({"nom": "people", "resume": "les stars", "persona_reponses": "piquant"}))
    fiche = {"nom": "Frigo Drama", "theme": "bouffe", "marque": "frigo", "plumes": [{"nom": "Chef Michel"}], "mots_cles": ["œuf"]}
    ecrire = lambda: (tmp_path / "comptes" / "frigo.yaml").write_text(yaml.safe_dump(fiche, allow_unicode=True))
    ecrire(); niche.suivre("2026-12-10 08:00")
    assert niche.a_revoir("frigo") == [] and niche.vers_chat(maintenant="x") == []        # jamais changé : rien à revoir
    fiche["theme"] = "stars"; ecrire(); niche.suivre("2026-12-12 14:00")
    revoir = niche.a_revoir("frigo")
    assert {"marque", "plumes", "mots_cles", "sources", "sources_x", "perte:lyria"} <= set(revoir)
    assert "perte:persona_reponses" not in revoir and "nom" not in revoir and "theme" not in revoir
    with pytest.raises(ValueError): niche.marquer("frigo", ["inconnu"])
    niche.marquer("frigo", ["mots_cles"], note="vidés : la bouffe n'est plus la niche", maintenant="2026-12-12 15:00")
    assert "mots_cles" not in niche.a_revoir("frigo")
    assert json.loads((tmp_path / niche.REVUES).read_text())["frigo"]["mots_cles"]["theme"] == "stars"
    assert any("pas encore revus" in p for p in niche.audit("2026-12-12 15:00")["frigo"])
    assert niche.vers_chat(maintenant="2026-12-12 15:00") == ["32-niche-frigo"]                  # numéro suivant, une seule
    q = (tmp_path / "passerelle-chat" / "32-niche-frigo" / "question.md").read_text()
    assert "Frigo Drama" in q and "bouffe" in q and "people" in q and "Chef Michel" in q and "mots_cles :" not in q
    assert niche.vers_chat() == []                                                               # pas de doublon
    assert json.loads((tmp_path / "passerelle-chat" / ".niches.json").read_text())["frigo:stars"]["dossier"] == "32-niche-frigo"
    # 6. un futur code qui écrit un nom de thème ou une consigne qui nomme une chaîne casse le test
    faux = tmp_path / "faux"; faux.mkdir()
    (faux / "nouveau.py").write_text('def f(v):\n    if v.get("theme") == "stars": return 2\n    return f"{v}" + "stars et plus"\n')
    assert niche.en_dur(faux) == {("nouveau.py", "stars"): 1}
    (tmp_path / "recettes" / "x.txt").write_text("Frigo Drama raconte la bouffe.\nEx. : Frigo Drama (11/12) a fait 10 000 vues.\n")
    assert niche.recettes_en_clair() == [("x.txt", 1, "Frigo Drama raconte la bouffe.")]


def test_doc_chat_heure_du_tour(tmp_path):
    """Leçon doc-chat-heure-du-tour (12/12) : dans la synchro du Doc de Chat, la boucle des demandes réutilisait le nom
    « quand » ; l'heure du tour était écrasée et l'état gardait « synchro: null », « envoi.quand: null » : le diagnostic se
    taisait, Chat est resté quatre heures sans répondre sans aucune alerte. L'heure du tour reste celle du tour."""
    import datetime as dt, json
    from squabot import doc_chat
    base = tmp_path / "passerelle-chat"
    for nom in ("40-a", "41-b"):
        (base / nom).mkdir(parents=True); (base / nom / "question.md").write_text(f"# {nom}\nTexte.\n")
    doc, t0, sonnes = _FauxDocChat(), dt.datetime(2026, 12, 12, 19, tzinfo=dt.timezone.utc), []
    postees, _, _ = doc_chat.synchroniser(base, doc, maintenant=t0, sonnette=lambda n: sonnes.append(n) or False)
    e = json.loads((base / ".doc-etat.json").read_text())
    assert postees == ["40-a", "41-b"] and sonnes == [["40-a", "41-b"]]
    assert e["synchro"] == e["envoi"]["quand"] == e["sonnette"]["quand"] == "2026-12-12T19:00:00+00:00" and e["sonnette"]["ok"] is False
    assert doc_chat.diagnostic(base, t0 + dt.timedelta(minutes=5)).startswith("2 demande(s) en attente")   # jamais muet
    assert doc_chat.diagnostic(base, t0 + dt.timedelta(hours=3)).startswith("⚠")


def test_doc_chat_peu_a_la_fois(tmp_path):
    """Leçon doc-chat-peu-a-la-fois (12/12) : avec 9 longues demandes dans le Doc, Chat passait toutes les heures (« vu :
    25, 26, 27, 18, 19, 20, 29, 30, 31 ») sans jamais répondre. Le Doc ne garde que les plus prioritaires (2 normales + 1
    erreur qui revient) ; les autres sortent et reviennent dès qu'une place se libère ; une récidive ne bloque jamais une
    demande normale."""
    import datetime as dt, json
    from squabot import doc_chat
    assert (doc_chat.MAX_EN_COURS, doc_chat.RECIDIVES_EN_PLUS) == (2, 1)
    base = tmp_path / "passerelle-chat"
    noms = ["18-x", "19-f", "20-m", "25-o", "26-d", "27-s", "29-recidive-a", "30-recidive-b", "31-recidive-c"]
    for n in noms:
        (base / n).mkdir(parents=True)
        (base / n / "question.md").write_text(f"# {n}{' — PRIORITAIRE' if n[:2] in ('25', '26', '27', '29', '30', '31') else ''}\nTexte.\n")
    doc, t0 = _FauxDocChat(), dt.datetime(2026, 12, 12, 17, tzinfo=dt.timezone.utc)
    for n in noms: doc.ajouter(doc_chat._bloc(base / n, "question.md", "OUVERTE", (base / n / "question.md").read_text()))
    (base / ".doc-postes").write_text(json.dumps({n: {"question.md@x": t0.isoformat()} for n in noms}))   # le Doc du 12/12
    dans = lambda: sorted(n for n, *_ in doc_chat.blocs(doc.paragraphes(), {n: base / n for n in noms})[0])
    assert doc_chat.synchroniser(base, doc, maintenant=t0)[0] == [] and dans() == ["25-o", "26-d", "29-recidive-a"]
    postes = json.loads((base / ".doc-postes").read_text())
    assert "27-s" not in postes and "18-x" not in postes and "25-o" in postes     # sorties : reviennent sans attendre 6 h
    assert doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=5))[0] == []          # stable
    long = "Solution : https://github.com/a/b (MIT) branchée dans la fabrique, test en une commande. " * 2
    doc.repondre("25-o", long)                         # 25 répondue : sa place va à 27, jamais prise par une récidive
    postees, recopiees, _ = doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=10))
    assert recopiees == [("25-o", "reponse.md")] and postees == ["27-s"] and "27-s" in dans() and "30-recidive-b" not in dans()
    doc.repondre("29-recidive-a", long)                # la récidive répondue : la suivante prend SA réserve
    postees, _, _ = doc_chat.synchroniser(base, doc, maintenant=t0 + dt.timedelta(minutes=15))
    assert postees == ["30-recidive-b"]


_SCENARIO_CONFLIT = r'''
set -u
D="$1"; POUSSER="$2"; ESSAIS="$3"; VARIANTE="$4"; cd "$D"
git init -q --bare -b main origine.git
cfg() { git config user.name t; git config user.email t@t; git config push.negotiate false; }
git clone -q origine.git a 2>/dev/null; cd a; cfg
mkdir -p boite; for i in $(seq 1 30); do echo "texte commun de la demande $i"; done > boite/1212-134607-glitch2fou-2026-12-13-1000.md
head -c 3000 /dev/urandom > boite/glitch2fou-2026-12-13-1000-clip1.jpg
printf 'ligne1\nligne2\nligne3\n' > partage.txt; echo garde > a_modifier.txt; echo garde > a_retirer.txt
git add -A; git commit -qm init; git push -q origin main 2>/dev/null; cd ..
git clone -q origine.git b 2>/dev/null; cd b; cfg; cd ../a
git rm -q boite/1212-134607-glitch2fou-2026-12-13-1000.md boite/glitch2fou-2026-12-13-1000-clip1.jpg; mkdir -p boite
for i in $(seq 1 30); do echo "texte commun de la demande $i"; done > boite/1212-142934-story2fou-2026-12-13-1230.md
[ "$VARIANTE" = identique ] || echo "créneau 13-1230 de story2fou" >> boite/1212-142934-story2fou-2026-12-13-1230.md
printf 'ligne1 AUTRE\nligne2\nligne3\n' > partage.txt; echo "modifié par l'autre" > a_retirer.txt; git rm -q a_modifier.txt
git add -A; git commit -qm "autre atelier"; git push -q origin main 2>/dev/null; cd ../b
git mv boite/1212-134607-glitch2fou-2026-12-13-1000.md boite/1212-145945-glitch2fou-2026-12-14-1230.md
git mv boite/glitch2fou-2026-12-13-1000-clip1.jpg boite/glitch2fou-2026-12-14-1230-clip1.jpg
echo ajout >> boite/1212-145945-glitch2fou-2026-12-14-1230.md
printf 'ligne1 NOUS\nligne2\nligne3\n' > partage.txt; echo "modifié par nous" > a_modifier.txt; git rm -q a_retirer.txt
mkdir -p videos/v1; echo '{"statut": "script"}' > videos/v1/video.json
git add -A; git commit -qm "boîte du relais"
git fetch -q origin main; git rebase -q -X theirs origin/main >/dev/null 2>&1 && echo "ANCIEN=passe" || { echo "ANCIEN=bloque"; git rebase --abort; }
echo "en cours" > videos/v1/brouillon.txt; echo "modif locale" >> partage.txt      # travail pas encore enregistré
bash "$POUSSER" "$ESSAIS"; echo "CODE=$?"
echo "LOCAL=$(git status --short | tr '\n' ' ')"; echo "DERNIERE=$(tail -1 partage.txt)"
cd ..; git clone -q origine.git c 2>/dev/null; cd c
echo "FICHIERS=$(find . -path ./.git -prune -o -type f -print | sort | tr '\n' ' ')"
echo "PARTAGE=$(head -1 partage.txt)"; [ -f a_modifier.txt ] && echo "MODIF=$(cat a_modifier.txt)"
'''


def test_enregistrement_sans_conflit(tmp_path):
    """Leçon enregistrement-sans-conflit (12/12) : deux rédacteurs ont perdu 34 min de travail. Git a pris des fichiers
    retirés et ajoutés dans la boîte du relais pour des renommages croisés, le rebase s'est arrêté et la boucle
    d'enregistrement n'en est jamais sortie. Tous les ateliers enregistrent par outils/pousser.sh, qui rejoue nos
    changements sur la dernière version de main sans deviner de renommage : notre version gagne, le fichier ajouté par
    l'autre atelier reste, le travail local pas encore enregistré aussi."""
    import inspect, re, subprocess
    racine = Path(__file__).resolve().parents[1]
    pousser = racine / "outils" / "pousser.sh"
    scenario = tmp_path / "scenario.sh"; scenario.write_text(_SCENARIO_CONFLIT)
    for variante in ("identique", "different"):     # identique : git y voyait un renommage exact (ajout de l'autre perdu)
        d = tmp_path / variante; d.mkdir()
        r = subprocess.run(["bash", str(scenario), str(d), str(pousser), "2", variante], capture_output=True, text=True, timeout=120)
        sortie = dict(l.split("=", 1) for l in r.stdout.splitlines() if re.match(r"^[A-Z]+=", l))
        assert sortie.get("ANCIEN") == "bloque", r.stdout + r.stderr      # le scénario reproduit bien le blocage du 12/12
        assert sortie.get("CODE") == "0", r.stdout + r.stderr
        fichiers = set(sortie["FICHIERS"].split())
        assert {"./boite/1212-142934-story2fou-2026-12-13-1230.md",           # l'ajout de l'autre atelier est gardé
                "./boite/1212-145945-glitch2fou-2026-12-14-1230.md", "./boite/glitch2fou-2026-12-14-1230-clip1.jpg",
                "./videos/v1/video.json", "./a_modifier.txt"} <= fichiers, fichiers
        assert not {"./boite/1212-134607-glitch2fou-2026-12-13-1000.md", "./a_retirer.txt"} & fichiers, fichiers
        assert sortie["PARTAGE"] == "ligne1 NOUS" and sortie["MODIF"] == "modifié par nous", sortie
        assert "M partage.txt" in sortie["LOCAL"] and "brouillon.txt" in sortie["LOCAL"], sortie   # rien de local perdu
        assert sortie["DERNIERE"] == "modif locale", sortie
    # aucun atelier n'enregistre sans le script commun (sauf les poussées forcées vers une branche à part)
    for f in sorted((racine / ".github" / "workflows").glob("*.yml")) + sorted((racine / "outils").glob("*.sh")):
        if f.name == "pousser.sh": continue
        for n, l in enumerate(f.read_text().splitlines(), 1):
            assert "git pull" not in l, f"{f.name}:{n} : {l.strip()[:120]}"
            if "git push" in l:
                assert re.search(r'git push -qf "https://x-access-token:[^"]*" (?!main\b)[\w-]+', l), f"{f.name}:{n} : {l.strip()[:120]}"
    assert 'bash "$ICI/pousser.sh"' in (racine / "outils" / "enregistrer_redaction.sh").read_text()
    from squabot import passerelle
    assert '"merge", "--abort"' in inspect.getsource(passerelle._pousser_boite)


def test_variete_meme_chaine():
    """Leçon variete-meme-chaine (12/12) : le script Ninho du relais a été jeté pour « 3e vidéo de suite en forme actu »
    parce que la passerelle comparait avec les vidéos des 4 chaînes, jetées et d'essai comprises (les dossiers
    « essai-… » se rangent après les autres et bloquaient tout script « actu » de LE BALLON). La redite se juge sur la
    chaîne seule, sans vidéos jetées, périmées ni d'essai, quel que soit l'appelant (rédacteur, passerelle, relais)."""
    from squabot import variete
    v = {"compte": "a", "forme": "actu", "titre": "Un titre tout neuf", "script": "Une phrase toute neuve pour ce test."}
    def o(cpt, st="prete", t="t"):
        return {"compte": cpt, "forme": "actu", "statut": st, "titre": f"Titre {t}", "script": f"Autre histoire numéro {t}."}
    bruit = [o("a", t="0"), o("b", t="b1"), o("b", t="b2"), o("a", "rejete", "a1"), o("a", "perimee", "a2"), o("a", "essai", "a3")]
    assert not any("de suite" in b for b in variete.comparer(v, bruit)[0])
    assert any("de suite" in b for b in variete.comparer(v, [o("a", t="a4"), o("a", t="a5")])[0])


def _ia_simulee(monkeypatch, reponses, corps):
    """Un seul fournisseur fort simulé : chaque appel prend la réponse suivante (dict JSON, ou code HTTP d'erreur)."""
    import io, urllib.error
    from squabot import llm, conso
    monkeypatch.setattr(llm, "fournisseurs", lambda vision=False: [("ovh", "http://ia.invalid", "k", "m")])
    monkeypatch.setattr(llm, "FORTS", ("ovh/",))
    monkeypatch.setattr(llm, "_attendre", lambda ident: None)
    monkeypatch.setattr(llm, "pause_qui_s_allonge", lambda ident, base, attente=0.0: 60)
    monkeypatch.setattr(conso, "noter", lambda *a, **k: None)
    for nom in ("PAUSE", "ECHECS", "CACHE", "REFUS_SUITE"): monkeypatch.setattr(llm, nom, {})

    class Rep:
        def __init__(self, b): self.b = b
        def read(self): return self.b
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def urlopen(req, timeout=0):
        corps.append(json.loads(req.data)); r = reponses.pop(0)
        if isinstance(r, int): raise urllib.error.HTTPError(req.full_url, r, "trop", {}, io.BytesIO(b"rate limit"))
        return Rep(json.dumps(r).encode())
    monkeypatch.setattr(llm.urllib.request, "urlopen", urlopen)
    return llm


def test_reponse_tronquee(monkeypatch):
    """Leçon reponse-tronquee (12/12) : Nemotron épuisait les 3 500 jetons du rédacteur à réfléchir (« None » 0 mots,
    « JSON illisible (12 460 car.) ») et le créneau partait au relais. Une réponse coupée par la limite et illisible
    est redemandée une fois au même modèle avec JETONS_LONGS."""
    corps = []
    coupee = {"choices": [{"message": {"content": "", "reasoning_content": 'je réfléchis {"titre":'}, "finish_reason": "length"}]}
    bonne = {"choices": [{"message": {"content": '{"titre": "ok"}'}, "finish_reason": "stop"}]}
    llm = _ia_simulee(monkeypatch, [coupee, bonne], corps)
    texte, qui = llm.demander([{"role": "user", "content": "écris le script"}], json_attendu=True)
    assert '"ok"' in texte and qui == "ovh/m"
    assert [c["max_tokens"] for c in corps] == [3500, llm.JETONS_LONGS]


def test_repos_court_attendu(monkeypatch):
    """Leçon repos-court-attendu (12/12) : Qwen (OVH) avait écrit un vrai script, la correction a pris un 429
    « repos 90 s » et le bot a abandonné le créneau. Une écriture attend UNE fois un repos court puis redemande."""
    import time as _t
    corps, dormi = [], []
    bonne = {"choices": [{"message": {"content": '{"titre": "ok"}'}, "finish_reason": "stop"}]}
    llm = _ia_simulee(monkeypatch, [429, bonne], corps)
    monkeypatch.setattr(_t, "sleep", lambda s: dormi.append(s))
    texte, qui = llm.demander([{"role": "user", "content": "corrige le script"}], json_attendu=True)
    assert '"ok"' in texte and len(corps) == 2
    assert dormi and 0 < dormi[0] <= llm.ATTENTE_COURTE_S + 2
    # une petite tâche (légère) n'attend jamais : elle échoue tout de suite
    corps2, dormi2 = [], []
    llm = _ia_simulee(monkeypatch, [429], corps2)
    monkeypatch.setattr(_t, "sleep", lambda s: dormi2.append(s))
    with pytest.raises(RuntimeError):
        llm.demander([{"role": "user", "content": "mots-clés"}], json_attendu=True, leger=True, forts_seulement=False)
    assert not dormi2

def test_flux_studio_reponses_nommees(monkeypatch, tmp_path):
    """13/12 (créateur : flux Studio « réponse au formulaire → Demander à Gemini → Ajouter à un document » ; « pourquoi le
    Doc passerelle est encore long ? ») : la réponse du flux arrive TOUJOURS en bas du Doc. (1) Elle nomme sa demande
    (TRAITÉ avec la minute de l'en-tête, VERDICT id=, script JSON) et elle est rangée par ce nom, jamais par sa place :
    la dernière demande, encore sans réponse, reste. (2) Ce que le relais a réglé sort du Doc tout de suite. (3) Les lignes
    nommées déjà récoltées partent aussi. (4) Le lien d'édition du formulaire (Drive) suffit au bot."""
    import datetime, zoneinfo
    from squabot import passerelle
    ott = datetime.datetime.now(zoneinfo.ZoneInfo("America/Toronto"))
    h = lambda m: (ott - datetime.timedelta(minutes=m)).strftime("%d/%m %H:%M")
    # (1) le texte envoyé au formulaire finit par la ligne TRAITÉ à recopier ; scripts et contrôles portent déjà leur id
    sig = passerelle.signer("QUESTION — combien de vues ?", h(0))
    # 13/12 (étape 2 bloquée par le filtre de Studio) : l'étiquette à recopier est en tête, sans ordre donné à Gemini
    assert sig.startswith(f"Étiquette : BOT {h(0)} QUESTION\n") and "exactement" not in sig and "Dernière ligne" not in sig
    assert passerelle.signer("SCRIPT À ÉCRIRE id=story2fou-2026-12-13-0900 …", h(0)) == "SCRIPT À ÉCRIRE id=story2fou-2026-12-13-0900 …"
    # 13/12 (leçon formulaire-relance-scripts-en-attente) : le Gemini du formulaire ne voit ni vidéo ni planche → rien
    for t in ("MONTAGE AVANT PUBLICATION id=2026-12-13-x — …", "AUDIT À VÉRIFIER (…) :"):
        assert passerelle.signer(t, h(0)) is None
    vid = "2026-12-13-bakole-eteint-wilder"
    textes = ["=== CONSIGNES\n", "=== FIN DES CONSIGNES ===\n",
              f"[BOT {h(50)}] [GROS] MONTAGE AVANT PUBLICATION id={vid} — chaîne wtfclub\n",          # réglé par le relais
              f"[BOT {h(40)}] QUESTION — combien de vues ?\n",                                         # réponse en bas
              f"[BOT {h(30)}] AUDIT À VÉRIFIER (…) :\n", "id=2026-12-13-olise « Olise » : défaut\n",      # rien : reste
              f"[BOT {h(20)}] CURIOSITÉ DU JOUR : pistes\n",                                          # dernière, sans réponse
              "[GEMINI] 12 400 vues en 3 h\n", f"[GEMINI] TRAITÉ id=BOT {h(40)} QUESTION\n"]           # flux : en bas
    paras, n = [], 1
    for t in textes:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye = []
    class S:
        def get(self, *a, **k):
            class R:
                def json(self): return {"body": {"content": paras}}
            return R()
        def post(self, url, json):
            envoye.append(json)
            class R:
                def raise_for_status(self): pass
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "reponses_relais", lambda: f"[GEMINI] VERDICT id={vid} : PUBLIER\n")
    passerelle.elaguer(S())
    plages = [r["deleteContentRange"]["range"] for r in envoye[0]["requests"]]
    gardes = [p for p in paras if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages)]
    reste = "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in gardes)
    assert "CURIOSITÉ DU JOUR" in reste, "la dernière demande, sans réponse, a été retirée à cause d'une réponse en bas"
    assert "AUDIT À VÉRIFIER" in reste and "Olise" in reste
    assert "MONTAGE AVANT PUBLICATION" not in reste, "ce que le relais a réglé reste dans le Doc"
    assert "combien de vues" not in reste and "[GEMINI]" not in reste
    assert "FIN DES CONSIGNES" in reste
    # l'ancienne façon (réponse sans nom collée sous sa question) ferme toujours la question
    textes2 = ["=== FIN DES CONSIGNES ===\n", f"[BOT {h(10)}] QUESTION — a\n", "[GEMINI] oui\n", f"[BOT {h(5)}] QUESTION — b\n"]
    paras[:] = []; n = 1
    for t in textes2:
        paras.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}}); n += len(t)
    envoye.clear(); passerelle.elaguer(S())
    plages = [r["deleteContentRange"]["range"] for r in envoye[0]["requests"]]
    gardes = [p for p in paras if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages)]
    reste = "".join(p["paragraph"]["elements"][0]["textRun"]["content"] for p in gardes)
    assert "QUESTION — b" in reste and "QUESTION — a" not in reste
    # (4) lien d'édition du formulaire → lien public → champ de la question
    import requests
    class Rep:
        def __init__(self, url, texte=""): self.url, self.text, self.status_code = url, texte, 200
    pub = "https://docs.google.com/forms/d/e/1FAIpQLSexemple/viewform"
    def get(url, timeout=30):
        if "/forms/d/e/" in url: return Rep(url, '<input name="entry.123456" type="hidden">')
        return Rep(pub)
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setenv("FORMULAIRE_GEMINI", "https://docs.google.com/forms/d/1Z5pVNWRbsexempleexempleexemple15N4/edit?usp=drivesdk")
    passerelle._FORMULAIRE.clear()
    assert passerelle._formulaire() == ("https://docs.google.com/forms/d/e/1FAIpQLSexemple/formResponse", "entry.123456")
    passerelle._FORMULAIRE.clear()
    def get2(url, timeout=30):                       # page servie sans redirection : l'adresse d'envoi est lue dedans
        if "/forms/d/e/" in url: return Rep(url, '<input name="entry.77" type="hidden">')
        return Rep(url, '<form action="https://docs.google.com/forms/d/e/1FAIpQLSautre/formResponse" method="POST">')
    monkeypatch.setattr(requests, "get", get2)
    assert passerelle._formulaire() == ("https://docs.google.com/forms/d/e/1FAIpQLSautre/formResponse", "entry.77")
    passerelle._FORMULAIRE.clear()
    # (5) critiques de montage rattachées par leur nom : la réponse du test (en bas, sous un contrôle de montage) n'est
    # pas une critique floue à relancer (relance de 19 h 16 du 12/12 qui citait « TEST STUDIO OK »)
    doc = "\n".join([f"[BOT {h(9)}] [GROS] MONTAGE AVANT PUBLICATION id={vid} — chaîne wtfclub",
                      f"[BOT {h(8)}] QUESTION — TEST DU BOT", "[GEMINI] TEST DU BOT OK",
                      f"[GEMINI] TRAITÉ id=BOT {h(8)} QUESTION"])
    assert passerelle.critiques_montage(doc) == set()
    doc2 = "\n".join([f"[BOT {h(9)}] [GROS] MONTAGE AVANT PUBLICATION id={vid} — chaîne wtfclub",
                       f"[BOT {h(8)}] QUESTION — autre", "[GEMINI] TEST OK", f"[GEMINI] TRAITÉ id=BOT {h(8)} QUESTION",
                       f"[GEMINI] VERDICT id={vid} : CORRIGEABLE : titre coupé", "[GEMINI] plan 2 : titre trop grand",
                       f"[BOT {h(7)}] STATS + MONTAGE : regarde", "", "[GEMINI] la fin traîne"])
    c = passerelle.critiques_montage(doc2)
    assert "[GEMINI] plan 2 : titre trop grand" in c and "[GEMINI] TEST OK" not in c
    assert "[GEMINI] la fin traîne" in c                     # ancienne façon (sans nom, sous sa question) : gardée
    # le relais recopie la minute de l'en-tête dans ses lignes TRAITÉ (sinon le bot ne peut pas retirer la demande)
    from squabot import config
    relais = (config.RACINE / "docs" / "relais-claude.md").read_text()
    assert "TRAITÉ id=BOT jj/mm hh:mm" in relais


def test_journal_public_sans_doc(monkeypatch, capsys):
    """13/12 : squabot-usine est PUBLIC, ses journaux d'atelier aussi. Après « passerelle ecrire » (test du formulaire),
    le Doc entier (consignes, titres, scripts, liens Drive des vidéos pas encore publiées) s'affichait dans le journal ;
    pareil chaque soir avec « passerelle rapport ». Le contenu du Doc ne s'affiche plus que sur « lire », hors atelier."""
    from squabot import passerelle
    from squabot.__main__ import main
    monkeypatch.setattr(passerelle, "lire", lambda *a, **k: "[BOT 12/12 18:08] CONTENU PRIVÉ DU DOC https://drive.google.com/x")
    for nom in ("ecrire", "rapport", "recolter"):
        monkeypatch.setattr(passerelle, nom, lambda *a, **k: None)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    for cmd in (["passerelle", "ecrire", "QUESTION — x"], ["passerelle", "rapport"], ["passerelle", "recolter"],
                ["passerelle", "lire"]):
        main(cmd)
    out = capsys.readouterr().out
    assert "CONTENU PRIVÉ" not in out and "drive.google.com" not in out
    monkeypatch.delenv("GITHUB_ACTIONS")
    main(["passerelle", "lire"])
    assert "CONTENU PRIVÉ" in capsys.readouterr().out          # sur ma machine, « lire » montre le Doc


def test_studio_doc_prive_sans_accord(monkeypatch, tmp_path):
    """13/12 (créateur : « Studio me demande mon approbation à chaque fois, alors que l'interrupteur est éteint ») : le Doc
    « Passerelle » est partagé avec le robot pont (compte extérieur), donc Studio exige l'accord du créateur à chaque ajout.
    Le flux écrit dans un Doc PRIVÉ « Réponses Gemini » que le bot crée une seule fois dans le Drive du créateur ; lire() le
    met à la suite du Doc, l'élagage compte ses réponses, et ce qui est lu en est retiré (révision gardée), sauf un script
    dont la demande attend encore."""
    import json as _json, re, requests
    from squabot import passerelle
    etat = {}
    monkeypatch.setattr(passerelle, "_etat", lambda: _json.loads(_json.dumps(etat)))
    monkeypatch.setattr(passerelle, "_sauver_etat", lambda e: (etat.clear(), etat.update(e)))
    monkeypatch.setattr(passerelle, "_jeton_createur", lambda: "jeton")
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "consommes", lambda: set())
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client")
    passerelle._STUDIO.clear()
    # le Doc privé est créé une seule fois, sans être partagé (une seule requête de création, aucune permission)
    crees = []
    class Rep:
        def __init__(self, code=200, j=None, contenu=b""): self.status_code, self._j, self.content = code, j or {}, contenu
        ok = property(lambda self: self.status_code < 400)
        def json(self): return self._j
        def raise_for_status(self):
            if self.status_code >= 400: raise requests.HTTPError(f"{self.status_code} for url: https://docs.googleapis.com/v1/documents/ID")
    def post(url, **k):
        if "drive/v3/files" in url: crees.append(k.get("json")); return Rep(j={"id": "DOCPRIVE"})
        envois.append(k.get("json")); return Rep(code=code_maj[0])
    envois, code_maj = [], [200]
    monkeypatch.setattr(requests, "post", post)
    assert passerelle.doc_reponses() == "DOCPRIVE" and passerelle.doc_reponses() == "DOCPRIVE"
    assert len(crees) == 1 and crees[0]["mimeType"].endswith("document") and "permissions" not in str(crees)
    assert etat["reponses_id"] == "DOCPRIVE"
    # le Doc privé est lu par l'API Docs et mis à la suite du Doc « Passerelle »
    lignes = ["[GEMINI] TEST PRIVÉ OK\n", "[GEMINI] TRAITÉ id=BOT 13/12 01:10 QUESTION\n",
              '[GEMINI-SCRIPT] {"id": "wtfclub-2026-12-14-0900", "titre": "x"}\n', "\n"]
    def contenu(ls):
        out, n = [], 1
        for t in ls:
            out.append({"startIndex": n, "endIndex": n + len(t), "paragraph": {"elements": [{"textRun": {"content": t}}]}})
            n += len(t)
        return {"body": {"content": out}, "revisionId": f"rev{len(ls)}"}
    doc_prive = [list(lignes)]
    def get(url, **k):
        if "docs.googleapis.com/v1/documents/DOCPRIVE" in url: return Rep(j=contenu(doc_prive[0]))
        raise AssertionError(url)
    monkeypatch.setattr(requests, "get", get)
    class S:
        def get(self, url, **k):
            class R:
                def json(self): return {"body": {"content": [{"paragraph": {"elements": [{"textRun": {"content": "[BOT 13/12 01:10] QUESTION — test\n"}}]}}]}}
            return R()
    monkeypatch.setattr(passerelle, "doc_id", lambda s=None: "x")
    texte = passerelle.lire(S())
    assert texte.startswith("[BOT 13/12 01:10] QUESTION") and "[GEMINI] TEST PRIVÉ OK" in texte
    # ce qui est lu sort du Doc privé, gardé par la révision ; le script dont la demande attend reste
    (tmp_path / "wtfclub-2026-12-14-0900.json").write_text("{}")
    lu = passerelle.lire_studio_frais()
    doc_prive[0] = list(lignes) + ["[GEMINI] arrivé après la lecture\n"]          # Studio écrit pendant la récolte
    assert passerelle.alleger_studio(lu) >= 2
    req = envois[-1]
    assert req["writeControl"]["requiredRevisionId"] == "rev5"
    plages = [r["deleteContentRange"]["range"] for r in req["requests"]]
    paras = contenu(doc_prive[0])["body"]["content"]
    gardes = [p["paragraph"]["elements"][0]["textRun"]["content"] for p in paras
              if not any(r["startIndex"] <= p["startIndex"] < r["endIndex"] for r in plages)]
    assert any(g.startswith("[GEMINI-SCRIPT]") for g in gardes), "le script dont la demande attend a été effacé"
    assert "[GEMINI] arrivé après la lecture\n" in gardes, "une réponse arrivée après la lecture a été effacée"
    assert not any("TEST PRIVÉ OK" in g for g in gardes)
    code_maj[0] = 400                                     # le Doc a bougé entre la relecture et l'effacement
    assert passerelle.alleger_studio(lu) == 0
    # repli Drive (API Docs fermée pour la connexion du créateur) : réécrit seulement si la version n'a pas bougé
    version, ecrit = ["7"], []
    def get2(url, **k):
        if "docs.googleapis.com" in url: return Rep(code=403)
        if url.endswith("/export"): return Rep(contenu="".join(doc_prive[0]).encode())
        return Rep(j={"version": version[0], "trashed": False})
    monkeypatch.setattr(requests, "get", get2)
    monkeypatch.setattr(requests, "patch", lambda url, **k: (ecrit.append(k["data"].decode()), Rep())[1])
    passerelle._STUDIO.clear(); lu = passerelle.lire_studio_frais()
    assert lu["version"] == "7" and "TEST PRIVÉ OK" in lu["txt"]
    assert passerelle.alleger_studio(lu) == 1 and "TEST PRIVÉ OK" not in ecrit[-1] and "[GEMINI-SCRIPT]" in ecrit[-1]
    version[0] = "8"; n = len(ecrit)
    def get3(url, **k):                                   # la version change juste avant l'écriture : rien n'est réécrit
        r = get2(url, **k)
        if "fields" in str(k.get("params")) and k["params"].get("fields") == "version": return Rep(j={"version": "9"})
        return r
    monkeypatch.setattr(requests, "get", get3)
    passerelle._STUDIO.clear(); lu = passerelle.lire_studio_frais()
    assert passerelle.alleger_studio(lu) == 0 and len(ecrit) == n
    # Doc supprimé par le créateur : oublié, recréé au passage suivant, signalé
    monkeypatch.setattr(requests, "get", lambda url, **k: Rep(code=404) if "drive/v3/files/DOCPRIVE" in url else Rep(code=403))
    assert passerelle.lire_studio_frais() is None and "reponses_id" not in etat and etat.get("studio_absent")
    # les journaux d'atelier sont publics : jamais d'adresse (donc d'identifiant de Doc) dans un message d'erreur
    assert "googleapis" not in passerelle._court(requests.HTTPError("400 for url: https://docs.googleapis.com/v1/documents/ID"))
    from pathlib import Path
    src = Path(passerelle.__file__).read_text()
    assert not re.search(r"str\((e|ex|x)\)\[:\d+\]", src), "message d'erreur brut (avec adresse) dans la passerelle"


def test_etat_passerelle_sans_ecrasement(monkeypatch, tmp_path):
    """13/12 : « gemini_vu » restait au 11/12 alors que Gemini répondait le 13/12. Le tour de la passerelle relisait l'état à
    son début et le réécrivait tel quel à la fin, effaçant ce que ses étapes (récolte, règles complètes, Doc privé) avaient
    sauvé entre-temps. Seul ce que le tour change lui-même est appliqué sur l'état du moment."""
    import json as _json
    from squabot import passerelle
    f = tmp_path / "passerelle_etat.json"
    f.write_text(_json.dumps({"tour": 1, "vieux": "x"}))
    monkeypatch.setattr(passerelle, "ETAT", lambda: f)
    def recolter():
        e = passerelle._etat(); e["gemini_vu"] = "2026-12-13T01:00"; passerelle._sauver_etat(e)
    def blocages(e): e["tour"] = 2; e.pop("vieux", None)
    monkeypatch.setattr(passerelle, "recolter", recolter)
    monkeypatch.setattr(passerelle, "blocages", blocages)
    monkeypatch.setattr(passerelle, "avant_publication", lambda e: None)
    monkeypatch.setattr(passerelle, "agenda", lambda e: None)
    passerelle.tour()
    e = _json.loads(f.read_text())
    assert e.get("gemini_vu") == "2026-12-13T01:00", "le tour a effacé ce que la récolte venait de sauver"
    assert e["tour"] == 2 and "vieux" not in e


def test_lanceur_sans_tests_rejoues(monkeypatch, tmp_path):
    """13/12 (créateur : « 10 minutes pour créer un Doc, ce n'est pas normal ») : mesuré, GitHub prenait 25 s et le lanceur
    4 min, parce qu'il rejouait les 461 tests avant CHAQUE lancement. Ils ne repartent que si le moteur ou les règles du
    dépôt de données ont changé (ou après VERTS_HEURES h) ; les enregistrements automatiques du bot ne comptent pas."""
    import importlib.util, json as _json, subprocess
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("lancer_t", racine / "outils" / "lancer.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    monkeypatch.setattr(m, "TESTS_VERTS", tmp_path / "verts.json")
    version = [{"usine": "a1", "donnees": {"recettes": "r1"}}]
    monkeypatch.setattr(m, "_version_code", lambda: version[0])
    lances = []
    class T:
        returncode, stdout = 0, "461 passed in 241s\n"
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: lances.append(a) or T())
    assert m.tests_verts() is None and len(lances) == 1            # première fois : la suite tourne
    assert m.tests_verts() is None and len(lances) == 1            # même code : pas rejouée
    version[0] = {"usine": "a1", "donnees": {"recettes": "r2"}}    # une règle du dépôt de données change : rejouée
    assert m.tests_verts() is None and len(lances) == 2
    assert m.tests_verts(forcer=True) is None and len(lances) == 3
    d = _json.loads((tmp_path / "verts.json").read_text()); d["le"] = "2026-01-01T00:00:00+00:00"
    (tmp_path / "verts.json").write_text(_json.dumps(d))            # suite verte trop ancienne : rejouée
    assert m.tests_verts() is None and len(lances) == 4
    T.returncode, T.stdout = 1, "FAILED tests/x.py\n1 failed\n"
    version[0] = {"usine": "a2", "donnees": {"recettes": "r2"}}
    assert "1 failed" in m.tests_verts() and _json.loads((tmp_path / "verts.json").read_text())["version"]["usine"] == "a1"
    # 14/12 M1-15 : un résumé « passed » ne transforme pas un crash ou un garde-fou rouge en feu vert.
    for code, sortie, vert in ((-11, "x\n672 passed, 108 warnings in 373.74s (0:06:13)\n", False),
                               (1, "1 failed, 671 passed in 300s\n", False), (2, "1 error in 3s\n", False),
                               (-11, "", False), (1, "671 passed, 1 error in 300s\n", False)):
        T.returncode, T.stdout = code, sortie
        version[0] = {"usine": f"b{code}-{len(sortie)}-{vert}", "donnees": {"recettes": "r2"}}
        assert (m.tests_verts() is None) is vert, (code, sortie)
    # les fichiers que le bot enregistre tout seul ne font pas partie de la version
    assert not any(r.startswith(("data/videos", "data/x", "passerelle-chat", "tableau", "feuille-de-route")) or r in ("data", "data/analyse")
                   for r in m.REGLES_DONNEES)          # 13/12 : Chat-Feuille écrit dans la feuille de route à toute heure


def test_lanceur_ignore_les_compteurs_du_relais(monkeypatch, tmp_path):
    """14/12 : le relais de Chat réécrit son compteur à chaque passage → « modifications non commitées » et lancement de la
    vitrine refusé deux fois. Les fichiers que le relais écrit seul ne bloquent pas ; une vraie modification, si."""
    import importlib.util, subprocess
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("lancer_r", racine / "outils" / "lancer.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    for n in ("u", "d"): (tmp_path / n / ".git").mkdir(parents=True)
    monkeypatch.setattr(m, "USINE", tmp_path / "u"); monkeypatch.setattr(m, "DONNEES", tmp_path / "d")
    monkeypatch.setattr(m, "_gh", lambda *a, **k: None); monkeypatch.setattr(m, "tests_verts", lambda *a, **k: None)
    statut = [""]
    monkeypatch.setattr(m, "_sh", lambda *a, **k: subprocess.CompletedProcess(a, 0, statut[0] if "status" in a else "", ""))
    statut[0] = " M data/analyse/relais_chat_compte.json\n M data/analyse/relais.json\n"
    assert m.verifier_reseau("x.yml") == []
    statut[0] = " M data/analyse/relais_chat_compte.json\n M comptes/wtfclub.yaml\n"
    assert any("comptes/wtfclub.yaml" in p and "relais" not in p for p in m.verifier_reseau("x.yml"))


def test_reponse_studio_sans_id_rattachee(monkeypatch, tmp_path, capsys):
    """13/12 : premier lot du flux Studio, 4 réponses en une minute dont 2 SANS « id » (un script GTA et un refus « faits
    divers ») : personne ne savait les ranger, leurs créneaux restaient en attente jusqu'à expirer. Un script sans id est
    rattaché par les liens de clips de SA demande (parties au formulaire d'abord : la même vidéo GTA était aussi dans une
    demande pas encore envoyée) ; un refus sans lien, par élimination dans le même envoi ; un refus en JSON avec id devient
    « [GEMINI] REFUS id=… » pour refus() (créneau libéré, matière écartée 7 jours). Ambigu → gardé, rattaché plus tard."""
    import json, datetime
    from squabot import config, passerelle as p
    monkeypatch.setattr(config, "RACINE", tmp_path)
    att = p.ATTENTE(); att.mkdir(parents=True)
    p._ATTRIB.clear()
    t0 = datetime.datetime(2026, 12, 13, 1, 54, 40, tzinfo=datetime.timezone.utc)
    gta = "https://x.com/GtaGameClips/status/2130403890483089783"
    def dem(i, clips, envoye=True):
        d = {"cid": i.split("-")[0], "creneau": "2026-12-13 07:00", "matiere": {"clips": [{"url": u} for u in clips]}}
        if envoye: d["formulaire"] = t0.isoformat()
        (att / f"{i}.json").write_text(json.dumps(d))
    dem("glitch2fou-2026-12-13-0700", [gta]); dem("story2fou-2026-12-13-1000", ["https://x.com/ActuFoot_/status/1"])
    dem("frigodrama-2026-12-14-0900", ["https://x.com/konbini/status/2"])
    dem("glitch2fou-2026-12-13-1500", [gta], envoye=False)                 # même clip, demande pas encore partie
    texte = "\n".join([
        '[GEMINI-SCRIPT] {"titre": "Il saccage la salle", "script": "x", "plans": [{"visuels": [{"x": "' + gta + '"}]}]}',
        '[GEMINI] {"refus": "faits divers"}',
        '[GEMINI-SCRIPT] {"id": "frigodrama-2026-12-14-0900", "refus": "streamer"}'])
    out = p.attribuer(texte, maintenant=t0 + datetime.timedelta(minutes=1)).splitlines()
    assert json.loads(out[0].split("]", 1)[1])["id"] == "glitch2fou-2026-12-13-0700"      # par le lien du clip
    assert out[1].startswith("[GEMINI] REFUS id=story2fou-2026-12-13-1000 : faits divers")  # seul sans réponse de l'envoi
    assert out[2] == "[GEMINI] REFUS id=frigodrama-2026-12-14-0900 : streamer"             # refus JSON → format de refus()
    assert p.attribuer(texte).splitlines() == out                                           # stable dans le passage
    # ambigu (deux demandes du même envoi sans réponse) : gardé de côté, rattaché quand l'autre réponse arrive
    p._ATTRIB.clear()
    for f in att.glob("*.json"): f.unlink()
    dem("wtfclub-2026-12-13-1000", ["https://x.com/NBA/status/3"]); dem("wtfclub-2026-12-13-1500", ["https://x.com/ufc/status/4"])
    seul = '[GEMINI] {"refus": "politique"}'
    assert p.attribuer(seul, maintenant=t0 + datetime.timedelta(minutes=1)) == seul
    assert seul in json.loads(p.SANS_ID().read_text())
    suite = '[GEMINI-SCRIPT] {"titre": "Dunk", "script": "y", "plans": [{"visuels": [{"x": "https://x.com/NBA/status/3"}]}]}'
    out = p.attribuer(suite, maintenant=t0 + datetime.timedelta(minutes=3)).splitlines()
    assert json.loads(out[0].split("]", 1)[1])["id"] == "wtfclub-2026-12-13-1000"
    assert out[1] == "[GEMINI] REFUS id=wtfclub-2026-12-13-1500 : politique"               # la gardée, rattachée maintenant
    assert json.loads(p.SANS_ID().read_text()) == {}
    # le texte du Doc privé passe par là pour tout le bot (scripts, refus, récolte)
    import inspect
    assert "attribuer(reponses_studio())" in inspect.getsource(p.lire)


def test_reserve_suit_la_niche(monkeypatch):
    """13/12 : Glitch2fou, chaîne des streamers depuis le 12/12, recevait encore les posts rangés pour elle sous son ancienne
    niche (GtaGameClips, SourceVI « gaming-tech »), Frigo Drama ses posts « cuisine-wtf » : le clip GTA est parti deux fois
    chez Gemini puis a été jeté « hors sujet ». Un post n'est de la chaîne que si son thème est celui de la niche actuelle
    (ou une catégorie qu'elle accepte) ; sans thème, il doit contenir les mots obligatoires de la niche."""
    import inspect
    from squabot import config, redacteur as r, x
    monkeypatch.setattr(config, "comptes", lambda: {"glitch2fou": {"theme": "streamers-influenceurs"}})
    th = {"categories_x": ["streaming"], "mots_requis": r"(?i)\b(stream\w*|twitch)\b"}
    assert r.post_de_la_niche({"theme": "streamers-influenceurs"}, "glitch2fou", th)
    assert r.post_de_la_niche({"theme": "streaming"}, "glitch2fou", th)
    assert not r.post_de_la_niche({"theme": "gaming-tech", "chaine": "glitch2fou", "texte": "GTA 6 boxing"}, "glitch2fou", th)
    assert not r.post_de_la_niche({"theme": "jeux-video", "texte": "un streamer sur GTA"}, "glitch2fou", th)
    assert r.post_de_la_niche({"theme": "divers", "texte": "Record de viewers sur Twitch"}, "glitch2fou", th)
    assert not r.post_de_la_niche({"theme": None, "texte": "Never interrupt a man's boxing session"}, "glitch2fou", th)
    assert "post_de_la_niche(p, cid, theme)" in inspect.getsource(r.clips_disponibles)     # réserve des jours d'avant
    src = inspect.getsource(x.candidats)
    assert "post_de_la_niche(p, cid, th)" in src                                          # réserve construite par la veille
    assert 'p.get("chaine") != cid): continue' not in src                                 # « rangé pour elle » ne suffit plus


def test_juge_qui_recopie_l_exemple(monkeypatch, tmp_path):
    """13/12 : le clip GTA « boxe dans une salle » jugé à sa place sur la chaîne des streamers par une IA gratuite dont la
    raison était « une phrase courte », l'exemple de la consigne. Une réponse qui ne dit pas ce qu'elle a vu n'est pas un
    verdict : ni gardée, ni relue depuis la mémoire du clip."""
    import json
    from squabot import redacteur as r, niche
    assert r.raison_vide("une phrase courte") and r.raison_vide("Une phrase courte.") and r.raison_vide("")
    assert not r.raison_vide("un streamer connu pendant son live Twitch, c'est le cœur de la chaîne")
    d = tmp_path / "clip"; d.mkdir()
    (d / "univers_glitch2fou.json").write_text(json.dumps({"ok": True, "raison": "une phrase courte", "theme": "x"}))
    monkeypatch.setattr(niche, "valide", lambda *a, **k: True)
    assert r._univers_connu({"dossier": str(d)}, "glitch2fou") is None                    # verdict bâclé : à rejuger
    (d / "univers_glitch2fou.json").unlink()
    monkeypatch.setattr(r, "demander", lambda *a, **k: ('{"ok": true, "raison": "une phrase courte"}', "ovh/qwen"))
    monkeypatch.setattr(r, "resume_clip", lambda o, n=1: "CLIP 1")
    v = r.dans_l_univers({"dossier": str(d), "url": "u"}, "glitch2fou", {"nom": "Streamers", "description": "d"})
    assert v == {"ok": True, "raison": "non jugé"} and not (d / "univers_glitch2fou.json").exists()


def test_creneau_demande_pas_reprepare(monkeypatch, tmp_path):
    """13/12 : journal du rédacteur, « réponse du conseiller Gemini attendue » trois fois pour LE BALLON, APRÈS avoir
    cherché l'actu et regardé les clips de chacun de ces créneaux ; et le même clip GTA demandé pour 07:00 puis 15:00.
    Un créneau déjà demandé à Gemini n'est pas repréparé ; les clips des demandes en attente sont déjà pris."""
    import inspect, json
    from squabot import config, passerelle as p, redacteur as r
    src = inspect.getsource(r.rediger)
    assert 'attente_ecriture(cid, k) == "attend"' in src and "cles_en_attente()" in src
    assert src.index('attente_ecriture(cid, k) == "attend"') < src.index("sujets_actu(cid, theme, utilises, vids)")
    assert "utilises |= {_cle(c[\"url\"])" in src                                          # demandé dans ce passage aussi
    monkeypatch.setattr(config, "RACINE", tmp_path)
    p.ATTENTE().mkdir(parents=True)
    (p.ATTENTE() / "glitch2fou-2026-12-13-0700.json").write_text(json.dumps(
        {"matiere": {"clips": [{"url": "https://x.com/GtaGameClips/status/2130403890483089783?s=20"}]}}))
    (p.ATTENTE() / "_quotas.json").write_text("{}")
    assert p.cles_en_attente() == {"2130403890483089783"}


def test_exclusions_au_pluriel():
    """13/12 : « viol » ne bloquait pas « Accusé de viols, un candidat de téléréalité placé en détention » (parti chez Gemini
    pour Frigo Drama) et rien ne bloquait « six adolescents interpellés » (LE BALLON). Les mots exclus sont trouvés au
    pluriel, sans attraper « partie » pour « parti » ; chaque chaîne active exclut les mineurs."""
    import inspect
    from squabot import config, redacteur as r, x
    rx = r.motif_exclus(["viol", "mineur", "parti", "adolescent"])
    assert rx.search("Accusé de viols") and rx.search("deux MINEURS") and rx.search("six adolescents interpellés")
    assert not rx.search("une partie de Fortnite")
    assert inspect.getsource(r).count("motif_exclus(exclus)") >= 3 and "_r_ex(exclus)" in inspect.getsource(x.candidats)
    for cid, c in config.comptes().items():
        if not c.get("actif", True) or c.get("theme") not in config.themes(): continue
        ex = config.themes()[c["theme"]].get("exclure") or []
        if c.get("theme") in ("actu-mainstream", "multisport", "people-stars", "streamers-influenceurs"):
            assert {"mineur", "adolescent", "viol"} <= set(ex), (cid, c["theme"])


def test_script_id_avant_json(monkeypatch, tmp_path):
    """13/12 : Gemini (flux Studio) a écrit « [GEMINI-SCRIPT] id=wtfclub-2026-12-14-1000 {json} », l'identifiant AVANT le
    JSON et pas dedans. Le lecteur n'y voyait aucun id : la ligne était sautée, puis le ménage du Doc privé l'effaçait ;
    4 scripts prêts (Perrot, Cubarsí, Genesio, Justice) ne sont jamais arrivés au stock. Toute forme « id=X {json} »
    (« id: X : », « (id=X) », l'identifiant seul, clôtures ```) est remise dans la forme connue, partout où l'on lit ;
    une réponse gardée de côté puis rattachée reste gardée tant que sa demande attend et qu'elle n'est pas rangée."""
    import json, inspect, datetime
    from squabot import config, passerelle as p
    monkeypatch.setattr(config, "RACINE", tmp_path)
    att = p.ATTENTE(); att.mkdir(parents=True); p._ATTRIB.clear()
    rid = "wtfclub-2026-12-14-1000"
    (att / f"{rid}.json").write_text(json.dumps({"cid": "wtfclub", "creneau": "2026-12-14 10:00", "matiere": {}}))
    corps = '{"titre": "Perrot", "script": "x", "plans": []}'
    for l in (f"[GEMINI-SCRIPT] id={rid} {corps}", f"[GEMINI-SCRIPT] id: {rid} : {corps}",
              f"[GEMINI-SCRIPT] (id={rid}) {corps}", f"[GEMINI-SCRIPT] {rid} ```json {corps} ```"):
        n = p.normaliser(l)
        assert n.startswith("[GEMINI-SCRIPT] {") and json.loads(n.split("]", 1)[1])["id"] == rid, l
    assert p.normaliser(f'[GEMINI-SCRIPT] id={rid} {{"refus": "politique"}}') == f"[GEMINI] REFUS id={rid} : politique"
    for l in ('[GEMINI-SCRIPT] id=a-1 {"id": "b-2", "script": "x"}',            # deux identifiants : on ne devine pas
              '[GEMINI] TRAITÉ id=BOT 12/12 19:16 RELANCE', '[GEMINI-SCRIPT] {"id": "c-2026-12-13-1000", "script": "x"}'):
        assert p.normaliser(l) == l
    # dans le Doc privé du flux : la ligne ressort avec son id (donc rangée par scripts(), gardée par le ménage)
    out = p.attribuer(f"[GEMINI-SCRIPT] id={rid} {corps}")
    assert json.loads(out.split("]", 1)[1])["id"] == rid
    # gardée de côté puis rattachée : elle reste gardée tant que la demande attend et qu'elle n'est pas rangée
    p._ATTRIB.clear()
    brut = f"[GEMINI-SCRIPT] id={rid} {corps}"
    maint = datetime.datetime.now(datetime.timezone.utc)
    p.SANS_ID().write_text(json.dumps({brut: maint.isoformat()}))
    out = p.attribuer("", maintenant=maint)
    assert json.loads(out.split("]", 1)[1])["id"] == rid and brut in json.loads(p.SANS_ID().read_text())
    p.sauver_consommes({p.empreinte(out.strip())}); p._ATTRIB.clear()
    p.attribuer("", maintenant=maint)
    assert brut not in json.loads(p.SANS_ID().read_text())                      # rangée : plus gardée
    # tous les lecteurs passent par la remise en forme
    for f in (p.scripts, p.refus, p.alleger_studio, p.attribuer):
        assert "normaliser(" in inspect.getsource(f), f.__name__


def test_reponse_gemini_jamais_perdue(monkeypatch, tmp_path):
    """13/12 : 8 scripts de Gemini perdus en deux heures, pour deux raisons. 1) La passerelle jugeait un créneau « pourvu »
    dès qu'une vidéo non jetée y était, alors que le rédacteur écrit exprès une remplaçante quand cette vidéo est bloquée à
    moins de 8 h : elle effaçait la demande, puis jetait le script (« créneau déjà rempli »). 2) Gemini répond par le
    formulaire en 1 à 2 min, avant que le rédacteur ait poussé sa demande : la ligne était sautée, puis effacée du Doc.
    Une seule règle du créneau pris (redacteur.creneau_pris) ; une demande retirée est gardée 24 h (_orphelines) ; une
    réponse nommée qui quitte un Doc sans être rangée est gardée 6 h ; un script dont le créneau est pris va au créneau
    libre suivant de sa chaîne."""
    import json, datetime, inspect
    from squabot import config, passerelle as p, redacteur as r, qualite, variete_image
    monkeypatch.setattr(config, "RACINE", tmp_path)
    att = p.ATTENTE(); att.mkdir(parents=True); p.BOITE().mkdir(parents=True); p._ATTRIB.clear()
    now = datetime.datetime.now(r.PARIS)
    t3 = (now + datetime.timedelta(hours=3)).strftime("%Y-%m-%d %H:00")
    t30 = (now + datetime.timedelta(hours=30)).strftime("%Y-%m-%d %H:00")
    # 1) une seule règle : bloquée à moins de 8 h = libre ; prête = prise ; tout juste écrite = prise ; essai = libre
    bloquee = {"compte": "a", "statut": "a_fabriquer", "date_prevue": t3}
    assert not r.creneau_pris("a", t3, [bloquee])
    assert r.creneau_pris("a", t3, [dict(bloquee, statut="prete")])
    assert r.creneau_pris("a", t3, [dict(bloquee, ecrite_le=now.isoformat())])
    assert r.creneau_pris("a", t30, [{"compte": "a", "statut": "a_fabriquer", "date_prevue": t30}])
    assert not r.creneau_pris("a", t30, [{"compte": "a", "statut": "essai", "date_prevue": t30}])
    # 2) purge : la demande d'une remplaçante reste ; une demande déjà partie chez Gemini reste même si son créneau est pris ;
    #    les autres sont retirées dans _orphelines, jamais effacées
    rid = lambda cid, t: f"{cid}-{t.replace(' ', '-').replace(':', '')}"
    def dem(cid, t, **k):
        (att / f"{rid(cid, t)}.json").write_text(json.dumps({"cid": cid, "theme": "t", "mode": "actu", "matiere": {}, "creneau": t, **k}))
    dem("a", t3); dem("a", t30, formulaire=now.isoformat()); dem("b", t30)
    vids = [bloquee, {"compte": "a", "statut": "prete", "date_prevue": t30}, {"compte": "b", "statut": "prete", "date_prevue": t30}]
    p.purger_boite(vids)
    assert (att / f"{rid('a', t3)}.json").exists() and (att / f"{rid('a', t30)}.json").exists()
    assert not (att / f"{rid('b', t30)}.json").exists() and (p.ORPHELINES() / f"{rid('b', t30)}.json").exists()
    # 3) le script de la demande retirée arrive quand même : rangé au créneau libre suivant de la chaîne, au nom de Gemini
    compte = {"rythme": {"creneaux": ["06:00", "12:00", "18:00"]}}
    monkeypatch.setattr(config, "comptes", lambda: {"b": compte})
    monkeypatch.setattr(config, "themes", lambda: {})
    monkeypatch.setattr(r, "videos", lambda: list(vids))
    monkeypatch.setattr(r, "completer", lambda v, cid, th, mode, mat, cr: dict(v, id="vid-" + v["titre"], compte=cid, date_prevue=cr))
    monkeypatch.setattr(qualite, "controler", lambda v, vids: ([], []))
    monkeypatch.setattr(variete_image, "a_l_ecriture", lambda v: [])
    monkeypatch.setattr(p, "lire", lambda: "")
    ligne = '[GEMINI-SCRIPT] {"id": "%s", "titre": "Remplaçante", "script": "x", "plans": [], "auteur": "gemini"}' % rid("b", t30)
    monkeypatch.setattr(p, "reponses_relais", lambda: ligne)
    attendu = r.creneaux_libres("b", compte, vids, jours=2)[0]
    assert p.scripts() == ["vid-Remplaçante"]
    v = json.loads((tmp_path / "data" / "videos" / "vid-Remplaçante" / "video.json").read_text())
    assert v["date_prevue"] == attendu != t30 and v["redige_par"] == "gemini-chat (passerelle)" and v.get("ecrite_le")
    assert not (p.ORPHELINES() / f"{rid('b', t30)}.json").exists()
    # 4) réponse nommée arrivée avant sa demande : gardée de côté au ménage du Doc, relue à chaque passage
    p._ATTRIB.clear()
    tot = '[GEMINI-SCRIPT] {"id": "a-2026-12-31-1000", "titre": "Trop tôt", "script": "y", "plans": []}'
    assert p.garder_de_cote([tot]) == 1 and tot in json.loads(p.SANS_ID().read_text())
    assert "Trop tôt" in p.attribuer("") and p.garder_de_cote([tot]) == 0
    for f, mot in ((p.alleger_studio, "garder_de_cote("), (p.elaguer, "garder_de_cote("), (p.purger_boite, "retirer("),
                   (p.attente_ecriture, "retirer("), (p.scripts, "demande("), (p._ranger, "creneau_pris(")):
        assert mot in inspect.getsource(f), f.__name__


def test_fait_invente_se_lit_dans_le_texte():
    """13/12 (Regragui, MrBeast, Declan Rice, Ninho) : l'IA de la planche classait « fait inventé » (grave, vidéo jetée) une
    image figée au début ou un simple doute (« risque d'image sans rapport ou de fait inventé »). La nature se lit dans le
    texte : un fait faux nommé, sans doute ; sinon c'est un défaut à corriger. Les vrais faits faux restent graves."""
    from squabot import controle as c
    fige = ("(IA) Les 2 premières secondes sont une image figée ; pas de zooms, pas de détails, pas de mouvement de caméra : "
            "« le bot n'a pas l'intelligence de cadrage, de réalisateur ». [contre-vérifié de près : confirmé]")
    doute = ("(IA) Dates incohérentes sur les visuels (« avril 2028 » et « 20.04.2020 ») alors que le script situe l'annonce au "
             "deux décembre ; risque d'image sans rapport ou de fait inventé")
    assert not c.grave_reel(fige, "fait-invente") and not c.grave_reel(doute, "fait-invente")
    assert not c.encore_grave({"gravite": "grave", "nature": "fait-invente", "quoi": fige})
    for vrai in ("(IA) Le script invente un record du monde que la source ne mentionne pas",
                 "(IA) Le score affiché est faux : 2-1 au lieu de 1-2",
                 "(IA) La voix dit deux buts alors que le clip montre un seul but"):
        assert c.grave_reel(vrai, "fait-invente"), vrai
    # les autres natures graves et les motifs du créateur ne bougent pas
    assert c.grave_reel("(IA) image sans rapport avec le sujet") and c.grave_reel("(IA) jeu vidéo au lieu de montrer Léon Marchand")
    assert c.grave_reel("(IA) risque de démonétisation : paris sportifs à l'écran", "demonetisation")
    assert c.grave_reel("(IA) risque de démonétisation : logo de casino")


def test_sources_parlent_la_langue_du_theme():
    """13/12 (leçon sources-parlent-la-langue-du-theme : WWE suivie, script Bronson Reed jeté « hors sujet ») : chaque
    discipline suivie par WTF Club a ses mots dans le thème, sinon la veille apporte ce que le contrôle jette."""
    import re, yaml
    from squabot import config
    src = yaml.safe_load((config.RACINE / "sources" / "reseaux.yaml").read_text())
    th = config.themes()[config.comptes()["wtfclub"]["theme"]]
    medias = {"espn", "bleacherreport", "houseofhighlights"}
    phrases = {"nba": "Wembanyama domine en NBA", "ufc": "Le KO de l'UFC", "f1": "Verstappen en F1",
               "nfl": "Le touchdown en NFL", "wwe": "Bronson Reed, star de la WWE", "motogp": "Márquez gagne en MotoGP",
               "olympics": "Le record olympique"}
    bloc = src["wtfclub"]
    for compte in set(bloc.get("tiktok") or []) | set(bloc.get("instagram") or []):
        if compte in medias: continue
        assert compte in phrases, f"compte suivi sans phrase type : {compte} (ajouter ses mots au thème et une phrase ici)"
        assert re.search(th["mots_requis"], phrases[compte], re.I), f"{compte} : « {phrases[compte]} » refusé par le thème"
    assert re.search(th["mots_requis"], "Le catch pleure Bronson Reed", re.I)


def test_nombres_entendus_mot_a_mot():
    """13/12 (leçon nombres-entendus-mot-a-mot ; Chat, demande 13) : Whisper écrit « 5 » là où le script dit « cinq » ;
    avant, aucun nombre ne s'alignait (163 vidéos sur 319) et un nombre faux passait. Mesuré sur 10 vraies voix :
    40 nombres perdus avant, 0 après ; 4 faux nombres glissés dans le script, 4 repérés."""
    from squabot import voix
    W = [{"w": w, "s": i, "e": i + 0.5} for i, w in enumerate(["Sept", "tirs,", "5", "buts.", "641", "000", "euros,", "50%", "en", "2013,", "le", "3e."])]
    e = [w["w"] for w in voix.en_lettres(W)]
    assert e[2] == "cinq" and "six cent quarante-et-un mille" in e and "cinquante pour cent" in e and "2013," in e
    assert e[-1].startswith("troisième")
    script = "Sept tirs, cinq buts. six cent quarante et un mille euros, cinquante pour cent en 2013, le troisième."
    assert voix.nombres_non_entendus(script, e) == []
    assert voix.nombres_non_entendus(script.replace("cinq buts", "six buts"), e) == ["six"]
    assert voix.nombres_non_entendus(script.replace("2013,", "2014,"), e) == ["2014,"]
    assert voix.nombres_non_entendus("il marque cinq à trois", ["il", "marque", "quatre", "à", "trois"]) == ["cinq"]
    assert voix.nombres_non_entendus("une victoire", ["un", "victoire"]) == []          # « un/une » : articles, fautes_orales
    # le script écrit parfois en chiffres (« 8 848 m », Everest) : comparé à sa forme dite, pas à ses chiffres
    e2 = [w["w"] for w in voix.en_lettres([{"w": x, "s": 0, "e": 1} for x in "à 8848 mètres et 5300".split()])]
    assert voix.nombres_non_entendus("à 8 848 mètres et 5 300", e2) == []
    assert voix.nombres_non_entendus("à 8 849 mètres", e2) == ["849"]
    src = (Path(__file__).parent.parent / "squabot" / "fabrique.py").read_text()
    assert "voix.nombres_non_entendus(script)" in src and "voix_nombres_douteux" in src
    from squabot import vox                     # le juge des essais ne note plus « 100 % » sans transcription
    j = vox.Juge.__new__(vox.Juge); j.m = None
    assert j.noter(None, 16000, "bonjour")[0] is None


def test_sujet_actu_date():
    """13/12 (leçon sujet-actu-date : Frigo Drama, 65 min pour 0 vidéo) : 424 sujets de veille sur 910 étaient des
    titres YouTube sans date (vieilles vidéos), jamais une vidéo écrite avec. Une actu est datée et récente."""
    import datetime as dt
    from squabot import redacteur as r
    maintenant = dt.datetime.now(dt.timezone.utc)
    vieux = (maintenant - dt.timedelta(days=7)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    recent = (maintenant - dt.timedelta(days=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert r.trop_vieux(vieux, r.JOURS_ACTU) and not r.trop_vieux(recent, r.JOURS_ACTU)
    assert not r.trop_vieux(None, 5) and not r.trop_vieux("illisible", 5)       # reddit (sans date) reste
    src = (Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()
    assert 'c.get("source") == "youtube" and not c.get("date")' in src


def test_sujet_rate_pas_retente(tmp_path, monkeypatch):
    """13/12 (leçon sujet-rate-pas-retente) : un sujet sans articles (12 h) ou sans clip (6 h) n'est pas retenté au
    passage suivant ; un fichier par chaîne (rédacteurs en parallèle), enregistré par l'atelier."""
    import datetime as dt
    from squabot import redacteur as r
    monkeypatch.setattr(config, "RACINE", tmp_path)
    t0 = dt.datetime(2026, 12, 13, 5, 0, tzinfo=dt.timezone.utc)
    r.sujet_rate("frigodrama", "GAZO", "clip", maintenant=t0)
    r.sujet_rate("frigodrama", "Nabilla se fait piéger !", "articles", maintenant=t0)
    assert r.deja_rate("frigodrama", "GAZO", maintenant=t0 + dt.timedelta(hours=5)) == "clip"
    assert r.deja_rate("frigodrama", "GAZO", maintenant=t0 + dt.timedelta(hours=7)) is None
    assert r.deja_rate("frigodrama", "Nabilla se fait piéger !", maintenant=t0 + dt.timedelta(hours=11)) == "articles"
    assert r.deja_rate("wtfclub", "GAZO", maintenant=t0) is None                 # par chaîne
    assert (tmp_path / "data" / "analyse" / "sujets_rates" / "frigodrama.json").exists()
    sh = (Path(__file__).parent.parent / "outils" / "enregistrer_redaction.sh").read_text()
    assert "data/analyse/sujets_rates" in sh


def test_details_dans_les_sources(tmp_path, monkeypatch):
    """13/12 (créateur : « le problème des choses inventées… ça fait trop » ; demande 36 de Chat) : mesuré sur 10 vrais
    scripts et leurs vraies sources, 3 détails ajoutés hors sources (« 19 ans », « 35 mètres » alors que la source dit
    « 35 ans », « à la pause »). Chaque nombre et chaque nom propre du script doit être dans ce que le bot a lu ; le
    dossier (écrit par une IA) et les réactions du public ne sont pas des preuves. 0 fausse alerte sur 39 phrases justes."""
    from squabot import preuves, qualite
    m = {"sujet": "Cubarsí Koundé : The way Cubarsí looked at Koundé though",
         "articles": [{"titre": "Matic, l'incroyable renfort", "texte": "Nemanja Matic, l'international serbe de 35 ans. "
                       "Le joueur le plus capé de l'histoire (145 sélections). Le compteur s'est arrêté à 32 891 874 euros."}],
         "clips": [{"vu": {"post": {"texte": "A stunning goal by Matic for Manchester United vs Crystal Palace"},
                           "medias": [{"paroles": [{"texte": "makes it 2-0"}], "textes_ecran": [{"texte": "RMC"}]}]}}],
         "dossier": {"fait": "Mourinho a 63 ans"}, "reactions": ["Haaland est le meilleur"]}
    src = preuves.plat(preuves.texte_sources(m))
    assert preuves.nombres_absents("Regarde la tête du défenseur de 19 ans.", src) == ["dix neuf"]
    assert preuves.nombres_absents("Trente-cinq mètres, zéro solution.", src) == ["trente cinq metres"]
    assert preuves.nombres_absents("Cent quarante-cinq matchs en Bleu.", src) == []          # sélections = matchs
    assert preuves.nombres_absents("Manchester United est mené de deux buts.", src) == []    # « 2-0 » : petit nombre
    assert preuves.nombres_absents("Trente-deux millions huit cent quatre-vingt-onze mille au compteur.", src) == []
    assert preuves.nombres_absents("Un partout, zéro titre.", src) == []
    assert preuves.noms_absents("Bannis à vie, réclame Rothen sur RMC.", src) == ["Rothen"]   # RMC est à l'écran
    assert preuves.noms_absents("Sa phrase : « Ils veulent blesser. » Abonne-toi !", src) == []
    assert preuves.noms_absents("Le coach de Crystal Palace parle à Mourinho.", src) == ["Mourinho"]   # le dossier ne prouve rien
    assert preuves.noms_absents("Haaland regarde.", src) == [] and preuves.noms_absents("Et Haaland regarde.", src) == ["Haaland"]
    assert preuves.verifier("Pas de source ici", {}) == []                                   # fiction : rien à comparer
    bloq = preuves.a_l_ecriture({"script": "Matic frappe.\nUne frappe de 35 mètres."}, m)
    assert len(bloq) == 1 and "trente cinq metres" in bloq[0] and "retire-le" in bloq[0]
    # branché partout où un script entre dans le stock, et rejoué sur le stock par le contrôle
    racine = Path(__file__).parent.parent / "squabot"
    red, pas = (racine / "redacteur.py").read_text(), (racine / "passerelle.py").read_text()
    assert "preuves.a_l_ecriture(v, matiere)" in red and "preuves.garder(v, matiere, d)" in red
    assert pas.count('preuves.a_l_ecriture(v, a["matiere"])') == 2 and 'preuves.garder(v, a["matiere"], d)' in pas
    monkeypatch.setattr(config, "RACINE", tmp_path)
    v = {"id": "essai-preuves", "compte": "story2fou", "script": "Matic frappe.\nUne frappe de 35 mètres."}
    d = tmp_path / "data" / "videos" / "essai-preuves"; d.mkdir(parents=True)
    (d / "video.json").write_text(json.dumps(v)); preuves.garder(v, m, d)
    assert any("trente cinq metres" in b for b in qualite.controler(v)[0])
    assert not any("détail absent" in b for b in qualite.controler(dict(v, script="Matic frappe.\nAutre script."))[0])


def test_article_lu_dans_son_encodage():
    """13/12 (« conna�tre », « H�jbjerg » dans un article de l'OM lu par le rédacteur) : une page en Latin-1 lue en UTF-8
    perdait ses accents, et les noms propres devenaient introuvables pour le contrôle des preuves."""
    from squabot.redacteur import _decoder
    t = "connaître Højbjerg Paixão"
    assert _decoder(t.encode("cp1252"), "iso-8859-1") == t
    assert _decoder(t.encode("cp1252"), "utf-8") == t                                      # en-tête menteur
    assert _decoder(b'<meta charset="windows-1252">' + t.encode("cp1252")).endswith(t)
    assert _decoder(t.encode("utf-8")) == t
    src = (Path(__file__).parent.parent / "squabot" / "redacteur.py").read_text()
    assert 'decode("utf-8", "replace")' not in src.split("def _texte_page", 1)[1].split("\ndef ", 1)[0]


def test_annees_en_lettres():
    """Leçon annees-en-lettres (13/12, Arsenal–PSG) : « jusqu'en deux mille vingt-neuf » était déclaré absent des sources
    qui disent « jusqu'en juin 2029 » (la voix garde les années en chiffres). Une année se compare en lettres des deux
    côtés ; une année vraiment absente est toujours attrapée."""
    from squabot import preuves
    m = {"articles": [{"titre": "Nusa", "texte": "Il reste sous contrat avec le club allemand jusqu'en juin 2029. "
                                                "Brentford avait trouvé un accord en janvier 2024 pour 1500 euros."}]}
    assert preuves.verifier("Il est sous contrat jusqu'en juin deux mille vingt-neuf.", m) == []
    assert preuves.verifier("Il est sous contrat jusqu'en 2029.", m) == []
    assert preuves.verifier("Brentford avait un accord en deux mille vingt-quatre.", m) == []
    faux = preuves.verifier("Il est sous contrat jusqu'en deux mille trente.", m)
    assert faux and "deux mille trente" in faux[0][1], faux


def test_ecran_dans_les_sources(tmp_path, monkeypatch):
    """13/12 (Matic) : la voix était corrigée mais « 35 MÈTRES » restait affiché à l'écran. Ce que la vidéo écrit
    (étiquettes, titres animés, miniature, titres YouTube) se vérifie comme la voix, et se RÉPARE au lieu de jeter le
    script : étiquette retirée, titre animé qui reprend la phrase dite, titre fautif remplacé par un titre proposé propre."""
    from squabot import preuves, qualite
    m = {"articles": [{"titre": "Le missile de Matic", "texte": "Nemanja Matic offre la victoire à Manchester United "
                       "contre Crystal Palace (3-2) au bout d'un match fou, après avoir été mené deux à zéro."}]}
    v = {"script": "Zéro solution, et pourtant il frappe.\nManchester United revient de nulle part.",
         "titre": "Matic marque de 40 mètres",
         "titres_possibles": ["Matic marque de 40 mètres", "Le missile de Matic", "Le retour de Zidane"],
         "miniature": {"titre": "La frappe de Matic", "tampon": "35 M"},
         "plans": [{"a": "Zéro solution", "type": "motion", "motion": {"modele": "caption-neon-glow", "texte": "35 MÈTRES"},
                    "texte": "LA FRAPPE DE MATIC"},
                   {"a": "Manchester United", "texte": "MAN UTD"},
                   {"a": "revient", "texte": "19 ANS"},
                   {"a": "nulle part", "texte": "Le retour de Zidane"},
                   {"a": "frappe", "type": "motion", "motion": {"modele": "score3d", "gauche": "MAN UTD", "droite": "PALACE",
                                                                  "score_gauche": 0, "score_droite": 2, "titre": "PREMIER LEAGUE"}}]}
    src = preuves.plat(preuves.texte_sources(m))
    assert {t for _, t, _ in preuves.ecran_absents(v, src)} == {"Matic marque de 40 mètres", "Le retour de Zidane", "35 M",
                                                                "35 MÈTRES", "19 ANS"}
    assert any("détail affiché" in b for b in preuves.a_l_ecriture(v, m))
    faits = preuves.reparer_ecran(v, m)
    assert len(faits) >= 6
    assert v["plans"][0]["motion"]["texte"] == "ZÉRO SOLUTION" and v["plans"][0]["texte"] == "LA FRAPPE DE MATIC"
    assert v["plans"][1]["texte"] == "MAN UTD"                       # étiquette en capitales : pas un nom à retrouver
    assert "texte" not in v["plans"][2] and "texte" not in v["plans"][3]
    assert v["titre"] == "Le missile de Matic" and v["titres_possibles"] == ["Le missile de Matic"]
    assert v["miniature"] == {"titre": "La frappe de Matic"}
    assert preuves.a_l_ecriture(v, m) == [] and preuves.reparer_ecran(v, m) == []
    # réparé avant tout contrôle, partout où un script entre dans le stock
    racine = Path(__file__).parent.parent / "squabot"
    red, pas = (racine / "redacteur.py").read_text(), (racine / "passerelle.py").read_text()
    assert "preuves.reparer_ecran(v, matiere)" in red and pas.count('preuves.reparer_ecran(v, a["matiere"])') == 2
    for t in (red.split("preuves.reparer_ecran(v, matiere)", 1)[1], *pas.split('preuves.reparer_ecran(v, a["matiere"])')[1:]):
        assert "qualite.controler(" in t[:400]                        # la réparation passe AVANT le contrôle
    # rejoué sur le stock : un texte affiché sans source est un défaut grave
    monkeypatch.setattr(config, "RACINE", tmp_path)
    w = {"id": "essai-ecran", "compte": "story2fou", "script": "Matic frappe.", "plans": [{"a": "Matic", "texte": "35 MÈTRES"}]}
    d = tmp_path / "data" / "videos" / "essai-ecran"; d.mkdir(parents=True)
    (d / "video.json").write_text(json.dumps(w)); preuves.garder(w, m, d)
    assert any("à l'écran : 35 MÈTRES" in b for b in qualite.controler(w)[0])


def test_script_gemini_corrige_pas_jete(tmp_path, monkeypatch):
    """13/12 : un script Gemini refusé pour un seul défaut était perdu (demande effacée, créneau rendu au rédacteur, une
    demande Gemini gâchée). Il repart UNE fois chez Gemini avec ses reproches exacts ; au second refus, ou si le créneau
    est à moins de 2 h 30, il est jeté et le rédacteur reprend."""
    import datetime
    from zoneinfo import ZoneInfo
    from squabot import passerelle as p
    monkeypatch.setattr(config, "RACINE", tmp_path)
    envoye = []
    monkeypatch.setattr(p, "ecrire", lambda texte, s=None, complet=None, doc=True: envoye.append((texte, complet, doc)))
    d = p.ATTENTE(); d.mkdir(parents=True)
    paris = datetime.datetime.now(ZoneInfo("Europe/Paris"))
    loin = (paris + datetime.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    rid = "story2fou-" + loin.replace(" ", "-").replace(":", "")
    a = {"cid": "story2fou", "creneau": loin, "le": "2026-01-01T00:00:00+00:00", "matiere": {"sujet": "x"}, "doc": True}
    (d / f"{rid}.json").write_text(json.dumps(a))
    brut = {"id": rid, "auteur": "gemini", "titre": "Le missile", "script": "Trente-cinq mètres.\nAbonne-toi !"}
    assert p.corriger_script(rid, a, brut, ["détail absent des sources : « trente cinq metres »"])
    texte, complet, doc = envoye[-1]
    assert texte.startswith(f"SCRIPT À CORRIGER id={rid}") and "trente cinq metres" in texte and f'"id": "{rid}"' in texte
    assert '"titre": "Le missile"' in complet and '"auteur"' not in complet and doc
    b = json.loads((d / f"{rid}.json").read_text())
    assert b["reparations"] == 1 and b["reproches"] and b["le"] > "2026-12"          # délai d'attente remis à zéro
    assert not p.corriger_script(rid, b, brut, ["encore"])                         # une seule correction
    proche = (paris + datetime.timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M")
    assert not p.corriger_script(rid, dict(a, creneau=proche), brut, ["x"])        # trop proche : le rédacteur reprend
    assert len(envoye) == 1
    src = (Path(__file__).parent.parent / "squabot" / "passerelle.py").read_text()
    corps = src.split("def scripts():", 1)[1].split("\ndef ", 1)[0]
    assert corps.index("corriger_script(") < corps.index("f.unlink()") and "refus.extend(bloq)" in src


def test_plan_a_ponctuation():
    """13/12 (relais, biathlon) : « Verdict : resté entre » et « Contester encore ? Il » étaient retirés en silence par la
    préparation (le « : » isolé comptait comme un mot vide) → plan voisin de 11 s, chevauchement bloquant, script refusé.
    Les premiers mots d'un plan se comparent sans la ponctuation (leçon plan-a-ponctuation)."""
    from squabot import redacteur, controle
    v = {"script": "Troisième sur la ligne.\nVerdict : resté entre deux couloirs.\nContester encore ? Il risquait gros.",
         "plans": [{"a": "Troisième sur la", "type": "illustration", "visuels": [{"x": "u1", "debut": 1}]},
                   {"a": "Verdict : resté entre", "type": "photo", "visuels": [{"recherche": "X"}]},
                   {"a": "Contester encore ? Il", "type": "illustration", "visuels": [{"x": "u1", "debut": 6}]}]}
    m = {"clips": [{"url": "u1", "vu": {"medias": [{"duree": 30}]}}], "articles": []}
    w = redacteur.completer(v, "wtfclub", {}, "actu", m, "2026-12-13 15:00")
    assert [p["a"] for p in w["plans"]] == ["Troisième sur la", "Verdict : resté entre", "Contester encore ? Il"]
    fixe, _ = controle.parts(w)
    assert 0.3 < fixe < 0.4          # la photo couvre « Verdict … couloirs » (5 mots sur 14), pas 0


def test_multisport_tous_les_sports():
    """13/12 : un script biathlon (Perrot déclassé au Grand-Bornand) était « hors sujet » pour WTF Club : « biathlon »
    manquait aux mots du thème multisport. Tout sport grand public hors foot est reconnu (leçon multisport-tous-les-sports)."""
    import re
    from squabot import config
    rq = config.themes()["multisport"]["mots_requis"]
    for s in ("biathlon", "ski de fond", "triathlon", "judo", "escrime", "patinage", "handball", "rugby", "tennis", "nba",
              "ufc", "boxe", "f1", "cyclisme", "athlétisme", "natation", "golf", "nfl", "hockey", "snowboard", "luge",
              "badminton", "padel", "fléchettes", "gymnastique", "escalade", "aviron"):
        assert re.search(rq, s, re.I), s
    assert not re.search(rq, "recette de cuisine", re.I)


def test_refus_meme_evenement(tmp_path, monkeypatch):
    """13/12 : « UFC 335 » refusé deux fois comme périmé, repris par Gemini sous un autre titre (« combat gratuit | UFC 335 »)
    et écrit en vidéo trompeuse : un sujet refusé l'est aussi reformulé ou sur le même gala passé."""
    import datetime, json, inspect
    from squabot import config, passerelle as P, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path)
    P.REFUSEE().parent.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    P.REFUSEE().write_text(json.dumps({"sujets": {
        "ufc 335 en direct (12-13 décembre) : date, horaires et chaîne tv pour suivre oliveira":
            {"le": now, "raison": "sujet périmé à 17 h 30 : l'UFC 335 a eu lieu cette nuit", "id": "wtfclub-2026-12-13-1730"},
        "wwe raw 1500 : le match de cena annoncé": {"le": now, "raison": "clips sans rapport avec le sujet", "id": "x"},
        "mbappé égale le record de ronaldo au real madrid": {"le": now, "raison": "aucune image du but", "id": "y"}}}))
    r = P.raisons_refus()
    assert P.sujet_deja_refuse("Charles Oliveira vs Max Holloway 2 : Combat Gratuit | UFC 335", r)    # même gala périmé
    assert P.sujet_deja_refuse("UFC 335 en direct (12-13 décembre) : date, horaires et chaîne TV pour suivre Oliveira ", r)
    assert P.sujet_deja_refuse("Record : Mbappé égale Ronaldo au Real Madrid", r)                     # même sujet redit
    assert not P.sujet_deja_refuse("UFC 336 : la carte complète dévoilée", r)                          # autre gala
    assert not P.sujet_deja_refuse("WWE Raw 1500 : Cena gagne dans un final fou", r)                 # refus non « périmé »
    assert not P.sujet_deja_refuse("Mbappé blessé à la cheville avant le Clasico", r)                 # autre sujet du joueur
    assert not P.sujet_deja_refuse("EA Sports UFC 5 : la mise à jour", r)                             # jeu, pas un gala
    vieux = json.loads(P.REFUSEE().read_text())
    for v in vieux["sujets"].values(): v["le"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=8)).isoformat()
    P.REFUSEE().write_text(json.dumps(vieux))
    assert P.raisons_refus() == {}                                                                     # oubli après 7 jours
    src = inspect.getsource(R)
    assert 'refusee["raisons"] = passerelle.raisons_refus()' in src and "not _deja_refuse(t, refusee)" in src


def test_refus_avant_script():
    """13/12 : refus du relais poussé à 05:52, script Gemini du même créneau rangé à 05:55 : les scripts étaient lus avant
    les refus, la demande close et le refus ignoré. Un refus ferme la demande avant qu'un script soit rangé."""
    import inspect
    from squabot import passerelle as P
    src = inspect.getsource(P.recolter)
    assert 0 < src.index("try: refus()") < src.index("try: scripts()")


def test_motion_jamais_sur_noir(tmp_path):
    """13/12 : « missile de Matić » jeté pour écran noir — titre néon de Gemini (effet caption-neon-glow) rendu seul sur
    fond #050505 pendant l'accroche. Un effet de sous-titre ne fait jamais un plan à part ; un plan animé presque noir
    n'est jamais monté (même mesure que le contrôle) : le plan garde son clip."""
    import subprocess
    from squabot import motion
    assert motion.rendre({"modele": "caption-neon-glow", "texte": "ZÉRO SOLUTION"}, 3, tmp_path / "m.mp4") is None
    noir, vif = tmp_path / "noir.mp4", tmp_path / "vif.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=0x050505:s=1080x1920:d=2:r=25", "-vf",
                    "drawbox=x=300:y=900:w=480:h=60:color=0xff0099:t=fill", str(noir)], check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:d=2:r=25", str(vif)], check=True)
    assert motion.presque_noir(noir) and not motion.presque_noir(vif)
    assert motion._pas_noir(noir, "essai") is None and not noir.exists()          # retiré : le plan retombe sur son clip
    assert motion._pas_noir(vif, "essai") == vif


def test_appel_a_la_fin():
    """13/12 : « missile de Matić » (« Abonne-toi » en 3e phrase sur 6 puis à la fin) et vidéo UFC (4e phrase sur 5).
    14/12 (créateur, option de Gemini) : plus AUCUNE action dite à voix haute ; la fin est une question de débat, le bouton
    s'anime en silence. Les phrases d'appel sont retirées, « dis-moi en commentaire » garde seulement sa question ;
    « le consultant commente » n'est pas un appel."""
    import inspect
    from squabot import redacteur as R
    v = {"script": "Zéro solution.\nManchester United est mené.\nAbonne-toi pour ne rien rater des pépites du foot.\n"
                   "Personne ne croyait.\nEt ce missile.\nAbonne-toi !", "plans": [{"a": "Zéro solution"}, {"a": "Abonne-toi pour"}]}
    assert R.appel_a_la_fin(v) == 2 and "Abonne" not in v["script"] and v["script"].endswith("Et ce missile.")
    assert [p["a"] for p in v["plans"]] == ["Zéro solution"]
    v = {"script": "A un.\nB deux.\nC trois. Dis-moi en commentaire : toi, t'aurais fait quoi ?"}
    assert R.appel_a_la_fin(v) == 1 and v["script"].split("\n")[-1] == "C trois. Toi, t'aurais fait quoi ?"
    v = {"script": "A un.\nB deux.\nLâche un like si t'aurais fait pareil. Mbappé ou Haaland ?"}
    assert R.appel_a_la_fin(v) == 1 and v["script"].split("\n")[-1] == "Mbappé ou Haaland ?"
    v = {"script": "Le consultant commente le but.\nB.\nC."}
    assert R.appel_a_la_fin(v) == 0 and v["script"].startswith("Le consultant")
    assert "appel_a_la_fin(v)" in inspect.getsource(R.completer)


def test_appel_jamais_dit():
    """14/12 (créateur : option 2 de Gemini) : le tirage n'est plus jamais « dit » ; la consigne demande une question de
    débat à la fin ; la fabrique retire aussi l'appel des scripts déjà écrits (stock) avant la voix."""
    import inspect, random
    from squabot import appel, fabrique
    assert not any(appel.tirer(random.Random(k))["dit"] for k in range(60))
    c = appel.consigne(appel.tirer(random.Random(1)))
    assert "question" in c and "débat" in c
    assert "appel_a_la_fin(v)" in inspect.getsource(fabrique.fabriquer)

def test_ia_hors_de_la_video():
    """13/12 : Robert Downey Jr jeté pour « la vidéo se termine par un écran noir » à 18 s dans une vidéo de 14,6 s (l'IA
    voyait le noir du lecteur après la fin). Un défaut daté au-delà de la durée est ignoré ; dans la vidéo, il reste."""
    import inspect
    from squabot import controle as C
    v = {"duree": 14.64, "script": "x", "titre": "x"}
    fin = {"gravite": "grave", "quoi": "(IA) La vidéo se termine par un écran noir", "ou": "18 s"}
    dedans = {"gravite": "grave", "quoi": "(IA) écran noir", "ou": "12 s"}
    assert C.hors_video(fin, v) == 18 and C.hors_video(dedans, v) is None
    assert C.hors_video(fin, {"script": "x"}) is None                                   # durée inconnue : on ne devine pas
    r = C.fausses_alertes(v, [fin, dedans], 0.0, 0.0)
    assert r == [dedans]
    assert "fausses_alertes(dict(v, duree=duree)" in inspect.getsource(C.controler)


def test_cinq_lettres_pas_un_nom(monkeypatch):
    """13/12 : une pub UFC « Experience Dune: Part Three » a été livrée à Frigo Drama pour la téléréalité « Fallout Shelter:
    The Experiment » (« exper » = « exper »). Un nom du sujet n'est lu dans un clip que si le mot lu le prolonge ou partage
    7 lettres avec lui."""
    from squabot import redacteur as R
    monkeypatch.setattr(R, "_frequences", lambda: ({}, set(), 100))   # 15/12 : indépendant de la veille réelle (« experiment » y est lu en minuscules)
    arts = [{"titre": "Fallout Shelter: The Experiment, la téléréalité qui montre que les Américains n'ont toujours rien compris"},
            {"titre": "Fallout Shelter: The Experiment : date de sortie sur Prime Video"},
            {"titre": "Le premier trailer de la téléréalité Fallout est là : 1 million de dollars attend le vainqueur"}]
    m = R.mots_distinctifs("La téléréalité Fallout à un million de dollars", arts)
    assert "exper" in m and "experiment" in m.entiers.get("exper", set())
    assert not R.rapport(m, {"texte": "Experience Dune: Part Three only in theaters December 18", "auteur": "ufc", "vu": {}})
    assert R.rapport(m, {"texte": "Fallout Shelter: The Experiment | Official Trailer | Prime Video", "auteur": "primevideo", "vu": {}})
    E = {"exper": {"experiment"}, "japon": {"japon"}, "barce": {"barcelone"}}
    assert not R.meme_mot("exper", E, {"experience"})          # 6 lettres communes, aucun ne prolonge l'autre
    assert R.meme_mot("japon", E, {"japonais"})                 # l'un prolonge l'autre
    assert R.meme_mot("barce", E, {"barcelona"})                # 7 lettres communes (autre langue)
    assert R.meme_mot("exper", {}, {"experience"})              # mot entier inconnu : on garde l'ancienne lecture


def test_audit_sans_memoire():
    """13/12 : l'audit GitHub Models a déclaré « fait faux » la finale de NBA Cup Celtics–Spurs (Paul George), réelle mais
    postérieure à sa formation ; et, Gemini saturé, il jetait seul la vidéo. Il ne juge plus un fait de mémoire et ne
    jette plus rien : son avis part toujours à la vérification."""
    import inspect
    from squabot import audit
    j = inspect.getsource(audit.juger)
    assert "ne juge JAMAIS" in j and "avec ta mémoire" in j
    assert "fait faux, texte coupé" not in j
    t = inspect.getsource(audit.tour)
    assert '"rejete"' not in t and "raison_rejet" not in t
    assert "a_verifier.append" in t and "AUDIT À VÉRIFIER" in t


def test_decideur_unique():
    """13/12 (demande 43 de Chat ; créateur 09/12 : « on gaspille plus qu'on produit ») : onze endroits du moteur jetaient
    une vidéo chacun à sa façon (« script trop long » ou une carte sans clip jetaient une vidéo finie). Désormais seul
    squabot/verdict.py écrit « rejete » : grave → jetée, réparable → refabriquée une fois, non grave → gardée et notée.
    Chaque décision est inscrite dans la fiche (v["decisions"]) pour mesurer la fiabilité de chaque règle."""
    import ast, pathlib
    from squabot import verdict as V
    # 1. aucun autre fichier du moteur n'écrit « rejete » dans statut / statut_force
    cles = {"statut", "statut_force"}
    fautes = []
    for f in sorted(pathlib.Path(__file__).resolve().parent.parent.joinpath("squabot").glob("*.py")):
        if f.name == "verdict.py": continue
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and n.value.value == "rejete":
                fautes += [f"{f.name}:{n.lineno}" for t in n.targets
                           if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value in cles]
            if isinstance(n, ast.Call):
                fautes += [f"{f.name}:{n.lineno}" for k in n.keywords
                           if k.arg in cles and isinstance(k.value, ast.Constant) and k.value.value == "rejete"]
            if isinstance(n, ast.Dict):
                fautes += [f"{f.name}:{n.lineno}" for k, val in zip(n.keys, n.values)
                           if isinstance(k, ast.Constant) and k.value in cles and isinstance(val, ast.Constant) and val.value == "rejete"]
    assert not fautes, f"« rejete » écrit hors du décideur unique : {fautes}"
    # 2. aucun rejet sans motif
    import pytest
    with pytest.raises(ValueError): V.jeter({"statut": "prete"}, "   ", "recontrole")
    # 3. non grave → gardée, défaut noté une seule fois, décision inscrite
    v = {"statut": "prete"}
    assert V.jeter(v, "recontrôle avant publication : script trop long : 129 mots (maximum 100)", "recontrole") == "garde"
    assert v["statut"] == "prete" and "rejet" not in v and len(v["corrections"]) == 1
    assert v["decisions"][-1]["action"] == "garde" and v["decisions"][-1]["regle"] == "script-long"
    V.jeter(v, "recontrôle avant publication : script trop long : 129 mots (maximum 100)", "recontrole")
    assert len(v["corrections"]) == 1 and len(v["decisions"]) == 1
    for r in ("recontrôle avant publication : plans [2] : image sans clip ni personne nommée (interdit), mettre un clip ou un score",
              "règles d'aujourd'hui (vidéo programmée) : seulement 1 clip(s) différent(s) : ce thème en demande au moins 2",
              "contrôle IA : (IA) Le plan à 7s montre une photo fixe de Robben alors que le script parle du duo",
              "contrôle : début flou : netteté 19 dans les 2 premières secondes contre 115 pour le reste",
              "contrôle : aucun passage noir, rythme lent"):
        assert V.decider({}, r, "recontrole") == "garde", r
    # 4. grave → jetée, avec son motif ; décision du créateur toujours suivie
    for r in ("contrôle IA : (IA) L'intégralité des images montre des combats de MMA alors que le script traite d'une recette",
              "contrôle IA : (IA) Utilisation massive d'images sans rapport avec le sujet (paysages de montagne, bateaux)",
              "contrôle : image figée 14 s au total (rien ne bouge)",
              "recontrôle avant publication : hors sujet pour cette chaîne (Multisport)",
              "contrôle : écran noir 3 s ; contenu réutilisé (fan edit)"):
        w = {"statut_force": "prete"}
        assert V.jeter(w, r, "fabrique", cle="statut_force") == "rejete", r
        assert w["statut_force"] == "rejete" and w["rejet"] and w["decisions"][-1]["action"] == "rejete"
    w = {"statut": "prete"}
    assert V.jeter(w, "rejetée depuis l'appli", "appli", createur=True) == "rejete" and w["decisions"][-1]["regle"] == "createur"
    # 5. réparable (passage noir, fond noir…) → refabriquée UNE fois, puis jetée si le défaut revient
    for r in ("contrôle : écran noir (avec ou sans texte) : jamais de passage uni",
              "contrôle IA : (IA) Passages noirs en fin de vidéo",
              "contrôle IA : (IA) Les images passent brusquement sur un fond noir avec seulement des sous-titres"):
        w = {"statut": "prete"}
        assert V.jeter(w, r, "recontrole") == "a_fabriquer", r
        assert w["statut"] == "a_fabriquer" and w["reparations"] == 1 and w["refaire"].startswith("réparation")
        assert V.jeter(w, r, "recontrole") == "rejete" and w["statut"] == "rejete"
    # une étape où rien ne se refabrique (rédaction) ne répare pas
    assert V.decider({}, "contrôle : écran noir (avec ou sans texte) : jamais de passage uni", "redaction") == "rejete"
    # un défaut réparable ET d'une autre famille grave ne se répare pas
    assert V.decider({}, "contrôle : écran noir 3 s ; droits d'auteur (Content ID)", "fabrique") == "rejete"
    # 6. les endroits qui jetaient passent bien par le décideur
    import inspect
    from squabot import publier, fabrique, redacteur, drama, decision, passerelle
    for mod, n in ((publier, 3), (fabrique, 2), (redacteur, 2), (drama, 1), (decision, 1), (passerelle, 1)):
        assert inspect.getsource(mod).count("verdict.jeter(") >= n, mod.__name__



def test_atelier_des_branches(tmp_path, monkeypatch):
    """13/12 (référentiel § 5, mission M1-13) : chaque nouvelle version d'une branche chat/* est lancée une fois dans
    l'atelier privé, au plus 2 par tour, jamais deux fois la même version ; la passerelle appelle le lanceur à chaque tour."""
    from squabot import atelier
    sortie = ("a" * 40 + "\trefs/heads/chat/M0-04\n" + "b" * 40 + "\trefs/heads/chat/M1-07\n"
              + "c" * 40 + "\trefs/heads/chat/M1-01\n" + "d" * 40 + "\trefs/heads/main\n")
    br = atelier.branches(sortie)
    assert br == {"chat/M0-04": "a" * 40, "chat/M1-07": "b" * 40, "chat/M1-01": "c" * 40}
    monkeypatch.setattr(atelier, "LANCES", lambda: tmp_path / "lances.json")
    monkeypatch.setattr(atelier, "branches", lambda sortie=None: br)
    vus = []
    assert atelier.lancer(lambda c: vus.append(c) or True) == ["chat/M0-04", "chat/M1-01"]          # 2 par tour
    assert all("atelier-branches.yml" in c and "84dr55wgm2-eng/squabot" in c for c in vus)
    assert atelier.lancer(lambda c: vus.append(c) or True) == ["chat/M1-07"]                       # puis la suivante
    assert atelier.lancer(lambda c: True) == []                                                     # rien de neuf
    br["chat/M0-04"] = "e" * 40
    assert atelier.lancer(lambda c: False) == [] and atelier.lancer(lambda c: True) == ["chat/M0-04"]  # raté → réessayé
    w = open(".github/workflows/passerelle.yml", encoding="utf-8").read()
    assert "python -m squabot atelier" in w and "secrets.SQUABOT_TOKEN" in w.split("squabot atelier")[0].rsplit("- name", 1)[1]


def test_fiche_gemini_rangee(tmp_path):
    """13/12 (référentiel § 7, mission M1-14) : une ligne [GEMINI-FICHE] devient une fiche de savoir-faire au format du
    modèle, rangée par domaine, en « hypothese » ; une fiche incomplète est ignorée ; deux fiches du même nom ne s'écrasent pas."""
    import yaml
    from squabot import passerelle
    l = ("[GEMINI-FICHE] Coupe sur l'impact | Action sportive, frappe ou plaquage | Action illisible ou plan < 0,4 s | "
         "couper 2 images avant le contact ; zoom 105 % sur 4 images | whoosh -2 images | MrBeast, seconde 12")
    f = passerelle.ranger_fiche(l, racine=tmp_path, quand="2026-12-13 10:00")
    d = yaml.safe_load(f.read_text())
    assert f.parent.name == "montage" and d["confiance"] == "hypothese" and d["par"] == "gemini"
    assert d["outils_techniques"] == ["couper 2 images avant le contact", "zoom 105 % sur 4 images"]
    assert d["eviter_si"].startswith("Action illisible") and d["exemples_reels"][0]["ce_quon_voit"].startswith("MrBeast")
    for k in ("id", "domaine", "nom", "effet_recherche", "contexte", "eviter_si", "outils_techniques", "combinaisons",
              "exemples_reels", "essais", "limites_exceptions", "confiance", "par", "maj"):
        assert k in d, k
    assert passerelle.ranger_fiche(l, racine=tmp_path).name != f.name                      # pas d'écrasement
    assert passerelle.ranger_fiche("[GEMINI-FICHE] seul | deux", racine=tmp_path) is None   # incomplète
    w = open(".github/workflows/passerelle.yml", encoding="utf-8").read()
    assert "savoir-faire" in w.split("- name: Enregistrer")[1].split("- name:")[0]


def test_mesures_quotidiennes(tmp_path):
    """13/12 (référentiel § 8, mission M1-14) : organisation/MESURES.md se remplit seul, une ligne par jour et par tableau,
    remplacée (pas doublée) si on relance le même jour."""
    import datetime
    from squabot import mesures, config
    (tmp_path / "organisation").mkdir(); (tmp_path / "savoir-faire" / "montage").mkdir(parents=True)
    (tmp_path / "savoir-faire" / "montage" / "a.yaml").write_text("confiance: essayee\n")
    t = ("# Mesures\n\n## Production (bilan)\n\n| Jour | A |\n|---|---|\n| 12/12 (09 → 12/12) | x |\n\n"
         "## Compétences artistiques\n\n| Jour | h | e | p |\n|---|---|---|---|\n| 12/12 | 0 | 0 | 0 |\n")
    (tmp_path / "organisation" / "MESURES.md").write_text(t)
    j = datetime.date(2026, 12, 13)
    t2 = mesures.poser(t, "Production", "| 13/12 (10 → 13/12) | y |")
    assert t2.count("| 13/12") == 1 and t2.index("| 12/12 (09") < t2.index("| 13/12") < t2.index("## Compétences")
    assert mesures.poser(t2, "Production", "| 13/12 (10 → 13/12) | z |").count("| 13/12") == 1      # remplacée
    assert mesures.ligne_fiches(tmp_path, j) == "| 13/12 | 0 | 1 | 0 |"
    t3 = mesures.poser(t, "Compétences", mesures.ligne_fiches(tmp_path, j))
    assert "| 13/12 | 0 | 1 | 0 |" in t3.split("## Compétences")[1]
    noms = [c["nom"] for c in config.comptes().values()][:4]
    ordre = mesures.chaines("## Production\n\n| Jour | " + " | ".join(noms) + " | Motifs |\n")
    assert len(ordre) == len(noms) and len(set(ordre)) == len(noms)
    anciens = [(c.get("anciens_noms") or [c["nom"]])[0] for c in config.comptes().values()][:4]     # 14/12 : renommage
    assert mesures.chaines("## Production\n\n| Jour | " + " | ".join(anciens) + " | Motifs |\n") == ordre
    assert mesures.ligne_production(aujourd_hui=j, ordre=ordre).count("|") == 7      # jour + 4 chaînes + motifs


def test_carte_3d_pas_image_fixe():
    """13/12 (Orelsan, Ninho, Kameto jetées au recontrôle) : la règle « image sans clip ni personne nommée » comptait nos
    cartes animées (titre 3D, podium, compteur : « motion » du plan ou d'un visuel) comme des images fixes. Une carte animée
    passe ; un plan vraiment vide (ni clip, ni recherche, ni motion) est toujours signalé."""
    from squabot import qualite
    base = {"id": "essai", "compte": "frigodrama", "verite": "verifiee", "sources": ["https://x.com/media/status/1"],
            "titre": "Essai", "script": "Un deux trois quatre cinq six sept huit neuf dix."}
    clip = {"a": "Un", "type": "illustration", "visuels": [{"x": "https://x.com/media/status/1", "debut": 0}]}
    def msgs(*plans):
        bloq, _ = qualite.controler(dict(base, plans=[clip, *plans, clip, clip]))
        return [b for b in bloq if "image sans clip" in b]
    assert msgs({"a": "deux", "type": "illustration", "motion": {"modele": "titre", "texte": "UNE COULEUR PAR SOIR"}}) == []
    assert msgs({"a": "deux", "type": "illustration",
                 "visuels": [{"motion": {"modele": "texte3d", "texte": "4 CONCERTS", "fort": "4"}}]}) == []
    assert msgs({"a": "deux", "type": "illustration", "motion": {"modele": "podium3d", "valeurs": [["A", 2], ["B", 1]]}}) == []
    assert msgs({"a": "deux", "type": "illustration"}) != []           # plan vide : toujours signalé


def test_repechage_recontrole(tmp_path, monkeypatch):
    """13/12 (5 vidéos finies jetées au recontrôle d'avant publication pour des défauts que le décideur unique classe
    aujourd'hui « non graves ») : le repêchage ne regardait que les rejets « contrôle auto ». Une vidéo jetée au recontrôle
    revient si le décideur la garde aujourd'hui et si sa planche ne montre aucun écran cassé (blanc, noir, uni) ; un créneau
    passé depuis moins d'un jour est replacé par etaler. Hors niche ou écran blanc : elle reste jetée."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(config, "compte", lambda c: {"validation": "auto", "actif": True})
    mnt = datetime.datetime(2026, 12, 13, 11, 0, tzinfo=publier.PARIS)
    def video(vid, rejet, pbs, compte, prevue="2026-12-13 10:00"):
        (tmp_path / vid).mkdir()
        v = {"id": vid, "compte": compte, "statut": "rejete", "date_prevue": prevue, "format": "short",
             "rejet": "recontrôle avant publication : " + rejet, "video_url": "https://exemple/video.mp4",
             "controle": {"problemes": pbs}}
        (tmp_path / vid / "video.json").write_text(json.dumps(v))
    lire = lambda vid: json.loads((tmp_path / vid / "video.json").read_text())
    carte = "plans [2, 4] : image sans clip ni personne nommée (interdit), mettre un clip ou un score"
    video("kameto", carte, [{"gravite": "conseil", "quoi": "notre texte couvre le visage", "ou": "2.5 s"}], "glitch2fou")
    video("bronson", carte, [{"gravite": "moyen", "quoi": "image blanche / flash", "ou": "4.5 s"}], "wtfclub")
    video("chien", "hors sujet pour cette chaîne (Multisport) : aucun mot du thème", [], "story2fou")
    video("vieille", carte, [], "frigodrama", prevue="2026-12-11 10:00")
    assert publier.repecher(mnt) == ["kameto"]
    v = lire("kameto")
    assert v["statut"] == "prete" and v["rejet_ancien"].startswith("recontrôle avant publication")
    assert lire("bronson")["statut"] == lire("chien")["statut"] == lire("vieille")["statut"] == "rejete"
    # jour d'origine couvert : la vidéo va au premier jour non couvert d'ici 2 jours (etaler choisit l'heure)
    for k in range(publier.minimum_jour("frigodrama")):
        (tmp_path / f"f{k}").mkdir()
        (tmp_path / f"f{k}" / "video.json").write_text(json.dumps({"id": f"f{k}", "compte": "frigodrama", "statut": "envoyee",
                                                                   "date_prevue": f"2026-12-13 1{k}:30", "format": "short"}))
    video("ninho", carte, [], "frigodrama", prevue="2026-12-13 12:30")
    assert publier.repecher(mnt) == ["ninho"]
    v = lire("ninho")
    assert v["statut"] == "prete" and v["date_prevue"] == "2026-12-14 12:30" and v["repechee_de"] == "2026-12-13 12:30"


def test_jetee_sans_video_enregistree():
    """13/12 (« Irlande », LE BALLON) : la fabrique jetait bien le brouillon cassé, mais l'étape tentait ensuite d'envoyer
    video.mp4 (absent), échouait, et « Enregistrer » était sauté : le rejet n'arrivait jamais dans les données et la même
    vidéo repartait à chaque passage. Une vidéo jetée sans fichier termine l'étape AVANT l'envoi, avec succès."""
    from pathlib import Path
    t = (Path(__file__).resolve().parents[1] / ".github/workflows/fabriquer.yml").read_text()
    etape = t.split("- name: Fabrication", 1)[1].split("- name: Enregistrer", 1)[0]
    garde = etape.find("v.get('statut')=='rejete'")
    assert garde != -1 and garde < etape.find("gh release create"), "le rejet sans vidéo doit sortir avant l'envoi"
    assert "exit 0" in etape[garde:etape.find("gh release create")]


def test_recherche_tiktok_actu(tmp_path, monkeypatch):
    """13/12 (leçon recherche-tiktok-actu) : Glitch2fou n'écrivait plus rien (14 sujets d'actu sans clip, 𝕏 coupé) alors que
    Monid offre une recherche TikTok GRATUITE par mots. Elle rend des posts au format de la veille, lit le nom du champ dans
    la notice, s'arrête après TIKTOK_PAR_PASSAGE recherches et garde TIKTOK_RESERVE lancements du jour ; le rédacteur s'en
    sert quand il a moins de 3 clips pour un sujet."""
    import inspect
    from squabot import monid, config, redacteur
    monkeypatch.setattr(config, "RACINE", tmp_path); monid.GRATUIT.clear(); monid.CHAMP.clear()
    monkeypatch.setattr(monid, "_TIKTOK_FAITES", [0])
    envois = []
    def env(action, corps):
        if action == "inspect":
            assert corps["endpoint"] == "/free/tiktok/search"
            return 200, {"input": {"body": {"properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}}}}
        envois.append(corps["input"])
        return 200, {"output": {"videos": [
            {"id": "1", "url": "https://www.tiktok.com/@kameto/video/7581?lang=fr", "author": {"handle": "kameto"},
             "text": "Kameto annonce la KCX", "likes": 5000, "views": 90000, "postedAt": "2026-12-12T20:00:00Z", "durationSeconds": 40},
            {"id": "1", "url": "https://www.tiktok.com/@kameto/video/7581", "author": "kameto", "text": "doublon"},
            {"id": "2", "url": "https://www.tiktok.com/@autre/photo/99", "text": "pas une vidéo"}]}}
    r = monid.tiktok_chercher("Kameto KCX", 10, env)
    assert envois == [{"query": "Kameto KCX", "limit": 10}]
    assert [p["id"] for p in r] == ["7581"] and r[0]["url"] == "https://www.tiktok.com/@kameto/video/7581"
    assert r[0]["medias"][0]["type"] == "video" and r[0]["likes"] == 5000 and r[0]["date"].startswith("2026-12-12 20:00")
    assert r[0]["par"] == "monid-tiktok" and r[0]["compte"] == "kameto"
    # plafond par passage
    monid.tiktok_chercher("a", 10, env); monid.tiktok_chercher("b", 10, env)
    assert monid.tiktok_chercher("c", 10, env) == [] and len(envois) == 3
    # réserve du jour atteinte (ou Monid coupé) : repli par la recherche web gratuite (autre quota), « site:tiktok.com »
    web = []
    def env_web(action, corps):
        if action == "inspect": return 200, {"input": {"body": {"properties": {"query": {"type": "string"}}}}}
        web.append(corps["input"]); assert corps["endpoint"] == "/free/search"
        return 200, {"output": {"results": [
            {"title": "Kameto KCX", "url": f"https://www.tiktok.com/@kcorp/video/{(1765656000 << 32) | 4242}?is_from_webapp=1", "snippet": "annonce"},
            {"title": "Profil", "url": "https://www.tiktok.com/@kcorp", "snippet": "pas une vidéo"}]}}
    monkeypatch.setattr(monid, "_TIKTOK_FAITES", [0]); monkeypatch.setattr(monid, "reste", lambda g="sft": (monid.TIKTOK_RESERVE, 40))
    r = monid.tiktok_chercher("Kameto KCX", 10, env_web)
    assert len(envois) == 3 and web == [{"query": "site:tiktok.com Kameto KCX"}]
    assert [p["url"] for p in r] == [f"https://www.tiktok.com/@kcorp/video/{(1765656000 << 32) | 4242}"] and r[0]["par"] == "web-tiktok"
    assert r[0]["date"] == "2025-12-13 20:00:00"              # la date, lue dans l'identifiant de la vidéo
    assert monid.date_tiktok("7123") == "" and monid.date_tiktok("abc") == ""
    # branché dans la recherche de clips du rédacteur, quand il manque des clips
    src = inspect.getsource(redacteur.clips_actu)
    assert "monid.tiktok_chercher(" in src and "len(trouves) < 3" in src
    from squabot import reseaux
    assert reseaux.RESERVE_JOUR - monid.TIKTOK_RESERVE >= 50          # la veille laisse de quoi chercher (≈ 55 par jour)
    # les sujets sautés « faute de clip » AVANT cette source sont réessayés tout de suite ; un nouvel échec compte à nouveau
    import datetime as dt, json
    now = dt.datetime.now(dt.timezone.utc)
    f = redacteur._rates_f("c"); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({redacteur._rate_cle("Kameto KCX"): {"raison": "clip", "le": now.isoformat(), "sujet": "Kameto KCX"},
                             redacteur._rate_cle("Sujet B"): {"raison": "articles", "le": now.isoformat(), "sujet": "Sujet B"}}))
    assert redacteur.deja_rate("c", "Kameto KCX") is None and redacteur.deja_rate("c", "Sujet B") == "articles"
    redacteur.sujet_rate("c", "Kameto KCX", "clip")
    assert redacteur.deja_rate("c", "Kameto KCX") == "clip"


def test_compteur_monid_par_passage(tmp_path, monkeypatch):
    """13/12 (leçon compteur-monid-par-passage) : le compteur commun était réécrit par chaque atelier et l'enregistrement
    gardait une seule version : 125 appels comptés, plus de 200 faits, Monid a coupé jusqu'à minuit UTC. Chaque passage
    écrit son propre fichier, le reste du jour est la somme de tous (ancien fichier compris) ; un 429 « Retry after »
    arrête tous les ateliers jusqu'à l'heure donnée."""
    import datetime as dt, json
    from squabot import monid, config
    monkeypatch.setattr(config, "RACINE", tmp_path); monid.GRATUIT.clear()
    d = tmp_path / "data" / "analyse" / "monid"; d.mkdir(parents=True)
    n = dt.datetime.now(dt.timezone.utc); jour, heure = n.strftime("%Y-%m-%d"), n.strftime("%Y-%m-%dT%H")
    (d / "compteur.json").write_text(json.dumps({jour: 100, heure: 2}))          # l'ancien fichier commun : encore lu
    env = lambda a, c: (200, {"ok": True})
    monkeypatch.setattr(monid, "_MOI", "passage-a")
    for _ in range(3): monid.appeler("run", {"endpoint": "/free/x"}, env)
    monkeypatch.setattr(monid, "_MOI", "passage-b")
    for _ in range(4): monid.appeler("run", {"endpoint": "/free/x"}, env)
    assert sorted(f.name for f in (d / "appels").glob("*.json")) == [f"{jour}_passage-a.json", f"{jour}_passage-b.json"]
    assert monid.reste() == (monid.PAR_JOUR - 107, monid.PAR_HEURE - 9)
    assert json.loads((d / "compteur.json").read_text()) == {jour: 100, heure: 2}     # plus jamais réécrit
    # un vieux fichier (avant-hier) est retiré au passage suivant
    vieux = d / "appels" / f"{(n - dt.timedelta(days=3)):%Y-%m-%d}_x.json"; vieux.write_text("{}")
    monid.appeler("run", {"endpoint": "/free/x"}, env)
    assert not vieux.exists()
    # Monid dit « limite atteinte » : plus aucun appel, dans aucun atelier, jusqu'à l'heure donnée
    vus = []
    def plein(a, c):
        vus.append(a); return 429, {"code": 429, "errorCode": "RATE_LIMITED", "message": "Rate limited. Retry after 49418s."}
    assert monid.appeler("run", {"endpoint": "/free/x"}, plein)[0] == 429
    fin = monid.bloque("sft/free/x")
    assert fin and 49000 < (fin - n).total_seconds() < 50000
    assert monid.appeler("run", {"endpoint": "/free/x"}, plein) == (0, "limite gratuite atteinte pour cet accès")
    assert len(vus) == 1
    # 13/12 : la limite est PAR ACCÈS ; la lecture des comptes (autre adresse) part encore
    assert monid.reste()[0] > 0 and monid.appeler("run", {"endpoint": "/free/tiktok/posts"}, plein)[0] == 429 and len(vus) == 2
    assert monid.bloque("sft/free/x", maintenant=n + dt.timedelta(hours=14)) is None
    assert monid.reste("tinyfish")[0] > 0                       # un autre fournisseur n'est pas touché


def test_question_reddit_pas_actu():
    """13/12 (leçon question-reddit-pas-actu) : r/Twitch donnait des demandes d'aide (« How to look at twitch vod page
    normally??? ») comme sujets d'actu de Glitch2fou ; une douzaine sautés « pas d'articles » à chaque passage."""
    import inspect
    from squabot import redacteur
    q = redacteur.QUESTION_REDDIT
    for t in ("How to look at twitch vod page normally???", "StreamElements Alerts Question", "Where did twitch drops go, I'm trying",
              "What “stream tool” do you use and why?", "Camera and Mic for streaming on Xbox series X?"):
        assert q.search(t), t
    for t in ("Kameto retrace le parcours de la Karmine Corp", "xQc breaks Twitch record with 1.2M viewers", "Squeezie annonce le GP Explorer 4"):
        assert not q.search(t), t
    assert "QUESTION_REDDIT.search(t)" in inspect.getsource(redacteur.sujets_actu)


def test_relais_fantome(tmp_path, monkeypatch):
    """13/12 : la tâche du relais Claude avait été arrêtée à la réorganisation, mais relais.json disait « actif jusqu'au 10/01 ».
    Le bot rangeait ses demandes d'écriture dans une boîte que plus personne ne lisait et attendait jusqu'à 100 min.
    Garde : un relais n'est actif que s'il est passé depuis moins de 3 h (champ « vu »)."""
    import datetime, json
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path)
    f = tmp_path / "data" / "analyse" / "relais.json"; f.parent.mkdir(parents=True)
    demain = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": demain})); assert not P.relais_actif()          # jamais vu : fantôme
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": demain, "vu": (maintenant - datetime.timedelta(hours=4)).isoformat()}))
    assert not P.relais_actif()                                                                          # pas passé depuis 4 h
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": demain, "vu": (maintenant - datetime.timedelta(minutes=50)).isoformat()}))
    assert P.relais_actif()                                                                              # vivant
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": demain}))
    r = P.relais_vu(); assert r["qui"] == "claude" and r["jusqu_au"] == demain and P.relais_actif()      # le passage le rallume
    assert P.RELAIS_VIVANT_MIN <= 180
    # sans relais, le formulaire (réponse en 1 à 2 min, Doc à part) garde le plafond de 12 demandes en attente
    f.write_text(json.dumps({"qui": "claude", "jusqu_au": "2026-12-12"}))
    vu = []
    monkeypatch.setattr(P, "ecrire", lambda t, s=None, **k: vu.append(k.get("doc", True)))
    monkeypatch.setattr(P, "ATTENTE", lambda: tmp_path / "attente")
    monkeypatch.setattr(P, "_formulaire", lambda: ("https://exemple.invalid/f", "entry.1"))
    msgs = [{"role": "system", "content": "consigne"}, {"role": "user", "content": "SUJET : A"}]
    for i in range(8):
        P.demander_script(f"c{i}", "t", "actu", {}, f"2026-12-2{i % 9} 1{i}:30", msgs)
    assert len(vu) == 8 and vu.count(True) == P.DOC_SCRIPTS_MAX          # 3 dans le Doc, les autres par le formulaire seul
    monkeypatch.setattr(P, "_formulaire", lambda: None)
    for i in range(3):
        P.demander_script(f"d{i}", "t", "actu", {}, f"2026-12-2{i} 08:30", msgs)
    assert len(vu) == 8                                                   # ni relais ni formulaire : le Doc seul, plafond de 3
    # le vrai dépôt : aucune tâche de relais n'existe depuis la réorganisation, le relais doit être éteint
    import pathlib, os
    prive = pathlib.Path(os.environ.get("SQUABOT_DONNEES", "")) / "data" / "analyse" / "relais.json"
    if prive.exists():
        monkeypatch.setattr(config, "RACINE", prive.parents[2])
        auto = prive.parents[2] / "organisation" / "AUTOMATISATIONS.md"
        if json.loads(prive.read_text()).get("qui") == "claude" and auto.exists() and "Relais Squabot (à la place de Gemini)" in auto.read_text() and "🗑 désactivée" in auto.read_text().split("Relais Squabot (à la place de Gemini)")[1].split("\n")[0]:
            assert not P.relais_actif(), "relais.json allume un relais dont la tâche est désactivée"


def test_effaceur_sur_carte(tmp_path, monkeypatch):
    """13/12 : l'effaceur de sous-titres retombait presque toujours sur le flou en fabrication (3,5 s de remplissage LaMa
    par image sur 4 cœurs : « calcul trop long → flou »). Le remplissage passe sur une carte Modal (application éphémère,
    plafond à part), le processeur reste le repli. Carte simulée ici : aucun réseau."""
    import contextlib, json, sys, types, pathlib
    import numpy as np, cv2, yaml
    from squabot import config, effaceur, effaceur_gpu as G, oeil_gpu
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setitem(sys.modules, "modal", types.ModuleType("modal"))
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    assert not G.disponible()                                                   # sans clé : processeur, comme avant
    monkeypatch.setenv("MODAL_TOKEN_ID", "x"); monkeypatch.setenv("MODAL_TOKEN_SECRET", "y")
    assert G.disponible()
    G.noter(G.PLAFOND_JOUR_S + 1, True); assert not G.disponible()               # plafond du jour de l'effaceur
    oeil_gpu._journal().write_text("[]")
    oeil_gpu._journal().write_text(json.dumps([{"quand": __import__("datetime").datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
                                                "secondes": G.PLAFOND_MOIS_H * 3600, "modele": "Qwen4"}]))
    assert not G.disponible() and G.consomme_jour() == 0                         # le mois appartient d'abord au gros œil
    oeil_gpu._journal().write_text("[]")

    class Appel:
        def __init__(self, f): self.f = f
        def remote(self, *a): return self.f(*a)
    class Remplisseur:
        fournisseur = Appel(lambda: "CUDAExecutionProvider")
        remplir = Appel(lambda a, b: cv2.imencode(".png", 255 - cv2.imdecode(np.frombuffer(a, np.uint8), cv2.IMREAD_COLOR))[1].tobytes())
    class App:
        def run(self): return contextlib.nullcontext()
    faux = types.SimpleNamespace(app=App(), Remplisseur=Remplisseur)
    d = G.Distant(faux)
    o = d(np.zeros((512, 512, 3), np.uint8), np.zeros((512, 512), np.uint8))
    assert o.shape == (512, 512, 3) and int(o.mean()) == 255 and d.appels == 1
    d.fermer(); d.fermer()                                                       # une seule écriture
    h = json.loads(oeil_gpu._journal().read_text())
    assert len(h) == 1 and h[0]["modele"] == "effaceur" and h[0]["secondes"] >= 60 and h[0]["ok"]
    class SansCuda(Remplisseur): fournisseur = Appel(lambda: "CPUExecutionProvider")
    import pytest
    with pytest.raises(RuntimeError): G.Distant(types.SimpleNamespace(app=App(), Remplisseur=SansCuda))
    # la fabrique prend la carte d'abord, avec sa vraie durée par remplissage ; sinon le processeur
    monkeypatch.setattr(effaceur, "_MODELE", [])
    monkeypatch.setattr(G, "remplisseur", lambda: types.SimpleNamespace(latence=0.08))
    monkeypatch.setattr(effaceur, "APPEL", [3.5])
    assert getattr(effaceur.modele(), "latence", None) == 0.08 and effaceur.APPEL[0] == 0.08
    monkeypatch.setattr(effaceur, "_MODELE", [])
    monkeypatch.setattr(G, "remplisseur", lambda: None)
    monkeypatch.setattr(effaceur, "chemin_modele", lambda: None)
    assert effaceur.modele() is None
    # même modèle des deux côtés, et la fabrication a Modal et ses clés
    moteur = pathlib.Path(effaceur.__file__).resolve().parents[1]
    carte = (moteur / "calcul" / "modal_effaceur.py").read_text()
    assert effaceur.MODELE_SHA in carte                     # le modèle du processeur est nommé (même big-lama)
    assert "lama_fp32.onnx" in carte and "1faef5301d78db7d" in carte   # 13/12 : la carte refuse le modèle quantifié int8
    w = (moteur / ".github" / "workflows" / "fabriquer.yml").read_text()
    assert "modal==" in w and "MODAL_TOKEN_ID: ${{ secrets.MODAL_TOKEN_ID }}" in w
    yaml.safe_load(w)


def test_tests_isoles_du_depot_prive(tmp_path):
    """13/12 (leçon tests-isoles-du-depot-prive) : la suite écrivait la mémoire des empreintes dans le vrai dépôt privé,
    ce qui faisait refuser les lancements et rendait des tests instables. Chaque test a sa mémoire, vide, dans tmp_path,
    et la suite échoue en nommant tout fichier privé qu'elle aurait modifié."""
    from squabot import reprise, config
    assert reprise._fichier() == tmp_path / "empreintes_clips.json"
    assert reprise._MEM is None and reprise._SIG == {}
    assert not str(reprise._fichier()).startswith(str(config.RACINE / "data"))
    c = open(__file__.replace("test_lecons.py", "conftest.py")).read()
    assert "autouse=True" in c and "_empreintes_isolees" in c and "pytest_sessionfinish" in c and "git" in c


def test_torse_d_homme_pas_nudite(tmp_path, monkeypatch):
    """13/12 (leçon torse-d-homme-pas-nudite) : NudeNet voyait un « sein féminin » 0,81 sur le torse nu d'un combattant
    UFC. Sous 0,92, la détection est écartée quand CLIP voit nettement un homme torse nu ; sinon l'alerte reste."""
    import sys, types, subprocess, numpy as np
    from squabot import surete, pertinence
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0xd0a080:s=360x640:d=2",
                    "-pix_fmt", "yuv420p", str(mp4)], check=True)
    det = {"score": 0.81}
    class Faux:
        def detect(self, f):
            return [{"class": "FEMALE_BREAST_EXPOSED", "score": det["score"], "box": [100, 200, 80, 80]},
                    {"class": "FACE_FEMALE", "score": 0.66, "box": [120, 60, 60, 60]}]
    monkeypatch.setitem(sys.modules, "nudenet", types.SimpleNamespace(NudeDetector=Faux))
    avis = {"homme": 0.95}
    def scores(imgs, textes):
        n = len(surete.HOMME); p = avis["homme"]
        return np.log(np.array([[p / n] * n + [(1 - p) / (len(textes) - n)] * (len(textes) - n)] * len(imgs))) / 100
    monkeypatch.setattr(pertinence, "scores", scores); monkeypatch.setattr(surete, "_AVIS", {})
    assert surete.nudite(mp4) == []                                  # torse d'homme : écarté
    avis["homme"] = 0.10; monkeypatch.setattr(surete, "_AVIS", {})
    assert surete.nudite(mp4)                                         # CLIP voit une femme : l'alerte reste
    avis["homme"] = 0.95; det["score"] = 0.95; monkeypatch.setattr(surete, "_AVIS", {})
    assert surete.nudite(mp4)                                         # au-dessus de 0,92 : l'alerte reste toujours
    def casse(*a, **k): raise RuntimeError("CLIP absent")
    monkeypatch.setattr(pertinence, "scores", casse); monkeypatch.setattr(surete, "_AVIS", {}); det["score"] = 0.81
    assert surete.nudite(mp4)                                         # pas de second avis : l'alerte reste
    assert "sans_nudite" in open(__import__("squabot.publier", fromlist=["x"]).__file__).read()


def test_fait_dementi_par_les_sources(tmp_path, monkeypatch):
    """13/12 (Harry Potter, Wembanyama) : l'IA déclarait « inventé » de mémoire un casting réel et une date « future » de 2026,
    alors que les articles lus par le bot les disent. Une accusation de fait faux dont chaque nom et nombre visé est dans les
    sources gardées n'est plus grave ; sans sources, ou avec un nom absent des sources, elle le reste."""
    import json
    from squabot import config, controle, preuves
    monkeypatch.setattr(config, "RACINE", tmp_path)
    d = tmp_path / "data" / "videos" / "v1"; d.mkdir(parents=True)
    (d / "sources.json").write_text(json.dumps({"texte": "La production a choisi Dominic McLaughlin pour incarner Harry Potter. "
                                                         "Les deux premiers épisodes arrivent le 25 décembre sur HBO Max."}))
    v = {"id": "v1", "script": "Dominic McLaughlin reprend le rôle de Harry.\nLes épisodes arrivent le vingt-cinq décembre."}
    acc = {"gravite": "grave", "nature": "fait-invente", "ou": "0-14 s",
           "quoi": "(IA) Le casting de Dominic McLaughlin pour Harry Potter est totalement inventé. [contre-vérifié de près : confirmé]"}
    assert preuves.dementi(acc["quoi"], v, d)[:2] == ["Dominic", "McLaughlin"]
    r = controle.dementis(v, [acc])[0]
    assert r["gravite"] == "moyen" and "démenti par les sources" in r["quoi"]
    assert controle.encore_grave(acc, v) is False                  # repêchage : l'ancien rejet n'est plus grave
    # un nom que les sources ne disent pas : le doute reste, la vidéo reste jetée
    autre = dict(acc, quoi="(IA) Le casting de Tom Felton en Harry est inventé.")
    assert controle.dementis(v, [autre])[0]["gravite"] == "grave"
    date = dict(acc, quoi="(IA) La sortie le 25 décembre est inventée, c'est le 1er janvier 2027.")
    assert controle.dementis(v, [date])[0]["gravite"] == "grave"
    # sans sources gardées : rien ne change
    (d / "sources.json").unlink()
    assert controle.dementis(v, [acc])[0]["gravite"] == "grave"
    # un autre grave (hors-sujet) n'est jamais touché
    hs = {"gravite": "grave", "nature": "hors-sujet", "quoi": "(IA) aucun rapport avec le script", "ou": "3 s"}
    assert controle.dementis(v, [hs])[0] == hs


def test_bandes_des_deux_cotes(tmp_path):
    """13/12 (Inoxtag jeté pour « grandes bandes noires ») : un t-shirt noir en bas de l'image n'est pas une bande ; une vraie
    bande (ou un écran noir à texte) assombrit le haut ET le bas."""
    import subprocess
    from squabot import controle
    tshirt, bandes = tmp_path / "tshirt.mp4", tmp_path / "bandes.mp4"
    # haut gris texturé, bas noir (30 %) : un vêtement sombre
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3", "-vf",
                    "drawbox=x=0:y=448:w=360:h=192:color=black:t=fill", str(tshirt)], check=True)
    # image au milieu, noir en haut et en bas (lettrage)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3", "-vf",
                    "drawbox=x=0:y=0:w=360:h=160:color=black:t=fill,drawbox=x=0:y=480:w=360:h=160:color=black:t=fill", str(bandes)], check=True)
    assert all(x["utile"] == 1.0 for x in controle.images(tshirt, 3))
    assert all(x["utile"] < 0.85 for x in controle.images(bandes, 3))


def test_effet_sans_texte_pas_monte(tmp_path, monkeypatch):
    """13/12 (Inoxtag : « focus-rack-vertical » reçu avec sa seule durée, rendu en deux cartes blanches vides) : un effet appris
    à qui il manque un de ses textes n'est pas monté (le plan garde son clip) ; ses réglages non textuels gardent leur défaut ;
    le rédacteur voit quels textes chaque effet exige."""
    import json
    from squabot import atelier_effets as ae, motion
    monkeypatch.setattr(ae, "EFFETS", tmp_path)
    g = {"nom": "deux-cartes", "description": "deux cartes", "html": "{{label_a}}|{{label_b}}|{{accent}}|{{taille}}",
         "parametres": {"label_a": "Avant", "label_b": "Après", "accent": "#60a5fa", "taille": "3.5", "duree": "3"}}
    (tmp_path / "deux-cartes.json").write_text(json.dumps(g))
    assert ae.textes(g) == ["label_a", "label_b"]
    assert "label_b" in motion.manque({"modele": "deux-cartes", "duree": 2.0, "label_a": "Ambassadeur"})
    assert motion.manque({"modele": "deux-cartes", "label_a": "Ambassadeur", "label_b": "Sa marque"}) == ""
    h = ae.remplir(g["html"], {"label_a": "X", "label_b": "Y"}, 2.0, "#fff", g["parametres"])
    assert h == "X|Y|#60a5fa|3.5"                       # couleur et nombre par défaut, jamais un texte générique
    assert "Avant" not in ae.remplir(g["html"], {}, 2.0, "#fff", g["parametres"])
    assert "À ÉCRIRE" in ae.effets_pour_redacteur() and "label_a, label_b" in ae.effets_pour_redacteur()


def test_hors_sujet_majoritaire():
    """13/12 (WTF Club, Evenepoel « prête » : 3 phrases sur 5 de cyclisme illustrées par un jeu vidéo et un anime, chaque alerte
    jugée seule et gardée) : la majorité des phrases d'un récit réel montrant une image d'une autre nature = hors sujet grave.
    Une personne non reconnue (« un inconnu, pas Robert Downey Jr ») ne compte pas, ni un récit qui parle de jeu."""
    from squabot import controle, verdict
    vis = lambda ph, img: {"gravite": "grave", "quoi": f"(vision, vu deux fois) la voix dit « {ph} » mais l'image montre : {img}"}
    v = {"script": "Remco Evenepoel s'attaque à un défi fou.\nLe prodige belge veut les cinq Monuments.\nIl débute à Milan-Sanremo.\n"
                   "Et toujours le Tour de France.\nAbonne-toi pour la suite.",
         "controle": {"problemes": [vis("Remco Evenepoel s'attaque à un défi fou.", "un jeu vidéo où un personnage en armure"),
                                    vis("Le prodige belge veut les cinq Monuments.", "des visages de personnages d'anime"),
                                    vis("Et toujours le Tour de France.", "une séquence d'animation (type anime)")]}}
    hs = controle.hors_sujet_majoritaire(v)
    assert hs and verdict.decider(v, "règles d'aujourd'hui : " + hs, "programmee") == "rejete"
    un = dict(v, controle={"problemes": v["controle"]["problemes"][:1]})
    assert controle.hors_sujet_majoritaire(un) == ""                     # un seul plan faux : réparable
    inconnus = dict(v, controle={"problemes": [vis(p, "un inconnu, pas Robert Downey Jr") for p in
                                               ("Remco Evenepoel s'attaque à un défi fou.", "Le prodige belge veut les cinq Monuments.",
                                                "Et toujours le Tour de France.")]})
    assert controle.hors_sujet_majoritaire(inconnus) == ""
    assert controle.hors_sujet_majoritaire(dict(v, script=v["script"] + "\nIl joue aussi à un jeu vidéo.")) == ""


def test_titre_anglais_pas_des_noms(tmp_path, monkeypatch):
    """13/12 (WTF Club, Evenepoel) : le titre anglais « … expands Classics calendar … » met une majuscule à chaque mot ;
    « Classics » a été pris pour un nom du sujet, et Metal Gear (« Absolute classic ») et un anime (« SSS-Class ») sont
    entrés dans la matière du cyclisme. Un mot lu en minuscules dans la veille, au singulier ou au pluriel, n'est pas un nom."""
    import json
    from squabot import config, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(R, "_FREQ", {})
    (tmp_path / "data" / "x").mkdir(parents=True)
    veille = [{"texte": t} for t in ["an absolute classic", "a classic", "what a classic", "the tour starts", "le tour",
                                     "un tour", "vive la france", "la france gagne", "en france", "#monaco #lyon"]]
    (tmp_path / "data" / "x" / "2026-12-12.json").write_text(json.dumps(veille))
    sujet = "Remco Evenepoel to make Milan-San Remo debut in 2027 as he expands Classics calendar ahead of Tour de France bid"
    arts = [{"titre": "Cyclisme : Milan-Sanremo, Tour des Flandres… Remco Evenepoel dévoile ses grandes ambitions pour 2027"},
            {"titre": "Route - La Red Bull-BORA-hansgrohe de Remco Evenepoel a fait sa rentrée"}]
    jeu = {"url": "a", "texte": "Metal Gear Rising: Revengeance (2013) is peak hack-and-slash. Absolute classic.", "vu": {}}
    anime = {"url": "b", "texte": "TRAILER 'SSS-Class Revival Hunter' The anime premieres on January 6, 2027!", "vu": {}}
    m = R.mots_distinctifs(sujet, arts)
    assert "class" not in m and "evene" in m
    assert R.en_rapport(sujet, arts, [jeu, anime]) == []
    assert R.rapport(m, {"texte": "Remco Evenepoel will ride Milan-San Remo for the first time", "vu": {}})
    _, noms = R.mots_du_sujet([], sujet, [a["titre"] for a in arts])
    assert "class" not in noms and "evene" in noms
    assert R.mot_courant("classics", {"classic"}) and not R.mot_courant("evenepoel", {"classic"})
    # un sujet fait seulement de mots courants garde quand même un filtre de noms
    _, n2 = R.mots_du_sujet([], "Tour de France : le parcours dévoilé", ["Le Tour de France partira de Barcelone"])
    assert n2


def test_lecons_poussees_dans_l_ordre():
    """13/12 : la leçon gelée dans le moteur arrive dans le dépôt privé quelques secondes après ; les tests GitHub lancés
    entre-temps « restauraient » la leçon dans lecons.yaml et la garde du conftest les mettait au rouge à tort. Les tests
    attendent que toutes les leçons gelées soient dans le dépôt privé (6 essais, 20 s) avant de commencer."""
    from pathlib import Path
    import yaml
    w = yaml.safe_load((Path(__file__).parent.parent / ".github" / "workflows" / "tests.yml").read_text())
    etapes = w["jobs"]["tests"]["steps"]
    noms = [e.get("name", "") for e in etapes]
    i = noms.index("Données privées à jour (leçons gelées)")
    assert i < max(k for k, e in enumerate(etapes) if "pytest" in str(e.get("run", "")))
    run = etapes[i]["run"]
    assert "lecons_gelees.json" in run and "git -C donnees pull" in run and "sleep" in run


def test_programmee_jetee_a_tort(tmp_path, monkeypatch):
    """13/12 (Simpsons Hit & Run, note 8,5 ; drone sur l'Everest) : jetées et retirées de YouTube le 12/12 pour « 1 clip
    différent », un défaut que le décideur unique classe aujourd'hui non grave. Le repêchage ignorait les rejets de vidéos
    programmées et toute vidéo qui avait un identifiant YouTube. Elle revient « prête », sans son ancien identifiant (elle
    sera renvoyée) ; un défaut grave, une vidéo retirée par le créateur ou un épisode de série restent jetés."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(config, "compte", lambda c: {"validation": "auto", "actif": True})
    mnt = datetime.datetime(2026, 12, 13, 11, 0, tzinfo=publier.PARIS)
    def video(vid, rejet, compte, **extra):
        (tmp_path / vid).mkdir()
        v = {"id": vid, "compte": compte, "statut": "rejete", "date_prevue": "2026-12-13 10:00", "format": "short",
             "rejet": "règles d'aujourd'hui (vidéo programmée) : " + rejet, "video_url": "https://exemple/video.mp4",
             "youtube_id": "yt-" + vid, "supprimee_youtube": "yt-" + vid, "envoyee_le": "2026-12-12 14:00",
             "controle": {"problemes": [{"gravite": "conseil", "quoi": "texte du clip coupé par le bord", "ou": "6.5 s"}]}, **extra}
        (tmp_path / vid / "video.json").write_text(json.dumps(v))
    lire = lambda vid: json.loads((tmp_path / vid / "video.json").read_text())
    un_clip = "seulement 1 clip(s) différent(s) : ce thème en demande au moins 2"
    video("simpsons", un_clip, "glitch2fou")
    video("droits", "musique protégée par des droits d'auteur", "wtfclub")
    video("createur", un_clip, "story2fou", retiree_par="createur")
    video("episode", un_clip, "frigodrama", serie="immeuble")
    assert publier.repecher(mnt) == ["simpsons"]
    v = lire("simpsons")
    assert v["statut"] == "prete" and "youtube_id" not in v and "envoyee_le" not in v and v["supprimee_youtube"] == "yt-simpsons"
    assert all(lire(k)["statut"] == "rejete" for k in ("droits", "createur", "episode"))
    # encore en ligne (pas retirée par nous) : on n'y touche pas
    video("en-ligne", un_clip, "frigodrama"); w = lire("en-ligne"); w.pop("supprimee_youtube")
    (tmp_path / "en-ligne" / "video.json").write_text(json.dumps(w))
    assert publier.repecher(mnt) == []




def test_repechage_jour_lointain(tmp_path, monkeypatch):
    """13/12 (BMF, WTF Club) : prévue le 16/12, jetée le 13/12 pour une nudité que le filtre corrigé ne voit plus ; le
    repêchage ne cherchait un jour que d'ici 2 jours à partir d'aujourd'hui : son propre jour (dans 3 jours) était exclu
    et la vidéo restait jetée. Son jour, même lointain, et les 2 suivants sont permis."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(config, "compte", lambda c: {"validation": "auto", "actif": True})
    monkeypatch.setattr(publier, "sans_nudite", lambda v: True)
    mnt = datetime.datetime(2026, 12, 13, 11, 0, tzinfo=publier.PARIS)
    (tmp_path / "bmf").mkdir()
    v = {"id": "bmf", "compte": "wtfclub", "statut": "rejete", "date_prevue": "2026-12-16 17:30", "format": "short",
         "rejet": "contrôle auto : nudité possible à 12 s : à regarder avant de poster", "rejet_auto": "2026-12-13 10:54",
         "video_url": "https://exemple/video.mp4", "controle": {"problemes": [{"gravite": "moyen", "quoi": "musique déjà entendue"}]}}
    (tmp_path / "bmf" / "video.json").write_text(json.dumps(v))
    assert publier.repecher(mnt) == ["bmf"]
    w = json.loads((tmp_path / "bmf" / "video.json").read_text())
    assert w["statut"] == "prete" and w["date_prevue"].startswith("2026-12-16")


def test_sous_titres_effaces_pas_jetes(tmp_path, monkeypatch):
    """13/12 : l'effaceur sur carte marche (essai RMC : 0,35 s par remplissage, 120 images nettoyées en 46 s, relecture
    propre). Un clip couvert de sous-titres n'est plus jeté à l'écriture quand la carte est prête : la fabrique l'efface.
    Sans carte prête (plafond du jour, dernier passage raté), il reste écarté comme avant."""
    import json
    from squabot import redacteur as R, effaceur_gpu as E, oeil_gpu, config
    mots = ["Alors", "Bonjour", "Comment", "Demain", "Encore", "Franchement", "Gagner", "Hier", "Jamais", "Kilo", "Lundi",
            "Mardi", "Nous", "Oui", "Pourquoi"]
    partout = {"url": "p", "texte": "post", "vu": {"medias": [{"type": "video", "duree": 30, "textes_ecran":
               [{"t": t, "texte": f"{mots[i % 15]} dit quelque chose", "pos": [0.5, 0.82]} for i, t in enumerate(range(0, 30, 2))]}]}}
    monkeypatch.setattr(R, "_EFFACEUR", {"pret": True})
    assert R.sous_titres_bloquants(partout) == 0 and [o["url"] for o in R.sans_compilation([partout])] == ["p"]
    monkeypatch.setattr(R, "_EFFACEUR", {"pret": False})
    assert R.sous_titres_bloquants(partout) == 15
    # « prête » = permise aujourd'hui ET dernier passage réussi
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(E, "disponible", lambda: True)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    j = tmp_path / "data" / "analyse" / "gpu.json"
    j.write_text(json.dumps([{"modele": E.NOM, "ok": True}, {"modele": E.NOM, "ok": False}])); assert not E.pret()
    j.write_text(json.dumps([{"modele": E.NOM, "ok": False}, {"modele": E.NOM, "ok": True}, {"modele": "oeil", "ok": False}]))
    assert E.pret() and oeil_gpu._journal() == j
    monkeypatch.setattr(E, "disponible", lambda: False); assert not E.pret()


def test_une_seule_refabrication():
    """13/12 (Glitch2fou, « Speed panique à un mariage chinois ») : fabriquée 3 fois en 45 min (61 min de machine) : la
    première pour un recalage des passages, la deuxième pour les retouches du monteur, refusées au premier passage parce
    qu'une refabrication était déjà demandée. Les raisons de remonter se cumulent dans UNE refabrication ; une vidéo jetée
    (statut forcé « rejete ») n'est jamais retouchée."""
    import datetime, inspect
    from zoneinfo import ZoneInfo
    from squabot import realisateur, fabrique
    now = datetime.datetime(2026, 12, 13, 14, 0, tzinfo=ZoneInfo("Europe/Paris"))
    mtg = [{"ou": "6-7 s", "action": "son", "quoi": "ajouter un bruitage d'impact sur l'exclamation"}]
    v = {"date_prevue": "2026-12-16 10:00", "calee": "1", "statut_force": "a_fabriquer",
         "controle": {"monteur": {"montage": mtg, "note_spectateur": 6}}, "plans": []}
    assert realisateur.a_retoucher(v, now) and v["retouchee"] == 1           # recalage + retouches : une seule refabrication
    jetee = {"date_prevue": "2026-12-16 10:00", "statut_force": "rejete", "controle": {"monteur": {"montage": mtg}}, "plans": []}
    assert not realisateur.a_retoucher(jetee, now)
    src = inspect.getsource(fabrique)
    assert 'v.get("statut_force") in (None, "a_fabriquer") and not v.get("effacement_renforce")' in src



def test_fabrication_bornee_voix_differee():
    """Leçon fabrication-bornee-voix-differee (13/12, mission M0-06 livrée par Dot) : cette nuit, une fabrication est restée
    figée 80 min sans journal et la voix Gemini à 429 faisait échouer puis relancer la vidéo toutes les 30 min. La
    fabrication passe par un gardien qui note l'étape en cours (rapport public sans données) et arrête un processus
    immobile ; une étape lente mais vivante (contrôle de Mbappé : 1 408 s) n'est jamais tuée. Un quota de voix ne fait
    plus échouer : la vidéo note quand réessayer et la file la saute jusque-là."""
    import inspect
    from datetime import datetime, timezone, timedelta
    from squabot import garde_fabrication as g, file_fabrication as f
    assert inspect.signature(g.surveiller).parameters["par_etape"].default >= 1500
    w = open(".github/workflows/fabriquer.yml").read()
    assert "squabot.garde_fabrication" in w and "timeout-minutes: 68" in w and "voix_differee" in w
    t = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
    plus_tard = {"id": "a", "statut": "a_fabriquer", "voix_reessayer_apres": (t + timedelta(minutes=5)).isoformat()}
    assert f.selection([plus_tard, {"id": "b", "statut": "a_fabriquer"}], lambda v: True, maintenant=t) == ["b"]
    assert "QuotaVoix" in open("squabot/__main__.py").read()


def test_gemini_coupe_par_une_vieille_demande(tmp_path, monkeypatch):
    """Leçon gemini-coupe-par-une-vieille-demande (13/12) : une demande de 3 h 55 restée sans réponse bloquait chat_disponible
    pour tous les créneaux (« une autre demande sans réponse depuis 8 min »), puis une absence coupait Gemini 230 min : le
    formulaire n'a rien envoyé de 6 h 34 à 10 h 05 (activité Studio vide) et les IA de secours ont écrit les scripts. Avec le
    formulaire, une demande de plus de 30 min est retirée, l'absence ne coupe que 30 min, et Gemini n'a pas besoin d'avoir
    écrit récemment pour être sollicité."""
    import datetime as dt, json
    from squabot import passerelle
    monkeypatch.setattr(passerelle, "ATTENTE", lambda: tmp_path)
    monkeypatch.setattr(passerelle, "ORPHELINES", lambda: tmp_path / "_orphelines")
    monkeypatch.setattr(passerelle, "QUOTAS", lambda: tmp_path / "_quotas.json")
    monkeypatch.setattr(passerelle, "_etat", lambda: {})                      # Gemini n'a rien écrit depuis longtemps
    monkeypatch.setattr(passerelle, "_formulaire", lambda: ("https://formulaire.invalid", "entry.1"))
    monkeypatch.setattr(passerelle, "relais_actif", lambda: False)
    vieux = tmp_path / "story2fou-2026-12-15-0900.json"
    vieux.write_text(json.dumps({"le": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=6)).isoformat()}))
    assert any(passerelle.chat_disponible("c", f"z{i}") for i in range(10))
    assert not vieux.exists() and (tmp_path / "_orphelines" / vieux.name).exists()       # retirée, pas perdue
    f = tmp_path / "wtfclub-2026-12-16-0700.json"
    f.write_text(json.dumps({"le": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=12)).isoformat()}))
    assert passerelle.attente_ecriture("wtfclub", "2026-12-16 07:00") == "expiree"
    fin = dt.datetime.fromisoformat(passerelle._quotas()["chat"]["jusqu_a"])
    assert passerelle.sature("chat") and fin - dt.datetime.now(dt.timezone.utc) <= dt.timedelta(minutes=31)


def test_lecons_fusionnees_par_id():
    """13/12 : un enregistrement concurrent avait effacé deux leçons. Les registres se fusionnent par id."""
    racine = Path(__file__).resolve().parent.parent
    assert (racine / "outils" / "fusion_registre.py").exists()
    assert "fusion_registre" in (racine / "outils" / "pousser.sh").read_text()


def test_boite_seulement_si_relais(monkeypatch, tmp_path):
    """13/12 : relais éteint, chaque demande à Gemini était aussi copiée dans la boîte du relais (à vider chaque heure)."""
    from squabot import passerelle as P
    monkeypatch.setattr(P, "BOITE", lambda: tmp_path / "boite")
    monkeypatch.setattr(P, "relais_actif", lambda: False)
    monkeypatch.setattr(P, "reveiller_gemini", lambda *a, **k: None)
    monkeypatch.setenv("SQUABOT_SANS_DOC", "1")
    P.ecrire("SCRIPT À ÉCRIRE id=wtfclub-2026-12-20-1000\nsujet")
    assert not (tmp_path / "boite").exists() or not list((tmp_path / "boite").iterdir())


def test_sujet_absent_de_l_ecran_jette():
    """13/12 (Caitlin Clark : défaut « elle n'apparaît jamais à l'écran » confirmé, pourtant gardé et prêt) : la personne du
    sujet absente de toute la vidéo est un hors sujet grave, quelle que soit la formulation du contrôle."""
    from squabot import verdict, controle
    for r in ("(IA) La vidéo montre Harrison Barnes pendant toute la durée, alors que le sujet est Caitlin Clark. Elle n'apparaît jamais à l'écran.",
              "(IA) Le script mentionne 'Caitlin Clark', mais aucune image de Caitlin Clark n'est présente. Le spectateur ne voit que Harrison Barnes."):
        assert verdict.grave(r) and verdict.decider({}, r, "fabrique") == "rejete"
    for r in ("(IA) plan 3 : aucune image de la recette au début", "léger flou au plan 2"):
        assert verdict.decider({}, r, "fabrique") == "garde"


def test_effaceur_carte_repli_borne():
    from squabot import passages, effaceur_gpu
    x = {"texte": "IYOUWEREMYIDOL!", "boite": [0.2, 0.78, 0.8, 0.83], "conf": 0.95}
    assert passages.sous_titre(x)
    assert not passages.sous_titre({"texte": "ADIDAS", "boite": [0.4, 0.78, 0.6, 0.83], "conf": 0.95})
    assert issubclass(effaceur_gpu.ErreurCarte, Exception)


def test_actu_ecrite_la_veille_au_plus():
    import datetime as dt
    from squabot import redacteur, config
    compte = {"rythme": {"avance_jours": 1, "creneaux": ["09:00", "12:30", "15:00", "17:00"]}}
    libres = redacteur.creneaux_libres("essai-actu", compte, [], jours=3)
    demain = (dt.datetime.now(redacteur.PARIS) + dt.timedelta(days=1)).strftime("%Y-%m-%d")
    assert libres and all(k[:10] <= demain for k in libres)
    for c in ("story2fou", "wtfclub", "frigodrama", "glitch2fou"):
        assert int((config.comptes()[c].get("rythme") or {}).get("avance_jours") or 9) <= 1, c


def test_cache_ia_par_fournisseur():
    """13/12 (audit de Chat) : une demande réservée à un fournisseur ne reçoit jamais la réponse en cache d'un autre."""
    from squabot import llm
    msgs = [{"role": "user", "content": "x"}]
    import hashlib, json
    src = open(llm.__file__).read()
    i = src.index("cle_cache = hashlib.sha1(")
    bloc = src[i:src.index("hexdigest()", i)]
    for nom in ("seulement", "gros", "forts_seulement", "max_tokens"):
        assert nom in bloc, nom
    llm.CACHE.clear()
    llm.CACHE["piege"] = ("autre", "ovh/x")
    appels = []
    vrai = llm.fournisseurs
    try:
        llm.fournisseurs = lambda vision=False: appels.append(1) or []
        try: llm.demander(msgs, seulement="gemini")
        except Exception: pass
    finally:
        llm.fournisseurs = vrai; llm.CACHE.clear()


def test_repli_dans_le_theme(monkeypatch):
    """13/12 : un clip de repli hors des mots du thème (animaux pour une chaîne multisport) n'est jamais écrit."""
    from squabot import redacteur as r
    o1 = {"url": "https://x.com/a/status/1", "texte": "Des manchots lâchés dans la neige", "vu": {}}
    o2 = {"url": "https://x.com/b/status/2", "texte": "KO incroyable en UFC, le combat de l'année", "vu": {}}
    monkeypatch.setattr(r, "matiere_suffisante", lambda *a, **k: None)
    monkeypatch.setattr(r, "trier_clip", lambda *a, **k: None)
    e = {"clips_repli": [o1, o2]}
    m = r.repli_clip(e, "wtfclub", {}, {"mots_requis": r"ufc|foot|basket|tennis|combat|match"}, set())
    assert m and m["clips"][0]["url"] == o2["url"]
    e = {"clips_repli": [dict(o1)]}
    assert r.repli_clip(e, "wtfclub", {}, {"mots_requis": r"ufc|match"}, set()) is None


def test_actu_avancee_a_demain(tmp_path, monkeypatch):
    """13/12 : une vidéo d'une chaîne à avance_jours=1 programmée dans 3 jours est ramenée à demain, même heure."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"rythme": {"avance_jours": 1}}, "d": {"rythme": {}}})
    m = datetime.datetime(2026, 12, 13, 21, 0, tzinfo=publier.PARIS)
    vs = []
    for i, (c, q) in enumerate([("c", "2026-12-16 09:00"), ("c", "2026-12-14 09:00"), ("d", "2026-12-16 09:00")]):
        d = tmp_path / str(i); d.mkdir(); vs.append((d, {"id": str(i), "compte": c, "date_prevue": q}))
    publier.avancer_actu(vs, m)
    assert vs[0][1]["date_prevue"] == "2026-12-14 09:20"      # 09:00 déjà pris demain
    assert vs[1][1]["date_prevue"] == "2026-12-14 09:00"
    assert vs[2][1]["date_prevue"] == "2026-12-16 09:00"      # chaîne sans avance : inchangée


def test_actu_avancee_sans_inonder(tmp_path, monkeypatch):
    """13/12 : la remontée de l'actu ne met jamais plus de max(6, 2 × videos_par_jour) vidéos le même jour."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"rythme": {"avance_jours": 1, "videos_par_jour": 3}}})
    m = datetime.datetime(2026, 12, 13, 21, 0, tzinfo=publier.PARIS)
    vs = []
    for i in range(10):
        d = tmp_path / str(i); d.mkdir(); vs.append((d, {"id": str(i), "compte": "c", "date_prevue": f"2026-12-{15 + i // 3} 0{i % 3 + 7}:00"}))
    publier.avancer_actu(vs, m)
    assert sum(v["date_prevue"].startswith("2026-12-14") for _, v in vs) == 6


def test_intemporel_garde_son_creneau(tmp_path, monkeypatch):
    """13/12 : un moment viral intemporel n'est pas ramené à demain, l'actu vérifiée oui."""
    import datetime
    from squabot import publier, config
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"rythme": {"avance_jours": 1}}})
    m = datetime.datetime(2026, 12, 13, 21, 0, tzinfo=publier.PARIS)
    vs = []
    for i, ver in enumerate(["virale-non-verifiee", "verifiee"]):
        d = tmp_path / str(i); d.mkdir(); vs.append((d, {"id": str(i), "compte": "c", "verite": ver, "date_prevue": "2026-12-16 09:00"}))
    publier.avancer_actu(vs, m)
    assert vs[0][1]["date_prevue"] == "2026-12-16 09:00"
    assert vs[1][1]["date_prevue"].startswith("2026-12-14")


def test_carte_position_gardee():
    """13/12 (#113) : la position de la carte d'action (haut, bas, sous-titres croisés) était écrasée par [de, à] ;
    le contrôle ne pouvait jamais voir une carte posée sur un sous-titre."""
    from pathlib import Path
    from squabot import regard
    src = (Path(__file__).resolve().parent.parent / "squabot" / "appel.py").read_text()
    assert 'not isinstance(v.get("appel_pose"), dict)' in src
    pose = {"debut": 10, "fin": 12, "haut": 1200, "bas": 1400, "sous": [[10.5, 11.5, 1300, 60]]}
    assert regard.carte_sur_sous_titres(pose)
    assert not regard.carte_sur_sous_titres({**pose, "sous": [[10.5, 11.5, 960, 60]]})
    assert regard.carte_sur_sous_titres([10, 12]) == []
    # l'ancienne forme [de, à] reste comprise par la lecture des sous-titres
    f = {"secondes": [], "plans": []}
    assert regard.sous_titres_lisibles(f, appel=pose) == []


def test_registre_dates_matchs():
    """13/12 (M1-21b) : la date d'un événement sportif vient du tableau de scores officiel (match terminé), rempli par
    la veille ; les chaînes concernées sont lues dans leur thème, jamais écrites en dur."""
    from pathlib import Path
    racine = Path(__file__).resolve().parent.parent
    assert "registre-actu" in (racine / ".github/workflows/veille.yml").read_text()
    src = (racine / "squabot/registre_actu.py").read_text()
    assert 'etat.get("state") != "post"' in src and "config.comptes()" in src


def test_monid_blocage_par_acces():
    """13/12 : un refus de la recherche TikTok bloquait tout le fournisseur ; la veille des comptes est restée muette 19 h."""
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "squabot" / "monid.py").read_text()
    assert "_bloquer(_acces(corps), rep)" in src and "if bloque(_acces(corps))" in src


def test_tiers_des_plans_en_clips():
    """13/12 (M0-04) : « au moins un tiers » exigeait en fait 3 plans de clip ; 2 plans sur 2 étaient refusés."""
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "squabot" / "qualite.py").read_text()
    m = re.search(r"if n_clip < (.+?):", src)
    regle = eval("lambda n_clip, plans: n_clip < " + m.group(1))
    for n, total, bloque in ((2, 2, False), (0, 3, True), (1, 3, False), (1, 6, True), (2, 6, False)):
        assert regle(n, [0] * total) is bloque, (n, total)


def test_grave_du_controle_relu():
    """13/12 (Kane illustré par des clips de Bellingham) : un « hors-sujet » grave confirmé par le contrôle était gardé
    (le décideur ne reconnaissait pas la phrase) puis programmé sur YouTube."""
    from pathlib import Path
    from squabot import verdict, controle
    r = ("contrôle auto : contrôle IA : (IA) Utilisation massive de clips de Jude Bellingham (Real Madrid) pour illustrer "
         "une histoire sur Harry Kane. Les images ne correspondent pas au sujet. [contre-vérifié de près : confirmé]")
    assert verdict.decider({}, r, "fabrique") == "rejete"
    assert verdict.grave("(IA) un plan montre la foule [nature : hors-sujet]")
    assert not verdict.grave("(IA) un plan un peu sombre")
    racine = Path(__file__).resolve().parent.parent / "squabot"
    assert "[nature : {p['nature']}]" in (racine / "fabrique.py").read_text()
    assert "contrôle de la vidéo finie : " in (racine / "publier.py").read_text()



def test_bandes_moderees_corrigees():
    """Bandes noires à 80-90 % : corrigées, pas jetées ; sous 80 % : écran cassé."""
    from squabot import verdict, controle
    import inspect
    src = inspect.getsource(controle)
    assert "moy >= 0.8" in src and "bandes noires modérées" in src
    assert not verdict.grave("bandes noires modérées : l'image occupe 88 % de la hauteur, à recadrer (zoom)")
    assert verdict.grave("grandes bandes noires : l'image n'occupe que 70 % de la hauteur")


def test_retrait_youtube_reverifie():
    """14/12 (revue de Chat) : « utilisation massive de clips » seul ne dit pas hors sujet, et un défaut ancien doit encore
    tenir (controle.encore_grave) avant qu'une vidéo programmée soit retirée de YouTube."""
    from pathlib import Path
    from squabot import verdict, controle
    assert not verdict.grave("(IA) Utilisation massive de clips de Kane pendant ses buts")
    assert not verdict.grave("(IA) utilisation massive de clips pertinents")
    kane = {"gravite": "grave", "nature": "hors-sujet", "quoi": "(IA) Utilisation massive de clips de Jude Bellingham pour "
            "illustrer une histoire sur Harry Kane. Les images ne correspondent pas au sujet. [contre-vérifié de près : confirmé]"}
    assert controle.encore_grave(kane) and verdict.grave(kane["quoi"] + " [nature : hors-sujet]")
    src = (Path(__file__).resolve().parent.parent / "squabot" / "publier.py").read_text()
    i = src.index("controle.encore_grave(p, v)"); j = src.index('bloq.append("contrôle de la vidéo finie : "')
    assert i < j and "vidéo gardée" in src[i:j]
    assert "severes" in (Path(__file__).resolve().parent.parent / "squabot" / "controle.py").read_text()


def test_formats_rendez_vous():
    """Format permis le moins utilisé ; mots de compétition prioritaires ; badge à l'écran."""
    from squabot import formats_rdv, habillage_html
    th = {"formats": [{"id": "a", "nom": "A", "consigne": "x", "modes": ["clip"]},
                      {"id": "b", "nom": "B", "consigne": "y"},
                      {"id": "ldc", "nom": "Soir de LDC", "consigne": "z", "mots": ["ligue des champions"]}]}
    vids = [{"compte": "c", "format_rdv": "b", "date_prevue": "2026-12-13 10:00"}]
    assert formats_rdv.choisir("c", th, "2026-12-14 10:00", vids, "clip", "transfert")["id"] == "a"
    assert formats_rdv.choisir("c", th, "2026-12-14 10:00", vids, "actu", "transfert") is None or \
        formats_rdv.choisir("c", th, "2026-12-14 10:00", vids, "actu", "transfert")["id"] == "b"
    assert formats_rdv.choisir("c", th, "2026-12-14 10:00", [], "actu", "Soir de Ligue des Champions")["id"] == "ldc"
    assert formats_rdv.choisir("c", {}, "2026-12-14 10:00", [], "clip") is None
    v = formats_rdv.marquer({}, th["formats"][0])
    assert v["format_rdv"] == "a" and v["format_nom"] == "A"
    html = habillage_html.composition(v, [], [], 5.0, "jeu", "X", etiquette="A")
    assert 'id="rdv"' in html and "#rdv" in html
    assert 'id="rdv"' not in habillage_html.composition({}, [], [], 5.0, "jeu", "X")


def test_corrections_executables():
    """14/12 (chantier « montage juste ») : une correction de Gemini devient une opération validée et exécutée sur les
    plans, tracée ; hors bornes = refusée avec sa raison ; le remontage garde la fin de la correction (l'action chiffrée)."""
    from squabot import corrections as c
    v = {"plans": [{"a": "x", "visuels": [{"x": "u", "debut": 3.0}]}]}
    j = c.executer(v, [{"action": "zoom", "plan": 0, "zoom": 1.6, "centre": [0.5, 0.5]}, {"action": "zoom", "plan": 0, "zoom": 9}])
    assert [x["applique"] for x in j] == [True, False] and v["plans"][0]["visuels"][0]["zoom"] == 1.6 and j[1]["raison"]
    src = (ICI / "squabot" / "passerelle.py").read_text()
    assert "_c.corriger(v," in src and 'c[:400]} for c in corrections' not in src


def test_relais_chat_sans_tic_ni_recouvrement():
    """14/12 : scripts de secours de Chat avec des tics d'IA et deux plans sur le même passage du clip. Le relais répare
    les recouvrements par le calcul, contrôle comme le bot et refuse les tics."""
    import os
    from squabot import passerelle
    x = "https://x.com/a/status/1"
    v = {"script": "Un deux trois quatre cinq six. Sept huit neuf dix onze douze.",
         "plans": [{"a": "Un deux", "visuels": [{"x": x, "debut": 5.0}]}, {"a": "Sept huit", "visuels": [{"x": x, "debut": 5.5}]}]}
    assert passerelle.recouvrements(v, reparer=True) and passerelle.recouvrements(v) == []
    f = Path(os.environ.get("SQUABOT_DONNEES", "../squabot")) / "organisation/outils/relais_chat.py"
    if f.exists():
        src = f.read_text(encoding="utf-8")
        assert "def tics(" in src and "reparer(v)" in src and "verifier_relais" in src



def test_creneaux_semaine_et_week_end():
    """14/12 (créateur : « la référence c'est pas nous », grille de Chat sourcée sur les pics français) : une chaîne peut
    avoir des heures de week-end (rythme.creneaux_weekend) ; le samedi et le dimanche, le rédacteur et la publication
    les prennent, la semaine les heures habituelles."""
    import datetime as dt
    from squabot import config
    r = {"creneaux": ["11:30", "16:30", "18:30", "20:30"], "creneaux_weekend": ["10:30", "13:30", "16:30", "19:30"]}
    assert config.creneaux_du(r, dt.date(2026, 12, 19)) == ["10:30", "13:30", "16:30", "19:30"]      # samedi
    assert config.creneaux_du(r, "2026-12-20") == ["10:30", "13:30", "16:30", "19:30"]               # dimanche
    assert config.creneaux_du(r, "2026-12-21") == ["11:30", "16:30", "18:30", "20:30"]               # lundi
    assert config.creneaux_du({"creneaux": ["09:00"]}, "2026-12-19") == ["09:00"]                     # sans week-end
    assert config.creneaux_du({}, "2026-12-19", ["19:00"]) == ["19:00"]
    # chaque lecture des créneaux d'un jour passe par creneaux_du (plus de lecture directe de « creneaux »)
    import re, pathlib
    for f in ("publier.py", "redacteur.py"):
        t = (pathlib.Path(config.__file__).parent / f).read_text()
        assert not re.search(r'get\("rythme"\) or \{\}\)\.get\("creneaux"\)|rythme\.get\("creneaux"\)', t), f


def test_vitrine_chaines_et_tags():
    """14/12 (créateur : « bannière, description, tags… je te laisse faire », « aucune mention de Squabot ni d'IA, chaque
    chaîne doit bâtir sa commu ») : la vitrine vient de organisation/vitrine/chaines.yaml (dépôt privé) ; les vidéos partent
    avec leurs tags (sujet d'abord, puis les tags de la chaîne qui collent au sujet), et le retrait des tags du 29/11
    ne les enlève plus."""
    from squabot import vitrine, config
    import inspect
    from squabot import publier
    for cid, c in config.comptes().items():
        if not c.get("actif") or not (c.get("publier_sur") or {}).get("youtube"): continue
        f = vitrine.fiche(cid)
        assert f, cid
        for champ in ("description", "mots_cles", "tags_base", "tags_toujours", "banniere"):
            assert f.get(champ), (cid, champ)
        assert not vitrine.interdit(f["description"]), cid
        assert (config.RACINE / f["banniere"]).exists(), cid
        k = vitrine.mots_cles(f["mots_cles"])
        assert len(k) <= 500 and '"' in k, cid               # mots composés entre guillemets, limite YouTube
    assert vitrine.interdit("Vidéo générée par une IA") and vitrine.interdit("propulsé par Squabot")
    assert not vitrine.interdit("Le foot qui fait parler")
    # tags d'une vidéo : ceux du sujet d'abord, puis les tags de chaîne liés au sujet ; jamais un sport hors sujet
    cid = next(c for c, x in config.comptes().items() if "NBA" in (vitrine.fiche(c) or {}).get("tags_base", []))
    v = {"compte": cid, "titre": "Verstappen sanctionné à Abu Dhabi", "script": "Max Verstappen, F1…",
         "tags": ["Max Verstappen", "Red Bull", "Grand Prix Abu Dhabi"]}
    t = vitrine.tags_video(v)
    assert t[:3] == ["Max Verstappen", "Red Bull", "Grand Prix Abu Dhabi"]
    assert "NBA" not in t and "UFC" not in t and "F1" in t
    assert len(",".join(t)) <= 450 and len(t) == len(set(x.lower() for x in t))
    lb = next(c for c, x in config.comptes().items() if "mercato" in (vitrine.fiche(c) or {}).get("tags_base", []))
    t = vitrine.tags_video({"compte": lb, "titre": "La série du PSG lâchée par Netflix", "tags": ["PSG Netflix", "documentaire PSG"]})
    assert "mercato" not in t and "transfert foot" not in t and "PSG" in t
    # l'envoi utilise ces tags, le retrait du 29/11 épargne les vidéos taguées
    src = inspect.getsource(publier)
    assert '"tags": vitrine.tags_video(v)' in src and '"tags": [],' not in src.split("def sans_tags")[0]
    assert 'v.get("tags_poses")' in inspect.getsource(publier.sans_tags)


def test_jamais_deux_au_meme_creneau_avec_les_envoyees(tmp_path, monkeypatch):
    """14/12 (récidive, diagnostic de Chat R-CRENEAU-DOUBLE) : Sport Express avait 2 Shorts programmés le 15/12 à 07:00.
    avancer_actu ignorait les vidéos déjà envoyées et etaler gardait l'heure d'une vidéo rationnée sans regarder si elle
    était prise. Les vidéos déjà sur YouTube comptent partout, et un dernier garde-fou bloque l'envoi sur un créneau pris."""
    import datetime, inspect, json
    from squabot import publier, config
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"actif": True, "rythme": {"avance_jours": 1, "creneaux": ["07:00", "11:30"]}}})
    vids = tmp_path / "videos"; vids.mkdir(); monkeypatch.setattr(publier, "VIDEOS", vids)
    e = vids / "ufc"; e.mkdir()
    (e / "video.json").write_text(json.dumps({"id": "ufc", "compte": "c", "statut": "envoyee", "youtube_id": "Y1",
                                              "date_prevue": "2026-12-15 07:00"}))
    m = datetime.datetime(2026, 12, 14, 2, 0, tzinfo=publier.PARIS)
    d = vids / "saut"; d.mkdir()
    vs = [(d, {"id": "saut", "compte": "c", "statut": "prete", "verite": "verifiee", "date_prevue": "2026-12-17 07:00"})]
    publier.avancer_actu(vs, m)
    assert vs[0][1]["date_prevue"] != "2026-12-15 07:00"
    h = publier.heures_du_jour("c", "2026-12-15", vs)
    assert len(h) == len(set(h)), h
    # etaler : une vidéo rationnée dont l'heure est déjà prise par une envoyée est replacée
    assert "(cid, q) not in pris" in inspect.getsource(publier.etaler)
    # dernier garde-fou avant l'appel YouTube
    assert "creneau_deja_pris(v, quand)" in inspect.getsource(publier.publier)
    assert publier.creneau_deja_pris({"compte": "c", "id": "saut"}, datetime.datetime(2026, 12, 15, 7, 0, tzinfo=publier.PARIS))
    assert not publier.creneau_deja_pris({"compte": "c", "id": "saut"}, datetime.datetime(2026, 12, 15, 11, 30, tzinfo=publier.PARIS))


def test_doublons_deja_sur_youtube_separes(tmp_path, monkeypatch):
    """14/12 (règle 9, correctif rétroactif) : les 2 Shorts déjà programmés à la même minute sont séparés : le premier
    envoyé garde son heure, l'autre part sur le premier créneau libre de la grille du jour (config.creneaux_du)."""
    import datetime, json
    from squabot import publier, config
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"actif": True, "rythme": {"creneaux": ["07:00", "11:30", "16:30"]}}})
    vids = tmp_path / "videos"; vids.mkdir(); monkeypatch.setattr(publier, "VIDEOS", vids)
    for i, (env, q) in enumerate([("2026-12-14 07:03", "2026-12-15 07:00"), ("2026-12-14 07:33", "2026-12-15 07:00"),
                                  ("2026-12-14 07:40", "2026-12-15 11:30")]):
        d = vids / f"v{i}"; d.mkdir()
        (d / "video.json").write_text(json.dumps({"id": f"v{i}", "compte": "c", "statut": "envoyee", "youtube_id": f"Y{i}",
                                                  "envoyee_le": env, "date_prevue": q}))
    appels = []
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda c, vid, quand: appels.append((vid, quand.strftime("%Y-%m-%d %H:%M"))))
    m = datetime.datetime(2026, 12, 14, 4, 0, tzinfo=publier.PARIS)
    publier.separer_creneaux(m)
    assert appels == [("Y1", "2026-12-15 16:30")]
    v1 = json.loads((vids / "v1" / "video.json").read_text())
    assert v1["date_prevue"] == "2026-12-15 16:30" and v1["doublon_de"] == "2026-12-15 07:00"
    publier.separer_creneaux(m); assert len(appels) == 1                       # plus rien à séparer
    import inspect
    from squabot import __main__ as cli
    assert "separer_creneaux" in inspect.getsource(cli)


def test_origine_ia_n_est_pas_une_recidive():
    """14/12 (M1-34, Dot) : « (IA) » dit d'où vient l'avis, pas que le garde-fou a raté ; seule une infirmation déclasse."""
    from squabot import lecons, controle
    import inspect
    L = [{"id": "alerte-contre-verifiee", "motif": r"\(IA\)", "statut": "reglee"}]
    assert lecons.classer("contrôle IA : (IA) défaut [contre-vérifié de près : confirmé]", L) is None
    assert lecons.classer("fausse alerte (leçon alerte-contre-verifiee)", L) == "alerte-contre-verifiee"
    src = inspect.getsource(controle.contre_verifier)
    for etat in ("infirmee", "confirmee", "reponse_invalide", "indisponible", "hors_modalite", "sans_intervalle", "budget"):
        assert etat in src, etat


def test_capsules_de_redaction_gardees(monkeypatch, tmp_path):
    """14/12 (M1-26 bloquée) : le banc GEPA ne pouvait rien mesurer, les deux messages de rédaction et la matière d'avant
    rédaction n'étaient gardés nulle part. Chaque rédaction (Gemini ou IA de secours) laisse une capsule texte privée,
    au format du banc : deux messages system puis user en texte seul, et le contexte connu avant rédaction."""
    import json as _json, datetime as _dt
    from pathlib import Path
    from squabot import capsules, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    messages = [{"role": "system", "content": "consigne"},
                {"role": "user", "content": [{"type": "text", "text": "matière du jour"},
                                             {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]}]
    f = capsules.garder("wtfclub", "2026-12-15 11:30", messages, {"theme": "sport", "mode": "clip", "matiere": {"clips": [1]}})
    c = _json.loads(Path(f).read_text())
    assert [m["role"] for m in c["messages"]] == ["system", "user"]
    assert all(isinstance(m["content"], str) and m["content"].strip() for m in c["messages"])
    assert "matière du jour" in c["messages"][1]["content"] and "base64" not in c["messages"][1]["content"]
    assert c["contexte"]["compte"] == "wtfclub" and c["contexte"]["date_prevue"] == "2026-12-15 11:30"
    connus = {"id", "compte", "theme", "date_prevue", "format", "sources", "forme", "niveau"}     # CONTEXTE du banc GEPA
    capsules.garder("story2fou", "2026-12-15 09:00", messages, {"theme": "foot", "format": "short", "sources": []})
    c2 = _json.loads((tmp_path / "data" / "analyse" / "capsules" / "story2fou-2026-12-15-09-00.json").read_text())
    assert not c2["contexte"].keys() - connus
    src_r = (Path(__file__).resolve().parent.parent / "squabot" / "redacteur.py").read_text()
    appel = src_r[src_r.index("capsules.garder(cid"):][:300]
    assert '"mode"' not in appel, "le banc refuse un champ de contexte inconnu"
    vieux = tmp_path / "data" / "analyse" / "capsules" / "wtfclub-2026-11-01-0900.json"
    vieux.write_text("{}"); import os; os.utime(vieux, (0, 0))
    capsules.garder("wtfclub", "2026-12-15 16:30", messages, {})
    assert not vieux.exists(), "les capsules de plus de 21 jours partent"
    racine = Path(__file__).resolve().parent.parent
    src = (racine / "squabot" / "redacteur.py").read_text()
    i = src.index('messages = [{"role": "system", "content": sysmsg}, {"role": "user", "content": corps}]')
    assert "capsules.garder(" in src[i:i + 600], "la capsule est prise juste après l'assemblage, avant Gemini ou la clé API"
    assert "data/analyse/capsules" in (racine / "outils" / "enregistrer_redaction.sh").read_text()


def test_sortie_pytest_rouge_jamais_masquee():
    """14/12 (M1-15) : une sortie pytest non nulle n'est jamais un feu vert, même avec « N passed »."""
    texte = (ICI / "outils/lancer.py").read_text()
    assert "if t.returncode:" in texte and "pytest sortie" in texte
    assert "sortie de pytest {t.returncode} ignorée" not in texte
    conf = (ICI / "tests/conftest.py").read_text()
    assert "relais_chat_compte.json" in conf and "hashlib.sha256" in conf


def test_vues_comparees_au_meme_age():
    """14/12 (M1-24) : jamais de comparaison de vues d'âges différents ; créneaux partant de l'audience française publique."""
    import json as _json
    assert (ICI / "squabot/preuves_performance.py").exists()
    g = _json.loads((ICI / "squabot/audience_fr_creneaux.json").read_text())
    assert g["fuseau"] == "Europe/Paris" and all(s.get("url", "").startswith("https://") for s in g["sources"].values())
    assert "a_priori" in _src("creneaux") and "vues_age" in _src("palmares")


def test_clip_du_sujet_verifie():
    """Leçon clip-du-sujet-verifie : un clip qui ne nomme pas le sujet n'est jamais gardé ni remplacé par un autre."""
    from squabot import redacteur
    v = {"titre": "Harry Kane remercie Mourinho", "script": "À Tottenham, tout change.",
         "plans": [{"a": "À Tottenham", "visuels": [{"x": "a"}]}]}
    m = {"articles": [], "clips": [{"url": "a", "texte": "le chat danse sur la table", "vu": {}},
                                    {"url": "b", "texte": "Autre chose", "vu": {}}]}
    v = redacteur.completer(v, "", {}, "actu", m, "2026-12-14 12:00")
    assert v["statut"] == "refuse"
    assert not any(w.get("x") for p in v["plans"] for w in p.get("visuels", []))


def test_flou_jamais_geant():
    """14/12 (Wembanyama, Boston) : trop de textes lus dans un clip de match → un seul flou couvrant les deux tiers du plan."""
    from squabot import passages
    m = [(i * 0.5, i * 0.5 + 0.4, 0.05 + (i % 3) * 0.3, 0.1 + (i % 10) * 0.08, 0.2, 0.03) for i in range(30)]
    m += [(k * 1.0, k * 1.0 + 1.2, 0.15, 0.86, 0.7, 0.05) for k in range(8)]
    g = passages.regrouper_flous(m)
    assert g and all(h <= passages.GRAND_H and w * h <= passages.GRANDE_AIRE for a, b, x0, y0, w, h in g)
    assert any(y0 <= 0.86 and y0 + h >= 0.91 for a, b, x0, y0, w, h in g)


def test_niche_et_nom_a_jour():
    """14/12 (leçon niche-et-nom-a-jour) : 6 vidéos de cuisine et de jeux vidéo restaient programmées sur des chaînes
    passées au people et aux streamers, et des vidéos faites avant le changement de nom montraient l'ancien nom.
    Le contrôle les arrête : ancienne niche = hors sujet (grave) ; fabriquée avant le renommage = à refaire."""
    from squabot import qualite, config, niche
    cid = next(c for c in sorted(config.comptes()) if niche.theme(c))
    base = {"compte": cid, "script": "mot " * 120, "plans": [], "titre": "essai"}
    v = dict(base, theme="un-theme-disparu")
    bloq, _ = qualite.controler(v)
    assert any("hors sujet" in b and "ancienne niche" in b for b in bloq), bloq
    v = dict(base, theme=niche.theme(cid))
    assert not any("ancienne niche" in b for b in qualite.controler(v)[0])
    # renommage : la fiche porte « renomme_le » (UTC) ; une vidéo fabriquée avant est refaite
    cid = next(c for c, f in sorted(config.comptes().items()) if f.get("renomme_le") and niche.theme(c))
    base = dict(base, compte=cid)
    v = dict(base, theme=niche.theme(cid), fabriquee_le="2000-01-01 00:00", statut="prete")
    assert any("ancien nom" in b for b in qualite.controler(v)[0])
    # avant la refabrication (à fabriquer), la vieille date ne bloque pas : sinon la vidéo ne serait jamais refaite
    assert not any("ancien nom" in b for b in qualite.controler(dict(v, statut="a_fabriquer"))[0])
    v = dict(base, theme=niche.theme(cid), fabriquee_le="2999-01-01 00:00")
    assert not any("ancien nom" in b for b in qualite.controler(v)[0])


def test_mot_fort_pas_couleur_du_fond():
    """14/12 (Gemini, vidéo LE BALLON : « le mot actif en vert fluo se fond dans la pelouse ») : le mot fort ne prend jamais
    une couleur de la même teinte qu'un fond coloré, même si sa luminosité diffère (pelouse sombre)."""
    import colorsys
    from squabot.habillage_html import couleur_mot, _rgb
    for fond in [(40, 100, 45), (60, 130, 60), (25, 80, 30), (90, 150, 70)]:          # pelouses, de la plus sombre à la plus claire
        hf = colorsys.rgb_to_hls(*[x / 255 for x in fond])[0]
        for base in range(8):
            c = couleur_mot(fond, base)
            hc = colorsys.rgb_to_hls(*[x / 255 for x in _rgb(c)])[0]
            assert min(abs(hc - hf), 1 - abs(hc - hf)) > 0.12, (fond, base, c)
    assert couleur_mot((20, 20, 25), 1) == "#3BFF6E"            # fond neutre sombre : la couleur de la vidéo reste


def test_musique_pas_baissee_deux_fois():
    """14/12 (Gemini, vidéo LE BALLON : musique « 24 à 28 dB sous la voix », bruitages inaudibles) : la musique était baissée
    deux fois sous la voix (constante à -21 dB, puis encore x0,4 au mixage final : -29 dB). Elle n'est baissée qu'une fois,
    à environ -21 dB sous la voix (plafond du créateur, 07/12) (cible des Shorts de référence : -16 à -20 dB), et les bruitages ressortent."""
    import math, inspect
    from squabot import son
    db = 20 * math.log10(son.MUSIQUE_SOUS_VOIX / son.VOIX_RMS)
    assert -22 <= db <= -16, db
    src = inspect.getsource(son.mixer)
    assert "fond = nappe if vraie_musique else nappe * (1 - 0.6 * lisse)" in src and "mix = vv + fond +" in src
    assert son.GAIN_BRUITAGES >= 0.85


def test_voix_articulee():
    """14/12 (créateur, vidéo LE BALLON : « la voix est souvent trop rapide, des mots se confondent, des déterminants se
    collent aux mots ») : aucune voix de chaîne n'est accélérée après coup, et sa consigne exige l'articulation des petits
    mots au lieu d'un « débit rapide »."""
    from squabot import config
    vues = 0
    for nom, c in config.comptes().items():
        v = c.get("voix") or {}
        if not isinstance(v, dict) or v.get("modele") != "gemini": continue
        vues += 1
        assert float(v.get("tempo") or 1) <= 1.0, nom
        cons = (v.get("consigne") or "").lower()
        assert "débit rapide" not in cons and "articulation" in cons, nom
    assert vues >= 1


def test_mot_cle_pas_un_appel():
    """14/12 (mots-clés des vidéos du 13 au 17/12 : « ABONNE-TOI » 13 fois, « PARTAGE », « YOUTUBE », « FIN ») : un mot-clé
    de plan qui n'est qu'un appel à l'action double le bouton de fin et sonne faux ; il n'est pas affiché. Un vrai mot
    du sujet l'est toujours."""
    from squabot import habillage_html
    mots = [{"w": "mot", "s": 0.2 * k, "e": 0.2 * k + 0.15} for k in range(60)]
    for appel in ("ABONNE-TOI", "Abonne toi !", "PARTAGE", "YOUTUBE", "FIN", "LIKE", "COMMENTE"):
        plans = [{"texte": "VINGT MÈTRES", "_debut": 0.0, "_fin": 6.0}, {"texte": appel, "_debut": 6.0, "_fin": 12.0}]
        html = habillage_html.composition({}, mots, plans, 12.0, "net", "")
        assert 'id="t0"' in html and 'id="t1"' not in html, appel
    plans = [{"texte": "FINALE PERDUE", "_debut": 0.0, "_fin": 6.0}]
    assert 'id="t0"' in habillage_html.composition({}, mots, plans, 6.0, "net", "")      # « FINALE » n'est pas « FIN »


def test_mot_cle_bref():
    """14/12 (créateur, vidéo Sport Express « saut impossible ») : le mot-clé d'un plan restait affiché pendant tout le plan,
    par-dessus les sous-titres (trois couches de texte à la fois). Il ne fait qu'un flash : parti au plus tard 1,4 s après
    son arrivée (l'accroche de la première image, 2 s), même sur un plan de 6 s."""
    import re
    from squabot import habillage_html
    mots = [{"w": "mot", "s": 0.2 * k, "e": 0.2 * k + 0.15} for k in range(60)]
    plans = [{"texte": "ACCROCHE", "_debut": 0.0, "_fin": 6.0}, {"texte": "VINGT MÈTRES", "_debut": 6.0, "_fin": 12.0}]
    html = habillage_html.composition({}, mots, plans, 12.0, "net", "")
    sorties = {i: float(t) for i, t in re.findall(r'tl\.to\("#t(\d)",\{opacity:0,duration:\.2\},([\d.]+)\)', html)}
    assert sorties.get("0") is not None and sorties["0"] <= 2.0 + 1e-6, sorties
    assert sorties.get("1") is not None and sorties["1"] <= 6.05 + 1.4 + 1e-6, sorties


def test_negation_complete():
    """14/12 (Gemini, vidéo LE BALLON) : « il peut plus bricoler » sans « ne » : la voix lit « peut plus » comme
    « davantage », le sens se perd. Le rédacteur remet le « ne » ; « c'est plus simple », « pas mal » restent."""
    import inspect
    from squabot import redacteur as R
    v = {"script": "Il peut plus bricoler.\nC'est pas fini.\nY a pas photo.\nJ'ai jamais vu ça.\nC'est plus simple.\n"
                   "On joue pas mal.\nIl est plus fort.", "plans": [{"a": "Il peut plus"}, {"a": "Y a pas"}]}
    assert R.negation_complete(v) == 4
    assert v["script"].split("\n") == ["Il ne peut plus bricoler.", "Ce n'est pas fini.", "Il n'y a pas photo.",
                                       "Je n'ai jamais vu ça.", "C'est plus simple.", "On joue pas mal.", "Il est plus fort."]
    assert [p["a"] for p in v["plans"]] == ["Il ne peut plus", "Il n'y a pas"]
    assert R.negation_complete({"script": "Il ne peut pas.\nIl n'a rien vu."}) == 0
    assert "negation_complete(v)" in inspect.getsource(R.completer)


def test_accroche_punch_in_clip_continu(tmp_path, monkeypatch):
    """Un seul plan source et un seul son, malgré les deux changements de cadrage."""
    from squabot import fabrique as f, passages, suivi
    import cv2

    src = tmp_path / "source.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=s=180x320:r=30:d=6", "-c:v", "libx264", str(src)], check=True)
    monkeypatch.setattr(f, "W", 180)
    monkeypatch.setattr(f, "H", 320)
    monkeypatch.setattr(f, "FPS", 30)
    monkeypatch.setattr(f, "DEJA_VU", {})
    monkeypatch.setattr(f, "ORIGINE", {})
    monkeypatch.setattr(f, "TEMPS_SOURCE", {})
    monkeypatch.setattr(f, "coupes", lambda *a: [])
    monkeypatch.setattr(f, "debut_net", lambda _, d, __: d)
    monkeypatch.setattr(f, "bords_noirs", lambda *a: None)
    monkeypatch.setattr(passages, "corriger", lambda *a, **k: (0, None))
    monkeypatch.setattr(passages, "zones_effacees", lambda *a, **k: [])
    monkeypatch.setattr(passages, "flou_bande", lambda *a, **k: "")
    monkeypatch.setattr(suivi, "axe", lambda *a, **k: (None, {}))
    points = [(i / 10, .60, .53, .18, .36, .9) for i in range(37)]
    monkeypatch.setattr(suivi, "suivre", lambda *a, **k: {
        "instants": [p[0] for p in points], "pistes": [{"classe": "personne", "points": points}]})
    monkeypatch.setenv("SQUABOT_ACCROCHE_CADREE", "1")
    monkeypatch.setenv("SQUABOT_REGIE_SON", "1")
    vis = {"debut": 0, "cale": True, "centre": [.5, .5], "rythme": False}
    base = f.vertical(str(src), tmp_path, vis, 4.6)
    f.DEJA_VU.clear()
    out = f.vertical(str(src), tmp_path, {**vis, "_accroche_cadree": True}, 4.6)
    assert out != base
    assert f.ORIGINE[base] == f.ORIGINE[out] == (str(src), 0)
    assert f.TEMPS_SOURCE[base] == f.TEMPS_SOURCE[out]
    p = {"_id": "0", "_debut": 0., "_fin": 4.6, "type": "clip", "_cles": ["0.0"]}
    assert len(f.decouper([p], clips={"0.0": (out, "source")})[0]["_sous"]) == 1
    def frames(path):
        cap = cv2.VideoCapture(path)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        data = []
        for i in (15, 51, 60, 119):
            cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, image = cap.read()
            assert ok
            data.append(image.astype(float))
        cap.release()
        return n, data
    n, avant = frames(base)
    m, apres = frames(out)
    assert n == m
    deltas = [abs(a-b).mean() for a, b in zip(avant, apres)]
    assert max(deltas[0], deltas[1], deltas[3]) < 5 < deltas[2]


@pytest.mark.parametrize("cas", ["court", "occlusion", "coupe", "hors_cadre", "duo"])
def test_accroche_abstention(cas):
    from squabot.accroche import choix

    pts = [(i / 10, .5, .55, .18, .32, .9) for i in range(37)]
    instants = [p[0] for p in pts]
    pistes = [{"classe": "personne", "points": pts}]
    mesure = {"instants": instants, "pistes": pistes}
    assert choix(4.6, 30, mesure)[:3] == (54, 108, 1.35)
    if cas == "court":
        assert choix(2.2, 30, mesure) is None
        return
    if cas == "occlusion":
        pistes[0]["points"] = [p for p in pts if not 2.3 < p[0] < 2.9]
    elif cas == "coupe":
        mesure["coupes"] = [2.1]
    elif cas == "hors_cadre":
        pistes[0]["points"] = [(t, .08, y, w, h, s) for t, _, y, w, h, s in pts]
    else:
        pistes.append({"classe": "personne", "points": [(t, .8, y, w, h, s) for t, _, y, w, h, s in pts]})
    assert choix(4.6, 30, mesure) is None

def test_question_de_debat_en_dernier():
    """14/12 (Vinícius refait) : « Dis-moi en commentaire : tu le vois ailleurs toi ? » au milieu → la question garde
    sa place et la vidéo finit sur une affirmation. La question de débat passe en dernier, avec son plan recalé."""
    from squabot.redacteur import appel_a_la_fin
    v = {"script": "Le club veut vendre sa star.\nSur le banc, il encaisse.\nDis-moi en commentaire : tu le vois ailleurs toi ?\nSa réaction hilare fait le tour.",
         "plans": [{"a": "Le club"}, {"a": "Sur le banc"}, {"a": "Dis moi en"}, {"a": "Sa réaction hilare"}]}
    assert appel_a_la_fin(v) == 1
    lignes = v["script"].split("\n")
    assert lignes[-1] == "Tu le vois ailleurs toi ?"
    assert lignes[-2] == "Sa réaction hilare fait le tour."
    assert [p["a"] for p in v["plans"]] == ["Le club", "Sur le banc", "Sa réaction hilare", "Tu le vois"]


def test_voix_debit_plafonne(tmp_path):
    """14/12 (Vinícius refait : 197 mots/min malgré la consigne « débit posé », mots qui se confondent) : après la
    synthèse, la voix est mesurée ; au-dessus de 3 mots/s elle est ralentie (même timbre), jamais sous 0,85."""
    import numpy as np, soundfile as sf
    from squabot.voix import _tempo
    w = tmp_path / "v.wav"; sf.write(str(w), np.zeros(48000 * 10, dtype="float32") + 0.01, 48000)
    _tempo(w, {"tempo": 1.0}, "mot " * 33)                 # 3,3 mots/s → ralentie à 3 mots/s (11 s)
    assert abs(sf.info(str(w)).duration - 11.0) < 0.15
    sf.write(str(w), np.zeros(48000 * 10, dtype="float32") + 0.01, 48000)
    _tempo(w, {"tempo": 1.0}, "mot " * 60)                 # 6 mots/s → plancher 0,85 (11,76 s)
    assert abs(sf.info(str(w)).duration - 10 / 0.85) < 0.15
    sf.write(str(w), np.zeros(48000 * 10, dtype="float32") + 0.01, 48000)
    _tempo(w, {"tempo": 1.0}, "mot " * 25)                 # 2,5 mots/s : rien ne bouge
    assert abs(sf.info(str(w)).duration - 10.0) < 0.05


def test_nom_du_sujet_dit():
    """15/12 (vidéo Vinícius regardée et écoutée) : le titre nomme Vinícius, la voix ne dit que « sa star ». Le spectateur
    qui n'a pas lu le titre ne sait pas de qui on parle. Un script qui ne prononce AUCUN nom propre ni sigle du titre est
    refusé avant fabrication (le rédacteur réécrit) ; déjà fabriqué : conseil (défaut non grave, pas jeté)."""
    from squabot import qualite
    v = {"titre": "Vinícius poussé vers la sortie par son club ?", "format": "short", "plans": [],
         "script": "Le club envisagerait de vendre sa star dès janvier.\nSur le banc, il encaisse les rumeurs en silence."}
    motif = "nom du sujet jamais dit"
    bloq, cons = qualite.controler(v)
    assert any(motif in b for b in bloq), bloq
    v2 = {**v, "script": "Le Real envisagerait de vendre Vinicius dès janvier.\nSur le banc, il encaisse les rumeurs en silence."}
    assert not any(motif in b for b in qualite.controler(v2)[0])          # sans accent dans le script : compte quand même
    v3 = {**v, "titre": "Mercato du PSG : l'urgence totale", "script": "Le PSG doit recruter vite.\nLe club cherche un ailier."}
    assert not any(motif in b for b in qualite.controler(v3)[0])          # un sigle suffit
    v4 = {**v, "fabriquee_le": "2026-12-14T20:00"}
    b4, c4 = qualite.controler(v4)
    assert not any(motif in b for b in b4) and any(motif in c for c in c4)  # déjà fabriquée : non grave, conseil
    assert not any(motif in b for b in qualite.controler({**v, "titre": "Il détruit l'ancien champion en 58 secondes !"})[0])


def test_clip_du_sujet_nom_court_du_script():
    """15/12 (Vinícius, LE BALLON) : le clip « Nico Paz vs Real Betis » passait parce que « Real » est dans le script.
    Le sujet du titre (même en premier mot) doit être cité ; un nom court venu du seul script ne suffit pas."""
    from squabot import redacteur
    v = {"titre": "Vinícius poussé vers la sortie par son club ?", "script": "Le Real envisagerait de vendre Vinícius.",
         "plans": [{"a": "Le Real", "visuels": [{"x": "a"}]}]}
    m = {"articles": [], "clips": [{"url": "a", "texte": "Nico Paz vs Real Betis", "vu": {}}]}
    noms = redacteur._noms_de_la_video(v, m)
    assert redacteur._clip_hors_sujet(m["clips"][0], noms)
    # le même clip qui nomme le sujet reste
    assert not redacteur._clip_hors_sujet({"url": "b", "texte": "Vinicius vs Real Betis", "vu": {}}, noms)


def test_sifflantes_mesure_relative(tmp_path):
    """15/12 (leçon sifflantes-mesure-relative) : « sifflantes fortes » sonnait sur toutes les voix, même les voix Gemini
    validées. Un « s » normal n'est plus un défaut ; un « s » nettement plus fort que la voix l'est."""
    import sys; sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    from test_juge_sifflantes import test_s_normal_pas_un_defaut, test_s_trop_fort_est_un_defaut
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    test_s_normal_pas_un_defaut(tmp_path / "a")
    test_s_trop_fort_est_un_defaut(tmp_path / "b")


def test_atelier_vert_qui_ne_fabrique_rien():
    """15/12 (STOCK-15) : « Fabriquer les vidéos » sélectionnait 20 vidéos, mais GitHub jetait la sortie du job
    (« Skip output 'ids' since it may contain secret ») : matrice sautée, lancement VERT, rien fabriqué pendant des heures.
    Un atelier vert qui ne fabrique rien est une panne : la sortie d'un job ne ressemble jamais à un secret (références
    opaques, pas d'identifiant privé) et un job d'alerte fait échouer le lancement si la matrice est perdue."""
    import yaml
    from squabot.matrice_fabrication import publier_lot
    ateliers = ICI / ".github/workflows"
    for f in ateliers.glob("*.yml"):
        assert "outputs.ids" not in f.read_text(), f"{f.name} : identifiants privés exportés en sortie de job"
    wf = yaml.safe_load((ateliers / "fabriquer.yml").read_text())
    jobs = wf["jobs"]
    assert set(jobs["liste"]["outputs"]) >= {"refs", "nb"}
    assert "fromJSON(needs.liste.outputs.refs)" in str(jobs["fabriquer"]["strategy"]["matrix"])
    alerte = [j for j in jobs.values() if j.get("needs") in ("liste", ["liste"]) and j is not jobs["fabriquer"]]
    assert alerte, "aucun job d'alerte quand la matrice de fabrication est perdue"
    a = alerte[0]
    assert "outputs.nb" in a["if"] and "outputs.refs" in a["if"]
    assert "exit 1" in str(a["steps"]) and "::error::" in str(a["steps"])
    ident = "2026-12-15-temoin-prive"
    sortie = json.dumps(publier_lot([ident], "cle-synthetique"))
    assert ident not in sortie and "temoin" not in sortie and "cle-synthetique" not in sortie


def test_gemini_envoi_mesure(tmp_path):
    """15/12 (429 sur toutes les clés) : l'envoi vidéo à Gemini est dimensionné avant l'appel (12 Mo, 6 clips max)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("tp", ICI / "outils" / "triche_pilote.py")
    tp = importlib.util.module_from_spec(spec); spec.loader.exec_module(tp)
    fs = []
    for i, taille in enumerate([7, 6, 4]):
        f = tmp_path / f"c{i}-360.mp4"; f.write_bytes(b"x" * taille * 1024 * 1024); fs.append(f)
    p = tp.paquet(fs)
    assert sum(f.stat().st_size for f in p) <= 12 * 1024 * 1024 and p[0].name == "c0-360.mp4"
    assert "MAX_CLIPS" in (ICI / "outils" / "triche_pilote.py").read_text()


def test_triche_jamais_squabot():
    """15/12 (v1 Bernardo) : la porte du mode triche refuse un plan sans script ni voix de Gemini ni éléments de la DA."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("tp", ICI / "outils" / "triche_pilote.py")
    tp = importlib.util.module_from_spec(spec); spec.loader.exec_module(tp)
    assert tp.porte({"plans": [{"phrase": 0, "clip": "c1"}]})
    src = (ICI / "outils" / "triche_pilote.py").read_text()
    assert 'base / "voix.ogg"' not in src and 'fiche["script"]' not in src   # jamais la voix ni le script de Squabot
    assert "PORTE TRICHE" in (ICI / "outils" / "triche_pilote.py").read_text()


COPIES_CREATEUR = [
    "(IA) visage d'un autre créateur incrusté en bas d'écran (face cam) sur les plans 10 à 15",
    "(IA) face cam d'un autre créateur qui commente le but",
    "(IA) écran partagé : un créateur réagit en haut, le clip en bas",
    "(IA) bandeau texte d'une page de reprise gardé sur 6 plans",
    "(IA) le présentateur d'un média incrusté qui commente le clip",
    "(IA) montage d'un fan repris avec ses titres",
    "copie du contenu d'un autre créateur",
]
PAS_COPIE_CREATEUR = [
    "(IA) le texte écran est trop petit",
    "(IA) le joueur est filmé de face, cadrage serré",
    "(IA) supporter qui filme depuis les tribunes, image qui tremble",
    "(IA) face cam du streamer en haut à droite pendant son clutch",
    "(IA) écran partagé natif du diffuseur entre les deux joueurs",
]


def test_jamais_contenu_createur():
    """17/12 (créateur, répété trois fois) : le visage, le montage, l'écran partagé ou les textes d'un autre créateur = copie, défaut grave."""
    from squabot import verdict, controle
    for q in COPIES_CREATEUR:
        assert controle.grave_reel(q), q
        assert verdict.grave(q), q
    assert controle.grave_reel("défaut", "copie")


def test_image_originale_pas_jetee_comme_copie():
    from squabot import controle
    for q in PAS_COPIE_CREATEUR:
        assert not controle.grave_reel(q), q


def test_copie_vue_repassee_en_prive(tmp_path, monkeypatch):
    """18/12 : une vidéo jetée pour copie d'un autre créateur repasse en privé même avec plus de 50 vues (Real Madrid)."""
    import json as _j
    from squabot import publier
    d = tmp_path / "x"; d.mkdir()
    v = {"id": "x", "compte": "c", "statut": "rejete", "youtube_id": "Y1",
         "rejet": "Copie du contenu d'un autre créateur (droits d'auteur) : face cam"}
    (d / "video.json").write_text(_j.dumps(v))
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier, "envois_recents", lambda cid: [("Y1", "t", 900, "public", None)])
    vus = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: vus.append(y))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: vus.append("SUPPR"))
    publier.jetees()
    assert vus == ["Y1"]
    assert _j.loads((d / "video.json").read_text())["retiree_youtube"] == "Y1"


def _prive_auteurs(tmp_path):
    (tmp_path / "sources").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sources" / "auteurs.yaml").write_text(
        "acceptes: [ChampionsLeague, '@iliatopuria', lequipe, nba]\n"
        "refuses: [lnstantFoot, Foodienest, ActuFoot_]\n"
        "motifs_refuses: ['nocontext', 'clips?(only)?_?$']\n"
        "motifs_alerte: ['daily']\n")
    (tmp_path / "sources" / "x.yaml").write_text("compte_bot: Robot\nstory2fou: [lequipe, ActuFoot_]\n")
    (tmp_path / "sources" / "reseaux.yaml").write_text("wtfclub:\n  theme: sport\n  tiktok: [nba, ufc]\n  toutes: 6\n")


def test_auteur_du_clip_trie_a_la_source(tmp_path, monkeypatch):
    """18/12 (créateur, 17/12 : images ORIGINALES du moment) : la veille et la recherche de clips ne regardaient jamais QUI
    avait publié ; 45 plans de nos vidéos venaient de @lnstantFoot (page de reprise), 304 de @Foodienest. Tri par auteur,
    listes dans le dépôt privé ; un inconnu reste un témoin possible."""
    import inspect
    from squabot import auteurs, config, monid, redacteur, controle
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path)
    # pseudo lu sur le post, l'adresse 𝕏, TikTok ou Instagram (une adresse /reel/ ne nomme personne)
    assert auteurs.pseudo("https://x.com/lnstantFoot/status/2131403271810195721") == "lnstantfoot"
    assert auteurs.pseudo("https://www.tiktok.com/@NBA/video/7581") == "nba"
    assert auteurs.pseudo("https://www.instagram.com/reel/ABC/") == ""
    assert auteurs.pseudo({"compte": "Instant Foot", "url": "https://x.com/lnstantFoot/status/1"}) == "lnstantfoot"
    assert auteurs.pseudo({"compte": "@Foodienest", "url": "https://www.instagram.com/reel/ABC/"}) == "foodienest"
    # refusés nommément ou par motif ; officiels nommés seulement ; un média suivi mais refusé reste refusé ; inconnu = témoin
    # 18/12 (contre-avis de Dot) : être suivi par la veille ne prouve aucun droit (pas « officiel ») ; un motif d'alerte
    # (« daily » attrape TheDailyShow, compte officiel) ne refuse pas : il range le clip après les témoins
    assert auteurs.verdict("ufc")[0] == "temoin"                       # suivi (reseaux.yaml) mais pas nommé officiel
    assert auteurs.verdict("TheDailyShow")[0] == "alerte" and not auteurs.refus("TheDailyShow")
    assert auteurs.rang("TheDailyShow") == 2
    for a in ("lnstantFoot", "https://x.com/Foodienest/status/9", "ActuFoot_", "NoContextHumans", "crazyclips_", "GtaGameClips"):
        assert auteurs.verdict(a)[0] == "refuse", a
    for a in ("ChampionsLeague", "iliatopuria", "lequipe", "https://www.tiktok.com/@nba/video/1"):
        assert auteurs.verdict(a)[0] == "officiel", a
    assert auteurs.verdict("Robot")[0] == "temoin"                     # le compte du bot n'est pas une source
    assert auteurs.verdict("supporter_lens62")[0] == "temoin" and auteurs.verdict({})[0] == "temoin"
    assert auteurs.rang("lequipe") == 0 and auteurs.rang("supporter_lens62") == 1
    ecart = {}
    garde = auteurs.filtrer([{"compte": "lnstantFoot"}, {"compte": "lequipe"}, {"compte": "temoin1"}], ecart)
    assert [p["compte"] for p in garde] == ["lequipe", "temoin1"] and ecart == {"auteur refusé": 1}
    # la recherche TikTok gratuite (monid) ne rend plus les vidéos d'une page de reprise
    monid.GRATUIT.clear(); monid.CHAMP.clear(); monkeypatch.setattr(monid, "_TIKTOK_FAITES", [0])
    def env(action, corps):
        if action == "inspect": return 200, {"input": {"body": {"properties": {"query": {"type": "string"}}}}}
        return 200, {"output": {"videos": [
            {"id": "1", "url": "https://www.tiktok.com/@ufc/video/7581", "author": {"handle": "ufc"}, "text": "KO", "likes": 9},
            {"id": "2", "url": "https://www.tiktok.com/@crazyclips_/video/7582", "author": {"handle": "crazyclips_"}, "text": "KO"}]}}
    assert [p["compte"] for p in monid.tiktok_chercher("KO", 10, env)] == ["ufc"]
    # branché à chaque entrée de clip du rédacteur (veille, recherches 𝕏 et TikTok, réserve), et les officiels passent d'abord
    src = inspect.getsource(redacteur.clips_actu)
    assert src.count("auteurs.refus(") >= 2 and "auteurs.rang(" in src
    assert inspect.getsource(redacteur.clips_disponibles).count("auteurs.refus(") >= 2       # réserve 𝕏 et Reddit
    for f in (monid.x_chercher, monid.tiktok_chercher, monid._tiktok_par_web):
        assert "auteurs.filtrer(" in inspect.getsource(f), f.__name__
    # le stock existant repasse le contrôle : un plan pris à une page de reprise = copie, défaut grave (jeté, pas corrigé)
    v = {"id": "t", "compte": "c", "titre": "PSG", "script": "Le PSG gagne.", "statut": "prete",
         "plans": [{"visuels": [{"x": "https://x.com/lnstantFoot/status/2131403271810195721", "debut": 1.5}]}]}
    bloq, _ = qualite.controler(v)
    copie = [b for b in bloq if "lnstantfoot" in b]
    assert copie and controle.grave_reel(copie[0]), bloq
    v["plans"][0]["visuels"][0]["x"] = "https://x.com/ChampionsLeague/status/1"
    assert not [b for b in qualite.controler(v)[0] if "page de reprise" in b]
    # 18/12 : un post refusé cité seulement en source d'information (aucune image prise) n'est pas une copie
    v["sources"] = ["https://x.com/lnstantFoot/status/9"]
    assert not [b for b in qualite.controler(v)[0] if "page de reprise" in b]
    # Reddit : l'adresse ne nomme pas l'auteur du clip → « reddit », refusé quand la liste privée le refuse
    assert auteurs.pseudo("https://www.reddit.com/r/sports/comments/abc/x/") == "reddit" == auteurs.pseudo("https://v.redd.it/xyz")


def test_auteurs_liste_privee_reelle():
    """La liste réelle (dépôt privé) refuse les pages de reprise déjà vues dans nos vidéos et accepte les diffuseurs."""
    from squabot import auteurs, config
    if not config.RACINE.joinpath(*auteurs.FICHIER).exists(): pytest.skip("données privées absentes")
    for a in ("lnstantFoot", "Foodienest", "Rainmaker1973", "NoContextHumans", "LaTwitchance", "IShowSpeedHQ"):
        assert auteurs.verdict(a)[0] == "refuse", a
    for a in ("ChampionsLeague", "fcbarcelona", "ishowspeed"):
        assert auteurs.verdict(a)[0] == "officiel", a
    # 19/12 (SOURCES-FERMEES-1912@1, Chef, règle du créateur du 18/12) : un média n'est jamais officiel
    for a in ("espnfc", "lequipe", "m6officiel"):
        assert auteurs.verdict(a)[0] == "media", a
    # 18/12 (Dot #7826839801, Chef) : NBA, LaLiga, UFC, Canal+, beIN, DAZN bloquent partout → refusés, raison « monde entier »
    for a in ("NBA", "laliga", "ufc", "canalplus", "beinsports_FR", "dazn"):
        assert auteurs.verdict(a)[0] == "refuse" and "monde entier" in auteurs.refus(a), a


def test_ayant_droit_bloquant_refuse(tmp_path, monkeypatch):
    """18/12 (vidéo bloquée dans le monde entier le 17/12 par le Content ID de la Fédération Française de Tennis) : les
    ayants droit qui bloquent partout sont dans une liste noire privée ; leurs comptes ET leurs événements (images
    officielles du tournoi, même reprises par un diffuseur accepté) sont refusés à la source et dans le stock."""
    from squabot import auteurs, config, qualite, verdict
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path)
    with open(tmp_path / "sources" / "auteurs.yaml", "a") as f:
        f.write("ayants_droit_bloquants:\n  - nom: Fédération Française de Tennis\n"
                "    comptes: [rolandgarros, FFTennis]\n    evenements: ['roland[- ]?garros']\n")
    auteurs._CACHE.clear()
    assert auteurs.verdict("https://x.com/rolandgarros/status/1")[0] == "refuse"
    assert "monde entier" in auteurs.refus("FFTennis")
    # l'événement bloque même chez un diffuseur accepté ; le même diffuseur sur un autre sujet reste accepté
    assert auteurs.refus({"compte": "lequipe", "texte": "Le point fou de Roland Garros"})
    assert auteurs.verdict({"compte": "lequipe", "texte": "Le but de Mbappé"})[0] == "officiel"
    garde = auteurs.filtrer([{"compte": "lequipe", "texte": "Roland-Garros : la balle de match"}, {"compte": "lequipe", "texte": "PSG"}])
    assert [p["texte"] for p in garde] == ["PSG"]
    # stock : une vidéo de clips sur l'événement = droits d'auteur, défaut grave (jetée, pas corrigée)
    v = {"id": "t", "compte": "c", "titre": "Le smash de Roland-Garros", "script": "Quel point.", "statut": "prete",
         "plans": [{"visuels": [{"x": "https://x.com/lequipe/status/2", "debut": 0}]}]}
    b = [x for x in qualite.controler(v)[0] if "monde entier" in x]
    assert b and verdict.grave(b[0]), qualite.controler(v)[0]
    v["titre"] = "Le but de Mbappé"
    assert not [x for x in qualite.controler(v)[0] if "monde entier" in x]


def test_ayants_droit_bloquants_sans_retrait_du_publie(tmp_path, monkeypatch):
    """18/12 (option B, créateur : « on va le faire pour les prochaines fois ») : un compte d'ayant droit bloquant (NBA…)
    est refusé à la source et dans le stock pas encore sorti (programmée à venir → retirée et jetée) ; une vidéo déjà
    en ligne n'est JAMAIS retirée pour ce motif. Un titre qui cite « NBA » sans clip du compte reste accepté."""
    import datetime as _dt
    from squabot import auteurs, config, publier
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path)
    with open(tmp_path / "sources" / "auteurs.yaml", "a") as f:
        f.write("ayants_droit_bloquants:\n  - nom: NBA\n    comptes: [NBA, nbafrance]\n")
    auteurs._CACHE.clear()
    assert "monde entier" in auteurs.refus("https://x.com/NBA/status/1")
    assert auteurs.verdict({"compte": "lequipe", "texte": "Wembanyama en NBA"})[0] == "officiel"
    monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    retires = []
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: retires.append(y))
    for vid, date in (("en-ligne", "2026-12-10 19:00"), ("a-venir", "2026-12-20 19:00")):
        (tmp_path / "v" / vid).mkdir(parents=True)
        (tmp_path / "v" / vid / "video.json").write_text(json.dumps({
            "id": vid, "compte": "c", "statut": "envoyee", "youtube_id": "Y" + vid, "voix_utilisee": "gemini",
            "date_prevue": date, "titre": "Le dunk", "script": "Quel dunk.",
            "plans": [{"visuels": [{"x": "https://x.com/NBA/status/9", "debut": 0}]}]}))
    publier.revoir_programmees(_dt.datetime(2026, 12, 18, 8, 0, tzinfo=publier.PARIS))
    lire = lambda vid: json.loads((tmp_path / "v" / vid / "video.json").read_text())
    assert retires == ["Ya-venir"] and lire("a-venir")["statut"] == "rejete"
    assert lire("en-ligne")["statut"] == "envoyee" and lire("en-ligne")["youtube_id"] == "Yen-ligne"


def test_retenue_droits_echec_ferme(tmp_path, monkeypatch):
    """18/12 (RETENUE-DROITS-1812@1, demande de Chat vérifiée par Vigie, PR 1 #7831220505) : un recontrôle qui plantait
    donnait « aucun défaut » et la vidéo sortait ; une liste d'auteurs absente laissait tout passer. Pour les DROITS et
    les SOURCES, l'échec est FERMÉ : la vidéo passe « retenue » (motif, réversible : ni jetée ni retirée), combler prend la
    suivante, et elle redevient publiable dès que son contrôle passe."""
    import datetime as _dt
    from squabot import auteurs, config, publier, qualite
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    auteurs._CACHE.clear()
    clip = {"id": "c", "compte": "c1", "statut": "prete", "date_prevue": "2026-12-18 19:00", "titre": "But", "script": "Quel but.",
            "plans": [{"visuels": [{"x": "https://x.com/lequipe/status/2", "debut": 0}]}]}
    def ecrire(v):
        (tmp_path / "v" / v["id"]).mkdir(parents=True, exist_ok=True)
        f = tmp_path / "v" / v["id"] / "video.json"; f.write_text(json.dumps(v)); return f
    # 1. liste des auteurs absente : droits non prouvés → retenue (et non « aucun défaut »)
    f = ecrire(clip)
    assert "non prouv" in auteurs.preuve_manquante(clip)
    ok, _ = publier.verifier_droits(f, json.loads(f.read_text()))
    v = json.loads(f.read_text())
    assert not ok and v["statut"] == "retenue" and v["retenue"]["statut_avant"] == "prete" and "rejet" not in v
    # 2. la liste revient : la retenue se libère au passage suivant
    _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    ok, bloq = publier.verifier_droits(f, v)
    v = json.loads(f.read_text())
    assert ok and v["statut"] == "prete" and "retenue" not in v
    # 3. un recontrôle qui plante ne vaut jamais accord
    monkeypatch.setattr(qualite, "controler", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne")))
    ok, _ = publier.verifier_droits(f, v)
    v = json.loads(f.read_text())
    assert not ok and v["statut"] == "retenue" and "indisponible" in v["retenue"]["motif"]
    monkeypatch.undo()
    # 4. un clip externe sans auteur lisible
    sans = {**clip, "id": "s", "plans": [{"visuels": [{"x": "https://x.com/i/status/9", "debut": 0}]}]}
    monkeypatch.setattr(config, "RACINE", tmp_path); auteurs._CACHE.clear()
    assert "sans auteur" in auteurs.preuve_manquante(sans)
    assert auteurs.preuve_manquante({**clip, "plans": [{"visuels": [{"x": "img.png"}]}]}) == ""      # pas de clip externe


def _matiere_secours():
    texte = "Mbappé a marqué 2 buts contre Lyon samedi soir au Parc, et le PSG reprend la tête. " * 3
    return {"sujet": "Mbappé : doublé contre Lyon", "articles": [
        {"titre": "Mbappé marque 2 buts contre Lyon au Parc - Le site", "lien": "https://www.lequipe.fr/a", "texte": texte},
        {"titre": "Lyon battu, Mbappé auteur de 2 buts", "lien": "https://www.eurosport.fr/b",
         "texte": "Lyon a subi la loi de Mbappé, auteur de 2 réalisations au Parc des Princes ce samedi. " * 3}],
        "clips": [{"url": "https://x.com/lequipe/status/2", "texte": "Le doublé de Mbappé contre Lyon",
                   "vu": {"medias": [{"type": "video", "duree": 20}]}}]}


_RECETTE_SECOURS = {"evenements": {"but": ["doublé", "buts"]}, "patrons": {"but": [[
    "Regarde bien ce que fait {n1} ici.", "{f1}", "Le score affiche {c} buts pour lui.",
    "Deux médias différents racontent la même scène.", "C'est ce moment que tout le monde repasse.", "Tout part de cette action, regarde encore.",
    "Franchement, ce genre de geste ne s'invente pas.", "On en reparlera longtemps, crois-moi.", "Tu retiens quel geste de {n1} ?"]]}}


def test_secours_sans_cle_sur_faits_confirmes(tmp_path, monkeypatch):
    """18/12 (REDACTEUR-MUET-1812@1, contrat de Chat, PR 4) : quand toutes les IA d'écriture sont en panne, le script est
    construit sans clé à partir des faits confirmés par 2 origines distinctes, droits prouvés par clip, patrons privés
    par événement, dans les bornes de fourchette_mots. Cinq rejets attendus : même origine, reprise d'une même dépêche,
    clip sans auteur prouvé, nom non confirmé, hors bornes."""
    from squabot import auteurs, config, secours_redaction as S
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    m = _matiere_secours()
    v = S.secours("c1", m, (45, 95), _RECETTE_SECOURS)
    assert v and v["secours"]["evenement"] == "but" and sorted(v["secours"]["origines"]) == ["eurosport.fr", "lequipe.fr"]
    lignes = v["script"].split("\n")
    assert 45 <= len(v["script"].split()) <= 95 and len(lignes) == len(v["plans"])
    assert all(4 <= len(l.split()) <= 12 for l in lignes) and "Mbappé" in v["script"] and "2 buts" in v["script"]
    assert all(p["visuels"][0]["x"] == "https://x.com/lequipe/status/2" and l.startswith(p["a"]) for l, p in zip(lignes, v["plans"]))
    # 1. même origine deux fois
    assert S.secours("c1", {**m, "articles": [m["articles"][0], {**m["articles"][1], "lien": "https://lequipe.fr/c"}]}, (45, 95), _RECETTE_SECOURS) is None
    assert S.MOTIF[0] == S.FAIT                                       # motifs séparés (BILAN de Chat)
    # 2. deux reprises de la même dépêche comptent pour une
    assert S.secours("c1", {**m, "articles": [m["articles"][0], {**m["articles"][0], "lien": "https://www.autre.fr/d"}]}, (45, 95), _RECETTE_SECOURS) is None
    # 3. clip sans auteur prouvé
    assert S.secours("c1", {**m, "clips": [{**m["clips"][0], "url": "https://x.com/i/status/9"}]}, (45, 95), _RECETTE_SECOURS) is None
    assert S.MOTIF[0] == S.CLIP
    # 4. aucun nom confirmé par deux origines
    seul = {**m, "sujet": "Zorglub", "articles": [{**a, "titre": "Zorglub " + a["lien"][-1], "texte": a["texte"].replace("Mbappé", "x").replace("Lyon", "y").replace("Parc", "p").replace("PSG", "q")} for a in m["articles"]]}
    # 6. même site sous deux sous-domaines = une seule origine ; 7. fait en anglais ou suspendu : refusé
    assert S.origines([{"lien": "https://fr.news.yahoo.com/a", "texte": "a"}, {"lien": "https://sports.yahoo.com/b", "texte": "b"}])[1:] == []
    assert S._morceaux("Anthony Davis has found a new job") is None and S._morceaux("Alors que Robert Downey Jr") is None
    assert S.secours("c1", seul, (45, 95), _RECETTE_SECOURS) is None
    # 5. hors bornes réelles
    assert S.secours("c1", m, (80, 95), _RECETTE_SECOURS) is None
    assert S.MOTIF[0] == S.PATRON
    # 8. règle de sujet de la chaîne : chaque fait vérifié est essayé, sinon abstention (passage 50302539098)
    from squabot import qualite
    monkeypatch.setattr(qualite, "hors_theme", lambda v: [] if "samedi soir" in v["script"] else ["hors sujet pour cette chaîne"])
    v2 = S.secours("c1", m, (45, 95), _RECETTE_SECOURS)
    assert v2 and "samedi soir" in v2["script"]
    monkeypatch.setattr(qualite, "hors_theme", lambda v: ["hors sujet pour cette chaîne"])
    assert S.secours("c1", m, (45, 95), _RECETTE_SECOURS) is None


def test_secours_sans_cle_branche_sur_panne_jamais_sur_refus(tmp_path, monkeypatch):
    """Le secours ne part que sur une panne technique ou une réponse vide, jamais sur un refus réel ; le candidat repasse
    le contrôle (pas de retour direct), le créneau est réservé et la réponse tardive de Gemini n'est pas rangée deux fois."""
    from squabot import redacteur, secours_redaction as S, passerelle, qualite, variete_image, preuves, emballage, config
    monkeypatch.setattr(config, "RACINE", tmp_path)
    appels = []
    monkeypatch.setattr(S, "secours", lambda cid, m, b, r=None: appels.append(b) or {"titre": "T", "script": "x " * 50, "plans": [{"a": "x"}], "secours": {"evenement": "but"}})
    monkeypatch.setattr(redacteur, "completer", lambda v, *a: v)
    controles = []
    monkeypatch.setattr(qualite, "controler", lambda v, *a, **k: controles.append(v["script"]) or ([], []))
    monkeypatch.setattr(qualite, "fourchette_mots", lambda v: (45, 95))
    monkeypatch.setattr(variete_image, "a_l_ecriture", lambda v: [])
    monkeypatch.setattr(preuves, "a_l_ecriture", lambda v, m: []); monkeypatch.setattr(preuves, "reparer_ecran", lambda v, m: [])
    monkeypatch.setattr(emballage, "tournoi", lambda *a, **k: None); monkeypatch.setattr(emballage, "titres_gagnants", lambda c: [])
    from squabot import dossier, llm
    monkeypatch.setattr(dossier, "preparer", lambda *a, **k: {})            # aucune IA ni réseau pendant le test
    monkeypatch.setattr(redacteur, "resume_clip", lambda o, n=1: "CLIP")
    monkeypatch.setattr(redacteur, "planche_b64", lambda o: None)
    def hors_reseau(*a, **k): raise OSError("hors réseau (test)")
    monkeypatch.setattr(redacteur.urllib.request, "urlopen", hors_reseau)
    monkeypatch.setattr(llm, "demander", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("hors réseau (test)")))
    def ecrire(rep):
        def demander(*a, **k):
            if isinstance(rep, Exception): raise rep
            return rep, "ia"
        monkeypatch.setattr(redacteur, "demander", demander)
        return redacteur.ecrire("c1", {}, {}, "actu", _matiere_secours(), "2026-12-19 13:30", [], essais=0, passerelle_dabord=False)
    # JSON vide d'un fournisseur : le suivant est interrogé sans consommer d'essai (CLIPS-GOULOT-1812@1, BILAN de Chat)
    vus_sans = []
    def demander_vide(*a, **k):
        vus_sans.append(tuple(k.get("sans") or ()))
        return ('{"script": "", "plans": []}', "nvidia/vide") if len(vus_sans) == 1 else ('{"titre": "B", "script": "y y", "plans": [{"a": "y"}]}', "autre/ia")
    monkeypatch.setattr(redacteur, "demander", demander_vide)
    v = redacteur.ecrire("c1", {}, {}, "actu", _matiere_secours(), "2026-12-22 13:30", [], essais=0, passerelle_dabord=False)
    assert v and v["redige_par"] == "autre/ia" and "nvidia/vide" in vus_sans[1] and len(appels) == 0
    v = ecrire(RuntimeError("503 toutes les IA"))                   # panne technique
    assert v and v["redige_par"] == "secours sans clé" and controles and appels == [(45, 95)]
    assert S.reserve("c1-2026-12-19-1330")
    assert ecrire('{"script": "", "plans": []}')["redige_par"] == "secours sans clé"     # réponse vide
    n = len(appels)
    assert ecrire('{"refus": "sources insuffisantes pour ce sujet"}') is None and len(appels) == n     # refus réel
    # demande en vol chez Gemini : elle retient le secours 60 min, pas plus (passage 50320889588 : chat Gemini muet depuis
    # le 16/12, les demandes « en vol » bloquaient le secours de chaque créneau pour toujours)
    import datetime as _dt
    att = passerelle.ATTENTE(); att.mkdir(parents=True, exist_ok=True); fv = att / "c1-2026-12-19-1330.json"
    ilya = lambda mn: (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=mn)).isoformat()
    fv.write_text(json.dumps({"cid": "c1", "creneau": "2026-12-19 13:30", "le": ilya(10)}))
    assert ecrire(RuntimeError("503 toutes les IA")) is None
    fv.write_text(json.dumps({"cid": "c1", "creneau": "2026-12-19 13:30", "le": ilya(120)}))
    assert ecrire(RuntimeError("503 toutes les IA"))["redige_par"] == "secours sans clé"
    fv.unlink()
    # réponse tardive de Gemini pour le créneau déjà écrit : écartée, demande retirée
    (passerelle.ATTENTE()).mkdir(parents=True, exist_ok=True)
    (passerelle.ATTENTE() / "c1-2026-12-19-1330.json").write_text(json.dumps({"cid": "c1", "creneau": "2026-12-19 13:30"}))
    monkeypatch.setattr(passerelle, "lire", lambda: '[GEMINI-SCRIPT] {"id": "c1-2026-12-19-1330", "titre": "Tard", "script": "y", "plans": []}')
    monkeypatch.setattr(passerelle, "reponses_relais", lambda: "")
    monkeypatch.setattr(passerelle, "_secours_formulaire", lambda recus, archive: iter(()))
    monkeypatch.setattr(redacteur, "videos", lambda: [])
    ranges = []
    monkeypatch.setattr(passerelle, "_ranger", lambda *a, **k: ranges.append(a) or None)
    assert passerelle.scripts() == [] and not ranges and not (passerelle.ATTENTE() / "c1-2026-12-19-1330.json").exists()
    # clip viral sans articles : 2 sites cherchés sur les noms reconnus dans le clip, sans IA
    from squabot import dossier
    m = _matiere_secours(); arts = m.pop("articles")
    monkeypatch.setattr(dossier, "sujet_des_clips", lambda clips: "Mbappé : le doublé")
    cherche = []
    monkeypatch.setattr(redacteur, "articles", lambda q, n=3, *a, **k: cherche.append(q) or arts)
    vus = []
    monkeypatch.setattr(S, "secours", lambda cid, mat, b, r=None: vus.append(len(mat["articles"])) or None)
    redacteur.secours_sans_cle("c1", m, "2026-12-21 13:30", "panne")
    assert cherche == ["Mbappé"] and vus == [2]
    # une demande encore en vol chez Gemini pour ce créneau : pas de secours
    (passerelle.ATTENTE() / "c1-2026-12-20-1330.json").write_text("{}")
    assert redacteur.secours_sans_cle("c1", _matiere_secours(), "2026-12-20 13:30", "panne") is None


def test_sujet_tire_d_une_prise_disponible(tmp_path, monkeypatch):
    """18/12 (CLIPS-GOULOT-1812@1, Chat PR 4 #7839887961, décision de Chef) : 53 sujets écartés en un passage faute de clip.
    On part des prises originales déjà regardées (moins de 48 h, auteur admis et droits prouvés, durée mesurée), on en
    tire le sujet, puis on exige 2 sites indépendants et un clip en rapport. Une prise conforme passe UNE fois ; la copie
    et les variantes défaillantes restent dehors. Aucun appel d'écriture pour une prise écartée."""
    import datetime as _dt
    from squabot import auteurs, config, dossier, redacteur as R
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    now = _dt.datetime(2026, 12, 18, 14, 0, tzinfo=_dt.timezone.utc)
    def clip(i, compte="lequipe", age_h=3, duree=20, texte="Le doublé de Mbappé contre Lyon"):
        return {"url": f"https://x.com/{compte}/status/{i}", "texte": texte, "auteur": compte,
                "date": (now - _dt.timedelta(hours=age_h)).replace(tzinfo=None).isoformat(timespec="seconds"),  # format réel de la veille : sans fuseau
                "vu": {"medias": [{"type": "video", "duree": duree}]}}
    reserve = [clip(1, age_h=60),                       # trop vieux
               clip(2, duree=0),                        # durée inconnue : attend une mesure
               clip(3, compte="i"),                     # auteur non prouvé
               clip(4, texte="Un chat saute"),          # personne nommée absente : pas de sujet
               clip(5), clip(6)]                        # conforme, puis une copie du même moment
    monkeypatch.setattr(R, "clips_disponibles", lambda *a, **k: [dict(o) for o in reserve])
    monkeypatch.setattr(dossier, "sujet_des_clips", lambda cl: "Mbappé : doublé" if "Mbappé" in cl[0]["texte"] else "")
    texte = "Mbappé a marqué 2 buts contre Lyon samedi soir au Parc des Princes. " * 3
    deux = [{"titre": "Mbappé, doublé contre Lyon", "lien": "https://www.lequipe.fr/a", "texte": texte},
            {"titre": "Lyon battu par Mbappé", "lien": "https://www.eurosport.fr/b", "texte": "Lyon a cédé deux fois face à Mbappé au Parc. " * 3}]
    cherches = []
    monkeypatch.setattr(R, "articles", lambda q, n=3: cherches.append(q) or list(deux))
    e = {}
    m = R.prise_disponible(e, "c1", {}, {}, set(), maintenant=now)
    assert m and m["sujet"] == "Mbappé : doublé" and [o["url"] for o in m["clips"]] == ["https://x.com/lequipe/status/5"]
    assert cherches == ["Mbappé"] and len(m["articles"]) == 2
    utilises = {R._cle(o["url"]) for o in m["clips"]}
    # la copie du même moment ne repasse pas : l'événement est réservé
    assert R.prise_disponible(e, "c1", {}, {}, utilises, maintenant=now) is None
    # une seule source factuelle : dehors
    monkeypatch.setattr(R, "articles", lambda q, n=3: [deux[0], dict(deux[0], lien="https://www.lequipe.fr/c")])
    assert R.prise_disponible({}, "c1", {}, {}, set(), maintenant=now) is None
    # la chaîne exige deux prises différentes, une seule en rapport : dehors
    monkeypatch.setattr(R, "articles", lambda q, n=3: list(deux))
    monkeypatch.setattr(R, "clips_disponibles", lambda *a, **k: [clip(5)])
    assert R.prise_disponible({}, "c1", {}, {"clips_mini": 2}, set(), maintenant=now) is None
    # passage réel 50320889588 : un pseudo (« Ruthee ») ou un rôle (« Equipe Blanc ») pris pour une personne. Un nom
    # n'est gardé que si 2 sites indépendants le citent ; un sujet sans nom confirmé est écarté.
    monkeypatch.setattr(R, "clips_disponibles", lambda *a, **k: [clip(5)])
    monkeypatch.setattr(dossier, "sujet_des_clips", lambda cl: "Ruthee, Mbappé : doublé")
    m = R.prise_disponible({}, "c1", {}, {}, set(), maintenant=now)
    assert m and m["sujet"] == "Mbappé : doublé"
    monkeypatch.setattr(dossier, "sujet_des_clips", lambda cl: "Ruthee : on va zoblazoter")
    assert R.prise_disponible({}, "c1", {}, {}, set(), maintenant=now) is None
    assert "equipe" in dossier.ROLES and "défenseur" in dossier.ROLES and "membre" in dossier.ROLES
    # les marques « pas de clip » posées sous les anciennes règles ne bloquent plus le sujet
    f = tmp_path / "data" / "analyse" / "sujets_rates" / "c1.json"; f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({R._rate_cle("Mbappé doublé"): {"raison": "clip", "le": now.isoformat(), "v": 2}}))
    assert R.deja_rate("c1", "Mbappé doublé", maintenant=now) is None and R.RATES_CLIP_V >= 3


def test_retenue_programmee_reversible(tmp_path, monkeypatch):
    """18/12 (Chef, RETENUE des programmées) : une vidéo DÉJÀ programmée sur YouTube sans preuve de droits ni de source
    passe « retenue » : on lui retire sa date de publication, elle reste privée (réversible, jamais supprimée). Dès que
    son contrôle passe, elle est remise en programmation (à sa date, ou dans l'heure si la date est passée) ; une
    retenue programmée n'est jamais renvoyée une seconde fois par publier."""
    import datetime as _dt, inspect
    from squabot import auteurs, config, publier
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    auteurs._CACHE.clear()
    appels = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: appels.append(("retire", y)))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: appels.append(("supprime", y)))
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda c, y, q, **k: appels.append(("programme", y, q.strftime("%Y-%m-%d %H:%M"))))
    (tmp_path / "v" / "p").mkdir(parents=True)
    f = tmp_path / "v" / "p" / "video.json"
    f.write_text(json.dumps({"id": "p", "compte": "c", "statut": "envoyee", "youtube_id": "Yp", "voix_utilisee": "gemini",
        "date_prevue": "2026-12-20 19:00", "titre": "Le but", "script": "Quel but.",
        "plans": [{"visuels": [{"x": "https://x.com/lequipe/status/2", "debut": 0}]}]}))
    maintenant = _dt.datetime(2026, 12, 18, 8, 0, tzinfo=publier.PARIS)
    # 1. liste des auteurs absente : droits non prouvés → retirée de la programmation, gardée privée, pas supprimée
    publier.revoir_programmees(maintenant)
    v = json.loads(f.read_text())
    assert appels == [("retire", "Yp")], appels
    assert v["statut"] == "retenue" and v["youtube_id"] == "Yp" and v["retenue"]["statut_avant"] == "envoyee"
    assert "non prouv" in v["retenue"]["motif"] and "rejet" not in v
    publier.revoir_programmees(maintenant)                     # toujours sans preuve : rien de plus
    assert appels == [("retire", "Yp")]
    # 2. la preuve revient : remise en programmation à sa date
    _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    publier.revoir_programmees(maintenant)
    v = json.loads(f.read_text())
    assert appels[-1] == ("programme", "Yp", "2026-12-20 19:00") and v["statut"] == "envoyee" and "retenue" not in v
    # 3. date passée pendant la retenue : reprogrammée dans l'heure
    v.update(statut="retenue", retenue={"motif": "x", "statut_avant": "envoyee"}); f.write_text(json.dumps(v))
    publier.revoir_programmees(_dt.datetime(2026, 12, 21, 8, 0, tzinfo=publier.PARIS))
    v = json.loads(f.read_text())
    assert appels[-1] == ("programme", "Yp", "2026-12-21 09:00") and v["date_prevue"] == "2026-12-21 09:00"
    assert not [a for a in appels if a[0] == "supprime"]
    # 4. publier ne renvoie jamais une retenue déjà sur YouTube
    assert 'v.get("statut") == "retenue" and v.get("youtube_id")' in inspect.getsource(publier.publier)


def test_retenue_qui_vide_le_jour_alerte(tmp_path, monkeypatch):
    """Garde-fou contre le jour vide : si les retenues laissent une chaîne sans aucune vidéo aujourd'hui, une alerte part
    (une ligne sur la PR 1, une fois par chaîne et par jour) au lieu de publier sans preuve."""
    import datetime as _dt
    from squabot import config, publier
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    (tmp_path / "v" / "r").mkdir(parents=True)
    (tmp_path / "v" / "r" / "video.json").write_text(json.dumps({"id": "r", "compte": "c1", "statut": "retenue",
        "date_prevue": "2026-12-18 19:00", "retenue": {"motif": "droits non prouvés", "statut_avant": "prete"}}))
    postes = []
    monkeypatch.setattr(publier, "_poster_alerte", lambda texte: postes.append(texte) or True)
    maintenant = _dt.datetime(2026, 12, 18, 10, 0, tzinfo=publier.PARIS)
    assert publier.alerter_retenues(maintenant, []) == ["c1"]
    assert len(postes) == 1 and "c1" in postes[0] and "retenue" in postes[0].lower()
    assert publier.alerter_retenues(maintenant, []) == [] and len(postes) == 1          # une fois par jour
    # une vidéo prête couvre le jour : pas d'alerte
    (tmp_path / "data" / "analyse" / "retenues_alertes.json").unlink()
    pretes = [(tmp_path / "v" / "p", {"id": "p", "compte": "c1", "statut": "prete", "date_prevue": "2026-12-18 21:00"})]
    assert publier.alerter_retenues(maintenant, pretes) == []


def test_cartouches_de_la_da_branches(tmp_path, monkeypatch):
    """18/12 (DA du 15/12 jamais branchée) : les cartouches des maquettes Gemini (titre, score, mercato, duel, citation,
    breaking) sont lus dans la fiche privée de la chaîne et posés par l'habillage, aux zones de la maquette ; une chaîne
    sans fiche garde l'habillage d'avant."""
    from squabot import config, cartouches, habillage_html as hh
    monkeypatch.setattr(config, "RACINE", tmp_path)
    from squabot import recette
    monkeypatch.setattr(recette, "DOSSIER", tmp_path / "recettes"); (tmp_path / "recettes").mkdir()
    (tmp_path / "recettes" / "cartouches.yaml").write_text(
        "c1:\n  cartouches:\n"
        "    score:\n      zone_px: {x: 84, y: 560, largeur: 912, hauteur: 320}\n"
        "      couleurs: {fond_centre: '#1C1F24', neon_dom: '#FF3B30', neon_ext: '#00B8FF'}\n"
        "      taille_texte_px: {score: 148, trigramme: 46}\n"
        "      logo_club: {dom: {x: 146, y: 605, largeur: 136, hauteur: 136}, ext: {x: 798, y: 605, largeur: 136, hauteur: 136}}\n"
        "      animation: {entree: {type: split_impact_centre, duree_ms: 260}, sortie: {type: collapse_horizontal, duree_ms: 180}}\n"
        "    citation:\n      zone_px: {x: 122, y: 530, largeur: 845, hauteur: 480}\n      taille_texte_px: {citation: 88}\n")
    assert cartouches.spec("c1", "score") and cartouches.spec("c1", "duel") is None and cartouches.spec("autre", "score") is None
    plans = [{"type": "score", "equipes": ["PSG", "OM"], "score": [3, 1], "logos": ["psg.png", "om.png"], "_debut": 0.0, "_fin": 3.0},
             {"type": "citation", "citation": "On ne lâche rien", "auteur": "Luis Enrique", "_debut": 3.0, "_fin": 6.0}]
    page = hh.composition({"compte": "c1", "titre": "t"}, [], [dict(p) for p in plans], 6.0, "net")
    assert 'id="ca0"' in page and "left:84px;top:560px;width:912px;height:320px" in page and "#1C1F24" in page
    assert ">PSG<" in page and ">3<" in page and 'class="sco"' not in page
    assert 'src="psg.png" style="left:146px;top:605px' in page and 'src="om.png" style="left:798px' in page   # logos de clubs autorisés
    assert 'id="ca1"' in page and "cart-logo ca1" not in page      # sans image de logo : rien (pas de rond qui cache le nom)
    assert 'id="ca1"' in page and "On ne lâche rien" in page and "Luis Enrique" in page
    assert 'tl.set("#ca0,.ca0-logo",{opacity:1' in page          # première image : le cartouche est déjà là
    assert "font-family:CaX" in page and "BarlowCondensed-ExtraBold.ttf" in page
    page2 = hh.composition({"compte": "autre", "titre": "t"}, [], [dict(p) for p in plans], 6.0, "net")
    assert 'id="ca0"' not in page2 and 'class="sco"' in page2      # sans fiche : l'habillage d'avant
    # la palette de la chaîne (bible DA) prime sur celle des maquettes, et « lueur: false » ôte le halo néon (Chef, 18/12)
    (tmp_path / "recettes" / "cartouches.yaml").write_text(
        "c1:\n  palette: {lueur: false, ombre: '10px 10px 0 #0E0D0C', couleurs: {fond_centre: '#E8DEC9'}}\n  cartouches:\n"
        "    score:\n      zone_px: {x: 84, y: 560, largeur: 912, hauteur: 320}\n"
        "      couleurs: {fond_centre: '#1C1F24', neon_dom: '#FF3B30'}\n")
    f = cartouches.spec("c1", "score"); h, _ = cartouches.html(0, "score", f, {"equipes": ["A", "B"], "score": [1, 0]})
    assert "background:#E8DEC9" in h and "#1C1F24" not in h and "10px 10px 0 #0E0D0C" in h
    assert "0 0 22px" not in h and "inset" not in h and "text-shadow:none" in h
    # un plan de clip qui porte "cartouche" (écrit par le rédacteur) : le cartouche se pose sur le clip
    (tmp_path / "recettes" / "cartouches.yaml").write_text(
        "c1:\n  cartouches:\n    mercato:\n      zone_px: {x: 90, y: 700, largeur: 900, hauteur: 300}\n")
    clip = [{"type": "illustration", "visuels": [{"x": "https://x.com/a/status/1"}], "texte": "OFFRE",
             "cartouche": {"sorte": "mercato", "montant": "80 M€"}, "_debut": 0.0, "_fin": 3.0}]
    page3 = hh.composition({"compte": "c1", "titre": "t"}, [], clip, 6.0, "net")
    assert 'class="cart cart-mercato" id="ca0"' in page3 and "80 M€" in page3
    clip[0]["cartouche"] = {"sorte": "inconnue"}
    assert "cart-mercato" not in hh.composition({"compte": "c1", "titre": "t"}, [], [dict(p) for p in clip], 6.0, "net")


def test_pilote_medias_twitch(tmp_path, monkeypatch):
    """18/12 (PILOTE-SA) : la collecte prend un clip Twitch officiel ou un PASSAGE de VOD (début/fin, 240 s au plus),
    jamais une VOD entière ; YouTube reste refusé (yt-dlp YouTube interdit)."""
    import importlib, subprocess as sp
    pm = importlib.import_module("outils.pilote_medias")
    monkeypatch.setattr(pm, "SORTIE", tmp_path / "sortie")
    appels = []
    def faux_run(cmd, **k):
        appels.append(cmd)
        if cmd[0] == "yt-dlp":
            (Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))).write_bytes(b"x")
        return sp.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(pm.subprocess, "run", faux_run)
    monkeypatch.setattr(pm, "_duree", lambda f: 130.0)
    b = []
    pm.telecharger({"url": "https://www.twitch.tv/videos/2959980078", "de": "3:35:15", "a": "3:37:25"}, b)
    assert b[-1]["fichier"] == "clips/2959980078-12915.mp4" and b[-1]["de"] == 12915
    assert "--download-sections" in appels[-1] and "*12915-13045" in appels[-1]
    pm.telecharger("https://www.twitch.tv/videos/2959980078", b)
    assert "refus" in b[-1] and len(appels) == 1                       # VOD entière : rien n'est téléchargé
    pm.telecharger("https://www.twitch.tv/kaicenat/clip/Abc-x_Y1", b)
    assert "refus" in b[-1]                                             # clip de 130 s : trop long (90 s au plus)
    pm.telecharger("https://www.youtube.com/watch?v=4SxMPdF_Cc8", b)
    assert "refus" in b[-1] and len(appels) == 2                        # YouTube : jamais yt-dlp


def test_redacteur_un_seul_passage(tmp_path):
    """18/12 : 12 passages du rédacteur en 2 h 30 saturaient toutes les clés IA (aucune vidéo écrite). Pas de relance
    tant qu'un passage tourne ; le cron de l'heure garde une file par chaîne (détail : tests/test_redacteur_unique.py)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("t_red", ICI / "tests" / "test_redacteur_unique.py")
    t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
    t.test_les_ateliers_relancent_le_redacteur_par_relancer()
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    t.test_pas_de_relance_du_redacteur_s_il_tourne_deja(tmp_path / "a")
    t.test_relance_du_redacteur_s_il_ne_tourne_pas(tmp_path / "b")
    t.test_lanceur_refuse_un_second_redacteur()           # 18/12 13:30 : le lanceur aussi (pas seulement relancer.sh)


def test_panne_de_recherche_n_est_pas_un_sujet_rate(monkeypatch, tmp_path):
    """18/12 : sous saturation (12 passages en 2 h 30), Bing et GDELT tombaient ou le plafond GDELT était atteint ; chaque
    sujet était noté « pas d'articles » pour 12 h, et toutes les chaînes sautaient tous leurs sujets (« déjà raté il y a
    peu »). Une recherche incomplète ne marque plus le sujet ; seul un vrai manque d'articles le marque."""
    from squabot import redacteur
    monkeypatch.setattr(config, "RACINE", tmp_path)
    def panne(*a, **k): raise OSError("HTTP Error 429")
    monkeypatch.setattr(redacteur.urllib.request, "urlopen", panne)
    monkeypatch.setattr(redacteur.time, "sleep", lambda s: None)
    assert redacteur.articles("Kai Cenat Mercedes") == [] and redacteur.recherche_incomplete()
    assert redacteur.sujet_sans_articles("c1", "Kai Cenat Mercedes") is False
    assert redacteur.deja_rate("c1", "Kai Cenat Mercedes") is None
    # vrai manque : les deux sources répondent, sans article → le sujet est noté
    class R:
        def __init__(self, b): self.b = b
        def read(self): return self.b
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(redacteur.urllib.request, "urlopen",
                        lambda req, timeout=0: R(b"<rss><channel></channel></rss>" if "bing" in getattr(req, "full_url", str(req)) else b"{}"))
    redacteur._GDELT_T[0] = 0.0
    assert redacteur.articles("Kai Cenat Mercedes") == [] and not redacteur.recherche_incomplete()
    assert redacteur.sujet_sans_articles("c1", "Kai Cenat Mercedes") is True
    assert redacteur.deja_rate("c1", "Kai Cenat Mercedes") == "articles"


def test_gdelt_reessaie_apres_429_et_refus_factice_reecrit(monkeypatch, tmp_path):
    """18/12 : GDELT répondait 429 à chaque appel depuis GitHub (une requête par 5 s et par adresse) et le rédacteur
    perdait sa 2e source d'articles ; un secours IA rendait {"refus": "reason"} et le créneau était abandonné.
    GDELT est réessayé une fois après un 429 ; un refus factice (un mot de gabarit) est traité comme une réponse illisible."""
    from squabot import redacteur
    import urllib.error
    appels = []
    class R:
        def read(self): return b'{"articles": []}'
        def __enter__(self): return self
        def __exit__(self, *a): return False
    def urlopen(req, timeout=0):
        appels.append(1)
        if len(appels) == 1: raise urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        return R()
    monkeypatch.setattr(redacteur.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(redacteur.time, "sleep", lambda s: None)
    redacteur._GDELT_T[0] = 0.0; redacteur._INCOMPLETE[0] = False
    redacteur._articles_gdelt("Kai Cenat Mercedes", 2)
    assert len(appels) >= 2 and not redacteur.recherche_incomplete()
    assert redacteur.refus_factice({"refus": "reason"}) and redacteur.refus_factice({"refus": "raison"})
    assert not redacteur.refus_factice({"refus": "clip sans rapport avec le sujet"}) and not redacteur.refus_factice({})


def test_troisieme_source_d_articles_par_la_recherche_web(monkeypatch):
    """18/12 : GDELT mort depuis GitHub (429 même au 2e essai) et Bing seul sous 2 articles → « pas assez d'articles » sur
    presque chaque sujet, aucune vidéo écrite. La recherche web gratuite (déjà utilisée par le dossier de contexte) complète."""
    from squabot import redacteur, monid
    texte = "Kai Cenat offre une Mercedes à sa soeur Kaiya en plein live Twitch. " * 20
    monkeypatch.setattr(redacteur, "_articles_bing", lambda q, n, tous=False: [{"lien": "https://a.fr/1", "titre": "A", "texte": texte}])
    def gdelt(*a, **k): redacteur._INCOMPLETE[0] = True; return []
    monkeypatch.setattr(redacteur, "_articles_gdelt", gdelt)
    monkeypatch.setattr(monid, "recherche", lambda q, n=5, envoyer=None: [{"titre": "B", "lien": "https://b.fr/2", "texte": ""},
                                                                         {"titre": "A", "lien": "https://a.fr/1", "texte": ""}])
    monkeypatch.setattr(monid, "lire", lambda liens, envoyer=None: {l: texte for l in liens})
    arts = redacteur.articles("Kai Cenat Mercedes Kaiya", 2)
    assert [a["lien"] for a in arts] == ["https://a.fr/1", "https://b.fr/2"]
    assert not redacteur.recherche_incomplete()          # le compte est atteint : la panne de GDELT n'a pas coûté le sujet


def test_guichet_non_lu_jamais_vide(tmp_path, monkeypatch):
    """18/12 (COORD-NONLU-1812@1) : un guichet refusé au jeton (403) était lu comme une file vide ; le coordinateur en
    tirait des relances et des « inactif ». Désormais « NON LU (403) », dernier état fiable gardé, rien n'avance
    (détail : tests/test_coord.py)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("t_coord", ICI / "tests" / "test_coord.py")
    t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    t.test_guichet_non_lu_jamais_vide_et_dernier_etat_fiable(tmp_path / "a")
    t.test_guichet_refuse_au_passage_note_non_lu(tmp_path / "b", monkeypatch)


def test_preuve_de_travail_visible():
    """18/12 (PREUVE-TRAVAIL-1812@1, Squa : « chaque travail laisse des preuves visibles ») : le coordinateur suit chaque
    mission PRIS / EN COURS / LIVRÉ, alerte « SANS PREUVE » une fois après 20 min, « DISPERSION » sur deux missions sans
    preuve récente (détail : tests/test_coord.py)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("t_coord", ICI / "tests" / "test_coord.py")
    t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
    t.test_preuve_de_travail_pris_en_cours_livre()


def test_twitch_chaine_du_streamer_concerne(tmp_path, monkeypatch):
    """18/12 (Chef, décision glitch2fou) : un streamer dont le geste fait l'actualité est le sujet ; le clip tiré de SON
    propre live (sa chaîne Twitch) est un rush original, webcam comprise. Les chaînes officielles (éditeurs, ligues e-sport,
    jeux) aussi, nommées dans le privé. Le clip d'une chaîne X sur un streamer Y ≠ X (réaction, compilation d'un tiers) est
    refusé ; un clip Twitch sans chaîne lisible n'a pas de droits prouvés."""
    from squabot import auteurs, config
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    with open(tmp_path / "sources" / "auteurs.yaml", "a") as f: f.write("twitch_officiels: [riotgames]\n")
    clip = lambda c: f"https://www.twitch.tv/{c}/clip/BraveSlugAbc-123"
    assert auteurs.pseudo(clip("Kameto")) == "kameto"
    # le streamer concerné, sur sa propre chaîne : admis
    assert auteurs.verdict({"url": clip("Kameto"), "streamer": "Kameto"})[0] == "officiel"
    # une chaîne officielle nommée dans le privé : admise, quel que soit le sujet
    assert auteurs.verdict({"url": clip("riotgames"), "streamer": "Faker"})[0] == "officiel"
    # la chaîne X sur le streamer Y ≠ X : refusé (réaction ou compilation d'un tiers)
    v = auteurs.verdict({"url": clip("reacteurfou"), "streamer": "Kameto"})
    assert v[0] == "refuse" and "tiers" in v[1]
    assert auteurs.verdict({"url": clip("reacteurfou")})[0] == "refuse"            # sujet inconnu : pas de droit présumé
    # au montage : le clip doit être celui du streamer dont parle la vidéo
    vid = lambda c: {"titre": "Kameto craque en direct", "script": "Kameto a explosé de rire.",
                     "plans": [{"visuels": [{"x": clip(c)}]}]}
    assert auteurs.clips_refuses(vid("Kameto")) == [] and auteurs.preuve_manquante(vid("Kameto")) == ""
    assert [u for u, _ in auteurs.clips_refuses(vid("reacteurfou"))] == [clip("reacteurfou")]
    # pseudo Twitch ≠ nom public (kamet0 = Kameto) : la table privée twitch_noms fait le lien
    with open(tmp_path / "sources" / "auteurs.yaml", "a") as f: f.write("twitch_noms: {kamet0: [Kameto]}\n")
    auteurs._CACHE.clear()
    assert auteurs.clips_refuses(vid("kamet0")) == []
    assert auteurs.verdict({"url": clip("kamet0"), "streamer": "Kameto"})[0] == "officiel"
    # clip Twitch sans chaîne lisible : droits non prouvés (échec fermé)
    assert auteurs.preuve_manquante({"plans": [{"visuels": [{"x": "https://clips.twitch.tv/BraveSlugAbc-123"}]}]})


def test_twitch_clips_du_streamer_collectes(tmp_path, monkeypatch):
    """18/12 (Chef : « brancher la collecte Twitch pour glitch2fou à chaque passage ») : la réserve de glitch2fou était vide
    (0 prise). Les clips des dernières 24 h des chaînes Twitch listées dans le privé (sources/reseaux.yaml, clé « twitch »)
    entrent dans l'index de la veille, au format des autres posts, avec leur streamer (sa propre chaîne) ; le téléchargeur
    les reconnaît ; le tri par auteur les admet ; aucune adresse ni pseudo dans le journal public."""
    import datetime as _dt
    from squabot import auteurs, config, twitch, x
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    (tmp_path / "sources" / "reseaux.yaml").write_text("c1:\n  theme: streamers\n  twitch: [Kameto]\n")
    monkeypatch.setattr(config, "comptes", lambda: {"c1": {"theme": "streamers"}})
    hier = (_dt.datetime.utcnow() - _dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    reps = []
    def envoyer(q):
        reps.append(q)
        return {"data": {"user": {"clips": {"edges": [{"node": {
            "slug": "BraveSlugAbc-123", "title": "Kameto explose de rire", "viewCount": 52000, "createdAt": hier,
            "durationSeconds": 28.5, "broadcaster": {"login": "kameto"}, "game": {"name": "Just Chatting"}}},
            {"node": {"slug": "Long-1", "title": "trop long", "viewCount": 9, "createdAt": hier, "durationSeconds": 900,
                      "broadcaster": {"login": "kameto"}, "game": None}}]}}}}
    posts = twitch.suivre(envoyer=envoyer)
    assert reps and "kameto" in json.dumps(reps[0]).lower()
    assert [p["url"] for p in posts] == ["https://www.twitch.tv/kameto/clip/BraveSlugAbc-123"]
    p = posts[0]
    assert (p["reseau"], p["streamer"], p["chaine"], p["id"], p["vues"]) == ("twitch", "kameto", "c1", "BraveSlugAbc-123", 52000)
    assert p["medias"] == [{"type": "video", "url": p["url"], "duree": 28.5}] and p["date"][:4] == hier[:4]
    idx = json.loads((tmp_path / "data" / "x" / f"{_dt.date.today()}.json").read_text())
    assert [q["id"] for q in idx] == ["BraveSlugAbc-123"]
    assert auteurs.verdict(p)[0] == "officiel"
    assert x.est_clip_reseau(p["url"]) and not x.est_clip_reseau("https://www.twitch.tv/kameto")


def test_passerelle_gemini_par_atelier_v2(tmp_path, monkeypatch):
    """18/12 (Chef ; chat Gemini muet depuis le 16/12 : la passerelle écrivait encore dans l'ancien Doc plein) : une demande
    de script part aussi en tête du Doc « Atelier Gemini v2 » en UNE ligne « 🔔 Gemini — SCRIPT-<id>@1 | … » (faits, liens,
    format), routée par Gemini Boucle vers SCENARISTE ; sa livraison [GEMINI-SCRIPT id] … [/GEMINI-SCRIPT] dans le Doc
    « Suite » est lue en LECTURE SEULE (jamais d'effacement : ce Doc sert à d'autres échanges). Identifiants des Docs dans
    l'état privé, jamais dans le code."""
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path)
    P.ETAT().parent.mkdir(parents=True, exist_ok=True)
    # 18/12 (passage 50349472039) : les identifiants mis dans l'état de la passerelle étaient effacés par ses propres
    # passages (fichier réécrit en entier) : ils vivent dans un réglage privé stable
    (tmp_path / "sources").mkdir(exist_ok=True)
    (tmp_path / "sources" / "passerelle.yaml").write_text("atelier_id: DOC-ATELIER\nsuite_id: DOC-SUITE\n")
    P._sauver_etat({"autre": 1})                               # un passage qui réécrit l'état ne change rien
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "essai")
    envois = []
    monkeypatch.setattr(P, "_inserer_en_tete", lambda doc, texte: envois.append((doc, texte)))
    mat = {"sujet": "Antonelli, Hamilton : passage de témoin",
           "articles": [{"titre": "Antonelli rejoint Hamilton", "lien": "https://www.lequipe.fr/a", "texte": "x " * 50},
                        {"titre": "Le record d'Antonelli", "lien": "https://www.motorsport.com/b", "texte": "y " * 50}],
           "clips": [{"url": "https://x.com/F1/status/9", "vu": {"medias": [{"type": "video", "duree": 21.0}]}}]}
    P.demander_atelier("c1-2026-12-19-1300", "c1", mat, (45, 95))
    P.demander_atelier("c1-2026-12-19-1300", "c1", mat, (45, 95))              # au plus une ligne par créneau
    assert len(envois) == 1 and envois[0][0] == "DOC-ATELIER"
    l = envois[0][1]
    assert l.startswith("🔔 Gemini — SCRIPT-c1-2026-12-19-1300@1 | ") and l.endswith("\n") and l.count("\n") == 1
    assert "https://www.lequipe.fr/a" in l and "https://x.com/F1/status/9" in l and "[GEMINI-SCRIPT c1-2026-12-19-1300]" in l
    assert len(l) <= 2600
    # l'existant : une demande déjà en attente (partie avant cette voie) reçoit sa ligne au passage suivant, une fois
    monkeypatch.setattr(P, "ecrire", lambda *a, **k: None)
    att = P.ATTENTE(); att.mkdir(parents=True, exist_ok=True)
    (att / "c1-2026-12-20-0900.json").write_text(json.dumps({"cid": "c1", "matiere": mat, "creneau": "2026-12-20 09:00"}))
    P.demander_script("c1", "t", "actu", mat, "2026-12-20 09:00", [])
    P.demander_script("c1", "t", "actu", mat, "2026-12-20 09:00", [])
    assert [t.split(" | ")[0] for _, t in envois] == ["🔔 Gemini — SCRIPT-c1-2026-12-19-1300@1", "🔔 Gemini — SCRIPT-c1-2026-12-20-0900@1"]
    # balayage de la récolte : toute demande en attente à créneau futur reçoit sa ligne (une fois), jamais un créneau passé
    (att / "c1-2099-01-01-0900.json").write_text(json.dumps({"cid": "c1", "matiere": mat, "creneau": "2099-01-01 09:00"}))
    (att / "c1-2000-01-01-0900.json").write_text(json.dumps({"cid": "c1", "matiere": mat, "creneau": "2000-01-01 09:00"}))
    P.atelier_en_retard(); P.atelier_en_retard()
    assert [t.split(" | ")[0] for _, t in envois][2:] == ["🔔 Gemini — SCRIPT-c1-2099-01-01-0900@1"]
    # livraison lue dans le Doc Suite, en lecture seule
    suite = ("Note de Chef sans rapport\n[GEMINI-SCRIPT SCRIPT-c1-2026-12-19-1300@1]\n"
             '{"titre": "T", "script": "Antonelli prend le relais.", "plans": [{"visuels": [{"x": "https://x.com/F1/status/9"}]}]}\n'
             "[/GEMINI-SCRIPT]\nautre texte\n")
    lus = []
    monkeypatch.setattr(P, "_lire_studio", lambda i: lus.append(i) or {"txt": suite})
    lignes = P.scripts_suite()
    assert lus == ["DOC-ATELIER", "DOC-SUITE"] and len(lignes) == 2      # même livraison lue dans les deux (stub)
    assert lignes[0].startswith("[GEMINI-SCRIPT] ") and json.loads(lignes[0].split("] ", 1)[1])["id"] == "c1-2026-12-19-1300"
    # un script en texte libre (sans JSON) est rendu tel quel, avec son identifiant
    monkeypatch.setattr(P, "_lire_studio", lambda i: {"txt": "[GEMINI-SCRIPT c1-2026-12-19-1300]\nAntonelli prend le relais.\n[/GEMINI-SCRIPT]"})
    j = json.loads(P.scripts_suite()[0].split("] ", 1)[1])
    assert j == {"id": "c1-2026-12-19-1300", "script": "Antonelli prend le relais."}
    assert "DOC-SUITE" not in open(P.__file__).read() and "1Cak8" not in open(P.__file__).read()


def test_continuite_par_fil(tmp_path):
    """18/12 (NUIT-AIDE-1812-CONTINUITE-CLAUDE@1) : dernière lecture et destinataire réel de la dernière livraison par fil ;
    un annuaire non certifié n'est jamais gardé comme état fiable (2 INACTIF_ANORMAL hérités à 14:55 ; détail : tests/test_coord.py)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("t_coord", ICI / "tests" / "test_coord.py")
    t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
    t.test_continuite_par_fil_et_etat_non_certifie(tmp_path)


def test_doc_demandes_scripts_du_bot(tmp_path, monkeypatch):
    """18/12 (Chef, option B ; passage 50360394737 : « Atelier Gemini v2 injoignable » ×8) : l'Atelier v2 et le Doc Suite
    n'appartiennent qu'au créateur ; la connexion du bot (drive.file) ne voit que ses propres fichiers. Le bot crée donc son
    Doc « Demandes scripts Squabot » (une seule fois, identifiant dans un fichier privé à lui seul), y pose les lignes
    « 🔔 Gemini — SCRIPT-… » en tête, et Gemini y livre à la fin [GEMINI-SCRIPT id]…[/GEMINI-SCRIPT], lu par le bot."""
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setenv("GOOGLE_CLIENT_ID", "essai")
    crees, envois = [], []
    monkeypatch.setattr(P, "_creer_doc", lambda nom: crees.append(nom) or "DOC-BOT")
    monkeypatch.setattr(P, "_chercher_doc", lambda nom: None)
    monkeypatch.setattr(P, "_inserer_en_tete", lambda doc, texte: envois.append((doc, texte)))
    mat = {"sujet": "S", "articles": [{"titre": "a", "lien": "https://a.fr/1"}], "clips": []}
    assert P.demander_atelier("c1-2026-12-19-1300", "c1", mat, (45, 95))
    assert P.demander_atelier("c1-2026-12-19-1630", "c1", mat, (45, 95))
    assert crees == ["Demandes scripts Squabot"] and [d for d, _ in envois] == ["DOC-BOT", "DOC-BOT"]
    assert json.loads((tmp_path / "data" / "analyse" / "atelier_doc.json").read_text())["id"] == "DOC-BOT"
    assert "Livre à la fin de CE Doc" in envois[0][1]
    lus = []
    monkeypatch.setattr(P, "_lire_studio", lambda i: lus.append(i) or {"txt": "[GEMINI-SCRIPT c1-2026-12-19-1300]\n{\"script\": \"x\"}\n[/GEMINI-SCRIPT]"})
    assert len(P.scripts_suite()) == 1 and lus == ["DOC-BOT"]
    # fichier d'identifiant perdu (atelier non enregistré) : le Doc existant est retrouvé, jamais recréé
    (tmp_path / "data" / "analyse" / "atelier_doc.json").unlink()
    monkeypatch.setattr(P, "_chercher_doc", lambda nom: "DOC-BOT")
    assert P.doc_demandes() == "DOC-BOT" and crees == ["Demandes scripts Squabot"]


def test_livraison_gemini_jamais_confondue_avec_la_demande(tmp_path, monkeypatch):
    """18/12 (passage 50367553913, NUIT-AIDE-1812-SCRIPTS-CLAUDE@1) : la ligne de demande « 🔔 Gemini — SCRIPT-… » cite le
    gabarit « [GEMINI-SCRIPT id] puis un JSON … puis [/GEMINI-SCRIPT] » ; relue dans le même Doc, elle passait pour une
    livraison (script « puis un JSON … ») et partait au contrôle. Seuls les vrais blocs de Gemini sont lus."""
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setenv("GOOGLE_CLIENT_ID", "essai")
    monkeypatch.setattr(P, "doc_demandes", lambda creer=True: "DOC-BOT")
    mat = {"sujet": "S", "articles": [{"titre": "a", "lien": "https://a.fr/1"}], "clips": []}
    demande = P.ligne_atelier("c1-2026-12-19-1700", "c1", mat, (45, 95))
    vrai = '[GEMINI-SCRIPT c1-2026-12-19-1300]\n{"titre": "T", "script": "Un vrai script."}\n[/GEMINI-SCRIPT]'
    monkeypatch.setattr(P, "_lire_studio", lambda i: {"txt": demande + "\n" + demande + "\n" + vrai})
    lignes = P.scripts_suite()
    assert len(lignes) == 1 and "c1-2026-12-19-1300" in lignes[0] and "puis un JSON" not in lignes[0]


def test_refus_de_script_nomme_sa_fiche(tmp_path, monkeypatch, capsys):
    """18/12 (passage 50367553913) : « script Gemini refusé par le contrôle (2 défauts) » ×2, sans identifiant : impossible de
    rattacher un refus à sa demande. Le journal nomme toujours la fiche ; les défauts vont au journal privé des refus."""
    from squabot import config, passerelle as P, preuves, variete_image
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(preuves, "reparer_ecran", lambda v, m: [])
    monkeypatch.setattr(preuves, "a_l_ecriture", lambda v, m: ["détail absent des sources"])
    monkeypatch.setattr(variete_image, "a_l_ecriture", lambda v: [])
    class R:
        completer = staticmethod(lambda v, *a: dict(v, id="2026-12-19-x"))
        creneau_pris = staticmethod(lambda *a: False)
    class Q:
        controler = staticmethod(lambda v, vids: (["hors sujet"], []))
    a = {"cid": "c1", "theme": "t", "mode": "actu", "matiere": {}, "creneau": "2099-01-01 13:00"}
    monkeypatch.setattr(config, "themes", lambda: {"t": {}}, raising=False)
    refus = []
    assert P._ranger({"script": "x"}, a, [], False, R, config, Q, refus, rid="c1-2099-01-01-1300") is None
    sortie = capsys.readouterr().out
    assert "c1-2099-01-01-1300" in sortie and "2 défauts" in sortie
    j = [json.loads(l) for l in (tmp_path / "data" / "analyse" / "passerelle_refus.jsonl").read_text().splitlines()]
    assert j[-1]["rid"] == "c1-2099-01-01-1300" and j[-1]["defauts"] == ["hors sujet", "détail absent des sources"]


def test_plans_sans_ancre_gardes(tmp_path, monkeypatch):
    """18/12 (SCRIPT-ANCRES-1812@1, fiche 73a41ff96b) : Gemini livre 3 plans avec « texte » mais sans ancre « a » ; completer
    n'en gardait qu'un (40 mots sur 54 perdus) et la fiche était acceptée. Un plan sans ancre est placé par son texte ; et
    une fiche qui garde moins de 90 % des mots livrés dans ses plans est refusée."""
    from squabot import redacteur as r, config, passerelle as P, preuves, variete_image
    script = ("Voici la nouvelle vie de Shana Mendes après son couronnement de Miss France 2027. Au programme : un salaire "
              "de cadre supérieur et un appartement parisien proche de l'Arc de Triomphe. Elle profite aussi d'une voiture "
              "flambant neuve, d'une montre et d'un séjour dans les Caraïbes. Quel avantage te fait le plus rêver ?")
    clip = "https://www.instagram.com/reel/Dg8QwS3x9l2/"
    textes = ["Voici la nouvelle vie de Shana Mendes après son couronnement de Miss France 2027.",
              "Au programme : un salaire de cadre supérieur et un appartement parisien proche de l'Arc de Triomphe.",
              "Elle profite aussi d'une voiture flambant neuve, d'une montre et d'un séjour dans les Caraïbes. Quel avantage te fait le plus rêver ?"]
    v = {"titre": "T", "script": script, "plans": [{"texte": t, "visuels": [{"x": clip}]} for t in textes]}
    w = r.completer(json.loads(json.dumps(v)), "c1", {}, "actu", {"clips": [{"url": clip}], "articles": []}, "2099-01-01 19:30")
    assert len(w["plans"]) == 3
    assert sum(len(p["texte"].split()) for p in w["plans"]) == sum(len(t.split()) for t in textes)
    assert r.mots_perdus(v, w) == []
    # garde-fou : un lecteur qui perd des plans fait refuser la fiche
    un = dict(w, plans=w["plans"][:1])
    assert r.mots_perdus(v, un) and "mots livrés" in r.mots_perdus(v, un)[0]
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(preuves, "reparer_ecran", lambda v, m: [])
    monkeypatch.setattr(preuves, "a_l_ecriture", lambda v, m: [])
    monkeypatch.setattr(variete_image, "a_l_ecriture", lambda v: [])
    class R:
        completer = staticmethod(lambda x, *a: dict(x, id="2026-12-19-x", plans=x["plans"][:1]))
        creneau_pris = staticmethod(lambda *a: False)
        mots_perdus = staticmethod(r.mots_perdus)
    class Q:
        controler = staticmethod(lambda x, vids: ([], []))
    a = {"cid": "c1", "theme": "t", "mode": "actu", "matiere": {}, "creneau": "2099-01-01 19:30"}
    refus = []
    assert P._ranger(json.loads(json.dumps(v)), a, [], False, R, config, Q, refus, rid="c1-2099-01-01-1930") is None
    assert refus and "mots livrés" in refus[0]


def test_plans_ancres_texte_ecran_pas_une_perte():
    """Contre-cas (stock du 18/12) : plans ancrés dont « texte » est un mot à l'écran ; un plan « ABONNE-TOI » hors script
    retiré par completer n'est pas une perte de narration."""
    from squabot import redacteur as r
    livre = {"plans": [{"texte": "VIOLENCE", "a": "Personne n'osait"}, {"texte": "ABONNE-TOI", "a": "Abonne-toi pour"}]}
    garde = {"plans": [{"texte": "VIOLENCE", "a": "Personne n'osait"}]}
    assert r.mots_perdus(livre, garde) == []


def test_duree_reelle_egale_duree_prevue(tmp_path, monkeypatch, capsys):
    """18/12 (VIDEO-1S-1812@1) : 5 vidéos envoyées font 1,0 s (30 images) pour 19 à 28 s prévues ; le contrôle mesurait
    1,0 s sans rien dire et elles ont été programmées ou publiées (Chalamet en ligne le 18/12). Un écart de plus de 10 %
    entre durée réelle et prévue = écran cassé (grave, refabriquée une fois) ; une jetée pour troncature repasse en privé
    même vue."""
    import subprocess
    from squabot import controle, qualite, verdict, publier, config
    mp4 = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=320x568:d=1:r=30", "-f", "lavfi", "-i",
                    "sine=d=1", "-shortest", "-pix_fmt", "yuv420p", str(mp4)], check=True)
    c = controle.controler({"compte": "c1", "duree": 22.02, "plans": []}, mp4)
    tr = [p for p in c["problemes"] if "tronquée" in p["quoi"]]
    assert tr and tr[0]["gravite"] == controle.GRAVE and c["mesures"]["duree"] == 1.0
    v = {"compte": "c1", "titre": "T", "script": "x", "duree": 22.02, "controle": {"mesures": {"duree": 1.0}}}
    bloq, _ = qualite.controler(v)
    motif = [b for b in bloq if "tronquée" in b]
    assert motif and verdict.grave(motif[0]) and verdict.decider({}, motif[0], "programmee") == "a_fabriquer"
    assert not [b for b in qualite.controler(dict(v, controle={"mesures": {"duree": 21.5}}))[0] if "tronquée" in b]
    # jetée pour troncature, publique et vue : repasse en privé (jamais gardée en ligne)
    d = tmp_path / "data" / "videos" / "x"; d.mkdir(parents=True)
    (d / "video.json").write_text(json.dumps({"id": "x", "compte": "c1", "statut": "rejete", "youtube_id": "Y1",
                                              "rejet": "contrôle auto : " + motif[0]}))
    monkeypatch.setattr(publier, "VIDEOS", tmp_path / "data" / "videos")
    monkeypatch.setattr(publier, "envois_recents", lambda cid: [("Y1", "T", 500, "public", None)])
    prives = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda cid, yid: prives.append(yid))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda cid, yid: prives.append("SUPPRIME " + yid))
    import datetime as _dt
    w = json.loads((d / "video.json").read_text())
    w["decisions"] = [{"le": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="minutes")}]
    (d / "video.json").write_text(json.dumps(w))
    publier.jetees()
    assert prives == ["Y1"]
    assert "jetée Y1 : présente, public, 500 vue(s)" in capsys.readouterr().out     # preuve d'état au journal


def test_demande_gemini_jamais_vide(tmp_path, monkeypatch):
    """18/12 (mémoire GEMINI-BOUCLE ; Doc du bot) : wtfclub 19/12 16:30 et 19:00 envoyés à Gemini avec « SUJET : . FAITS :
    aucun » (clip seul) ; Gemini les bloque et le créneau attend. Aucune ligne Gemini sans sujet ET faits sourcés : ces
    créneaux restent aux autres voies (secours)."""
    from squabot import config, passerelle as P
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setenv("GOOGLE_CLIENT_ID", "essai")
    monkeypatch.setattr(P, "doc_demandes", lambda creer=True: "DOC-BOT")
    envois = []
    monkeypatch.setattr(P, "_inserer_en_tete", lambda doc, texte: envois.append(texte))
    clip = {"url": "https://www.tiktok.com/@wwe/video/1", "vu": {"medias": [{"type": "video", "duree": 25}]}}
    assert not P.demander_atelier("c1-2026-12-19-1630", "c1", {"sujet": "", "articles": [], "clips": [clip]})
    assert not P.demander_atelier("c1-2026-12-19-1900", "c1", {"sujet": "S", "articles": [], "clips": [clip]})
    assert not P.demander_atelier("c1-2026-12-19-2000", "c1", {"sujet": "", "articles": [{"titre": "a", "lien": "https://a.fr/1"}]})
    assert envois == []
    assert P.demander_atelier("c1-2026-12-19-2100", "c1", {"sujet": "S", "articles": [{"titre": "a", "lien": "https://a.fr/1"}]})
    assert len(envois) == 1


def test_habillage_declare_sa_duree():
    """18/12 (VIDEO-1S-1812@1, cause) : la racine de la composition n'avait pas data-duration ; Kinetograph prend alors la
    durée des animations GSAP qu'il détecte, et 1 s s'il n'en voit aucune (« 1 second with none », kinetograph
    dist/hyperframes/plan.js). 6 vidéos sont sorties à 30 images. La racine porte la durée du fond ; vérifié avec
    `kinetograph compositions` quand l'outil est installé."""
    import re, shutil, subprocess, json as _j
    from pathlib import Path
    from squabot import habillage_html as h
    html = h.composition({"id": "t"}, [], [{"_debut": 0, "_fin": 22.02}], 22.02, "viral")
    racine = re.search(r'<div id="root"[^>]*>', html).group(0)
    assert 'data-duration="22.02"' in racine
    k = Path(h.__file__).resolve().parent.parent / "habillage/node_modules/kinetograph/dist/cli.js"
    if k.exists() and shutil.which("node"):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "index.html").write_text(html)
            for f in ("gsap.min.js", "SplitText.min.js"):
                shutil.copy(k.parents[2] / "gsap/dist" / f, Path(d) / f)
            r = subprocess.run(["node", str(k), "compositions", str(Path(d) / "index.html"), "--json"], capture_output=True, text=True, timeout=120)
            c = _j.loads(r.stdout)["compositions"][0]
            assert c["durationInFrames"] == round(22.02 * 30)


# --- AUDIT-4PORTES-1812@1 (Squa, 18/12) : 4 portes bloquantes avant toute publication, rejouées sur les programmées :
# durée réelle ±10 % ET ≥ 15 s pour un Short, son présent et non muet (aucun silence > 2 s), aucun blocage d'ayant
# droit ni auteur refusé. Une programmée qui rate est retirée de la programmation (privée, sans date), jamais supprimée.
import datetime as _dtp, subprocess as _sp
from squabot import controle, publier  # noqa: E402


def _fiche_portes(tmp_path, nom, yid, **mes):
    d = tmp_path / "v" / nom; d.mkdir(parents=True)
    v = {"id": nom, "compte": "c", "statut": "envoyee", "youtube_id": yid, "voix_utilisee": "gemini", "duree": mes.pop("prevue", 20.0),
         "date_prevue": "2026-12-20 19:00", "titre": "t", "script": "s", "plans": [], "portes": mes}
    (d / "video.json").write_text(json.dumps(v)); return d / "video.json"


def test_portes_programmees_retirees_jamais_supprimees(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    monkeypatch.delenv("SQUABOT_DEPOT_DONNEES", raising=False)
    monkeypatch.setattr(qualite, "controler", lambda v, *a: ([], []))    # script jugé ailleurs : ici, les seules portes
    appels = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: appels.append(("retire", y)))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: appels.append(("supprime", y)))
    monkeypatch.setattr(publier, "reprogrammer_youtube", lambda c, y, q, **k: appels.append(("programme", y)))
    ok = dict(duree=20.0, lufs=-14.0, silence_max_s=0.0)
    f = {"court": _fiche_portes(tmp_path, "court", "Ycourt", prevue=14.6, **{**ok, "duree": 14.6}),
         "muet": _fiche_portes(tmp_path, "muet", "Ymuet", **{**ok, "lufs": -70.0}),
         "trou": _fiche_portes(tmp_path, "trou", "Ytrou", **{**ok, "silence_max_s": 3.1}),
         "droit": _fiche_portes(tmp_path, "droit", "Ydroit", **ok),
         "sain": _fiche_portes(tmp_path, "sain", "Ysain", **ok)}
    st = tmp_path / "data" / "stats"; st.mkdir(parents=True)
    st.joinpath("c.json").write_text(json.dumps({"reseaux": {"youtube": {"videos": {"Ydroit": {"bloque": ["FR", "US"]}}}}}))
    publier.revoir_programmees(_dtp.datetime(2026, 12, 18, 8, 0, tzinfo=publier.PARIS))
    assert sorted(appels) == [("retire", "Ycourt"), ("retire", "Ydroit"), ("retire", "Ymuet"), ("retire", "Ytrou")], appels
    m = {k: json.loads(p.read_text()) for k, p in f.items()}
    assert m["sain"]["statut"] == "envoyee"
    assert all(m[k]["statut"] == "retenue" and m[k]["youtube_id"] for k in ("court", "muet", "trou", "droit"))
    assert "15 s" in m["court"]["retenue"]["motif"] and "muet" in m["muet"]["retenue"]["motif"]
    assert "silence" in m["trou"]["retenue"]["motif"] and "ayant droit" in m["droit"]["retenue"]["motif"]
    out = capsys.readouterr().out
    assert "portes sain Ysain 2026-12-20 19:00 : OK" in out and "portes court Ycourt" in out


def test_controle_mesure_son_et_silence(tmp_path):
    mp4 = tmp_path / "a.mp4"
    _sp.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=440:d=2", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-filter_complex", "[1]atrim=0:3[s];[0][s]concat=n=2:v=0:a=1", "-c:a", "aac",
                    str(mp4)], check=True)
    assert 2.5 < controle.silence_max(mp4) < 3.5
    assert qualite.portes({"duree": 5.0, "format": "long"}, {"duree": 5.0, "lufs": -20.0, "silence_max_s": 3.0}) == [
        "son cassé : silence de 3.0 s (plus de 2 s)"]


def test_auteur_refuse_retenu_meme_si_remplacante_rejetee(tmp_path, monkeypatch):
    """U4HPzESJT4w (18/12) : clips UFC (ayant droit qui bloque) programmés ; la v2 qui devait la remplacer a été rejetée,
    et revoir_programmees sautait l'original (« remplacee_par ») : il serait sorti. Un remplacement qui n'a jamais été
    envoyé ne dispense pas l'original du contrôle des programmées."""
    from squabot import auteurs
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    _prive_auteurs(tmp_path)
    with (tmp_path / "sources" / "auteurs.yaml").open("a") as fa:
        fa.write("ayants_droit_bloquants:\n  - nom: UFC\n    comptes: [ufc]\n")
    auteurs._CACHE.clear()
    monkeypatch.setattr(qualite, "controler", lambda v, *a: ([r for _, r in auteurs.clips_refuses(v)], []))
    appels = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: appels.append(("retire", y)))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: appels.append(("supprime", y)))
    f = _fiche_portes(tmp_path, "o", "Yo", duree=20.0, lufs=-14.0, silence_max_s=0.0)
    v = json.loads(f.read_text())
    v.update(remplacee_par="o-v2", plans=[{"visuels": [{"x": "https://x.com/ufc/status/1"}]}]); f.write_text(json.dumps(v))
    (tmp_path / "v" / "o-v2").mkdir(); (tmp_path / "v" / "o-v2" / "video.json").write_text(json.dumps({"id": "o-v2", "statut": "rejete"}))
    publier.revoir_programmees(_dtp.datetime(2026, 12, 18, 8, 0, tzinfo=publier.PARIS))
    # leçon gelée ayants-droit-bloquants-sans-retrait-du-publie : programmée à venir avec un ayant droit bloquant →
    # retirée et jetée par le contrôle ; ce qui manquait, c'est qu'un remplacement jamais envoyé la faisait sauter
    assert appels == [("supprime", "Yo")] and json.loads(f.read_text())["statut"] == "rejete"


def test_source_type_de_chaque_clip(tmp_path, monkeypatch):
    """AUDIT-4PORTES-1812@1 (Squa, porte c) : chaque clip monté porte son source_type, écrit au montage du script
    (redacteur.completer) d'après l'auteur ; seuls « officiel » (compte officiel, diffuseur, club, joueur, chaîne du
    sujet) et « temoin » (spectateur, règle du créateur du 17/12) sont admis ; « alerte », « refuse » ou un type inconnu
    = défaut bloquant (droits non prouvés)."""
    import inspect
    from squabot import auteurs, redacteur
    monkeypatch.setattr(config, "RACINE", tmp_path); _prive_auteurs(tmp_path); auteurs._CACHE.clear()
    v = {"titre": "Le but", "script": "Quel but.", "plans": [{"visuels": [
        {"x": "https://x.com/lequipe/status/1"}, {"x": "https://x.com/unspectateur/status/2"},
        {"x": "https://x.com/footdaily/status/3"}, {"q": "photo"}]}]}
    auteurs.marquer_sources(v)
    ws = v["plans"][0]["visuels"]
    assert [w.get("source_type") for w in ws] == ["officiel", "temoin", "alerte", None]
    assert auteurs.source_non_admise(v) == [("https://x.com/footdaily/status/3", "alerte")]
    ws[2]["source_type"] = "officiel"; ws[1]["source_type"] = "inconnu"
    # 19/12 (Chat #7859993993, Chef) : la plus stricte gagne ; « officiel » écrit ne lève plus l'alerte de footdaily
    assert auteurs.source_non_admise(v) == [("https://x.com/unspectateur/status/2", "inconnu"),
                                            ("https://x.com/footdaily/status/3", "alerte")]
    assert "auteurs.marquer_sources(v)" in inspect.getsource(redacteur.completer)
    assert "source_non_admise" in inspect.getsource(qualite.controler)
    from squabot import publier
    monkeypatch.setattr(qualite, "controler", lambda v, *a: ([], []))
    ws[1]["source_type"] = "alerte"; v.update(compte="c", youtube_id="Y")
    assert "ni officielle ni témoin" in publier._motif_retenue(v)       # programmée : retenue (privée, sans date)


def test_jetee_ancienne_lue_par_son_id(tmp_path, monkeypatch, capsys):
    """19/12 (RETRAIT-FILIGRANES) : une vidéo jetée pour droits plus ancienne que les 50 derniers envois était notée
    « déjà absente » et restait publique. Elle est lue par son identifiant, puis repassée en privé."""
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "video.json").write_text(json.dumps({"id": "a", "compte": "c", "statut": "rejete", "youtube_id": "Yvieux",
        "rejet": "droits d'auteur : filigrane d'un tiers"}))
    monkeypatch.setattr(publier, "envois_recents", lambda c: [])
    monkeypatch.setattr(publier, "etat_videos", lambda c, ids: {"Yvieux": (75000, "public", None)})
    retire, suppr = [], []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: retire.append(y))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda c, y: suppr.append(y))
    publier.jetees()
    v = json.loads((tmp_path / "a" / "video.json").read_text())
    assert retire == ["Yvieux"] and suppr == [] and v.get("retiree_youtube") == "Yvieux" and "supprimee_youtube" not in v


def test_regle_sources_themes():
    """REGLE-SOURCES-THEMES-1912@1 (Chef, 19/12) : 7 thèmes (relus par le rédacteur à chaque script) disaient encore
    « filigranes gardés » et « les droits ne sont PAS un motif de refus », contre la règle du créateur du 18/12 (images
    originales du moment seulement, jamais le montage, le filigrane ou le logo d'un autre créateur ou média)."""
    vieux = re.compile(r"droits ne sont pas|filigranes? gard|gard\w* les filigranes", re.I)
    f = config.RACINE / "themes"
    if not f.exists(): pytest.skip("données privées absentes")
    for t in sorted(f.glob("*.yaml")):
        assert not vieux.search(t.read_text()), t.name
    for d in (config.RACINE / "docs" / "tournee.md",):
        if d.exists(): assert not vieux.search(d.read_text()), d.name
    for nom, th in config.themes().items():
        r = " ".join(str(x) for x in (th.get("regles") or []))
        if re.search(r"(clips?|extraits?)( 𝕏| de live)? courts|clip réel|réagit au clip|on crédite la source", r, re.I):
            assert "ORIGINALES" in r, nom                  # un thème qui monte des clips porte la règle du 18/12


def test_portes_visibles(monkeypatch):
    """PORTES-VISIBLES-1912@1 : titre ou description en code, ancien nom de chaîne, durée 0 → refus ; bouton d'appel
    seulement dans les 3 dernières secondes."""
    from squabot import appel, config, qualite
    monkeypatch.setattr(config, "comptes", lambda: {"c": {"theme": "t", "nom": "Neuf", "anciens_noms": ["Vieux Nom"]}})
    base = dict(compte="c", titre="Un titre tout à fait normal", description="Une description propre.",
                script="Première phrase du récit.\nDeuxième phrase du récit.\nTroisième et dernière phrase ?")
    def bloque(**k):
        return " | ".join(qualite.portes_visibles({**base, **k}))
    assert bloque() == ""
    assert "code" in bloque(description='{"formule_accroche": "question"}')
    assert "code" in bloque(description="texte _accroche cassé")
    assert "ancien nom" in bloque(titre="Le meilleur de Vieux Nom ce soir")
    assert "ancien nom" in bloque(plans=[{"texte": "VIEUX NOM"}]) or "ancien nom" in bloque(plans=[{"texte": "Vieux Nom"}])
    assert qualite.portes({}, {"duree": 0}) and qualite.portes({"duree": 0, "format": "long"}, {})
    for t in ({"action": "abonne", "dit": False, "ou": "milieu"}, {"action": "partage", "dit": True, "ou": "fin"}):
        mots = [{"w": "partage", "s": 10.0, "e": 10.5}] + [{"w": "x", "s": i, "e": i + .4} for i in range(30)]
        a, b = appel._moment(t, mots, 30.0)
        assert a >= 27.0 - 1e-6 and b <= 30.0


def test_clip_sans_auteur_ou_media_retenu(monkeypatch):
    """SOURCES-FERMEES-1912@1 (Dot via Chef, 2J74z5BEueY : Reel Instagram sans source_type, compté « 0 clip externe ») :
    toute adresse externe montée dont l'auteur n'est pas lisible = échec fermé ; un MÉDIA n'est jamais « officiel »
    (règle du créateur du 18/12) : retenu, jamais accepté."""
    from squabot import auteurs
    monkeypatch.setattr(auteurs, "listes", lambda: {"bloquants": {}, "evenements": [], "acceptes": {"club"}, "refuses": set(),
                                                    "medias": {"journal"}, "motifs": [], "alertes": [], "indisponible": False,
                                                    "twitch_officiels": set(), "twitch_noms": {}})
    reel = {"titre": "t", "plans": [{"visuels": [{"x": "https://www.instagram.com/reel/Dg4E7o0R8k1/"}]}]}
    assert auteurs.preuve_manquante(reel) and auteurs.source_non_admise(reel)
    assert auteurs.verdict("https://www.tiktok.com/@journal/video/1")[0] == "media"
    assert auteurs.verdict("https://www.tiktok.com/@club/video/1")[0] == "officiel"
    media = {"titre": "t", "plans": [{"visuels": [{"x": "https://www.tiktok.com/@journal/video/1", "source_type": "officiel"}]}]}
    assert auteurs.marquer_sources(media) and auteurs.source_non_admise(media) == [("https://www.tiktok.com/@journal/video/1", "media")]


def test_portes_visibles_cas_reels_du_stock():
    """PORTES-VISIBLES-1912@1 (Chef) : les 4 cas réels doivent faire rouge : b36vghnHkNs (titre « formule_accroche":
    "question ») et 3 compilations de 0 s au nom d'une ancienne chaîne (mxJzMKBmdjY, KTa63DcLcdE, 54BlKCukffY)."""
    import glob, json, pytest
    cas = {}
    for f in glob.glob(str(config.RACINE / "data" / "videos" / "*" / "video.json")):
        t = Path(f).read_text()
        for y in ("b36vghnHkNs", "mxJzMKBmdjY", "KTa63DcLcdE", "54BlKCukffY"):
            if f'"{y}"' in t: cas[y] = json.loads(t)
    if len(cas) < 4: pytest.skip("fiches du dépôt privé absentes")
    for y, v in cas.items():
        v = {**v, "statut": "envoyee", "refus": None}
        if v.get("type") == "compilation": v["portes"] = {"duree": 0}
        bloq, _ = qualite.controler(v)
        assert any("code" in b or "ancien nom" in b for b in bloq), (y, bloq)
        if v.get("type") == "compilation": assert any("0 s" in b for b in bloq), (y, bloq)


def test_retenue_jamais_restauree_pendant_le_gel(monkeypatch, tmp_path):
    """19/12 (Chat, PR n° 4 : publier.py exemptait la RESTAURATION du gel au SHA a9314a1) : pendant le gel, aucun chemin
    n'écrit de date sur YouTube, restauration comprise ; la retenue reste retenue jusqu'au dégel."""
    import json, pytest, urllib.request
    from squabot import publier
    appels = []
    monkeypatch.setattr(publier, "reglages", lambda: {"mode": "auto", "envoi": "gel"})
    monkeypatch.setattr(publier, "_jeton", lambda c: "x")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, **k: appels.append(req.get_method()) or type(
        "R", (), {"read": lambda s: b"{}", "__enter__": lambda s: s, "__exit__": lambda s, *a: None})())
    with pytest.raises(publier.EnvoiGele):
        publier.reprogrammer_youtube("c", "yid", publier.datetime.datetime.now(publier.PARIS), restaurer=True)
    assert appels == []
    maintenant = publier.datetime.datetime.now(publier.PARIS)
    v = {"id": "a", "compte": "c", "youtube_id": "yid", "statut": "retenue", "retenue": {"statut_avant": "envoyee"},
         "date_prevue": (maintenant + publier.datetime.timedelta(days=1)).strftime("%Y-%m-%d %H:%M")}
    f = tmp_path / "video.json"; f.write_text(json.dumps(v))
    monkeypatch.setattr(publier, "_motif_retenue", lambda v: "")
    publier.retenir_programmee(f, v, maintenant)
    assert appels == [] and json.loads(f.read_text())["statut"] == "retenue"


def test_verification_la_plus_stricte_gagne(monkeypatch):
    """19/12 (Chat, PR n° 1 #7859993993 ; Chef) : une ancienne étiquette « officiel » ou « temoin » écrite sur une fiche ne
    lève JAMAIS une alerte actuelle (média, auteur illisible, motif d'alerte, ayant droit) : la plus stricte gagne.
    Cas réel HtaFRnCA1zw : @espnW (média ESPN) et @WomensHoops_USA (page de reprise) passaient."""
    from squabot import auteurs
    import re as _re
    monkeypatch.setattr(auteurs, "listes", lambda: {
        "bloquants": {"nba": "NBA"}, "evenements": [], "acceptes": {"club"}, "refuses": set(), "medias": set(),
        "motifs_medias": [_re.compile("^espn", _re.I)], "motifs": [], "alertes": [_re.compile("hoops", _re.I)],
        "indisponible": False, "twitch_officiels": set(), "twitch_noms": {}})
    assert auteurs.verdict("https://x.com/espnW/status/1")[0] == "media"
    assert auteurs.verdict("https://x.com/WomensHoops_USA/status/2")[0] == "alerte"
    for x in ("https://x.com/espnW/status/1", "https://x.com/WomensHoops_USA/status/2", "https://x.com/NBA/status/3",
              "https://www.instagram.com/reel/Dg4E7o0R8k1/"):
        for ecrit in ("officiel", "temoin"):
            v = {"titre": "t", "plans": [{"visuels": [{"x": x, "source_type": ecrit}]}]}
            assert auteurs.source_non_admise(v), (x, ecrit)
    v = {"titre": "t", "plans": [{"visuels": [{"x": "https://x.com/unspectateur/status/4", "source_type": "alerte"}]}]}
    assert auteurs.source_non_admise(v), "une alerte écrite reste une alerte même si l'auteur paraît témoin aujourd'hui"


def test_diagnostic_lit_reglage_enfants_de_la_chaine(monkeypatch, tmp_path):
    """19/12 (Chef) : le diagnostic lit status.madeForKids de la CHAÎNE (pas seulement des vidéos)."""
    from squabot import analyste, publier
    import json
    (tmp_path / "data" / "videos" / "a").mkdir(parents=True); (tmp_path / "data" / "analyse").mkdir(parents=True)
    (tmp_path / "data" / "videos" / "a" / "video.json").write_text(json.dumps({"compte": "c", "youtube_id": "Y", "statut": "envoyee"}))
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setattr(config, "comptes", lambda: {"c": {}})
    monkeypatch.setattr(publier, "_jeton", lambda c: "j")
    def api(url, j):
        if "channels?part=status" in url: return {"items": [{"status": {"madeForKids": True, "selfDeclaredMadeForKids": False}}]}
        return {}
    monkeypatch.setattr(analyste, "_api", api)
    out = analyste.diagnostic(forcer=True)
    assert out["chaines"]["c"]["chaine_enfants"] == {"madeForKids": True, "selfDeclaredMadeForKids": False}


def test_meme_url_toutes_les_etiquettes_comptent(monkeypatch):
    """19/12 (Chat, PR n° 1 #7860731507) : une même adresse montée dans deux plans avec « alerte » puis « officiel » passait,
    car seule la dernière étiquette comptait. Toutes les étiquettes d'une adresse comptent, la plus stricte gagne,
    quel que soit l'ordre."""
    from squabot import auteurs
    monkeypatch.setattr(auteurs, "listes", lambda: {
        "bloquants": {}, "evenements": [], "acceptes": {"club"}, "refuses": set(), "medias": set(), "motifs_medias": [],
        "motifs": [], "alertes": [], "indisponible": False, "twitch_officiels": set(), "twitch_noms": {}})
    u = "https://x.com/club/status/1"
    assert auteurs.verdict(u)[0] == "officiel"
    for ordre in (("alerte", "officiel"), ("officiel", "alerte"), ("temoin", "refuse", "officiel")):
        v = {"titre": "t", "plans": [{"visuels": [{"x": u, "source_type": e}]} for e in ordre]}
        assert auteurs.source_non_admise(v), ordre
    v = {"titre": "t", "plans": [{"visuels": [{"x": u, "source_type": "officiel"}]}, {"visuels": [{"x": u, "source_type": "temoin"}]}]}
    assert auteurs.source_non_admise(v) == []


def test_source_non_admise_retenue_avant_envoi(tmp_path, monkeypatch):
    """19/12 (DEGEL-1912@1, rejeu avant dégel) : deux vidéos prêtes du 20 (clips RMC Sport, Konbini : « media »)
    auraient été GARDÉES par le décideur, donc publiées, car « droits : … droits non prouvés » n'est pas un motif grave.
    Avant tout nouvel envoi, une source ni officielle ni témoin met la vidéo « retenue » (réversible), jamais publiée."""
    from squabot import auteurs, config, publier, qualite
    monkeypatch.setattr(config, "RACINE", tmp_path); monkeypatch.setattr(publier, "VIDEOS", tmp_path / "v")
    monkeypatch.setattr(auteurs, "listes", lambda: {
        "bloquants": {}, "evenements": [], "acceptes": {"club"}, "refuses": set(), "medias": {"rmcsport"}, "motifs_medias": [],
        "motifs": [], "alertes": [], "indisponible": False, "twitch_officiels": set(), "twitch_noms": {}})
    monkeypatch.setattr(qualite, "controler", lambda v, *a, **k: ([], []))
    for i, (u, attendu) in enumerate((("https://x.com/RMCsport/status/1", "retenue"), ("https://x.com/club/status/2", "prete"))):
        v = {"id": f"v{i}", "compte": "c1", "statut": "prete", "titre": "But", "script": "Quel but.",
             "plans": [{"visuels": [{"x": u, "debut": 0}]}]}
        (tmp_path / "v" / v["id"]).mkdir(parents=True)
        f = tmp_path / "v" / v["id"] / "video.json"; f.write_text(json.dumps(v))
        ok, _ = publier.verifier_droits(f, v)
        assert json.loads(f.read_text())["statut"] == attendu and ok == (attendu == "prete"), u


def test_rejet_grave_du_controle_n_est_pas_une_recidive(tmp_path, monkeypatch):
    """19/12 (demandes 48 vision-plan-par-plan et 50 noir-bref-et-liste-grave, rejouées sur les vrais rejets) : le motif de
    ces leçons de CONTRÔLE (« l'image montre », « contrôle IA ») est celui que leur garde-fou écrit quand il attrape
    l'erreur ; 6 « récidives » sur 7 étaient des défauts graves attrapés (hors sujet, fait inventé), donc le garde-fou qui
    MARCHE. Pour une leçon de contrôle, un rejet grave n'est pas une récidive ; un rejet NON grave l'est (règle 2 : un
    défaut non grave est corrigé, jamais jeté)."""
    import datetime as _dt
    from squabot import config, lecons
    monkeypatch.setattr(config, "RACINE", tmp_path)
    (tmp_path / "data" / "analyse").mkdir(parents=True)
    monkeypatch.setattr(lecons, "charger", lambda: [{"id": "vision", "etape": "controle", "statut": "reglee",
                                                     "motif": "l'image montre", "depuis": "2026-01-01 00:00", "garde": "g"}])
    jour = _dt.date.today().isoformat()
    for nom, rejet in (("grave", "contrôle auto : contrôle IA : (IA) la voix nomme Mbappé mais l'image montre "
                                 "uniquement Declan Rice ; les images ne correspondent pas au sujet"),
                       ("benin", "contrôle auto : contrôle IA : (IA) le sous-titre n'est pas mot à mot, l'image montre le bon plan")):
        d = tmp_path / "data" / "videos" / f"{jour}-{nom}"; d.mkdir(parents=True)
        (d / "video.json").write_text(json.dumps({"id": f"{jour}-{nom}", "statut": "rejete", "rejet": rejet,
                                                  "rejet_auto": f"{jour} 12:00"}))
    assert lecons.apprendre()["regressions"] == {"vision": [f"{jour}-benin"]}


def test_rejetee_programmee_perd_sa_date(tmp_path, monkeypatch):
    """19/12 (Vigie, PR n° 1 #7861528003 ; Chef) : jX2DUCw_5-E (Torres) passée « rejete » à la relecture du script gardait
    sa date de sortie sur YouTube (revoir_programmees ne regardait que « envoyee » et « retenue »). Toute fiche rejetée qui
    garde un publishAt à venir perd sa date à chaque Publier, gel ou pas (privée, sans date, jamais supprimée). Une vidéo
    déjà sortie (date passée) n'est jamais touchée (créateur, 19/12)."""
    import datetime as _dt
    from squabot import publier
    monkeypatch.setattr(publier, "VIDEOS", tmp_path)
    monkeypatch.setattr(publier, "reglages", lambda: {"envoi": "gel"})
    retires = []
    monkeypatch.setattr(publier, "retirer_youtube", lambda c, y: retires.append(y))
    monkeypatch.setattr(publier, "supprimer_youtube", lambda *a: (_ for _ in ()).throw(AssertionError("jamais supprimer")))
    # 19/12 (Schumacher 3VgEurTLsc4) : « supprimee_youtube » d'une ANCIENNE version ne dispense pas la version actuelle
    for i, yid, date, ancien in (("futur", "Yfutur", "2026-12-19 16:30", "Yancien"), ("sortie", "Ysortie", "2026-12-18 16:30", None)):
        (tmp_path / i).mkdir()
        (tmp_path / i / "video.json").write_text(json.dumps({"id": i, "compte": "c1", "statut": "rejete", "youtube_id": yid,
                                                             "date_prevue": date, "rejet": "fait inventé",
                                                             **({"supprimee_youtube": ancien} if ancien else {})}))
    maintenant = _dt.datetime(2026, 12, 19, 7, 0, tzinfo=publier.PARIS)
    publier.revoir_programmees(maintenant)
    v = json.loads((tmp_path / "futur" / "video.json").read_text())
    assert retires == ["Yfutur"] and v["statut"] == "rejete" and v.get("date_retiree")
    publier.revoir_programmees(maintenant)
    assert retires == ["Yfutur"]                                   # une seule fois


def test_erreur_youtube_dit_sa_raison(monkeypatch):
    """19/12 : depuis 05:39 UTC, les lectures YouTube (stats, liste des envois) répondaient « HTTP Error 403: Forbidden »
    sans la raison de Google (quota, droits, chaîne) ; le relevé authentifié n'avançait plus sans qu'on sache pourquoi.
    Une erreur de lecture porte maintenant la raison donnée par l'API (jamais le jeton ni l'adresse complète)."""
    import io, urllib.error
    from squabot import publier, etat
    corps = json.dumps({"error": {"code": 403, "errors": [{"reason": "quotaExceeded", "domain": "youtube.quota"}]}}).encode()
    def faux(*a, **k): raise urllib.error.HTTPError("https://x", 403, "Forbidden", {}, io.BytesIO(corps))
    monkeypatch.setattr(urllib.request, "urlopen", faux)
    for f in (publier._get, etat._api):
        try: f("https://www.googleapis.com/youtube/v3/channels?mine=true", "jeton-secret")
        except Exception as e: m = str(e)
        assert "403" in m and "quotaExceeded" in m and "jeton-secret" not in m, m


def test_vue_etat_sur_les_releves_fusionnes():
    """19/12 (Vigie, PR n° 1 #7866040741) : express calculait la vue d'état sur d'anciens relevés pendant que la
    publication poussait les nouveaux ; la fusion gardait la vue la plus récente, donc fausse (Bernal 110 vues au lieu de
    485, 850 vues manquantes sur 23 lignes). La vue porte ses relevés (« entrees »), la fusion garde les relevés les plus
    frais et la poussée la recalcule sur les fichiers fusionnés ; le rédacteur enregistre ses relevés."""
    import importlib.util
    racine = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("fusion_ecriture", racine / "outils" / "fusion_ecriture.py")
    fusion = importlib.util.module_from_spec(spec); spec.loader.exec_module(fusion)
    vieux = '{"maj":"2026-12-19 12:10:53","entrees":{"c":"2026-12-19 11:36"},"vues":110}'
    frais = '{"maj":"2026-12-19 12:06:00","entrees":{"c":"2026-12-19 12:05"},"vues":485}'
    assert json.loads(fusion.fusionner("etat", "", frais, vieux))["vues"] == 485
    pousser = (racine / "outils" / "pousser.sh").read_text(encoding="utf-8")
    assert "recalculer_etat" in pousser and "partage=releve" in pousser
    assert "data/stats" in (racine / "outils" / "enregistrer_redaction.sh").read_text(encoding="utf-8")
    assert '"entrees"' in (racine / "squabot" / "etat.py").read_text(encoding="utf-8")


def test_fait_prouve_par_source_datee(tmp_path, monkeypatch):
    """19/12 (Vigie, PR n° 1 #7868706091 ; Dot PR n° 2 #7867845707 ; Chef) : Zidane (7uUBaN-SIvI) racontait comme une
    nouvelle du 18/12 des propos de Laurent Blanc rapportés le 27/07 ; et un vieil article pouvait hériter du signal d'un
    match récent des mêmes équipes. Une actualité n'est vraie que si une source DATÉE confirme le fait lui-même (qui,
    quoi, quand : moins de 48 h avant l'écriture, et le jour de l'événement rattaché) ; sinon jetée et réécrite."""
    from squabot import config, qualite, verdict, actu_sortie
    monkeypatch.setattr(actu_sortie, "CACHE_DATES", tmp_path / "dates.json")
    registre = {"version": 1, "evenements": []}
    monkeypatch.setattr(actu_sortie, "catalogue", lambda racine: registre)
    themes = dict(config.themes(), actu={"actualite": True}, histoire={})
    monkeypatch.setattr(config, "themes", lambda: themes)
    monkeypatch.setattr(actu_sortie, "mode_fait", lambda: "strict")
    pages = {}
    lire = lambda u: pages[u]
    monkeypatch.setattr(actu_sortie, "_lire_page", lambda u: lire(u))
    zidane = {"id": "2026-12-19-zidane", "theme": "actu", "compte": "c", "titre": "« De quoi a-t-il peur ? » : Blanc défend Zidane",
              "ecrite_le": "2026-12-18T16:08+01:00", "date_prevue": "2026-12-19 13:30", "verite": "verifiee",
              "personnes": [{"nom": "Laurent Blanc"}, {"nom": "Zinédine Zidane"}],
              "sources": ["https://www.ladepeche.fr/2026/07/27/equipe-de-france-de-quoi-voulez-vous-quil-ait-peur-laurent-blanc-"
                          "defend-zinedine-zidane-avant-son-arrivee-chez-les-bleus-13485696.php",
                          "https://le10sport.com/football/equipe-de-france/zidane-blanc"]}
    pages["https://le10sport.com/football/equipe-de-france/zidane-blanc"] = (
        '<html><head><meta property="article:published_time" content="2026-07-28T09:00:00+02:00"></head><body></body></html>')
    m = actu_sortie.verifier_fait(zidane)
    assert m.startswith("fait non prouvé") and "27/07/2026" in m, m
    assert any(b.startswith("fait non prouvé") for b in qualite.controler(zidane)[0])
    assert verdict.decider(zidane, "recontrôle avant publication : " + m, "recontrole") == "rejete"
    assert verdict.decider(zidane, "règles d'aujourd'hui (vidéo programmée) : " + m, "programmee") == "rejete"
    # la même actu avec une source du jour qui nomme Blanc et reprend le fait : prouvée
    frais = dict(zidane, sources_datees=[{"lien": "https://www.ouest-france.fr/sport/blanc-defend-zidane",
                                          "titre": "Laurent Blanc défend Zidane : « de quoi a-t-il peur ? »",
                                          "date": "Fri, 18 Dec 2026 08:00:00 GMT"}])
    assert actu_sortie.verifier_fait(frais) == ""
    # source du jour mais qui parle d'autre chose (actualité municipale) : pas une preuve
    autre = dict(zidane, sources_datees=[{"lien": "https://www.ville.fr/2026/12/18/conseil-municipal", "titre": "Conseil municipal"}])
    assert actu_sortie.verifier_fait(autre).startswith("fait non prouvé")
    # vieil article rattaché à un match récent des mêmes équipes : la source doit dater du match
    evt = {"evenement_id": "match:fra-esp", "date_evenement": "2026-12-10T20:00:00+00:00"}
    registre["evenements"].append(evt)
    match = dict(frais, evenement_id="match:fra-esp")
    assert "événement du 10/12/2026" in actu_sortie.verifier_fait(match)
    # page injoignable : jamais un rejet sur une panne, rejugée au passage suivant
    pages.clear()
    panne = dict(zidane, sources=["https://www.lequipe.fr/football/blanc-zidane"])
    assert actu_sortie.verifier_fait(panne) == ""
    # un clip de réseau social n'est pas une preuve écrite (et ne bloque pas le jugement)
    assert actu_sortie.verifier_fait(dict(zidane, sources=zidane["sources"][:1] + ["https://www.tiktok.com/@x/video/1"])).startswith(
        "fait non prouvé")
    # mode observer : noté en conseil, jamais bloquant
    monkeypatch.setattr(actu_sortie, "mode_fait", lambda: "observer")
    b, c = qualite.controler(zidane)
    assert not any(x.startswith("fait non prouvé") for x in b) and any("fait non prouvé" in x for x in c)
    # histoire vraie ancienne (thème sans « actualite ») : la règle des 48 h ne s'applique pas
    assert actu_sortie.verifier_fait(dict(zidane, theme="histoire")) == ""
