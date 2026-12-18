"""Independent cross-checks of numbers reported in the write-up.

1. Every G2 in the main comparisons is recomputed with scipy's log-likelihood
   (power_divergence), not with the g2() function in loanwords.py.
2. Raw phrase counts are taken straight from the corpus files with a regular
   expression, bypassing the search code in loanwords.py.

Run:  python3 analysis/verify_numbers.py   (writes output/verify_numbers.txt)
"""
import glob, io, os, re, sys, contextlib
from collections import Counter
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
with contextlib.redirect_stdout(io.StringIO()):
    import robustness as rb
import loanwords as lw

out = []
P = out.append


def scipy_g2(a, sa, b, sb):
    e1 = sa * (a + b) / (sa + sb); e2 = sb * (a + b) / (sa + sb)
    obs = [x for x in (a, b)]; exp = [e1, e2]
    # power_divergence needs equal sums; zero cells contribute 0 to G2
    G, _ = stats.power_divergence(obs, exp, lambda_="log-likelihood")
    return G, stats.chi2.sf(G, 1)


def check(name, a, sa, b, sb, reported):
    G_script = lw.g2(a, sa, b, sb)
    G, p = scipy_g2(a, sa, b, sb)
    ok = abs(G - G_script) < 0.01 and abs(G - reported) < 0.01 * max(1, reported)
    P(f"{'OK ' if ok else 'XX '} {name:42} counts {a}/{sa:,} vs {b}/{sb:,}  script G2={G_script:.2f}  "
      f"scipy G2={G:.2f} p={p:.3g}  report says {reported}")


core = rb.core
size = Counter()
for tid, (reg, n) in rb.tsize.items():
    size["S" if reg[0] == "S" else "W"] += n
    size[reg] += n
eth_words = Counter()
for k, n in rb.spk_size.items():
    eth_words[rb.speakers.get(k, "unknown")] += n
s = sum(h["corpus"] == "WSC" for h in core); w = len(core) - s
m = sum(h["corpus"] == "WSC" and h["ethnicity"] == "Maori" for h in core)
pk = sum(h["corpus"] == "WSC" and h["ethnicity"] == "Pakeha" for h in core)

P("1. G2 recomputed with scipy")
check("core: speech vs writing", s, size["S"], w, size["W"], 0.02)
check("core: Maori vs Pakeha speakers", m, eth_words["Maori"], pk, eth_words["Pakeha"], 1269.22)
wh = Counter(h["register"] for h in core if h["lemma"] == "whānau" or h["lemma"] == "whanau")
check("whanau: informal speech vs official/academic", wh["S-informal"], size["S-informal"],
      wh["W-official/academic"], size["W-official/academic"], 3.26)
reg = Counter(h["register"] for h in core)
check("core: informal vs formal speech", reg["S-informal"], size["S-informal"], reg["S-formal"], size["S-formal"], 9.39)

P("\n2. Raw counts straight from the corpus files (all occurrences, before any labelling)")
ROOT = os.path.dirname(HERE)
files = {"speech": glob.glob(os.path.join(ROOT, "WSC 1", "*.TXT")),
         "writing": [f for f in glob.glob(os.path.join(ROOT, "WWC 3", "**", "*"), recursive=True) if os.path.isfile(f)]}
pats = {"kohanga reo": r"k(?:o|oo|ō)hanga\s+reo", "kura kaupapa": r"kura\s+kaupapa", "marae": r"\bmarae\b"}
for word, pat in pats.items():
    raw = {}
    for mode, fs in files.items():
        n = 0
        for f in fs:
            t = re.sub(r"<[^>]*>", " ", open(f, encoding="latin-1").read())
            n += len(re.findall(pat, t, re.I))
        raw[mode] = n
    lem = word
    sc = Counter("speech" if h["corpus"] == "WSC" else "writing" for h in core if h["lemma"] == lem)
    P(f"   {word:14} raw speech {raw['speech']:4}  raw writing {raw['writing']:4}   |  core count speech {sc['speech']:4}  writing {sc['writing']:4}")
P("   (raw can be higher than core: raw includes names, e.g. a marae's name, and <?> uncertain words)")

text = "\n".join(out)
print(text)
open(os.path.join(lw.OUT, "verify_numbers.txt"), "w").write(text + "\n")
