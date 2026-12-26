#!/usr/bin/env python3
"""Tạo từ điển ghép từ tiếng Anh (A -> B) từ dump Wikipedia tiếng Anh. Chỉ dùng thư viện chuẩn."""
import argparse, bz2, gzip, html, json, re, shutil, sqlite3, sys, time, urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

MILESTONES = [10_000, 50_000, 100_000, 500_000, 1_000_000]
BASE = "https://dumps.wikimedia.org/enwiki/"
UA = {"User-Agent": "en-bigram-dict/1.0 (GitHub Actions; open-source keyboard dictionary)"}

# ---------- từ tiếng Anh ----------
WORD = re.compile(r"[a-z]+(?:'[a-z]+)?")

def is_english(w):
    if len(w) == 1:
        return w in ("a", "i")
    return len(w) <= 20 and bool(WORD.fullmatch(w))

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
    return html.unescape(text).lower().replace("\u2019", "'")

def bigrams(text):
    for segment in re.split(r"[^\w\s']+|\n+|_", clean(text)):
        prev = None
        for w in segment.split():
            w = w.strip("'")
            if not is_english(w):
                prev = None
                continue
            if prev:
                yield prev, w
            prev = w

# ---------- dump ----------
def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120)

def latest_parts():
    """Danh sách URL các phần của bản dump enwiki mới nhất đã tạo xong."""
    dates = sorted(re.findall(r'href="(\d{8})/"', fetch(BASE).read().decode()), reverse=True)
    for d in dates:
        try:
            job = json.load(fetch(f"{BASE}{d}/dumpstatus.json"))["jobs"]["articlesdump"]
        except (OSError, KeyError, ValueError):
            continue
        found = []
        for name in job.get("files", {}):
            m = re.search(r"pages-articles(\d+)\.xml-p(\d+)p\d+\.bz2$", name)
            if m:
                found.append((int(m[1]), int(m[2]), name))
        if job.get("status") == "done" and found:
            return d, [f"{BASE}{d}/{name}" for _, _, name in sorted(found)]
    sys.exit("Không tìm thấy dump enwiki")

def download(url, path):
    if path.exists():
        return
    print("Đang tải", url, flush=True)
    tmp = path.with_suffix(".part")
    with fetch(url) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.rename(path)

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
            "source": "Wikipedia tiếng Anh"}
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
    p.add_argument("--dump", type=Path, nargs="+", help="dùng các file .xml.bz2 có sẵn")
    p.add_argument("--min-count", type=int, default=3)
    p.add_argument("--batch", type=int, default=500)
    p.add_argument("--show", type=int, default=50, help="số từ mới in ra mỗi đợt, 0 = in hết")
    p.add_argument("--max-minutes", type=float, default=300)
    p.add_argument("--max-rows", type=int, default=15_000_000, help="vượt mức này thì bỏ cặp hiếm")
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

    if a.dump:
        parts = [str(x) for x in a.dump]
    elif get(db, "parts"):
        parts = json.loads(get(db, "parts"))  # cố định 1 bản dump để resume đúng
    else:
        date, parts = latest_parts()
        put(db, "dump", date); put(db, "parts", json.dumps(parts)); db.commit()

    done = int(get(db, "pages", 0))
    reached = int(get(db, "reached", 0))  # số mốc đã xuất
    batch = Counter()
    part = int(get(db, "part", 0))
    offset = int(get(db, "offset", 0))  # số trang đã xử lý trong phần hiện tại
    commits = 0

    def prune():
        for limit in (1, a.min_count - 1):
            rows = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
            if rows <= a.max_rows or limit < 1:
                return
            db.execute("DELETE FROM pairs WHERE c <= ?", (limit,))
            print(f"Dọn cặp hiếm (<= {limit} lần), trước đó có {rows:,} cặp", flush=True)

    def commit(n, pos):
        nonlocal reached, commits
        commits += 1
        with db:  # số đếm và vị trí được lưu trong cùng 1 transaction
            new = []
            for (x, y), c in batch.items():
                total_c = db.execute(
                    "INSERT INTO pairs VALUES(?,?,?) ON CONFLICT(a,b) DO UPDATE SET c=c+excluded.c RETURNING c",
                    (x, y, c)).fetchone()[0]
                if total_c - c < a.min_count <= total_c:  # vừa đạt chuẩn, mỗi cặp chỉ in 1 lần
                    new.append((total_c, x, y))
            put(db, "pages", n)
            put(db, "part", pos[0])
            put(db, "offset", pos[1])
            if commits % 20 == 0:
                prune()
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

    n = done
    for i in range(part, len(parts)):
        path = Path(parts[i])
        if not a.dump:
            path = a.work / parts[i].rsplit("/", 1)[-1]
            download(parts[i], path)
        print(f"Phần {i + 1}/{len(parts)}: {path.name}", flush=True)
        for pos, text in enumerate(pages(path), 1):
            if pos <= offset:
                continue
            n += 1
            batch.update(bigrams(text))
            if n % a.batch == 0:
                if commit(n, (i, pos)):
                    return finish()
                if time.time() - start > a.max_minutes * 60:
                    status.write_text("continue")
                    return print("Hết thời gian, đã lưu checkpoint.")
        offset = 0
        full = commit(n, (i + 1, 0))  # xong một phần
        if not a.dump:
            path.unlink()
        if full:
            break
    finish()

if __name__ == "__main__":
    main()
