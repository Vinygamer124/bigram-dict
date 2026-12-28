"""Sinh các cách gõ Latin cho từ Hindi, Bengali, Tamil để tra ngược."""
import re, unicodedata

# Tên Unicode của ký tự -> âm Latin
SPECIAL = {"NGA": "ng", "NYA": "ny", "CA": "ch", "CHA": "chh", "TTA": "t", "TTHA": "th", "DDA": "d", "DDHA": "dh",
           "NNA": "n", "NNNA": "n", "SHA": "sh", "SSA": "sh", "LLA": "l", "LLLA": "zh", "RRA": "r", "YYA": "y"}
VOWEL = {"A": "a", "AA": "aa", "I": "i", "II": "ee", "U": "u", "UU": "oo", "E": "e", "EE": "e", "AI": "ai",
         "O": "o", "OO": "o", "AU": "au", "VOCALIC R": "ri", "CANDRA O": "o", "CANDRA E": "e"}

def base(word, lang):
    """Latin hóa chuẩn; phụ âm không có dấu mang 'a'."""
    out, open_ = [], False
    for c in unicodedata.normalize("NFC", word):
        name = unicodedata.name(c, "")
        if " LETTER " in name:
            key = name.split(" LETTER ")[1]
            if open_:
                out.append("a")
            if key in VOWEL:
                out.append(VOWEL[key]); open_ = False
            else:
                out.append(SPECIAL.get(key, key[:-1].lower() if key.endswith("A") else key.lower()))
                open_ = True
        elif "VOWEL SIGN" in name:
            out.append(VOWEL.get(name.split("VOWEL SIGN ")[1], "")); open_ = False
        elif "VIRAMA" in name:
            open_ = False
        elif "ANUSVARA" in name or "CANDRABINDU" in name:
            if open_:
                out.append("a")
            out.append("n"); open_ = False
    if open_ and lang == "ta":
        out.append("a")  # Tamil không nuốt 'a' cuối từ
    return "".join(c for c in "".join(out) if c.isascii())

RULES = [("aa", "a"), ("ee", "i"), ("oo", "u"), ("v", "w"), ("chh", "ch"), ("ph", "f"), ("th", "t"), ("dh", "d"),
         (r"chchh?", "ch"), ("chchh", "cch"), ("nr", "ndr"),
         (r"e$", "ey"), (r"(?<=[aiou][^aeiou])a(?=[^aeiou][aiou])", "")]

def variants(word, lang, limit=48):
    """(chính, mọi biến thể). Khung phụ âm (nmst) để gõ tắt."""
    main = base(word, lang)
    seen = {main}
    if word[-1:] in ("\u0901", "\u0902", "\u0981", "\u0982") and main.endswith("n"):
        seen.add(main[:-1])  # नहीं được gõ là "nahi"
    for a, b in RULES:
        for s in sorted(seen):
            if len(seen) < limit:
                seen.add(re.sub(a, b, s))
    skeleton = main[:1] + re.sub(r"[aeiou]", "", main[1:])
    return main, {s for s in seen if s}, skeleton

def table(words, lang, observed):
    """words: [(từ, tần suất)] giảm dần. Giữ biến thể có thật trong văn bản Latin, cách viết chính và khung."""
    keys = {}
    for w, n in words:
        main, all_, skeleton = variants(w, lang)
        for key in all_ | {skeleton}:
            seen = observed.get(key, 0)
            if key == main or seen >= 3 or (key == skeleton and len(key) >= 3) or (not observed and key in all_):
                keys.setdefault(key, []).append(w)
    return {k: v[:5] for k, v in sorted(keys.items()) if k}
