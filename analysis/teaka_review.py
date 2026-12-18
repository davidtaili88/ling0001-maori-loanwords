"""
Context dump for the Te Aka headword candidates (output/teaka_candidates.csv), used to decide
by hand which ones are borrowed words in English (add to the list) and which are names,
English words or only found inside Maori-language stretches.

    python3 analysis/teaka_review.py > output/teaka_review.txt
"""
import csv, os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loanwords import read_wsc, read_wwc, maori_looking, OUT

cand = {r["form"]: r for r in csv.DictReader(open(os.path.join(OUT, "teaka_candidates.csv")))
        if r["teaka"] == "headword"}
occ = defaultdict(list)
for corpus, data in (("WSC", read_wsc()), ("WWC", read_wwc())):
    for tid, reg, toks in data:
        for i, t in enumerate(toks):
            if t["n"] in cand:
                near = [x["n"] for x in toks[max(0, i - 2):i] + toks[i + 1:i + 3]]
                m = sum(maori_looking(w) for w in near)
                occ[t["n"]].append({
                    "id": f"{tid}:{i}", "corpus": corpus,
                    "tag": corpus == "WSC" and t["indig"] > 0,
                    "cap": t["cap"], "maori_near": m,
                    "ctx": " ".join(x["w"] for x in toks[max(0, i - 7):i]) + " [" + t["w"] + "] "
                           + " ".join(x["w"] for x in toks[i + 1:i + 7])})

for f in sorted(cand, key=lambda f: -len(occ[f])):
    o = occ[f]
    embedded = sum(x["maori_near"] >= 2 for x in o)
    caps = sum(x["cap"] for x in o)
    c = cand[f]
    print(f"## {f}  n={len(o)}  embedded={embedded}  capmid={caps}  tagged={sum(x['tag'] for x in o)}"
          f"  | {c['word_classes']} | {c['first_definition'][:70]}")
    for x in o[:4]:
        print(f"   {x['id']:12}{'T' if x['tag'] else ' '}{'M' if x['maori_near'] >= 2 else ' '} {x['ctx']}")
