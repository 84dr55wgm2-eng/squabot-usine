import importlib.util, json, subprocess
from pathlib import Path

spec = importlib.util.spec_from_file_location("tp", Path(__file__).resolve().parent.parent / "outils" / "triche_pilote.py")
tp = importlib.util.module_from_spec(spec); spec.loader.exec_module(tp)


def test_phrases_minutees_sans_trou():
    mots = [{"w": w, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, w in enumerate("Il a six titres . Les fans ont provoqué".split())]
    mots = [m for m in mots if m["w"] != "."]
    ph = tp.phrases("Il a six titres.\nLes fans ont provoqué.", mots)
    assert [p["texte"] for p in ph] == ["Il a six titres.", "Les fans ont provoqué."]
    assert ph[0]["de"] == 0.0 and ph[0]["a"] == ph[1]["de"] == 2.5


def test_assemblage_reel_vertical(tmp_path):
    clip = tmp_path / "c1.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", "-t", "3", str(clip)], check=True)
    voix = tmp_path / "v.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=2", str(voix)], check=True)
    ph = [{"texte": "a", "de": 0.0, "a": 1.0}, {"texte": "b", "de": 1.0, "a": 2.0}]
    plans = [{"phrase": 0, "clip": "c1", "debut": 0.5, "x": 0.2, "x_fin": 0.8, "habillage": "SIX TITRES"},
             {"phrase": 1, "clip": "c1", "debut": 9.0, "x": 0.5}]          # début au-delà du clip : ramené dedans
    brut, segs = tp.assembler(plans, ph, {"c1": clip}, voix, tmp_path)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(brut)], capture_output=True, text=True).stdout.strip()
    assert r == "1080,1920"
    assert abs(tp.duree(brut) - 2.0) < 0.3
    ass = tp.sous_titres([{"w": "Six", "s": 0.0, "e": 0.5}, {"w": "titres", "s": 0.5, "e": 1.0}], segs, tmp_path).read_text()
    assert "SIX TITRES" in ass and "Dialogue" in ass


def test_envoi_gemini_mesure(tmp_path):
    """Leçon gemini-envoi-mesure : le paquet envoyé à Gemini ne dépasse jamais la limite, l'ordre de priorité est gardé."""
    fs = []
    for i, taille in enumerate([5, 4, 6, 2]):
        f = tmp_path / f"c{i}-360.mp4"; f.write_bytes(b"x" * taille * 1024 * 1024); fs.append(f)
    p = tp.paquet(fs, 12 * 1024 * 1024)
    assert [f.name for f in p] == ["c0-360.mp4", "c1-360.mp4", "c3-360.mp4"]
    assert sum(f.stat().st_size for f in p) <= 12 * 1024 * 1024
    assert tp.ENVOI_MAX <= 12 * 1024 * 1024


def _luma(mp4, y, h):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-frames:v", "1", "-vf", f"crop=1080:{h}:0:{y},scale=1:1,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    return r.stdout[0]


def test_bandes_noires_coupees_et_masque(tmp_path):
    """Un clip vertical déjà encadré de noir remplit tout l'écran ; une zone « masque » est floutée."""
    clip = tmp_path / "c1.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1080x608:rate=30", "-t", "3",
                    "-vf", "pad=1080:1920:0:656:black", str(clip)], check=True)
    voix = tmp_path / "v.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=1", str(voix)], check=True)
    ph = [{"texte": "a", "de": 0.0, "a": 1.0}]
    brut, _ = tp.assembler([{"phrase": 0, "clip": "c1", "debut": 0.5, "masques": [[0, 0, 1, 0.1]]}], ph, {"c1": clip}, voix, tmp_path)
    assert _luma(brut, 200, 200) > 30          # plus de bande noire en haut de l'écran
    assert tp.bandes(clip, 0.5) is not None


def test_porte_triche_refuse_le_rendu_squabot(tmp_path):
    """Leçon triche-jamais-squabot : la porte vérifie des fichiers réels, pas des déclarations, et que le moteur sait poser les couches."""
    v1 = {"plans": [{"phrase": 0, "clip": "c1", "debut": 0.2, "x": 0.5, "habillage": "6 TITRES"}]}
    assert {"script de Gemini", "voix de Gemini", "éléments graphiques de la DA"} <= set(tp.porte(v1, tmp_path))
    menteur = {"script_par": "gemini", "script": "x", "voix": "absente.wav", "mots": "absent.json",
               "couches": [{"type": "asset", "fichier": "absent.png"}]}
    assert {"voix de Gemini", "éléments graphiques de la DA"} <= set(tp.porte(menteur, tmp_path))   # déclarer ne suffit pas
    for f in ("voix.wav", "mots.json", "couronne.png"): (tmp_path / f).write_bytes(b"x")
    vrai = {"script_par": "gemini", "script": "x", "voix": "voix.wav", "mots": "mots.json",
            "couches": [{"type": "asset", "fichier": "couronne.png"}]}
    assert tp.porte(vrai, tmp_path) == ["éléments graphiques de la DA"]          # un fichier nommé .png qui n'est pas une image
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=64x64", "-frames:v", "1",
                    str(tmp_path / "couronne.png")], check=True)
    assert tp.porte(vrai, tmp_path) == []                                        # 16/12 : la couche « asset » est exécutée
    inconnu = dict(vrai, couches=vrai["couches"] + [{"type": "particules"}])
    assert tp.porte(inconnu, tmp_path) == ["moteur de couches (l'exécuteur ne sait pas poser ces couches)"]
    src = (Path(tp.__file__)).read_text()
    assert 'base / "voix.ogg"' not in src and 'fiche["script"]' not in src and "-FINAL.mp4" not in src


def _pixel(mp4, t, x, y):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(mp4), "-frames:v", "1", "-vf", f"crop=4:4:{x}:{y},scale=1:1,format=rgb24",
                        "-f", "rawvideo", "-"], capture_output=True)
    return tuple(r.stdout[:3])


def test_couche_asset_posee_au_bon_endroit_et_au_bon_moment(tmp_path):
    """LOT-TG-1612 : une couche PNG de la DA est posée sur son intervalle, à sa place, et nulle part ailleurs."""
    fond = tmp_path / "fond.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:size=1080x1920:rate=30", "-f", "lavfi", "-i", "sine=d=2",
                    "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(fond)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:size=200x200", "-frames:v", "1", str(tmp_path / "repere.png")], check=True)
    couches = [{"type": "asset", "fichier": "repere.png", "de": 0.5, "a": 1.5, "x": 0.5, "y": 0.25, "largeur": 0.2}]
    out = tp.poser_couches(fond, couches, tmp_path, tmp_path / "pose.mp4")
    rouge = lambda p: p[0] > 180 and p[1] < 70 and p[2] < 70
    noir = lambda p: max(p) < 40
    assert noir(_pixel(out, 0.2, 540, 480))                    # avant l'intervalle : rien
    assert rouge(_pixel(out, 1.0, 540, 480))                   # pendant : au centre demandé (50 % ; 25 %)
    assert rouge(_pixel(out, 1.0, 540 - 100, 480 - 100))       # largeur 20 % de 1080 = 216 px : le bord est couvert
    assert noir(_pixel(out, 1.0, 540 - 130, 480)) and noir(_pixel(out, 1.0, 540, 1400))   # et pas plus large, ni ailleurs
    assert noir(_pixel(out, 1.8, 540, 480))                    # après : retirée
    assert abs(tp.duree(out) - tp.duree(fond)) < 0.1
    son = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(out)],
                         capture_output=True, text=True).stdout.strip()
    assert son == "aac"                                        # le son du témoin n'est pas touché
    assert tp.poser_couches(fond, [], tmp_path, tmp_path / "rien.mp4") == fond          # ne rien ajouter = le témoin tel quel


def test_porte_triche_refuse_un_rush_fabrique(tmp_path):
    """16/12 (Chat, CAP-TRICHE-1612) : jamais de clip généré en entier ni de faux rush pour remplacer une source absente.
    Cas réel : pilote Bernardo, 5 rushs du manifeste, chacun avec l'adresse de sa source ; contre-exemple : un rush « généré »."""
    (tmp_path / "v.wav").write_bytes(b"RIFF"); (tmp_path / "m.json").write_text("[]"); (tmp_path / "a.png").write_bytes(tp.PNG + b"x")
    base = {"script_par": "gemini", "script": "x", "voix": "v.wav", "mots": "m.json", "couches": [{"type": "asset", "fichier": "a.png"}]}
    reel = {**base, "rushs": [{"id": "DgvolZPxuE8", "source": "https://www.instagram.com/reel/DgvolZPxuE8"}]}
    assert tp.porte(reel, tmp_path) == []
    genere = {**base, "rushs": reel["rushs"] + [{"id": "plan4-trophee", "source": "https://exemple.test/x", "genere": True}]}
    assert tp.porte(genere, tmp_path) == ["rush fabriqué ou sans source réelle : plan4-trophee"]
    sans_source = {**base, "rushs": [{"id": "plan7", "source": ""}]}
    assert tp.porte(sans_source, tmp_path) == ["rush fabriqué ou sans source réelle : plan7"]
    hors_manifeste = {**reel, "plans": [{"clip": "DgvolZPxuE8"}, {"clip": "invente"}]}
    assert tp.porte(hors_manifeste, tmp_path) == ["rush fabriqué ou sans source réelle : invente"]


def test_lanceur_refuse_les_medias_tiers_en_archive_publique():
    """16/12 (sécurité) : l'archive « pilote-medias » de l'usine PUBLIQUE contenait des rushs de comptes tiers, téléchargeables 7 jours.
    Le lanceur refuse tout atelier qui collecte ou reprend ces rushs et les publie en archive non chiffrée (.bin = chiffré, comme boucle.yml)."""
    import importlib.util
    racine = Path(tp.__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("lancer", racine / "outils" / "lancer.py")
    l = importlib.util.module_from_spec(spec); spec.loader.exec_module(l)
    envoi = lambda nom, chemin: {"uses": "actions/upload-artifact@v4", "with": {"name": nom, "path": chemin}}
    collecte = {"run": "python outils/pilote_medias.py"}
    reprise = {"uses": "actions/download-artifact@v4", "with": {"name": "pilote-medias", "path": "medias"}}
    atelier = lambda *etapes: {"jobs": {"j": {"steps": list(etapes)}}}
    assert l.medias_tiers_exposes(atelier(collecte, envoi("pilote-medias", "pilote-sortie"))) == ["pilote-medias"]   # cas réel du 15/12
    assert l.medias_tiers_exposes(atelier(reprise, envoi("triche-pilote", "triche-sortie"))) == ["triche-pilote"]
    assert l.medias_tiers_exposes(atelier(collecte, envoi("pilote-medias", "medias.bin"))) == []                     # chiffré
    assert l.medias_tiers_exposes(atelier({"run": "python -m squabot.fabriquer"}, envoi("diagnostic", "sortie"))) == []  # pas de rush tiers
    for nom in ("pilote-medias.yml", "triche-pilote.yml"):
        if (racine / ".github" / "workflows" / nom).exists() and l.medias_tiers_exposes(l._yaml(racine / ".github" / "workflows" / nom)):
            assert any("médias tiers" in p for p in l.verifier(nom, {"id": "x", "run_medias": "1"}))                   # tant que l'atelier n'est pas corrigé
    assert l.verifier("fabriquer.yml", {"seul": "x"}) == []
