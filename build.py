#!/usr/bin/env python3
"""Tạo từ điển ghép từ tiếng Việt (A -> B) từ dump Wikipedia. Chỉ dùng thư viện chuẩn."""
import argparse, bz2, gzip, html, json, re, shutil, sqlite3, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

MILESTONES = [10_000, 50_000, 100_000, 500_000, 1_000_000]
BASE = "https://dumps.wikimedia.org/viwiki/"
UA = {"User-Agent": "vi-bigram-dict/1.0 (GitHub Actions; open-source keyboard dictionary)"}

# ---------- âm tiết tiếng Việt ----------
TONES = "\u0300\u0301\u0303\u0309\u0323"
SYLLABLE = re.compile(
    r"^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?"
    r"[aăâeêioôơuưy]{1,3}(ch|ng|nh|[cmnpt])?$")

def _nfc(s): return unicodedata.normalize("NFC", s)

# chuẩn hoá vị trí dấu về kiểu mới: hoà, hoá, khoẻ, thuý
STYLE = []
for t in TONES:
    for a, b in (("o", "a"), ("o", "e"), ("u", "y")):
        STYLE.append((_nfc(a + t) + b, a + _nfc(b + t)))

def normalize_syllable(w):
    for old, new in STYLE:
        if w.endswith(old) and not (old[1] == "y" and w[:-2].endswith("q")):
            return w[:-2] + new
    return w

def is_vietnamese(w):
    if len(w) > 8:
        return False
    plain = "".join(c for c in unicodedata.normalize("NFD", w) if c not in TONES)
    return bool(SYLLABLE.match(_nfc(plain)))

# ---------- làm sạch wikitext ----------
def clean(text):
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<(math|code|source|syntaxhighlight|gallery)\b.*?</\1>", " . ", text, flags=re.S | re.I)
    for _ in range(6):  # template lồng nhau
        text, n = re.subn(r"\{\{[^{}]*\}\}", " . ", text)
        if not n:
            break
    text = re.sub(r"\{\|.*?\|\}", " . ", text, flags=re.S)
    text = re.sub(r"\[\[(?:Tập tin|File|Hình|Image|Thể loại|Category):(?:[^\[\]]|\[\[[^\]]*\]\])*\]\]", " . ", text, flags=re.I)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[https?://[^\s\]]*|https?://\S+", " . ", text)
    text = re.sub(r"<[^>]+>|'{2,}", "", text)
    return _nfc(html.unescape(text)).lower()

def bigrams(text):
    for segment in re.split(r"[^\w\s]+|\n+|_", clean(text)):
        prev = None
        for w in segment.split():
            w = normalize_syllable(w)
            if not is_vietnamese(w):
                prev = None
                continue
            if prev:
                yield prev, w
            prev = w

# ---------- dump ----------
def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120)

def dump_url(date):
    return f"{BASE}{date}/viwiki-{date}-pages-articles.xml.bz2"

def latest_date():
    dates = sorted(re.findall(r'href="(\d{8})/"', fetch(BASE).read().decode()), reverse=True)
    for d in dates:  # bỏ qua dump đang tạo dở
        try:
            urllib.request.urlopen(urllib.request.Request(dump_url(d), headers=UA, method="HEAD"), timeout=60)
            return d
        except OSError:
            pass
    sys.exit("Không tìm thấy dump viwiki")

def pages(path):
    with bz2.open(path, "rb") as f:
        context = ET.iterparse(f, events=("start", "end"))
        _, root = next(context)
        for event, el in context:
            if event != "end" or el.tag.rsplit("}", 1)[-1] != "page":
                continue
            ns = el.findtext("{*}ns")
            text = el.findtext("{*}revision/{*}text") or ""
            redirect = el.find("{*}redirect") is not None
            yield text if ns == "0" and not redirect else ""
            root.clear()

# ---------- cơ sở dữ liệu (chính là checkpoint) ----------
def open_db(path, min_count):
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS pairs(a TEXT, b TEXT, c INTEGER, PRIMARY KEY(a,b)) WITHOUT ROWID;
    CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT);
    """)
    saved = get(db, "min_count")
    if saved and int(saved) != min_count:
        sys.exit(f"Checkpoint dùng min_count={saved}, không thể đổi giữa chừng")
    put(db, "min_count", min_count)
    db.execute(f"CREATE INDEX IF NOT EXISTS ok ON pairs(c) WHERE c >= {int(min_count)}")
    db.commit()
    return db

def get(db, k, default=None):
    row = db.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
    return row[0] if row else default

def put(db, k, v):
    db.execute("INSERT OR REPLACE INTO state VALUES(?,?)", (k, str(v)))

def export(db, out, size, min_count, name=None):
    rows = db.execute(
        f"SELECT a,b,c FROM pairs WHERE c >= {int(min_count)} ORDER BY c DESC, a, b LIMIT ?", (size,))
    words, total = {}, 0
    for a, b, c in rows:
        words.setdefault(a, []).append([b, c])
        total += 1
    meta = {"target": size, "pairs": total, "pages": int(get(db, "pages", 0)),
            "dump": get(db, "dump"), "license": "CC BY-SA 4.0",
            "source": "Wikipedia tiếng Việt"}
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name or f'dict_{size}'}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "words": words}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Đã xuất {path}: {total:,} cặp", flush=True)

def android_db(db, out, size, min_count):
    path = out / "suggest.db"
    path.unlink(missing_ok=True)
    target = sqlite3.connect(path)
    target.execute("CREATE TABLE bigram(prev TEXT, next TEXT, freq INTEGER, PRIMARY KEY(prev,next)) WITHOUT ROWID")
    target.executemany("INSERT INTO bigram VALUES(?,?,?)", db.execute(
        f"SELECT a,b,c FROM pairs WHERE c >= {int(min_count)} ORDER BY c DESC, a, b LIMIT ?", (size,)))
    target.commit()
    target.close()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", default="work", type=Path)
    p.add_argument("--out", default="dist", type=Path)
    p.add_argument("--dump", type=Path, help="dùng file .xml.bz2 có sẵn")
    p.add_argument("--min-count", type=int, default=3)
    p.add_argument("--batch", type=int, default=500)
    p.add_argument("--show", type=int, default=50, help="số từ mới in ra mỗi đợt, 0 = in hết")
    p.add_argument("--max-minutes", type=float, default=300)
    p.add_argument("--milestones", default=",".join(map(str, MILESTONES)))
    a = p.parse_args()
    start = time.time()
    goals = sorted(int(x) for x in a.milestones.split(","))
    a.work.mkdir(parents=True, exist_ok=True)
    a.out.mkdir(parents=True, exist_ok=True)
    db = open_db(a.work / "state.db", a.min_count)
    status = a.work / "status.txt"
    if get(db, "finished"):
        status.write_text("done")
        return print("Đã hoàn thành từ trước.")

    dump = a.dump
    if not dump:
        date = get(db, "dump") or latest_date()  # cố định 1 bản dump để resume đúng
        put(db, "dump", date); db.commit()
        dump = a.work / f"viwiki-{date}.xml.bz2"
        if not dump.exists():
            print("Đang tải", dump_url(date), flush=True)
            tmp = dump.with_suffix(".part")
            with fetch(dump_url(date)) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            tmp.rename(dump)

    done = int(get(db, "pages", 0))
    reached = int(get(db, "reached", 0))  # số mốc đã xuất
    batch = Counter()

    def commit(n):
        nonlocal reached
        with db:  # số đếm và vị trí được lưu trong cùng 1 transaction
            new = []
            for (x, y), c in batch.items():
                total_c = db.execute(
                    "INSERT INTO pairs VALUES(?,?,?) ON CONFLICT(a,b) DO UPDATE SET c=c+excluded.c RETURNING c",
                    (x, y, c)).fetchone()[0]
                if total_c - c < a.min_count <= total_c:  # vừa đạt chuẩn, mỗi cặp chỉ in 1 lần
                    new.append((total_c, x, y))
            put(db, "pages", n)
        batch.clear()
        new.sort(reverse=True)
        for c, x, y in new[:a.show or None]:
            print(f"  + {x} {y} ({c})")
        if a.show and len(new) > a.show:
            print(f"  ... và {len(new) - a.show:,} từ mới khác")
        total = db.execute(f"SELECT count(*) FROM pairs WHERE c >= {a.min_count}").fetchone()[0]
        print(f"trang {n:,} | cặp đạt chuẩn {total:,}", flush=True)
        while reached < len(goals) and total >= goals[reached]:
            export(db, a.out, goals[reached], a.min_count)
            reached += 1
            with db:
                put(db, "reached", reached)
        return reached == len(goals)

    def finish():
        for size in goals[:reached]:  # xuất lại bằng số đếm cuối cùng (chất lượng hơn)
            export(db, a.out, size, a.min_count, f"final_{size}")
        if reached < len(goals):  # hết Wikipedia trước khi đạt mốc
            export(db, a.out, goals[-1], a.min_count, "final_all")
        android_db(db, a.out, goals[-1], a.min_count)
        with db:
            put(db, "finished", 1)
        status.write_text("done")

    n = 0
    for n, text in enumerate(pages(dump), 1):
        if n <= done:
            continue
        batch.update(bigrams(text))
        if n % a.batch == 0:
            if commit(n):
                return finish()
            if time.time() - start > a.max_minutes * 60:
                status.write_text("continue")
                return print("Hết thời gian, đã lưu checkpoint.")
    commit(max(n, done))
    finish()

if __name__ == "__main__":
    main()
