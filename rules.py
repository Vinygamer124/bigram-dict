"""Quy tắc riêng từng ngôn ngữ: chuẩn hóa, ký tự hợp lệ, lỗi cấu trúc, nhóm chính tả dễ nhầm."""
import re, unicodedata

# mã: (mã Tatoeba, regex một từ hợp lệ)
LANGS = {
    "ru": ("rus", r"[а-яё]+(-[а-яё]+)?"),
    "uk": ("ukr", r"[а-щьюяєіїґ]+(['-][а-щьюяєіїґ]+)?"),
    "bg": ("bul", r"[а-ъьюяѝ]+(-[а-ъьюяѝ]+)?"),
    "sr": ("srp", r"[абвгдђежзијклљмнњопрстћуфхцчџш]+"),
    "el": ("ell", r"[α-ωάέήίόύώϊϋΐΰ]+"),
    "he": ("heb", r"[א-ת]+(['\"][א-ת]*)?"),
    "fa": ("pes", r"[ءآأؤئابپتثجچحخدذرزژسشصضطظعغفقکگلمنوهیۀة\u200c]+"),
    "ur": ("urd", r"[ءآأؤئابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوۂہھیےۓۃ]+"),
    "hi": ("hin", r"[\u0900-\u094d\u0950-\u0963\u0971-\u097f]+"),
    "bn": ("ben", r"[\u0981-\u09cd\u09ce\u09d7\u09dc-\u09e3\u09f0\u09f1]+"),
    "ar": ("ara", r"[ء-غف-ي]+"),
    "ta": ("tam", r"[\u0b82-\u0bcd\u0bd7]+"),
    "ko": ("kor", r"[가-힣]+"),
    "th": ("tha", r"[\u0e01-\u0e3a\u0e40-\u0e4e]+"),
}
ROMAN_CORPUS = {"hi", "bn", "ta"}  # CC-100 có bản Latin hóa <mã>_rom

SR_LATIN = [("lj", "љ"), ("nj", "њ"), ("dž", "џ")] + list(zip("abvgdđežzijklmnoprstćufhcčš", "абвгдђежзијклмнопрстћуфхцчш"))

def sr_to_cyrillic(s):
    for a, b in SR_LATIN:
        s = s.replace(a, b)
    return s

def sr_to_latin(s):
    for a, b in SR_LATIN:
        s = s.replace(b, a)
    return s

def normalize(line, lang):
    line = unicodedata.normalize("NFC", line).lower().replace("\u2019", "'").replace("\u02bc", "'")
    if lang == "sr" and not re.search(r"[qwxy]", line):  # có q/w/x/y thì không phải tiếng Serbia
        line = sr_to_cyrillic(line)
    if lang in ("ar", "fa", "ur"):
        line = re.sub(r"[\u064b-\u0652\u0670\u0640\u0610-\u061a\u06d6-\u06ed]", "", line)
    if lang in ("fa", "ur"):
        line = line.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک")
    if lang == "ur":
        line = line.replace("ه", "ہ")
    if lang == "he":
        line = re.sub(r"[\u0591-\u05c7]", "", line).replace("׳", "'").replace("״", '"')
    if lang in ("hi", "bn", "ta"):
        line = line.replace("\u200c", "").replace("\u200d", "")
    return line

MARK = lambda c: unicodedata.category(c).startswith("M")
VIRAMA = "\u094d\u09cd\u0bcd"

def reject(w, lang):
    """Lý do loại nếu từ sai về cấu trúc, ngược lại None."""
    if not re.fullmatch(LANGS[lang][1], w):
        return "sai bảng chữ"
    if len(w) > 30:
        return "quá dài"
    if re.search(r"(.)\1\1", w):
        return "lặp 3 ký tự"
    if MARK(w[0]):
        return "dấu đứng đầu"
    if lang in ("hi", "bn", "ta"):
        signs = [c for c in w if MARK(c)]
        vowel = lambda c: "VOWEL SIGN" in unicodedata.name(c, "")
        if signs and any((vowel(a) or a in VIRAMA) and vowel(b) for a, b in zip(w, w[1:])):
            return "hai dấu nguyên âm liền nhau"
    if lang == "el":
        if "ς" in w[:-1] or w.endswith("σ"):
            return "sai dạng sigma"
        groups = re.findall(r"ου|ει|οι|αι|[αεηιουωάέήίόύώϊϋΐΰ]", w)
        if len(groups) > 1 and not re.search(r"[άέήίόύώΐΰ]", w):
            return "thiếu dấu trọng âm"
    if lang == "he" and (re.search(r"[ךםןףץ](?=[א-ת])", w) or re.search(r"[כמנפצ]$", w) and len(w) > 2):
        return "sai dạng chữ cuối"
    if lang == "ar" and re.search(r"[ةى](?=.)", w):
        return "ة/ى nằm giữa từ"
    if lang == "th" and w[0] in "\u0e30\u0e32\u0e33\u0e45":
        return "bắt đầu bằng nguyên âm sau"
    return None

def fold(w, lang):
    """Các cách viết hay bị nhầm lẫn nhau cho cùng một khóa."""
    if lang == "el":
        return "".join(c for c in unicodedata.normalize("NFD", w) if not MARK(c))
    table = {
        "ru": str.maketrans("ё", "е"), "uk": str.maketrans("ґї", "гі", "'"),
        "ar": str.maketrans("أإآىةؤئ", "ااايهوي"), "fa": str.maketrans("أآۀة", "ااهه", "\u200c"),
        "ur": str.maketrans("أآۃھۂ", "ااہہہ"), "hi": str.maketrans("ँ", "ं", "़"),
        "bn": str.maketrans("ীূ", "িু"), "he": str.maketrans("", "", "'\""),
    }.get(lang)
    return w.translate(table) if table else w
