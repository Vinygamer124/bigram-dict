import bz2, json, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build

class T(unittest.TestCase):
    def test_text(self):
        got = list(build.bigrams("[[New York|The city]] {{x}} don\u2019t stop, 'hello world' caf\u00e9 au lait"))
        self.assertIn(("the", "city"), got)
        self.assertIn(("don't", "stop"), got)
        self.assertIn(("hello", "world"), got)
        self.assertIn(("au", "lait"), got)
        self.assertNotIn(("stop", "hello"), got)

    def test_resume_and_stop(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            page = "<page><ns>0</ns><revision><text>{}</text></revision></page>"
            texts = ["good morning", "good night", "good luck", "thank you"]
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
