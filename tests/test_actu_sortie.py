import datetime as dt
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from squabot import actu_sortie as a, radar_actu as r
from outils.banc_actu_sortie import rejouer

H = a.instant("2026-01-10T12:00Z")
URL = "https://example.org/communique"
SORTIE = H + dt.timedelta(minutes=12)


def evenement(age=10, name="x-01"):
    return {"evenement_id": name, "date_evenement": (H - dt.timedelta(hours=age)).isoformat(),
            "source_evenement": URL, "verifie_le": (H - dt.timedelta(minutes=3)).isoformat(),
            "niches": {"a": .8}, "alias": ["Camille gagne la finale"], "videos": ["mon-id"]}


def serie(vals=(30, 45, 60), decal=0):
    pts = [(H - dt.timedelta(minutes=m + decal)).isoformat() for m in (30, 15, 0)]
    return {"source": "google-trends-web", "comparabilite": "meme-serie", "url": URL, "geo": "FR",
            "requete": "Camille résultat finale",
            "points": [{"fin": t, "lu_le": t, "valeur": v} for t, v in zip(pts, vals)]}


class Actu(unittest.TestCase):
    def test_duree_36_h_relative_a_la_sortie(self):
        e = evenement(35.8)
        self.assertEqual(a.tranche(e, SORTIE, H), "perime")
        self.assertEqual(a.tranche(evenement(35.7), SORTIE, H), "frais")

    def test_timezone_obligatoire_sur_la_preuve(self):
        e = evenement() | {"date_evenement": "2026-01-10"}
        self.assertEqual(a.tranche(e, SORTIE, H), "date_non_verifiee")
        self.assertEqual(a.instant("2026-01-10T02:00-05:00"), a.instant("2026-01-10T07:00Z"))

    def test_on_ne_backdate_pas_la_verification(self):
        e = evenement() | {"verifie_le": SORTIE.isoformat()}
        self.assertEqual(a.tranche(e, SORTIE, H), "date_non_verifiee")

    def test_rss_et_presse_ne_prouvent_pas_demande(self):
        for source in ("google-actus", "google-trends-rss", "wikipedia", "gdelt", "youtube-suggest"):
            self.assertEqual(a.phase(serie() | {"source": source}, H, SORTIE), "inconnu")

    def test_montee_pic_chute_et_bruit(self):
        for vals, etat in (((30, 40, 63), "monte"), ((30, 68, 70), "pic"), ((75, 92, 65), "chute"),
                           ((0, 2, 3), "inconnu"), ((32, 34, 33), "inconnu"), ((30, 80, 78), "inconnu")):
            self.assertEqual(a.phase(serie(vals), H, SORTIE), etat, vals)

    def test_expiration_et_fuite_du_futur(self):
        self.assertEqual(a.phase(serie(decal=35), H, SORTIE), "inconnu")
        e = serie()
        e["points"][-1]["lu_le"] = SORTIE.isoformat()
        self.assertEqual(a.phase(e, H, SORTIE), "inconnu")

    def test_doublon_meme_chaine_et_jour_de_paris(self):
        v = evenement() | {"id": "nouvelle", "compte": "a"}
        w = v | {"id": "autre-titre", "statut": "envoyee", "date_prevue": "2026-01-10 07:00"}
        self.assertTrue(a.deja(v, SORTIE, [w]))
        self.assertFalse(a.deja(v, SORTIE, [w | {"compte": "b"}]))
        self.assertFalse(a.deja(v, SORTIE, [w | {"statut": "rejete"}]))
        self.assertTrue(a.deja(v, SORTIE, [w | {"date_prevue": "2026-01-09 23:59", "sortie_youtube": "2026-01-09T23:10Z"}]))

    def test_alias_ambigus_et_pas_de_rapprochement_nom_seul(self):
        e = evenement()
        self.assertEqual(a.trouver({"evenements": [e]}, "a", "Camille", asof=H), {})
        self.assertEqual(a.trouver({"evenements": [e, evenement(name="x-02")]}, "a",
                                   "Camille gagne la finale", asof=H), {})
        self.assertEqual(a.trouver({"evenements": [e]}, "a", video_id="mon-id", asof=H), e)

    def test_classement_avec_niche_et_fraicheur(self):
        e = evenement() | {"interet": serie()}
        data = {"evenements": [e]}
        self.assertEqual(a.ordonner(["rumeur", "Camille gagne la finale"], data, "a", H, SORTIE)[0],
                         "Camille gagne la finale")
        self.assertEqual(a.seo(data, "a", "Camille gagne la finale", H), "Camille résultat finale")

    def test_meme_document_et_pas_de_date_ia(self):
        e = evenement() | {"interet": serie()}
        v = a.developper({"compte": "a", "id": "nouvelle", "date_evenement": "inventee"}, e)
        self.assertEqual(a.decision(v, SORTIE, H, {"evenements": [e]}), "monte")
        self.assertEqual(a.decision(v | {"date_evenement": H.isoformat()}, SORTIE, H, {"evenements": [e]}),
                         "date_non_verifiee")
        self.assertNotIn("date_evenement", a.developper(v, {}))

    def test_pas_de_collision_deux_evenements_distincts(self):
        e = evenement() | {"interet": serie()}
        v = dict(e, compte="a", id="nouvelle")
        w = {"compte": "a", "id": "autre", "sortie_youtube": SORTIE.isoformat(), "statut": "envoyee"}
        self.assertEqual(a.decision(v, SORTIE, H, {"evenements": [e]}, [w]), "creneau_occupe")

    def test_frais_avant_ancien_dans_les_memes_creneaux(self):
        b = evenement(1, "x-02") | {"interet": serie(), "videos": ["autre"], "alias": []}
        e = evenement(20) | {"interet": serie()}
        pair = [(None, {"id": "mon-id", "compte": "a", "date_prevue": "2026-01-10 13:07"}),
                (None, {"id": "autre", "compte": "a", "date_prevue": "2026-01-10 13:17"})]
        self.assertEqual(a.trier_sorties(pair, {"evenements": [e, b]}, H, lambda _, q: q, lambda _: False),
                         [a.instant("2026-01-10T12:17Z"), a.instant("2026-01-10T12:07Z")])

    def test_garde_upload_ne_demande_pas_de_jeton(self):
        from squabot import publier
        v = {"id": "old", "compte": "a", "titre": "Ancien"}
        with TemporaryDirectory() as tmp, patch.dict("os.environ", SQUABOT_ACTU_SORTIE="strict"):
            with patch.object(publier, "VIDEOS", Path(tmp)), patch.object(publier.config, "RACINE", Path(tmp)):
                with patch.object(publier, "_jeton") as jeton:
                    with self.assertRaises(a.AttenteActu): publier.envoyer_youtube(v, Path(tmp) / "absent.mp4", None)
                    jeton.assert_not_called()

    def test_rss_date_sans_renommer_heure_evenement(self):
        flux = b'<rss><channel><item><title>Une requete</title><pubDate>Sat, 10 Jan 2026 11:00:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(r.tendances(flux)[0]["timestamp_flux"], "2026-01-10T11:00:00+00:00")
        self.assertNotIn("date_evenement", r.tendances(flux)[0])
        self.assertEqual(r.actualites(flux, H - dt.timedelta(hours=2)), [])
        with self.assertRaises(ValueError): r.tendances(b'<!DOCTYPE rss><rss/>')

    def test_calendrier_4_sports_heure_de_debut_non_finale(self):
        for ligue in r.SPORTS:
            x = {"id": "123", "date": "2026-01-10T10:00Z", "status": {"type": {"state": "post", "completed": True}}}
            m = r.calendrier(json.dumps({"events": [x]}), ligue, H)[0]
            self.assertTrue(m["final_observe"])
            self.assertIsNone(r.creneau_post_match(m, H))
            self.assertEqual(r.creneau_post_match(m | {"fin_confirmee": "2026-01-10T11:25Z"}, H), SORTIE)
            self.assertIsNone(r.creneau_post_match(m | {"fin_confirmee": "2026-01-10T10:00Z"}, H))

    def test_banc_retrospectif_avoue_l_absence_de_serie(self):
        row = {"sortie": SORTIE.isoformat(), "au_plus_tot": (H - dt.timedelta(hours=40)).isoformat(),
               "au_plus_tard": (H - dt.timedelta(hours=34)).isoformat()}
        self.assertEqual(rejouer([row])["lignes"][0]["age"], "indetermine")
        self.assertFalse(rejouer([row])["lignes"][0]["admis"])


if __name__ == "__main__":
    unittest.main()


def test_registre_actu_dates_reelles(tmp_path):
    """M1-21b (13/12) : seuls les matchs TERMINÉS entrent au registre, avec l'heure du coup d'envoi ; un sujet qui nomme
    les deux équipes retrouve son match ; un sujet vieux de plus de 36 h est « périmé »."""
    import datetime as dt
    from squabot import actu_sortie, registre_actu
    now = dt.datetime(2026, 12, 13, 22, 0, tzinfo=dt.timezone.utc)
    def eq(n, c): return {"team": {"displayName": n, "shortDisplayName": c, "location": n}}
    tableau = {"events": [
        {"id": "701", "name": "Arsenal at Real Madrid", "date": "2026-12-13T20:00Z",
         "status": {"type": {"state": "post", "completed": True}},
         "competitions": [{"competitors": [eq("Real Madrid", "Madrid"), eq("Arsenal", "Arsenal")]}]},
        {"id": "702", "name": "Lyon at Lens", "date": "2026-12-13T21:30Z",
         "status": {"type": {"state": "in", "completed": False}},
         "competitions": [{"competitors": [eq("Lens", "Lens"), eq("Lyon", "Lyon")]}]},
        {"id": "703", "name": "Nice at Brest", "date": "2026-12-11T18:00Z",
         "status": {"type": {"state": "post", "completed": True}},
         "competitions": [{"competitors": [eq("Brest", "Brest"), eq("Nice", "Nice")]}]}]}
    def lire(url):
        if "soccer/uefa.champions" in url and "20261213" in url: return tableau
        raise OSError("vide")
    n = registre_actu.alimenter(tmp_path, maintenant=now, lire=lire)
    data = actu_sortie.catalogue(tmp_path)
    ids = {e["evenement_id"] for e in data["evenements"]}
    assert n == 2 and ids == {"espn:uefa.champions:701", "espn:uefa.champions:703"}       # le match en cours n'entre pas
    e = actu_sortie.trouver(data, "story2fou", "Le Real Madrid humilie Arsenal en Ligue des champions", asof=now)
    assert e.get("evenement_id") == "espn:uefa.champions:701"
    assert actu_sortie.trouver(data, "story2fou", "Arsenal signe un défenseur", asof=now) == {}   # une seule équipe : abstention
    assert actu_sortie.tranche(e, now + dt.timedelta(hours=10), now) == "frais"
    vieux = actu_sortie.trouver(data, "story2fou", "Brest bat Nice", asof=now)
    assert actu_sortie.tranche(vieux, now + dt.timedelta(hours=1), now) == "perime"
    # réseau coupé : le registre n'est pas effacé
    assert registre_actu.alimenter(tmp_path, maintenant=now, lire=lambda u: (_ for _ in ()).throw(OSError())) == 2
    assert len(actu_sortie.catalogue(tmp_path)["evenements"]) == 2
