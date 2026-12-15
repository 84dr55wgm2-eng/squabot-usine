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
    assert tp.porte(vrai, tmp_path) == ["moteur de couches (l'exécuteur ne sait pas poser ces couches)"]
    src = (Path(tp.__file__)).read_text()
    assert 'base / "voix.ogg"' not in src and 'fiche["script"]' not in src and "-FINAL.mp4" not in src
