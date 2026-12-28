#!/usr/bin/env python3
"""Từ điển unigram/bigram/trigram cho ngôn ngữ khó: nhiều nguồn, lọc nhiều tầng."""
import argparse, bz2, gzip, html, http.client, io, json, lzma, re, subprocess, time, urllib.request
from collections import Counter, defaultdict
from pathlib import Path
import roman
from rules import LANGS, ROMAN_CORPUS, fold, normalize, reject, sr_to_latin

# nguồn: ngân sách token. Mỗi nguồn là một "phiếu" độc lập khi lọc.
BUDGET = {"subtitles": 100_000_000, "wikipedia": 60_000_000, "cc100": 120_000_000,
          "wikiother": 20_000_000, "tatoeba": 20_000_000}
UA = {"User-Agent": "multi-dict/2.0 (open-source keyboard dictionary)"}
DUMPS = "https://dumps.wikimedia.org/{0}{1}/latest/{0}{1}-latest-{2}"

def urls(lang):
    pages = "pages-articles.xml.bz2"
    return {
        "subtitles": [f"https://object.pouta.csc.fi/OPUS-OpenSubtitles/v2018/mono/{lang}.txt.gz"],
        "wikipedia": [DUMPS.format(lang, "wiki", pages)],
        "cc100": [f"https://data.statmt.org/cc-100/{lang}.txt.xz"],
        "wikiother": [DUMPS.format(lang, p, pages) for p in ("wikisource", "wikibooks", "wikiquote", "wikinews")],
        "tatoeba": [f"https://downloads.tatoeba.org/exports/per_language/{LANGS[lang][0]}/{LANGS[lang][0]}_sentences.tsv.bz2"],
    }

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

def open_url(url):
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120)
    if url.endswith(".gz"):
        stream = gzip.GzipFile(fileobj=raw)
    elif url.endswith(".xz"):
        stream = lzma.LZMAFile(raw)
    else:
        stream = bz2.BZ2File(raw)
    return io.TextIOWrapper(stream, "utf-8", errors="replace")

def lines(name, url):
    text = open_url(url)
    if name.startswith("wiki"):
        yield from wiki_lines(text)
    elif name == "tatoeba":
        for l in text:
            yield l.rstrip("\n").split("\t")[-1]
    else:
        yield from text

# Dấu câu ngắt chuỗi bigram; cả cụm có chữ số ("2020년") bị bỏ để không sinh mảnh từ
BREAK = re.compile(r"[.,;:!?()\[\]{}<>«»“”„…—–/\\|=+*%&$@~^_।॥،؛؟۔·]+|\s[-\"']+\s|\S*\d\S*")

def tokenizer(lang):
    if lang == "th":  # tiếng Thái không có dấu cách
        from pythainlp.tokenize import word_tokenize
        return lambda s: word_tokenize(s, engine="newmm", keep_whitespace=False)
    return str.split

def segments(line, lang, split):
    for part in BREAK.split(normalize(line, lang)):
        run = []
        for w in split(part) + [""]:
            w = w.strip("'\"-\u200c")
            if w and not reject(w, lang):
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

def count(source, budget, uni, bi, tri, cap, lang, split):
    used, next_prune, last = 0, 2_000_000, None
    for line in source:
        if line == last:  # phụ đề và web hay lặp nguyên dòng
            continue
        last = line
        for run in segments(line, lang, split):
            used += len(run)
            uni.update(run)
            bi.update(f"{a} {b}" for a, b in zip(run, run[1:]))
            tri.update(f"{a} {b} {c}" for a, b, c in zip(run, run[1:], run[2:]))
        if used >= next_prune:
            prune(uni, cap); prune(bi, cap); prune(tri, cap)
            next_prune += 2_000_000
            print(f"  {used:,} token | từ {len(uni):,} | bigram {len(bi):,}", flush=True)
        if used >= budget:
            break
    return used

def wiktionary(lang):
    try:
        titles = open_url(DUMPS.format(lang, "wiktionary", "all-titles-in-ns0.gz"))
        return {normalize(t.strip(), lang).replace("_", " ") for t in titles}
    except (OSError, EOFError, http.client.HTTPException) as e:
        print(f"::warning::wiktionary lỗi: {e}", flush=True)
        return set()

def find_speller(root, lang):
    """Đường dẫn (không đuôi) tới bộ hunspell trong kho LibreOffice."""
    found = [p.with_suffix("") for p in Path(root).rglob("*.dic")
             if re.fullmatch(lang + r"([_-].*)?", p.stem, re.I) and p.with_suffix(".aff").exists()]
    return min(found, key=lambda p: (p.name != lang, len(p.name), p.name), default=None)

def spell(base, words):
    """Tập từ được hunspell chấp nhận, hoặc None nếu không dùng được."""
    if not base or not words:
        return None
    try:
        r = subprocess.run(["hunspell", "-i", "utf-8", "-d", str(base), "-l"], input="\n".join(words),
                           capture_output=True, text=True, encoding="utf-8", timeout=1800)
    except (OSError, subprocess.SubprocessError, UnicodeError) as e:
        print(f"::warning::hunspell lỗi: {e}", flush=True)
        return None
    good = set(words) - set(r.stdout.split())
    head = words[:2000]
    # Nếu chê quá nửa số từ phổ biến nhất thì bộ kiểm tra không khớp, không được dùng để lọc
    if r.returncode or sum(w in good for w in head) < len(head) * 0.5:
        print(f"::warning::bỏ qua hunspell {base.name}: không đáng tin", flush=True)
        return None
    return good

def near(w, alphabet):
    """Mọi chuỗi cách w một lỗi gõ."""
    for i in range(len(w) + 1):
        a, b = w[:i], w[i:]
        if b:
            yield a + b[1:]
            for c in alphabet:
                if c != b[0]:
                    yield a + c + b[1:]
        if len(b) > 1:
            yield a + b[1] + b[0] + b[2:]
        for c in alphabet:
            yield a + c + b

def select(lang, counts, speller, wikt, limit=50_000):
    """counts: {nguồn: Counter}. Trả về ({từ: tần suất}, {từ: lý do loại})."""
    total = Counter()
    for c in counts.values():
        total.update(c)
    votes = {w: sum(c[w] >= 2 for c in counts.values()) for w in total}
    need = min(2, len(counts))
    pool = [w for w, n in total.most_common(200_000) if n >= 5]
    good = spell(speller, pool)
    good, has_speller = good or set(), good is not None
    known = good | (wikt & set(pool))
    accepted, out = {}, {}
    for w in pool:
        n, v = total[w], votes[w]
        why = reject(w, lang)
        if not why and v < need:
            why = "chỉ có ở một nguồn"
        if not why and w not in known:
            # Tên riêng, văn nói, từ vay mượn: nhiều nguồn và đủ dùng, hoặc rất phổ biến
            if not (v >= min(3, len(counts)) and n >= (30 if has_speller else 15) or n >= 500):
                why = "không có trong từ điển chuẩn"
        if why:
            out[w] = why
        else:
            accepted[w] = n
    # Cách viết nhầm của một từ phổ biến hơn (thiếu dấu, sai hamza, ё/е…)
    groups = defaultdict(list)
    for w in accepted:
        groups[fold(w, lang)].append(w)
    for group in groups.values():
        best = max(group, key=lambda w: (w in known, accepted[w]))
        for w in group:
            if w != best and w not in known and accepted[w] < accepted[best] * 0.3:
                out[w] = f"viết nhầm của {best}"
                del accepted[w]
    # "हैः": dấu hai chấm bị gõ thành visarga
    if lang in ("hi", "bn"):
        for w in [w for w in accepted if w[-1] in "\u0903\u0983"]:
            if accepted.get(w[:-1], 0) > accepted[w] * 20:
                out[w] = f"viết nhầm của {w[:-1]}"
                del accepted[w]
    # Lỗi gõ: từ lạ chỉ cách một từ rất phổ biến một ký tự
    if lang not in ("ko", "th"):
        chars = Counter(c for w in list(accepted)[:5000] for c in w)
        alphabet = [c for c, _ in chars.most_common(70)]
        for w in [w for w in accepted if w not in known and len(w) >= 4]:
            n = accepted[w]
            twin = next((x for x in near(w, alphabet) if x in known and accepted.get(x, 0) > n * 50), None)
            if twin:
                out[w] = f"lỗi gõ của {twin}"
                del accepted[w]
    return dict(sorted(accepted.items(), key=lambda kv: -kv[1])[:limit]), out

def group(counter, keep, limit=1_000_000):
    out = defaultdict(list)
    for key, n in counter.most_common(limit):
        words = key.split(" ")
        if n >= 3 and all(w in keep for w in words):
            out[" ".join(words[:-1])].append([words[-1], n])
    return out

def write_bin(path, words, bi, tri):
    pairs, ctx = group(bi, words), group(tri, words)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as o:
        for w, n in words.items():
            o.write(f"{w}\t{n}\t{' '.join(x for x, _ in pairs.get(w, [])[:3])}\n")
        for head in sorted(ctx, key=lambda h: -sum(n for _, n in ctx[h]))[:60_000]:
            o.write(f"{head}\t0\t{' '.join(x for x, _ in ctx[head][:3])}\n")

def export(lang, words, rejected, bi, tri, out, meta, observed):
    out.mkdir(parents=True, exist_ok=True)
    write_bin(out / f"{lang}.bin", words, bi, tri)
    if lang == "sr":  # một từ điển, hai bộ chữ
        latin = lambda c: Counter({sr_to_latin(k): v for k, v in c.items()})
        write_bin(out / "sr-latn.bin", dict(latin(words).most_common()), latin(bi), latin(tri))
    if lang in ROMAN_CORPUS:
        with gzip.open(out / f"{lang}.roman.tsv.gz", "wt", encoding="utf-8") as o:
            for key, ws in roman.table(list(words.items())[:30_000], lang, observed).items():
                o.write(f"{key}\t{' '.join(ws)}\n")
    with open(out / f"rejected_{lang}.tsv", "w", encoding="utf-8") as o:
        for w, why in list(rejected.items())[:5000]:
            o.write(f"{w}\t{why}\n")
    meta.update(words=len(words), rejected=len(rejected), reasons=Counter(r.split(" của ")[0] for r in rejected.values()))
    (out / f"report_{lang}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False), flush=True)

def timed(source, deadline):
    for n, line in enumerate(source):
        if n % 10000 == 0 and time.time() > deadline:
            return
        yield line

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--lang", required=True, choices=LANGS)
    p.add_argument("--out", default="dist", type=Path)
    p.add_argument("--spellers", default="spellers", help="thư mục kho LibreOffice/dictionaries")
    p.add_argument("--max-minutes", type=float, default=280)
    p.add_argument("--cap", type=int, default=4_000_000)
    a = p.parse_args()
    split = tokenizer(a.lang)
    bi, tri, counts, used = Counter(), Counter(), {}, {}
    start = time.time()
    all_urls = urls(a.lang)
    for i, (name, links) in enumerate(all_urls.items()):
        deadline = start + a.max_minutes * 60 * (i + 1) / len(all_urls)
        uni, used[name] = Counter(), 0
        for url in links:
            print(f"== {a.lang} / {name}: {url}", flush=True)
            try:
                used[name] += count(timed(lines(name, url), deadline), BUDGET[name] - used[name],
                                    uni, bi, tri, a.cap, a.lang, split)
            except (OSError, EOFError, lzma.LZMAError, http.client.HTTPException) as e:
                print(f"::warning::{name} lỗi: {e}", flush=True)
        if uni:
            counts[name] = uni
    if len(counts) < 2:
        raise SystemExit("Cần ít nhất 2 nguồn để đối chiếu, chỉ tải được: " + ", ".join(counts))
    speller = find_speller(a.spellers, a.lang)
    wikt = wiktionary(a.lang)
    if a.lang == "th":
        from pythainlp.corpus import thai_words
        wikt |= set(thai_words())
    words, rejected = select(a.lang, counts, speller, wikt)
    observed = Counter()
    if a.lang in ROMAN_CORPUS:
        try:
            for n, line in enumerate(open_url(f"https://data.statmt.org/cc-100/{a.lang}_rom.txt.xz")):
                observed.update(re.findall(r"[a-z]+", line.lower()))
                if n >= 3_000_000:
                    break
        except (OSError, EOFError, lzma.LZMAError, http.client.HTTPException) as e:
            print(f"::warning::văn bản Latin lỗi: {e}", flush=True)
    export(a.lang, words, rejected, bi, tri, a.out,
           {"lang": a.lang, "tokens": used, "hunspell": speller.name if speller else None,
            "wiktionary": len(wikt),
            "license": "Wikimedia CC BY-SA 4.0; OpenSubtitles qua OPUS; Tatoeba CC BY 2.0 FR; CC-100 (Common Crawl); hunspell theo giấy phép từng bộ"}, observed)

if __name__ == "__main__":
    main()
