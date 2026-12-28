import gzip, sys, tempfile, unittest
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build, roman, rules

class T(unittest.TestCase):
    def test_rules(self):
        for lang, w in [("ru", "привет"), ("el", "καλημέρα"), ("he", "שלום"), ("hi", "नमस्ते"),
                        ("bn", "আমি"), ("ta", "வணக்கம்"), ("ar", "مدرسة"), ("ko", "안녕"), ("ur", "پاکستان")]:
            self.assertIsNone(rules.reject(w, lang), (lang, w))
        for lang, w in [("ru", "приveт"), ("uk", "мы"), ("el", "καλημερα"), ("he", "שלומ"),
                        ("hi", "ािक"), ("ar", "مدرةس"), ("ru", "даааа")]:
            self.assertIsNotNone(rules.reject(w, lang), (lang, w))

    def test_normalize(self):
        self.assertEqual(rules.normalize("Ljubav", "sr"), "љубав")
        self.assertEqual(rules.sr_to_latin("љубав"), "ljubav")
        self.assertEqual(rules.normalize("مَدْرَسَة", "ar"), "مدرسة")

    def test_select_and_export(self):
        a = Counter({"привет": 900, "здравствуйте": 100, "превет": 8, "мусор": 90})
        b = Counter({"привет": 500, "здравствуйте": 80, "превет": 4})
        c = Counter({"привет": 100, "превет": 3})
        words, out = build.select("ru", {"a": a, "b": b, "c": c}, None, {"привет", "здравствуйте"})
        self.assertIn("привет", words)
        self.assertNotIn("превет", words)
        self.assertEqual(out["мусор"], "chỉ có ở một nguồn")
        with tempfile.TemporaryDirectory() as d:
            build.export("ru", words, out, Counter({"привет здравствуйте": 5}), Counter(), Path(d), {}, {})
            text = gzip.open(Path(d, "ru.bin"), "rt", encoding="utf-8").read()
            self.assertIn("привет\t1500\tздравствуйте", text)

    def test_roman(self):
        keys = roman.table([("नमस्ते", 10)], "hi", Counter({"namastey": 5}))
        for k in ("namaste", "namastey", "nmst"):
            self.assertIn("नमस्ते", keys.get(k, []), (k, list(keys)))

    def test_fixes(self):
        for lang, word, key in [("hi", "नहीं", "nahi"), ("hi", "अच्छा", "acha"), ("bn", "ভালো", "bhalo"), ("ta", "நன்றி", "nandri")]:
            self.assertIn(key, roman.variants(word, lang)[1], word)
        self.assertEqual(list(build.segments("2020년 안녕", "ko", str.split)), [["안녕"]])
        c = Counter({"है": 5000, "हैः": 10})
        self.assertNotIn("हैः", build.select("hi", {"a": c, "b": c}, None, {"है", "हैः"})[0])
        with tempfile.TemporaryDirectory() as d:
            for ext in ("dic", "aff"):
                Path(d, "fa-IR." + ext).touch()
            self.assertEqual(build.find_speller(d, "fa").name, "fa-IR")


if __name__ == "__main__":
    unittest.main()
