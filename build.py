#!/usr/bin/env python3
"""Bigram + trigram đa ngôn ngữ, nhiều nguồn. Chỉ dùng thư viện chuẩn."""
import argparse, bz2, gzip, html, http.client, io, json, re, time, unicodedata, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

# mã: (mã Tatoeba, mã OpenSubtitles); mã Wikipedia trùng với mã ngôn ngữ
LANGS = {
    "ms": ("zsm", "ms"), "sv": ("swe", "sv"), "no": ("nob", "no"), "da": ("dan", "da"), "fi": ("fin", "fi"), "is": ("isl", "is"), "cs": ("ces", "cs"), "sk": ("slk", "sk"), "hu": ("hun", "hu"), "ro": ("ron", "ro"), "hr": ("hrv", "hr"), "sl": ("slv", "sl"), "sq": ("sqi", "sq"), "lt": ("lit", "lt"), "lv": ("lvs", "lv"), "et": ("est", "et"), "ca": ("cat", "ca"), "af": ("afr", "af"), "sw": ("swh", "sw")}
# (tên nguồn, ngân sách token): phụ đề nhiều nhất vì gần với văn nhắn tin
BUDGET = {"subtitles": 120_000_000, "wikipedia": 80_000_000, "tatoeba": 30_000_000}
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)*")
CA_WORD = re.compile(r"[^\W\d_]+(?:['·][^\W\d_]+)*")
BREAK = re.compile(r"[^\w\s']+|\d+|_")
UA = {"User-Agent": "multi-dict/1.0 (open-source keyboard dictionary)"}

def urls(lang):
    iso3, opus = LANGS[lang]
    return {"subtitles": f"https://object.pouta.csc.fi/OPUS-OpenSubtitles/v2018/mono/{opus}.txt.gz",
            "wikipedia": f"https://dumps.wikimedia.org/{lang}wiki/latest/{lang}wiki-latest-pages-articles.xml.bz2",
            "tatoeba": f"https://downloads.tatoeba.org/exports/per_language/{iso3}/{iso3}_sentences.tsv.bz2"}

def wiki_lines(f):
    """Lấy phần văn bản trong <text>, bỏ template/bảng/ref theo từng dòng."""
    inside, depth = False, 0
    for line in f:
        if "<text" in line:
            inside, depth, line = True, 0, line.split("<text", 1)[1].split(">", 1)[-1]
        if not inside:
            continue
        if "</text>" in line:
            inside, line = False, line.split("</text>")[0]
        line = html.unescape(line).strip()
        opened = line.count("{{") + line.count("{|")
        closed = line.count("}}") + line.count("|}")
        skip = depth > 0 or line.startswith(("|", "!", "{", "=", "[[Category", "#"))
        depth = max(0, depth + opened - closed)
        if skip:
            continue
        line = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->|<[^>]+>|\{\{.*?\}\}|'{2,}|https?://\S+", " ", line)
        line = re.sub(r"\[\[(?:[^\[\]|]*:)[^\[\]]*\]\]", " . ", line)
        yield re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)

def lines(name, url):
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120)
    opener = gzip.GzipFile if url.endswith(".gz") else bz2.BZ2File
    text = io.TextIOWrapper(opener(fileobj=raw) if opener is gzip.GzipFile else opener(raw), "utf-8", errors="replace")
    if name == "wikipedia":
        yield from wiki_lines(text)
    elif name == "tatoeba":
        for l in text:
            yield l.rstrip("\n").split("\t")[-1]
    else:
        yield from text

def segments(line, lang=""):
    line = unicodedata.normalize("NFC", line).lower().replace("\u2019", "'")
    # Catalan viết "col·legi": dấu chấm giữa là một phần của từ
    parts = re.split(r"[^\w\s'·]+|\d+|_", line) if lang == "ca" else BREAK.split(line)
    word = CA_WORD if lang == "ca" else WORD
    for seg in parts:
        words = [w.strip("'") for w in seg.split()]
        run = []
        for w in words + [""]:
            if len(w) <= 20 and word.fullmatch(w):
                run.append(w)
            else:
                if run:
                    yield run
                run = []

def prune(c, cap):
    floor = 1
    while len(c) > cap:
        for k in [k for k, v in c.items() if v <= floor]:
            del c[k]
        floor += 1

def count(source, budget, uni, bi, tri, cap, lang=""):
    used, next_prune = 0, 2_000_000
    for line in source:
        for run in segments(line, lang):
            used += len(run)
            uni.update(run)
            bi.update(f"{a} {b}" for a, b in zip(run, run[1:]))
            tri.update(f"{a} {b} {c}" for a, b, c in zip(run, run[1:], run[2:]))
        if used >= next_prune:
            prune(bi, cap); prune(tri, cap)
            next_prune += 2_000_000
            print(f"  {used:,} token | bigram {len(bi):,} | trigram {len(tri):,}", flush=True)
        if used >= budget:
            break
    return used

def group(counter, limit):
    out = defaultdict(list)
    for key, n in counter.most_common(limit):
        head, _, tail = key.rpartition(" ")
        out[head].append([tail, n])
    return out

def export(lang, uni, bi, tri, out, sources, pairs=1_000_000):
    out.mkdir(parents=True, exist_ok=True)
    words, ctx = group(bi, pairs), group(tri, pairs)
    total = sum(map(len, words.values()))
    meta = {"lang": lang, "pairs": total, "sources": sources,
            "license": "Wikipedia CC BY-SA 4.0; OpenSubtitles (opensubtitles.org) qua OPUS; Tatoeba CC BY 2.0 FR"}
    with open(out / f"final_{lang}.json", "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "words": words, "context": ctx}, f, ensure_ascii=False, separators=(",", ":"))
    top = [w for w, _ in uni.most_common(30_000)]
    keep = set(top)
    with gzip.open(out / f"{lang}.bin", "wt", encoding="utf-8", compresslevel=9) as o:
        for w in top:
            nxt = [x for x, _ in words.get(w, []) if x in keep][:3]
            o.write(f"{w}\t{uni[w]}\t{' '.join(nxt)}\n")
        # ngữ cảnh 2 từ: khoá có dấu cách; chỉ giữ 60.000 ngữ cảnh phổ biến nhất
        heads = sorted(ctx, key=lambda h: -sum(n for _, n in ctx[h]))
        written = 0
        for head in heads:
            nxt = [x for x, n in ctx[head] if x in keep and n >= 3][:3]
            if nxt and all(w in keep for w in head.split()):
                o.write(f"{head}\t0\t{' '.join(nxt)}\n")
                written += 1
                if written == 60_000:
                    break
    print(f"{lang}: {total:,} cặp, {written:,} ngữ cảnh 2 từ", flush=True)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--lang", required=True, choices=LANGS)
    p.add_argument("--out", default="dist", type=Path)
    p.add_argument("--max-minutes", type=float, default=330)
    p.add_argument("--cap", type=int, default=6_000_000)
    a = p.parse_args()
    uni, bi, tri, done = Counter(), Counter(), Counter(), {}
    start = time.time()
    for i, (name, url) in enumerate(urls(a.lang).items()):
        deadline = start + a.max_minutes * 60 * (i + 1) / 3
        def timed(src):
            for n, line in enumerate(src):
                if n % 10000 == 0 and time.time() > deadline:
                    return
                yield line
        print(f"== {a.lang} / {name}", flush=True)
        try:
            done[name] = count(timed(lines(name, url)), BUDGET[name], uni, bi, tri, a.cap, a.lang)
        except (OSError, EOFError, http.client.HTTPException) as e:
            print(f"::warning::{name} lỗi: {e}", flush=True)
    if not bi:
        raise SystemExit("Không tải được nguồn nào")
    export(a.lang, uni, bi, tri, a.out, done)

if __name__ == "__main__":
    main()
