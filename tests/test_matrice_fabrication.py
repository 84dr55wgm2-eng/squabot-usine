"""Stock-15: synthetic IDs and no live GitHub, release, or publish operation."""
from pathlib import Path
import json
import tempfile
import unittest

from squabot.file_fabrication import selection
from squabot.matrice_fabrication import handle, publier_lot, resoudre_lot

BASE = Path(__file__).resolve().parents[1]
WORKFLOW = BASE / ".github/workflows/fabriquer.yml"
KEY = "cle-synthetique-atelier"
ID = "2026-01-01-secret-temoin"


class TestMatriceFabrication(unittest.TestCase):
    def test_output_never_contains_private_id(self):
        fixtures = [{"id": ID, "statut": "a_fabriquer"},
                    {"id": "autre", "statut": "prete"}]
        ids = selection(fixtures, lambda _: True)
        old_output = json.dumps(ids)
        self.assertIn(ID, old_output)
        new_output = json.dumps(publier_lot(ids, KEY))
        self.assertNotIn(ID, new_output)
        self.assertNotIn(KEY, new_output)
        self.assertEqual(json.loads(new_output), [handle(ID, KEY)])

    def test_private_checkout_resolution_and_stable_lock(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            secret_handle = handle(ID, KEY)
            for name in (ID, "000-insertion-plus-tard"):
                (root / name).mkdir()
                (root / name / "video.json").write_text("{}")
            self.assertEqual(resoudre_lot(root, secret_handle, KEY), ID)
            self.assertEqual(publier_lot([ID], KEY)[0], secret_handle)
            self.assertNotEqual(handle(ID, "rotation-cle"), secret_handle)
            with self.assertRaises(ValueError):
                resoudre_lot(root, secret_handle, "rotation-cle")
            (root / ID / "video.json").unlink()
            with self.assertRaises(ValueError):
                resoudre_lot(root, secret_handle, KEY)

    def test_empty_and_invalid_inputs(self):
        self.assertEqual(publier_lot([], KEY), [])
        for bad in ("../externe", "-option", "invalide\nmasque", ID + "/enfant"):
            with self.assertRaises(ValueError):
                handle(bad, KEY)
        with self.assertRaises(ValueError):
            publier_lot([ID], "")
        with self.assertRaises(ValueError):
            publier_lot([ID, ID], KEY)

    def test_symlink_is_not_resolved(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "cible").mkdir()
            (root / "cible" / "video.json").write_text("{}")
            (root / ID).symlink_to(root / "cible", target_is_directory=True)
            with self.assertRaises(ValueError):
                resoudre_lot(root, handle(ID, KEY), KEY)

    def test_workflow_does_not_export_raw_ids(self):
        wf = WORKFLOW.read_text()
        self.assertNotIn("steps.l.outputs.ids", wf)
        self.assertNotIn("matrix.id", wf)
        self.assertIn("publier_lot(ids, os.environ['CLE_MATRICE'])", wf)
        self.assertIn("resoudre_lot(", wf)
        self.assertIn("::add-mask::", wf)
        self.assertIn("Matrice de fabrication non transmise", wf)


if __name__ == "__main__":
    unittest.main()
