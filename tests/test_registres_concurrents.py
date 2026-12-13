"""Tests d'intégration du pousseur sur un dépôt local jetable."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

RACINE = Path(__file__).resolve().parents[1]
POUSSER = RACINE / "outils" / "pousser.sh"
LECONS = "data/analyse/lecons.yaml"
JOURNAL = "data/analyse/lancements.jsonl"


def git(d, *args):
    r = subprocess.run(["git", "-C", str(d), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, check=True, timeout=20)
    return r.stdout


def ecrire(d, p, valeur):
    f = d / p
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(valeur, encoding="utf-8")


def registre(d, *lecons):
    ecrire(d, LECONS, yaml.safe_dump({"lecons": list(lecons)}, sort_keys=False))


def l(lid, **k):
    return {"id": lid, **k}


class RegistresConcurrents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = Path(self.tmp.name)
        self.orig, self.a, self.b = p / "origin", p / "a", p / "b"
        for d in (self.orig, self.a, self.b):
            d.mkdir()
        git(self.orig, "init", "--bare", "-b", "main")
        git(self.a, "clone", str(self.orig), ".")
        self.config(self.a)
        registre(self.a, l("initiale", statut="reglee", regle="Pas de retour en arrière."))
        self.commit(self.a)
        git(self.a, "push", "origin", "HEAD")
        git(self.b, "clone", str(self.orig), ".")
        self.config(self.b)

    def config(self, d):
        git(d, "config", "user.name", "Test Registres")
        git(d, "config", "user.email", "test@example.invalid")
        git(d, "config", "commit.gpgsign", "false")

    def commit(self, d):
        git(d, "add", "-A")
        git(d, "commit", "-m", "Atelier fictif")

    def pousser(self, d):
        return subprocess.run(["bash", str(POUSSER), "1"], cwd=d, text=True,
                              capture_output=True, timeout=30)

    def distant(self, p):
        return git(self.orig, "show", f"main:{p}")

    def test_lecon_distante_et_edits_locaux_touches_a_la_meme_ligne(self):
        registre(self.a, l("initiale", statut="reglee", regle="Pas de retour en arrière."),
                 l("regle-distante", statut="reglee", regle="Nouvelle règle."))
        registre(self.b, l("initiale", statut="reglee", regle="Pas de retour en arrière.", garde="test_local"))
        self.commit(self.a)
        self.commit(self.b)
        git(self.a, "push", "origin", "HEAD")
        r = self.pousser(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(yaml.safe_load(self.distant(LECONS))["lecons"],
                         [l("initiale", statut="reglee", regle="Pas de retour en arrière.", garde="test_local"),
                          l("regle-distante", statut="reglee", regle="Nouvelle règle.")])

    def test_deux_insertions_et_deux_creations_du_meme_journal(self):
        for d, nom in ((self.a, "a"), (self.b, "b")):
            registre(d, l("initiale", statut="reglee", regle="Pas de retour en arrière."),
                     l(nom, statut="a_traiter"))
            ecrire(d, JOURNAL, '{"atelier":"' + nom + '"}\n')
            self.commit(d)
        git(self.a, "push", "origin", "HEAD")
        r = self.pousser(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([x["id"] for x in yaml.safe_load(self.distant(LECONS))["lecons"]],
                         ["initiale", "a", "b"])
        self.assertEqual(self.distant(JOURNAL), '{"atelier":"a"}\n{"atelier":"b"}\n')

    def test_fast_forward_ne_retrograde_pas_une_regle_ni_ne_perd_son_texte(self):
        registre(self.a, l("initiale", statut="a_traiter", regle="Texte obsolète."))
        self.commit(self.a)
        r = self.pousser(self.a)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(yaml.safe_load(self.distant(LECONS))["lecons"],
                         [l("initiale", statut="reglee", regle="Pas de retour en arrière.")])

    def test_suppression_de_fichier_preserve_registre_sur_fast_forward(self):
        (self.a / LECONS).unlink()
        self.commit(self.a)
        r = self.pousser(self.a)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("id: initiale", self.distant(LECONS))

    def test_le_journal_ne_perd_pas_le_prefixe_et_ne_deduplique_pas_la_base(self):
        ecrire(self.a, JOURNAL, '{"n":0}\n{"n":0}\n')
        self.commit(self.a)
        git(self.a, "push", "origin", "HEAD")
        git(self.b, "pull", "--ff-only")
        for d, n in ((self.a, 1), (self.b, 2)):
            with (d / JOURNAL).open("a") as f:
                f.write('{"n":' + str(n) + '}\n')
            self.commit(d)
        git(self.a, "push", "origin", "HEAD")
        r = self.pousser(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.distant(JOURNAL), '{"n":0}\n{"n":0}\n{"n":1}\n{"n":2}\n')

    def test_publication_peut_lire_les_lecons_reconstituees_sans_ecriture(self):
        from squabot import lecons
        f = self.a / LECONS
        avant = f.read_bytes()
        with patch.object(lecons, "_f", return_value=f), patch.object(
                lecons, "gelees", return_value={"ajoutee": l("ajoutee", statut="reglee", regle="Règle.")}):
            valeurs = lecons.charger(restaurer_sur_disque=False)
            self.assertIn("ajoutee", [x["id"] for x in valeurs])
            self.assertEqual(f.read_bytes(), avant)
            lecons.charger()
            self.assertNotEqual(f.read_bytes(), avant)

    def test_conflit_meme_champ_refuse_sans_rien_pousser(self):
        for d, nom in ((self.a, "a"), (self.b, "b")):
            registre(d, l("initiale", statut="reglee", regle=nom))
            self.commit(d)
        git(self.a, "push", "origin", "HEAD")
        avant = git(self.orig, "rev-parse", "main")
        moi = git(self.b, "rev-parse", "HEAD")
        r = self.pousser(self.b)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("registre protégé", r.stdout)
        self.assertEqual(git(self.orig, "rev-parse", "main"), avant)
        self.assertEqual(git(self.b, "rev-parse", "HEAD"), moi)

    def test_conflit_par_champ_fusionne_les_edits_independants(self):
        for d, k in ((self.a, {"garde": "nouveau test"}), (self.b, {"motif": "nouveau motif"})):
            registre(d, l("initiale", statut="reglee", regle="Pas de retour en arrière.", **k))
            self.commit(d)
        git(self.a, "push", "origin", "HEAD")
        r = self.pousser(self.b)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(yaml.safe_load(self.distant(LECONS))["lecons"],
                         [l("initiale", statut="reglee", regle="Pas de retour en arrière.",
                            garde="nouveau test", motif="nouveau motif")])


if __name__ == "__main__":
    unittest.main()
