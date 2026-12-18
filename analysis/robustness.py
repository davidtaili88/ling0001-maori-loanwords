"""Robustness checks for the main results (core loanwords).

G2 treats every word token as independent, but hits cluster in a few texts and
speakers. These checks use the text or the speaker as the unit instead:

1. Speech vs writing: Mann-Whitney U on per-text rates; Fisher's exact test on
   the share of texts with any loanword, for texts of similar length.
2. Registers: pairwise Mann-Whitney U on per-text rates within speech and
   within writing.
3. Maori vs Pakeha speakers: Mann-Whitney U on per-speaker rates, and the
   result without the five Maori speakers who use the most loanwords.
4. Word categories, speech vs writing (pooled G2).

Run:  python3 analysis/robustness.py   (writes output/robustness.txt)
"""
import csv, os, sys
from collections import Counter
import numpy as np
from scipy import stats

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0]]
import loanwords as lw

MIN_SPK_WORDS = 100        # speakers with fewer words give meaningless rates

speakers = lw.load_speakers()
wsc, wwc = lw.read_wsc(), lw.read_wwc()
tsize, spk_size = {}, Counter()
for tid, reg, toks in wsc + wwc:
    tsize[tid] = (reg, len(toks))
for tid, reg, toks in wsc:
    for t in toks:
        spk_size[(tid, t["spk"])] += 1
hits = [h for h in lw.find_hits("WSC", wsc, speakers) + lw.find_hits("WWC", wwc, speakers)
        if not h["auto_exclude"]]
dec = {r["hit_id"]: r for r in csv.DictReader(open(os.path.join(lw.OUT, "hits_checked.csv"), encoding="utf-8"))}


def core_hits():
    """Core hits, with the same filtering as loanwords.py."""
    out = []
    for h0 in hits:
        h = dict(h0)
        r = dec.get(h["hit_id"])
        lab = (r.get("label") or "").strip() if r else ""
        if r and ((r.get("keep") or "").strip().upper() == "N" or lab in ("drop", "name")):
            continue
        sense = (r.get("sense") or "").strip() if r else ""
        if sense in lw.SENSES.get(h["lemma"], []):
            h["lemma"] = sense
            h["category"] = lw.ENTRIES[sense]["category"]
            h["ethnonym"] = "Y" if lw.is_ethnonym(sense) else ""
        if lab in ("loan", "proper", "codeswitch"):
            h["proper"] = "Y" if lab == "proper" else ""
            h["codeswitch"] = "Y" if lab == "codeswitch" else ""
        elif lab == "other":
            mode = (r.get("include") or "").strip() or lw.OTHER_MODE
            if mode == "drop":
                continue
            h["other"] = "Y" if mode == "noncore" else ""
        if lw.SCEN["core"](h):
            out.append(h)
    return out


def g2_line(a, sa, b, sb):
    G = lw.g2(a, sa, b, sb)
    return f"{a / sa * 1e4:6.2f} vs {b / sb * 1e4:6.2f} per 10k  G2={G:7.2f}  p={lw.p_from_g2(G):.3g}"


def describe(name, rates):
    return (f"  {name:10} units={len(rates):4}  mean={rates.mean():6.2f}  median={np.median(rates):6.2f}  "
            f"units with 0 hits={np.mean(rates == 0):.0%}")


lines = []
P = lines.append
core = core_hits()

# 1. Speech vs writing, text as unit ------------------------------------------
per_text = Counter(h["text"] for h in core)
units = {m: [t for t, (reg, n) in tsize.items() if reg[0] == m[0] and n > 0] for m in ("SPEECH", "WRITING")}
arr = {m: (np.array([per_text[t] for t in ts], float), np.array([tsize[t][1] for t in ts], float))
       for m, ts in units.items()}
rate = {m: n / w * 1e4 for m, (n, w) in arr.items()}
P("1. SPEECH vs WRITING, per-text rates of core loanwords (per 10k words)")
for m in rate:
    P(describe(m, rate[m]))
U, p = stats.mannwhitneyu(rate["SPEECH"], rate["WRITING"], alternative="two-sided")
P(f"  Mann-Whitney U={U:.0f}  p={p:.3g}")
# WSC texts vary in length (57-7007 words), WWC texts are ~2000; check on texts of similar length
sel = {m: [t for t in ts if 1800 <= tsize[t][1] <= 2300] for m, ts in units.items()}
any_hit = {m: np.array([per_text[t] > 0 for t in ts]) for m, ts in sel.items()}
tab = [[int(any_hit[m].sum()), int((~any_hit[m]).sum())] for m in ("SPEECH", "WRITING")]
OR, p = stats.fisher_exact(tab)
P(f"  texts of 1800-2300 words only: >=1 core loanword in {any_hit['SPEECH'].mean():.0%} of {len(sel['SPEECH'])} spoken "
  f"vs {any_hit['WRITING'].mean():.0%} of {len(sel['WRITING'])} written texts  (Fisher exact p={p:.3g})")
U, p = stats.mannwhitneyu(*[np.array([per_text[t] / tsize[t][1] for t in sel[m]]) for m in ("SPEECH", "WRITING")],
                          alternative="two-sided")
P(f"  Mann-Whitney on those texts p={p:.3g}")
for m in ("SPEECH", "WRITING"):
    c = Counter({t: per_text[t] for t in units[m]})
    top = sum(n for _, n in c.most_common(10))
    P(f"  {m}: top 10 texts hold {top}/{sum(c.values())} ({top / sum(c.values()):.0%}) of core hits")

# 2. Registers, text as unit ----------------------------------------------------
P("\n2. SEVEN REGISTERS, per-text rates")
groups = []
for reg in lw.REGISTERS:
    ts = [t for t, (r, n) in tsize.items() if r == reg and n > 0]
    rr = np.array([per_text[t] / tsize[t][1] * 1e4 for t in ts])
    groups.append(rr)
    P(describe(reg, rr))
P("  pairwise within speech (Mann-Whitney):")
for a, b in (("S-formal", "S-semiformal"), ("S-formal", "S-informal"), ("S-semiformal", "S-informal")):
    ia, ib = lw.REGISTERS.index(a), lw.REGISTERS.index(b)
    U, p = stats.mannwhitneyu(groups[ia], groups[ib], alternative="two-sided")
    P(f"    {a} vs {b}: U={U:.0f} p={p:.3g}")
P("  pairwise within writing (Mann-Whitney):")
WREG = [r for r in lw.REGISTERS if r.startswith("W")]
for i, a in enumerate(WREG):
    for b in WREG[i + 1:]:
        ia, ib = lw.REGISTERS.index(a), lw.REGISTERS.index(b)
        U, p = stats.mannwhitneyu(groups[ia], groups[ib], alternative="two-sided")
        P(f"    {a} vs {b}: U={U:.0f} p={p:.3g}")

# 3. Maori vs Pakeha speakers, speaker as unit ---------------------------------
P(f"\n3. MAORI vs PAKEHA SPEAKERS, per-speaker rates (speakers with >= {MIN_SPK_WORDS} words)")
per_spk = Counter((h["text"], h["speaker"]) for h in core if h["corpus"] == "WSC")
sp = {}
for e in ("Maori", "Pakeha"):
    ks = [k for k, n in spk_size.items() if speakers.get(k) == e and n >= MIN_SPK_WORDS]
    sp[e] = (np.array([per_spk[k] for k in ks], float), np.array([spk_size[k] for k in ks], float))
    P(describe(e, sp[e][0] / sp[e][1] * 1e4))
    P(f"             speakers using >=1 core loanword: {np.mean(sp[e][0] > 0):.0%}")
U, p = stats.mannwhitneyu(sp["Maori"][0] / sp["Maori"][1], sp["Pakeha"][0] / sp["Pakeha"][1], alternative="two-sided")
P(f"  Mann-Whitney U={U:.0f}  p={p:.3g}")
pooled = (sp["Maori"][0].sum() / sp["Maori"][1].sum()) / (sp["Pakeha"][0].sum() / sp["Pakeha"][1].sum())
P(f"  pooled rate ratio Maori/Pakeha = {pooled:.1f}")
# how concentrated: share of Maori-speaker hits from the top 5 speakers
c = Counter({k: per_spk[k] for k in per_spk if speakers.get(k) == "Maori"})
top5 = sum(n for _, n in c.most_common(5))
P(f"  top 5 Maori speakers produce {top5}/{sum(c.values())} ({top5 / sum(c.values()):.0%}) of Maori-speaker hits")
# leave out top 5 Maori speakers
keep = [i for i, k in enumerate([k for k, n in spk_size.items() if speakers.get(k) == "Maori" and n >= MIN_SPK_WORDS])
        if k not in dict(c.most_common(5))]
n_m, w_m = sp["Maori"][0][keep], sp["Maori"][1][keep]
P(f"  without top 5 Maori speakers: {g2_line(n_m.sum(), w_m.sum(), sp['Pakeha'][0].sum(), sp['Pakeha'][1].sum())}"
  f"  ratio {(n_m.sum() / w_m.sum()) / (sp['Pakeha'][0].sum() / sp['Pakeha'][1].sum()):.1f}")

size = Counter()
for tid, (reg, n) in tsize.items():
    size["SPEECH" if reg[0] == "S" else "WRITING"] += n

# 4. Categories, speech vs writing (pooled G2) ------------------------------------
P("\n4. CATEGORIES, speech vs writing (pooled G2, core)")
for cat in sorted({h["category"] for h in core}):
    s = sum(h["corpus"] == "WSC" and h["category"] == cat for h in core)
    w = sum(h["corpus"] == "WWC" and h["category"] == cat for h in core)
    P(f"  {cat:9} n={s:4} vs {w:4}  {g2_line(s, size['SPEECH'], w, size['WRITING'])}")

text = "\n".join(lines)
print(text)
open(os.path.join(lw.OUT, "robustness.txt"), "w").write(text + "\n")
