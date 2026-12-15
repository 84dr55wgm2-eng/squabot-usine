"""Pas de fournisseur retiré et pas d'appel réseau pendant les tests."""
from pathlib import Path
import os
from unittest import TestCase, mock

from squabot import boucle, llm, yeux


class TestRelaisIA(TestCase):
    def test_aucun_ancien_endpoint_dans_le_code(self):
        racine = Path(__file__).resolve().parents[1]
        domaines = ("models." + "github.ai", "models." + "inference.ai.azure.com")
        suffixes = {".py", ".sh", ".yml", ".yaml", ".js", ".mjs", ".ts", ".json", ".ipynb"}
        fichiers = (p for p in racine.rglob("*") if p.is_file() and p.suffix in suffixes
                    and not any(d.startswith(".") and d != ".github"
                                for d in p.relative_to(racine).parts[:-1])
                    and not {"venv", "node_modules", "data"}.intersection(p.relative_to(racine).parts))
        mauvais = [str(p.relative_to(racine)) for p in fichiers
                   if any(h in p.read_text(encoding="utf-8", errors="replace").lower()
                          for h in domaines)]
        self.assertEqual(mauvais, [])

    def test_ecriture_et_cache_vision_ne_ressuscitent_pas_la_route(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "faux", "GITHUB_ACTIONS": "true",
                                          "SQUABOT_SONDE": "1"}, clear=True), \
             mock.patch.object(llm, "tpu_adresse", return_value=None), \
             mock.patch.object(yeux, "charger", return_value={"ok": [
                 {"nom": "github", "modele": "ancien"}
             ]}), mock.patch.object(yeux, "locale_si_prete", return_value=None):
            self.assertEqual(yeux.verifies(), [])
            for vision in (False, True):
                routes = llm.fournisseurs(vision=vision)
                self.assertTrue(routes)
                self.assertNotIn("github", [f[0] for f in routes])
                self.assertIn("ovh", [f[0] for f in routes])

    def test_second_jury_budget_et_pas_de_vote_duplique(self):
        with mock.patch.object(boucle, "gemini", return_value={"note": 7, "raison": "ok"}) as g:
            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ValueError):
                    boucle.gemini_second(["test"])
            with mock.patch.dict(os.environ, {"SQUABOT_JURY_SECOND_GRATUIT": "1",
                                              "GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=True):
                with self.assertRaises(ValueError):
                    boucle.gemini_second(["test"])
            g.assert_not_called()
            with mock.patch.dict(os.environ, {"SQUABOT_JURY_SECOND_GRATUIT": "1"}, clear=True):
                self.assertEqual(boucle.gemini_second(["test"])["note"], 7)
                g.assert_called_once_with(["test"], modele="gemini-3.5-flash-lite", tentatives=1)
