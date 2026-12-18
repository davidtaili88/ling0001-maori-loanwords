"""
Sweep for possible multi-word units that the word list counts as separate words
(like "te atawhai", "tu tangata", "te kaha" before they were added).

For every hit, look at the words right next to it.  A neighbour is joined on when it
looks like part of the same Māori unit:
  * WSC: the transcribers tagged it as Māori together with the hit (short stretches only;
    long tagged stretches are clauses, i.e. code-switches, and are skipped)
  * it is 'te', 'nga', 'ngati', 'ngai' or 'ko' just before the hit (a name or Māori phrase?)
  * it is on the word list itself
  * it has Māori spelling (only h k m n p r t w ng wh + vowels, every syllable open)
    and is not an English dictionary word
  * WWC: it is capitalised and has Māori spelling (a name?)
Skipped: phrases already on the word list, repetitions (ae ae), tag particles (urupa ne),
and English 'Maori/Pakeha + noun' (a Maori pa).

Output: analysis/output/multiword_candidates.csv, one row per phrase, the ones that
currently change the core count first.  Nothing in the analysis is changed.

    python3 analysis/multiword_sweep.py
"""
import csv
import os
import re
from collections import defaultdict

import loanwords as lw

OUT = os.path.join(lw.ROOT, "analysis", "output")
MAORI_SHAPE = re.compile(r"^(?:(?:ng|wh|[hkmnprtw])?[aeiou])+$")
LEFT_WORDS = {"te", "nga", "ngati", "ngai", "ko"}
PARTICLES = {"ae", "ne", "e", "aue", "auee", "oti", "hoki", "nei", "na", "ra"}   # never part of a name or compound
ETHNONYM_FORMS = {"maori", "maoris", "pakeha", "pakehas"}
MAX_STRETCH = 5          # tagged stretches longer than this are clauses (code-switch)
REACH = 3                # look at most 3 words either side
ENGLISH = {w.strip().lower() for w in open("/usr/share/dict/words", encoding="latin-1")}
LIST_WORDS = {k[0] for k in lw.FORMS if len(k) == 1}


def maori_looking(tok):
    n = tok["n"]
    return len(n) >= 3 and bool(MAORI_SHAPE.match(n)) and n not in ENGLISH


def join_reason(tok, corpus, hit_tagged, side):
    """why this neighbour belongs to the unit, or '' if it doesn't."""
    n = tok["n"]
    if n in PARTICLES:
        return ""
    if corpus == "WSC" and hit_tagged and 0 < tok["indig"] <= MAX_STRETCH:
        return "WSC-tagged together"
    if side == "left" and n in LEFT_WORDS:
        return f"after '{n}'"
    if n in LIST_WORDS:
        return "next to another list word"
    if corpus == "WWC" and tok["w"][:1].isupper() and MAORI_SHAPE.match(n) and len(n) >= 3:
        return "capitalised Maori-looking word"
    if maori_looking(tok):
        return "Maori-looking word not in English dictionary"
    return ""


def treatment(h, lab):
    l = (lab or {}).get("label", "")
    if h["auto_exclude"] or (h["uncertain"] and l not in ("loan", "proper", "codeswitch", "other")):
        return "dropped"
    if l in ("drop", "name") or (lab or {}).get("keep", "").upper() == "N":
        return "dropped"
    if l == "proper":
        return "proper"
    if l == "codeswitch":
        return "codeswitch"
    if l == "other":
        return "other"
    if h["ethnonym"]:
        return "ethnonym"
    if l != "loan" and h["proper"]:
        return "proper"
    if l != "loan" and h["codeswitch"]:
        return "codeswitch"
    return "CORE"


def main():
    texts = {("WSC", t): toks for t, _, toks in lw.read_wsc()}
    texts.update({("WWC", t): toks for t, _, toks in lw.read_wwc()})
    hits = list(csv.DictReader(open(os.path.join(OUT, "hits.csv"), encoding="utf-8")))
    labels = {}
    p = os.path.join(OUT, "hits_checked.csv")
    if os.path.exists(p):
        labels = {r["hit_id"]: r for r in csv.DictReader(open(p, encoding="utf-8"))}

    groups = defaultdict(lambda: {"ids": [], "texts": set(), "corpora": set(), "why": set(),
                                  "treat": defaultdict(int), "examples": [], "lemmas": set()})
    for h in hits:
        toks = texts[(h["corpus"], h["text"])]
        i = int(h["hit_id"].rsplit(":", 1)[1])
        n = len(h["form"].split())
        tagged = h["corpus"] == "WSC" and toks[i]["indig"] > 0
        if tagged and toks[i]["indig"] > MAX_STRETCH:
            continue                                  # inside a Māori clause: a code-switch, not a name
        lo, hi, why = i, i + n, []
        for _ in range(REACH):                        # extend left
            if lo == 0:
                break
            r = join_reason(toks[lo - 1], h["corpus"], tagged, "left")
            if not r:
                break
            lo -= 1
            why.append(r)
        for _ in range(REACH):                        # extend right
            if hi >= len(toks):
                break
            r = join_reason(toks[hi], h["corpus"], tagged, "right")
            if not r:
                break
            hi += 1
            why.append(r)
        if (lo, hi) == (i, i + n):
            continue
        key = tuple(re.sub(r"'s$|s'$", "", t["n"]) for t in toks[lo:hi])   # te kawa's -> te kawa
        if key in lw.FORMS or tuple(t["n"] for t in toks[lo:hi]) in lw.FORMS:
            continue                                  # already one unit on the list
        if len(set(key)) == 1:
            continue                                  # repetition (ae ae, kakapo kakapo)
        if key[0] in ETHNONYM_FORMS and len(key) == 2:
            continue                                  # English adjective + noun (a Maori pa)
        g = groups[" ".join(key)]
        g["ids"].append(h["hit_id"])
        g["texts"].add(h["text"])
        g["corpora"].add(h["corpus"])
        g["why"].update(why)
        g["lemmas"].add(h["lemma"])
        g["treat"][treatment(h, labels.get(h["hit_id"]))] += 1
        if len(g["examples"]) < 2:
            left = " ".join(t["w"] for t in toks[max(0, lo - 6):lo])
            right = " ".join(t["w"] for t in toks[hi:hi + 6])
            g["examples"].append(f"{h['hit_id']}: {left} [{' '.join(t['w'] for t in toks[lo:hi])}] {right}")

    rows = []
    for phrase, g in groups.items():
        rows.append({
            "phrase": phrase,
            "hits": len(g["ids"]),
            "counted_in_core_now": g["treat"].get("CORE", 0),
            "current_treatment": "; ".join(f"{k} {v}" for k, v in sorted(g["treat"].items())),
            "list_words_inside": ", ".join(sorted(g["lemmas"])),
            "texts": len(g["texts"]),
            "corpus": "/".join(sorted(g["corpora"])),
            "why_joined": "; ".join(sorted(g["why"])),
            "example_1": g["examples"][0],
            "example_2": g["examples"][1] if len(g["examples"]) > 1 else "",
            "hit_ids": " ".join(g["ids"]),
            "decision": "",
        })
    rows.sort(key=lambda r: (-(r["counted_in_core_now"] > 0), -r["hits"], r["phrase"]))
    out = os.path.join(OUT, "multiword_candidates.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    core = [r for r in rows if r["counted_in_core_now"]]
    print(f"{len(rows)} candidate phrases ({sum(r['hits'] for r in rows)} hit-phrase matches); "
          f"{len(core)} currently add to the core count ({sum(r['counted_in_core_now'] for r in core)} hits)")
    print(f"written to {out}")


if __name__ == "__main__":
    main()
