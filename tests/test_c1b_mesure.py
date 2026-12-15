"""Banc C1b en conteneur : démarrage du conteneur, file, rendu et total viennent des horodatages (valeurs calculées à la main)."""
import outils.c1b_mesure as m


def _job(nom, cree, debut, fin, etapes=()):
    return {"name": nom, "created_at": cree, "started_at": debut, "completed_at": fin,
            "steps": [{"name": n, "started_at": a, "completed_at": b} for n, a, b in etapes]}


def test_bilan_conteneur():
    T = "2026-12-15T10:%sZ"
    run = {"created_at": T % "00:00"}
    jobs = [
        _job("plan", T % "00:01", T % "00:05", T % "00:10"),
        _job("scene (0)", T % "00:11", T % "00:20", T % "01:00",
             [(m.CONTENEUR, T % "00:21", T % "00:33"), (m.RENDRE, T % "00:40", T % "00:50"), (m.ENVOYER, T % "00:50", T % "00:53")]),
        _job("scene (1)", T % "00:11", T % "00:40", T % "01:30",
             [(m.CONTENEUR, T % "00:41", T % "01:01"), (m.RENDRE, T % "01:02", T % "01:14"), (m.ENVOYER, T % "01:14", T % "01:19")]),
        _job("join", T % "01:31", T % "01:41", None,
             [(m.CONTENEUR, T % "01:42", T % "01:47"), (m.RECEVOIR, T % "01:50", T % "01:56"), (m.ASSEMBLER, T % "01:56", T % "02:10")]),
    ]
    plans = [{"seconds": 9.5, "rows": [{"cycles_s": 4.0}, {"cycles_s": 5.0}]}, {"seconds": 12.0, "rows": [{"cycles_s": 11.0}]}]
    b = m.bilan(run, jobs, plans, {"seconds": 2.0})
    assert b["voies"] == 2
    assert b["file_attente_s"] == {"plans_max": 29, "plans_mediane": 19.0, "assemblage": 10}
    assert b["demarrage_conteneur_s"] == {"plans_max": 20, "plans_mediane": 16.0, "assemblage": 5}
    assert b["rendu_s"]["plus_longue_voie"] == 12.0 and b["rendu_s"]["etape_max"] == 12
    assert b["cycles_par_plan_s"] == {"mediane": 5.0, "max": 11.0, "plans": 3}
    assert b["total_s"] == 130            # 10:00:00 → fin de l'assemblage 10:02:10
    assert b["hors_rendu_s"] == 118       # total − plus longue voie, arrondi
