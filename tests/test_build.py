import gzip, json, sys, tempfile, unittest
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build

class T(unittest.TestCase):
    def test_pipeline(self):
        u, b, t = Counter(), Counter(), Counter()
        build.count(["Lập trình viên, l’homme 12 abc"] * 3, 100, u, b, t, 1000)
        self.assertEqual(t["lập trình viên"], 3)
        self.assertNotIn("viên l'homme", b)
        with tempfile.TemporaryDirectory() as d:
            build.export("vi", u, b, t, Path(d), {})
            j = json.loads(Path(d, "final_vi.json").read_text("utf-8"))
            self.assertEqual(j["context"]["lập trình"], [["viên", 3]])
            self.assertIn("lập trình\t0\tviên", gzip.open(Path(d, "vi.bin"), "rt", encoding="utf-8").read())

    def test_turkish_and_tagalog(self):
        self.assertEqual(list(build.segments("IŞIK İyi", "tr")), [["ışık", "iyi"]])
        self.assertEqual(list(build.segments("Mag-aral - araw-araw", "tl")), [["mag-aral"], ["araw-araw"]])

    def test_wiki(self):
        out = " ".join(build.wiki_lines(["<text a>[[Hà Nội|thủ đô]] đẹp\n", "{{Hộp\n", "rác\n", "}}\n", "hết</text>\n"]))
        self.assertIn("thủ đô đẹp", out)
        self.assertNotIn("rác", out)

if __name__ == "__main__":
    unittest.main()
