"""
Look up every unlisted Maori-looking word from the candidate sweep in Te Aka
(maoridictionary.co.nz), so real borrowed words can be told apart from names
and English words.

    python3 analysis/sweep_candidates.py      # refresh the candidate list first
    python3 analysis/teaka_check.py

Input : output/candidates_not_in_list.csv
Output: output/teaka_candidates.csv  (one row per candidate form)
Cache : output/teaka_cache.json        (raw lookups; re-runs only fetch new forms)

A candidate is looked up when it is not a known place name and is either not an
English dictionary word or was tagged as Maori in WSC.  Requests are spaced
1 second apart.
"""
import csv, html, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output")
CACHE = os.path.join(OUT, "teaka_cache.json")
URL = "https://maoridictionary.co.nz/search?keywords="
UA = "Mozilla/5.0 (university coursework; word-list check)"


def plain(s):
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def parse(page):
    """-> list of {head, id, defs:[(class, text)]} for each entry on the result page"""
    entries = []
    for m in re.finditer(r'<h2 class="title[^"]*">(.*?)</h2>(.*?)(?=<h2 class="title|<footer|$)', page, re.S):
        head = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        wid = re.search(r"maoridictionary\.co\.nz/word/(\d+)", m.group(1))
        defs = []
        for d in re.finditer(r'<p class="mb-0"><strong>\d+\.</strong>(.*?)</p>', m.group(2), re.S):
            t = html.unescape(re.sub(r"<[^>]+>", " ", d.group(1)))
            t = " ".join(t.split())
            cls = re.match(r"\(([^)]*)\)\s*", t)
            defs.append((cls.group(1) if cls else "", t[cls.end():] if cls else t))
        entries.append({"head": head, "id": wid.group(1) if wid else "", "defs": defs[:3]})
    return entries


def lookup(word, cache):
    if word in cache:
        return cache[word]
    req = urllib.request.Request(URL + urllib.parse.quote(word), headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            page = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
            break
        except Exception as e:                          # network hiccup: wait and retry
            time.sleep(5 * (attempt + 1))
    else:
        return None
    cache[word] = parse(page)
    time.sleep(1)
    return cache[word]


def main():
    cands = list(csv.DictReader(open(os.path.join(OUT, "candidates_not_in_list.csv"), encoding="utf-8")))
    todo = [r for r in cands if r["known_placename"] != "Y"
            and (r["in_english_dict"] == "N" or int(r["WSC_tagged_maori"] or 0) > 0)]
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    rows = []
    for k, r in enumerate(todo, 1):
        res = lookup(r["form"], cache)
        if k % 25 == 0:
            json.dump(cache, open(CACHE, "w"), ensure_ascii=False)
            print(f"{k}/{len(todo)}", file=sys.stderr)
        exact = [e for e in (res or []) if plain(e["head"]) == r["form"]]
        classes = sorted({c for e in exact for c, _ in e["defs"]})
        first = exact[0]["defs"][0] if exact and exact[0]["defs"] else ("", "")
        rows.append({
            "form": r["form"], "total": r["total"], "WSC": r["WSC"], "WWC": r["WWC"], "texts": r["texts"],
            "WSC_tagged_maori": r["WSC_tagged_maori"], "WWC_capitalised_share": r["WWC_capitalised_share"],
            "in_english_dict": r["in_english_dict"],
            "teaka": "lookup failed" if res is None else ("headword" if exact else "no headword"),
            "teaka_head": exact[0]["head"] if exact else "",
            "teaka_url": f"https://maoridictionary.co.nz/word/{exact[0]['id']}" if exact and exact[0]["id"] else "",
            "word_classes": "; ".join(classes),
            "first_definition": (f"({first[0]}) " if first[0] else "") + first[1][:160],
            "example": r["example"],
        })
    json.dump(cache, open(CACHE, "w"), ensure_ascii=False)
    with open(os.path.join(OUT, "teaka_candidates.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    n = sum(r["teaka"] == "headword" for r in rows)
    print(f"{len(rows)} candidates looked up; {n} are Te Aka headwords -> output/teaka_candidates.csv")


if __name__ == "__main__":
    main()
