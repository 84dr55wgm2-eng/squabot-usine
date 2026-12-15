import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "outils"))
import lot_restauration as lot


def row(**changes):
    return dict({"id": "P01", "sha256": "a" * 64, "categorie": "score",
                 "source": "source.mkv", "debut_image": 0, "images": 30}, **changes)


class TestLot(unittest.TestCase):
    def test_labo_distingue_de_lot_complet(self):
        lot.manifest([row()], lab=True)
        with self.assertRaisesRegex(ValueError, "20 plans"):
            lot.manifest([row()])

    def test_chevauchement_interdit(self):
        with self.assertRaisesRegex(ValueError, "chevauchent"):
            lot.manifest([row(), row(id="P02", debut_image=29)], lab=True)

    def test_source_ailleurs_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside.mkv"
            outside.touch()
            folder = root / "private"
            folder.mkdir()
            with self.assertRaisesRegex(ValueError, "hors"):
                lot.source_path(folder, "../outside.mkv")

    def test_jury_et_plus_mauvaise_queue_bloquent(self):
        keys = [f"P{i:02}" for i in range(20)]
        metrics = lambda m, p: {"vmaf": {}, "ssimulacra2": {},
                                 "psnr_y_db": {"median": m, "p10": p}}
        scores = {i: {"lanczos": metrics(20, 18), "modele": metrics(21.1, 18.2)} for i in keys}
        reviews = {i: dict(identite="intacte", chiffres="intacts", scintillement="non_aggrave",
                           verifie=True) for i in keys}
        self.assertTrue(lot.decision(scores, reviews, False)["adoption"])
        self.assertFalse(lot.decision(scores, reviews, True)["adoption"])
        reviews[keys[0]]["chiffres"] = "non_applicable"
        self.assertFalse(lot.decision(scores, reviews, False, {keys[0]: "score"})["adoption"])
        reviews[keys[0]]["chiffres"] = "intacts"
        scores[keys[0]]["modele"] = metrics(25, 18)
        self.assertFalse(lot.decision(scores, reviews, False)["adoption"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requis")
    def test_arrondi_du_conteneur_ne_perd_pas_une_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mkv"
            lot.bench.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                           "testsrc2=size=288x512:rate=30", "-t", "2",
                           "-threads", "1", "-c:v", "ffv1", str(source)])
            master, weak = lot.prepare(row(sha256=lot.digest(source), debut_image=8, images=45),
                                       root, root, lab=True)
            scores = lot.bench.measure(master, weak, lot.bench.video_info(master), root / "scores",
                                       index_aligned=True)
            self.assertEqual(scores["ssim"]["frames"], 45)

    def test_chronologie_moyenne_trompeuse(self):
        from unittest.mock import patch
        report = json.dumps({"frames": [{"best_effort_timestamp": n} for n in (0, 15, 16, 30)],
                             "streams": [{"time_base": "1/30"}]})
        with patch.object(lot.bench, "run", return_value=report):
            with self.assertRaisesRegex(ValueError, "chronologie"):
                lot.timeline(Path("source.mkv"), lot.Fraction(3), 4)


if __name__ == "__main__":
    unittest.main()
