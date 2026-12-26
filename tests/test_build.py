import bz2, json, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build

class T(unittest.TestCase):
    def test_text(self):
        got = list(build.bigrams("[[Học tập|Học hành]] {{x}} chăm chỉ, hòa bình world cup quý gì"))
        self.assertIn(("học", "hành"), got)
        self.assertIn(("hoà", "bình"), got)
        self.assertIn(("quý", "gì"), got)
        self.assertNotIn(("chỉ", "hoà"), got)
        self.assertFalse(any("world" in p for p in got))

    def test_resume_and_stop(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            page = "<page><ns>0</ns><revision><text>{}</text></revision></page>"
            texts = ["học hành", "học tập", "học sinh", "nhà cửa"]
            (d / "x.bz2").write_bytes(bz2.compress(
                ("<mediawiki>" + "".join(page.format(t) for t in texts) + "</mediawiki>").encode()))
            cmd = [sys.executable, str(ROOT / "build.py"), "--dump", d / "x.bz2", "--work", d / "w",
                   "--out", d / "o", "--min-count", "1", "--batch", "1", "--milestones", "2,3"]
            subprocess.run(cmd + ["--max-minutes", "0"], check=True)
            self.assertEqual((d / "w/status.txt").read_text(), "continue")
            subprocess.run(cmd, check=True)
            self.assertEqual((d / "w/status.txt").read_text(), "done")
            self.assertEqual(json.loads((d / "o/dict_3.json").read_text())["meta"]["pairs"], 3)
            db = sqlite3.connect(d / "w/state.db")
            self.assertEqual(db.execute("SELECT sum(c) FROM pairs").fetchone()[0], 3)
            db.close()

if __name__ == "__main__":
    unittest.main()
