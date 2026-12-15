"""Bilan du banc C1 sur GitHub : les durées viennent des horodatages des travaux (valeurs attendues calculées à la main)."""
import outils.c1_mesure as m


def _job(nom, cree, debut, fin, etapes=()):
    return {"name": nom, "created_at": cree, "started_at": debut, "completed_at": fin,
            "steps": [{"name": n, "started_at": a, "completed_at": b} for n, a, b in etapes]}


def test_bilan_depuis_les_horodatages():
    T = "2026-12-15T10:%sZ"
    run = {"created_at": T % "00:00"}
    jobs = [
        _job("plan", T % "00:01", T % "00:05", T % "00:10"),
        _job("scene (0)", T % "00:11", T % "00:20", T % "01:00",
             [(m.INSTALLER, T % "00:22", T % "00:40"), (m.RENDRE, T % "00:40", T % "00:50"), (m.ENVOYER, T % "00:50", T % "00:53")]),
        _job("scene (1)", T % "00:11", T % "00:40", T % "01:30",
             [(m.INSTALLER, T % "00:42", T % "01:00"), (m.RENDRE, T % "01:00", T % "01:14"), (m.ENVOYER, T % "01:14", T % "01:19")]),
        _job("join", T % "01:31", T % "01:41", None,
             [(m.INSTALLER, T % "01:43", T % "01:50"), (m.RECEVOIR, T % "01:50", T % "01:56"), ("Assembler", T % "01:56", None)]),
    ]
    b = m.bilan(run, jobs, [{"seconds": 9.5}, {"seconds": 13.0}], {"seconds": 2.0}, fin=T % "02:10")
    assert b["voies"] == 2
    assert b["file_attente_s"] == {"plans_max": 29, "plans_mediane": 19.0, "assemblage": 10}
    assert b["installation_ffmpeg_s"]["plans_max"] == 18
    assert b["rendu_s"] == {"plus_longue_voie": 13.0, "somme_des_voies": 22.5, "etape_max": 14}
    assert b["transferts_s"] == {"envoi_max": 5, "envoi_mediane": 4.0, "telechargement": 6}
    assert b["phase_plans_s"] == 79          # 10:00:11 → 10:01:30
    assert b["assemblage_s"] == 2.0
    assert b["total_s"] == 130


def test_bilan_refuse_un_releve_vide():
    import pytest
    with pytest.raises(ValueError):
        m.bilan({"created_at": "2026-12-15T10:00:00Z"}, [], [], {"seconds": 1}, fin="2026-12-15T10:01:00Z")
