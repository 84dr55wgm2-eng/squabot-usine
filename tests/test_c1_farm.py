import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import outils.c1_farm as c1


class SyntheticFarm(unittest.TestCase):
    def test_manifest_and_lanes(self):
        s=c1.load(c1.MANIFEST)
        self.assertEqual(sum(x["frames"] for x in s),720)
        for n in (1,5,20):
            pieces=[x["id"] for i in range(n) for x in s[i::n]]
            self.assertEqual(sorted(pieces),sorted(x["id"] for x in s))
            self.assertEqual(len(set(pieces)),20)

    def test_fingerprint_and_one_scene_change(self):
        s=c1.load(c1.MANIFEST)
        patch=[{**x,"color":"aaaaaa"} if i==7 else x for i,x in enumerate(s)]
        self.assertEqual(sum(c1.key(x,"p")==c1.key(y,"p") for x,y in zip(s,patch)),19)
        self.assertNotEqual(c1.key(s[0],"p"),c1.key(s[0],"q"))

    def test_reject_corrupt_and_missing_receipts(self):
        with TemporaryDirectory() as d:
            d=Path(d)
            v,m=c1.paths(d,"a"*64)
            v.write_bytes(b"fake")
            self.assertIsNone(c1.lookup(d,"a"*64))
            m.write_text(json.dumps({"scene_key":"a"*64,"sha256":"b"*64}))
            with self.assertRaisesRegex(ValueError,"corrupt"):
                c1.lookup(d,"a"*64)
            self.assertFalse((d/"out"/"master.mp4").exists())

    def test_reject_duplicate_receipts_before_mux(self):
        with TemporaryDirectory() as d:
            d=Path(d)
            s=c1.load(c1.MANIFEST)[:1]
            h=c1.key(s[0],"test")
            for k in ("a","b"):
                p=d/k; p.mkdir()
                v,m=c1.paths(p,h)
                v.write_bytes(b"fake")
                m.write_text(json.dumps({"scene_key":h,"sha256":c1.media_hash(v)}))
            with self.assertRaisesRegex(ValueError,"exactly one receipt.*: 2"):
                c1.assemble(s,"test",[d/"a",d/"b"],d/"out")
            self.assertFalse((d/"out"/"master.mp4").exists())

    def test_bounds(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"manifest.json"
            p.write_text('{"schema":"c1.synthetic.v1","scenes":[{"id":"../../test","frames":30,"color":"ffeedd","x":0}]}')
            with self.assertRaises(ValueError):
                c1.load(p)


class OneSceneResume(unittest.TestCase):
    """Reprise d'une seule scène : seul le plan modifié est refait, les autres viennent des objets déjà rendus."""

    def test_revise_renders_only_the_changed_scene(self):
        import shutil
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg absent")
        s=[{"id":"s00","frames":2,"color":"102030","x":0},{"id":"s01","frames":3,"color":"405060","x":10}]
        with TemporaryDirectory() as d:
            d=Path(d)
            p=c1.fingerprint()
            self.assertEqual(c1.build(s,p,d/"lane0",1)["rendered"],2)
            r=c1.revise(s,p,[d/"lane0"],d/"reprise",1,"e03030")
            self.assertEqual((r["rendered"],r["hits"]),(1,1))
            self.assertEqual(r["master"]["frames"],5)
            self.assertEqual(len(list((d/"reprise"/"objects").glob("*.mp4"))),1)
            self.assertTrue((d/"reprise"/"master"/"master.mp4").is_file())
            with self.assertRaisesRegex(ValueError,"must change"):
                c1.revise(s,p,[d/"lane0"],d/"pareil",1,"405060")
