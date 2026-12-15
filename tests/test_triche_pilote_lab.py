import json
from pathlib import Path
import shutil
import tempfile
import unittest
from outils.triche_pilote_lab import ID, render, valider_entree


class Canari(unittest.TestCase):
    def test_refus_entrees_reelles(self):
        for ident, upstream in (("sujet-reel", ""), (ID, "123"), ("", "")):
            with self.subTest(ident=ident, upstream=upstream), self.assertRaises(ValueError):
                valider_entree(ident, upstream)
        valider_entree(ID, "")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg absent")
    def test_rendu_et_aucun_jury_invente(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "resultat"
            render(out)
            self.assertEqual({p.name for p in out.iterdir()},
                             {"synth.mp4", "planche.jpg", "cutplan.json", "jury.json"})
            self.assertTrue((out / "planche.jpg").read_bytes().startswith(b"\xff\xd8"))
            r = json.loads((out / "jury.json").read_bytes())
            self.assertEqual(r["statut"], "NON_EVALUABLE")
            self.assertEqual(r["mesures_techniques"]["images"], 30)
            self.assertEqual(r["mesures_techniques"]["pistes_audio"], 1)
