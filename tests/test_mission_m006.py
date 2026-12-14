import io
import json
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from squabot import file_fabrication as file, garde_fabrication as garde, voix

UTC = timezone.utc


def test_file_ne_garde_que_les_creneaux_admissibles_et_les_trie():
    maintenant = datetime(2026, 12, 13, 8, tzinfo=UTC)
    videos = [
        dict(id="a", statut="a_fabriquer", date_prevue="2026-12-14 12:00"),
        dict(id="z", statut="a_fabriquer", date_prevue="2026-12-13 12:00"),
        dict(id="x", statut="a_fabriquer", voix_reessayer_apres="2026-12-13T09:00:00+00:00"),
        dict(id="r", statut="prete"),
    ]
    assert file.selection(videos, lambda v: True, maintenant=maintenant) == ["z", "a"]
    assert file.selection(videos, lambda v: True, seul="x", maintenant=maintenant) == []
    assert file.selection(videos, lambda v: True, seul="x",
                          maintenant=datetime(2026, 12, 13, 9, tzinfo=UTC)) == ["x"]


def test_reprise_jour_a_minuit_pacifique_meme_en_ete():
    assert file.prochaine_voix(True, datetime(2026, 12, 13, 7, tzinfo=UTC)).isoformat() == "2026-12-13T08:05:00+00:00"
    assert file.prochaine_voix(True, datetime(2026, 7, 1, 6, tzinfo=UTC)).isoformat() == "2026-07-01T07:05:00+00:00"
    assert file.prochaine_voix(False, datetime(2026, 7, 1, 6, tzinfo=UTC)).minute == 10


@pytest.mark.parametrize("journal,quotidienne,attendus", [
    ('{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}', True, 2),
    ('{"quotaId":"GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}', False, 4),
])
def test_quota_distinct_et_404_pas_reessaye(monkeypatch, journal, quotidienne, attendus):
    trace = []
    def refus(req, timeout):
        manque = "/mort:" in req.full_url
        trace.append(manque)
        raise urllib.error.HTTPError(req.full_url, 404 if manque else 429, "", None,
                                     io.BytesIO(journal.encode()))
    monkeypatch.setattr(voix, "_paires", lambda: [("faux-jeton", "mort"), ("faux-jeton", "actif")])
    for nom in ("GEMINI_PLEINS", "_SERVI", "_PASSES", "_ABSENTS"):
        monkeypatch.setattr(voix, nom, set())
    monkeypatch.setattr(voix, "_RYTHME", dict(dernier=0, ecart=0))
    monkeypatch.setattr(urllib.request, "urlopen", refus)
    monkeypatch.setattr("time.sleep", lambda _: None)
    with pytest.raises(voix.QuotaVoix) as e:
        voix._gemini_audio({})
    assert e.value.quotidienne is quotidienne
    assert "faux-jeton" not in str(e.value)
    assert sum(trace) == 1 and len(trace) == attendus


@pytest.mark.parametrize("programme,etape,etat,code", [
    ("etape('medias'); time.sleep(8)", "medias", "delai_etape", 124),
    ("etape('controle'); time.sleep(.1); sys.exit(7)", "controle", "sortie", 7),
])
def test_garde_point_ferme_et_sans_donnee_privee(tmp_path, programme, etape, etat, code):
    rapport = tmp_path / "diagnostic.json"
    commande = [sys.executable, "-c", "import time,sys; from squabot.garde_fabrication import etape; " + programme,
                "https://exemple.invalid/jeton-prive"]
    assert garde.surveiller(commande, rapport, total=10, par_etape=2, intervalle=.03, grace=.1) == code   # 13/12 : marge (machine chargée)
    resultat = rapport.read_text()
    r = json.loads(resultat)
    assert r["etape"] == etape and r["etat"] == etat
    assert "jeton" not in resultat and list(tmp_path.iterdir()) == [rapport]


def test_publication_independante_et_diagnostic_sur_echec():
    p = Path(__file__).resolve().parents[1] / ".github/workflows/fabriquer.yml"
    jobs = yaml.safe_load(p.read_text())["jobs"]
    assert "publier" not in jobs
    steps = jobs["fabriquer"]["steps"]
    i = next(i for i, s in enumerate(steps) if s.get("id") == "enregistrer")
    diag = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))
    signal = next(s for s in steps[i + 1:] if "publier.yml" in s.get("run", ""))
    assert "steps.enregistrer.outputs.prete == 'oui'" in signal["if"]
    assert "github.event.repository.default_branch" in signal["if"]
    assert diag["if"] == "always()" and diag["with"]["path"].endswith("/fabrication-public.json")


def test_file_de_fabrication_prend_les_20_places():
    """14/12 (créateur : « j'ai décidé qu'on utilise les 20 ») : la file sert les 20 machines de l'atelier, plus 10."""
    videos = [dict(id=f"v{i:02d}", statut="a_fabriquer", date_prevue="2026-12-14 12:00") for i in range(25)]
    assert len(file.selection(videos, lambda v: True, maintenant=datetime(2026, 12, 14, 9, tzinfo=UTC))) == 20
