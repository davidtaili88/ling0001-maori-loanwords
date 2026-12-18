"""
Coverage check for the target word list.

Finds every word in WSC + WWC that (a) fits Māori spelling rules and
(b) is NOT already in analysis/target_loanwords.csv, then ranks them by
frequency so they can be reviewed by hand. Also measures how much of the
<indig=Maori>-tagged material in WSC the list already covers.

    python3 analysis/sweep_candidates.py
Output: analysis/output/candidates_not_in_list.csv
"""
import csv, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loanwords import read_wsc, read_wwc, norm_tok, base_forms, ROOT, OUT

# Māori syllables: optional consonant (incl. wh, ng) + vowel(s); no closed syllables
MAORI_SHAPE = re.compile(r"^(?:(?:wh|ng|[hkmnprtw])?[aeiou]{1,2})+$")

# words already on the list (every word of every lemma / variant)
listed = set()
for r in csv.DictReader(open(os.path.join(ROOT, "analysis", "target_loanwords.csv"))):
    for form in [r["lemma"]] + [v for v in r["variants"].split(";") if v]:
        listed.update(norm_tok(w) for w in form.split())

placenames = set()
pn_path = os.path.join(ROOT, "analysis", "maori_placenames.csv")
if os.path.exists(pn_path):
    for r in csv.DictReader(open(pn_path)):
        placenames.update(norm_tok(w) for w in r["search_form"].split() if len(w) > 2)

english = set()
if os.path.exists("/usr/share/dict/words"):
    english = {w.strip().lower() for w in open("/usr/share/dict/words")}

freq = defaultdict(Counter)       # form -> corpus -> n
texts = defaultdict(set)
tagged = Counter()
caps = Counter()
example = {}
tag_tokens = tag_covered = 0

for corpus, data in (("WSC", read_wsc()), ("WWC", read_wwc())):
    for tid, reg, toks in data:
        for i, t in enumerate(toks):
            n = t["n"]
            is_listed = any(b in listed for b in base_forms(n))
            if corpus == "WSC" and t["indig"]:
                tag_tokens += 1
                tag_covered += is_listed
            if is_listed or len(n) < 3 or not MAORI_SHAPE.match(n):
                continue
            freq[n][corpus] += 1
            texts[n].add(tid)
            if t["indig"]:
                tagged[n] += 1
            if t["cap"]:
                caps[n] += 1
            if n not in example:
                example[n] = f"{tid}: " + " ".join(x["w"] for x in toks[max(0, i - 6):i + 7])

rows = []
for n, c in freq.items():
    total = c["WSC"] + c["WWC"]
    in_eng = n in english or any(b in english for b in base_forms(n)[1:])
    rows.append({
        "form": n, "total": total, "WSC": c["WSC"], "WWC": c["WWC"], "texts": len(texts[n]),
        "WSC_tagged_maori": tagged[n],
        "WWC_capitalised_share": round(caps[n] / c["WWC"], 2) if c["WWC"] else "",
        "in_english_dict": "Y" if in_eng else "N",
        "known_placename": "Y" if n in placenames else "",
        "example": example[n], "decision": "",
    })
# likely-Māori first: tagged in WSC, or not an English dictionary word
rows.sort(key=lambda r: (r["WSC_tagged_maori"] == 0 and r["in_english_dict"] == "Y", -r["total"]))

with open(os.path.join(OUT, "candidates_not_in_list.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

likely = [r for r in rows if r["WSC_tagged_maori"] or r["in_english_dict"] == "N"]
print(f"WSC <indig=Maori> tokens covered by list: {tag_covered}/{tag_tokens} "
      f"= {tag_covered / tag_tokens:.1%}")
print(f"candidate forms not on list: {len(rows)} "
      f"({len(likely)} tagged-Māori or not in English dictionary)")
print(f"{'form':18}{'tot':>5}{'WSC':>5}{'WWC':>5}{'txt':>5}{'tag':>5}{'cap':>6}")
for r in likely[:120]:
    print(f"{r['form']:18}{r['total']:>5}{r['WSC']:>5}{r['WWC']:>5}{r['texts']:>5}"
          f"{r['WSC_tagged_maori']:>5}{str(r['WWC_capitalised_share']):>6}")
