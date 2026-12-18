"""17/12 : le pilote triche exécute un plan au format de l'exécuteur (outils/monter_plan.py) dicté par Gemini ;
la porte reste fermée tant que le script et la voix ne viennent pas de Gemini."""
import importlib.util, json, subprocess
from pathlib import Path

ICI = Path(__file__).resolve().parents[1]


def _charger():
    spec = importlib.util.spec_from_file_location("triche_pilote", ICI / "outils" / "triche_pilote.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def _ff(*a): subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True)


def _monte(tmp_path, monkeypatch, script_par="gemini"):
    vid = "2099-01-01-essai"
    don = tmp_path / "donnees"; (don / "data" / "videos" / vid).mkdir(parents=True)
    (don / "data" / "videos" / vid / "video.json").write_text(json.dumps({"titre": "Essai", "sources": ["x/clipA"]}))
    med = tmp_path / "medias"; med.mkdir()
    _ff("-f", "lavfi", "-i", "testsrc2=s=1280x720:d=6:r=25", "-f", "lavfi", "-i", "sine=d=6", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(med / "clipA.mp4"))
    tri = don / "data" / "triche" / vid; tri.mkdir(parents=True)
    _ff("-f", "lavfi", "-i", "sine=f=220:d=1.5", str(tri / "vo1.wav"))
    (tri / "cutplan.json").write_text(json.dumps({
        "format": "monter_plan", "script_par": script_par, "script": "Il croyait à une attaque.",
        "da": {"fond": "#0B0B10", "accents": {"menthe": "#3FE0C0"}},
        "plans": [{"source": "clipA", "de": 0.5, "a": 3.0, "mise": "plein", "crop": [0.2, 0, 0.6, 1], "son": "voix",
                   "voix": [{"fichier": "vo1.wav", "de": 0.2}]},
                  {"source": "clipA", "de": 3.0, "a": 5.0, "mise": "plein", "crop": [0.3, 0, 0.7, 1], "son": "original"}],
        "sous_titres": [{"de": 0.2, "a": 1.7, "texte": "il croyait à une attaque"}]}))
    sortie = tmp_path / "sortie"
    monkeypatch.setenv("VIDEO_ID", vid); monkeypatch.setenv("SQUABOT_DONNEES", str(don)); monkeypatch.setenv("MEDIAS", str(med))
    monkeypatch.setenv("TRICHE_SORTIE", str(sortie)); monkeypatch.delenv("TRICHE_DRIVE", raising=False)
    m = _charger(); m.SORTIE = sortie
    monkeypatch.setattr(m, "appeler", lambda *a, **k: (_ for _ in ()).throw(AssertionError("pas de clé API en mode triche")))
    return m, sortie, vid


def test_plan_monter_execute_par_l_executeur(tmp_path, monkeypatch):
    m, sortie, vid = _monte(tmp_path, monkeypatch)
    from squabot import passerelle
    deposes = []
    monkeypatch.setattr(passerelle, "deposer", lambda f, nom, e, *a: deposes.append((Path(f).name, nom)) or "lien")
    m.main()
    assert deposes == [(f"{vid}-triche.mp4", f"triche-{vid}-CANDIDAT-a-juger.mp4"), ("apercu.mp4", f"triche-{vid}-APERCU.mp4"),
                       ("planche.jpg", f"triche-{vid}-PLANCHE.jpg")]     # 18/12 : candidat, aperçu < 10 Mo et planche au Drive
    final = sortie / f"{vid}-triche.mp4"
    assert final.is_file() and final.stat().st_size > 10_000
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(final)],
                       capture_output=True, text=True)
    assert "1080,1920" in r.stdout


def test_porte_fermee_si_le_script_n_est_pas_de_gemini(tmp_path, monkeypatch):
    import pytest
    m, sortie, vid = _monte(tmp_path, monkeypatch, script_par="squabot")
    with pytest.raises(SystemExit) as e:
        m.main()
    assert "PORTE TRICHE" in str(e.value)
