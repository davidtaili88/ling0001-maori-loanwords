"""
Māori loanwords in NZ English: frequency analysis of the Wellington Spoken
(WSC) and Written (WWC) corpora by register.

Run from the project folder:
    python3 analysis/loanwords.py

Inputs:
    analysis/target_loanwords.csv   the word list (target = Y / TAG / N)
        Y   counted everywhere
        TAG English homograph: counted only where WSC tags it <indig=Maori>
        N   not counted; Māori function words used to detect code-switching
    analysis/wsc_speakers.csv       speaker ethnicity (built from the WSC Guide on first run)

Outputs (analysis/output/):
    hits.csv                 every match with context, flags, speaker, blank `keep` column
    register_sizes.csv       word counts used as denominators
    word_by_register.csv     per-lemma counts, rates per 10k, number of texts
    category_by_register.csv
    speech_by_ethnicity.csv
    tests.csv                log-likelihood (G2) tests + log-ratio effect sizes
    summary.txt              headline numbers

Scenarios reported:
    all        every hit (after automatic exclusions / manual N)
    no_eth     excluding the ethnonyms Māori, Pākehā, Kiwi
    core       excluding ethnonyms, proper nouns, and likely code-switches
    core_listed  core, minus words that are on the list only because they were found in the
               corpora (source TG = WSC <indig> tag, CORPUS = Te Aka sweep): no nonce borrowings

Manual checking: run `python3 analysis/label_server.py` and label hits in the
browser. Labels go to output/hits_checked.csv and are applied on the next run:
drop / name (or keep=N) remove a hit from every count; loan / proper /
codeswitch override the automatic classification; unsure changes nothing;
WSC <?> (uncertain transcription) hits are counted in all/no_eth but never in core, whatever their label (drop/name still drop them);
other is counted according to OTHER_MODE / --other=noncore|drop|core;
a `sense` (e.g. "moko (tattoo)") re-files the hit under that meaning and its category.
"""
import csv, glob, math, os, re, subprocess, sys
from collections import defaultdict, Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "analysis", "output")
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------------------
# 1. Registers
# ---------------------------------------------------------------------------
# WSC: the manual's own three formality levels (WSC Guide, ch. 8).
WSC_REGISTER = {
    **{c: "S-formal" for c in ["MSN", "MST", "MSW", "MUC", "MUJ", "MUL", "MUS", "DGU"]},
    **{c: "S-semiformal" for c in ["DGI", "DPH", "DPP"]},
    **{c: "S-informal" for c in ["DPC", "DPF", "DGB", "DGZ"]},
}
# WWC: genre sections grouped (WWC Manual, Table 1).
WWC_REGISTER = {
    **{s: "W-press" for s in "ABC"},
    **{s: "W-general" for s in "DEFG"},
    **{s: "W-official/academic" for s in "HJ"},
    **{s: "W-fiction" for s in "KL"},
}
REGISTERS = ["S-formal", "S-semiformal", "S-informal",
             "W-press", "W-official/academic", "W-general", "W-fiction"]
SECTIONS = list("ABCDEFGHJ") + ["KL"]

# ---------------------------------------------------------------------------
# 2. Normalisation helpers (also imported by the list-building scripts)
# ---------------------------------------------------------------------------
TOKEN_RE = r"[A-Za-z]+(?:'[A-Za-z]+)*"


def norm_tok(t):
    """lower-case, collapse doubled vowels (Maaori -> maori)."""
    return re.sub(r"([aeiou])\1", r"\1", t.lower())


def base_forms(t):
    """possible lemma forms for a token: itself, minus 's / s' / -s plural."""
    forms = [t]
    for suf in ("'s", "s'"):
        if t.endswith(suf):
            forms.append(t[:-2])
    if t.endswith("s") and len(t) > 3:
        forms.append(t[:-1])
    if t == "pas":                                     # "two fighting pas": the only 3-letter plural
        forms.append("pa")                             # (French pas is excluded in find_hits)
    return forms

# ---------------------------------------------------------------------------
# 3. Word list
# ---------------------------------------------------------------------------
ENGLISH_LIKE_MARKERS = {"a", "i", "e", "o", "he", "no", "me", "to", "na", "ma", "ta", "tu",
                        "take", "hoki", "pea", "tae", "tina", "ana", "au", "ao", "mea"}


def load_list():
    """target Y / TAG: searched for.  N: code-switch marker only.
    SENSE: one meaning of a word with several, named "word (meaning)", e.g. "moko (tattoo)".
           Not searched for; a hit is moved to it by the `sense` column of hits_checked.csv."""
    entries, forms, markers, senses = {}, {}, set(), defaultdict(list)
    path = os.path.join(ROOT, "analysis", "target_loanwords.csv")
    for r in csv.DictReader(open(path, encoding="utf-8")):
        lemma = r["lemma"]
        if r["target"] == "N":
            if "homograph" not in r["flag"] and lemma not in ENGLISH_LIKE_MARKERS:
                markers.add(norm_tok(lemma))
            continue
        entries[lemma] = r
        if r["target"] == "SENSE":
            senses[lemma.split(" (")[0]].append(lemma)
            continue
        for f in [lemma] + [v for v in r["variants"].split(";") if v]:
            forms[tuple(norm_tok(w) for w in f.split())] = lemma
    return entries, forms, markers, senses


ENTRIES, FORMS, MARKERS, SENSES = load_list()
FORM_KEYS = sorted(FORMS, key=len, reverse=True)       # longest match first
MAXN = max(len(k) for k in FORM_KEYS)
FIRST = defaultdict(list)
for k in FORM_KEYS:
    FIRST[k[0]].append(k)


def is_ethnonym(lemma):
    return ENTRIES[lemma]["category"] == "ethnonym"


def is_proper(lemma):
    return ENTRIES[lemma]["proper_noun"] == "Y"

# ---------------------------------------------------------------------------
# 4. Speaker ethnicity (WSC Guide)
# ---------------------------------------------------------------------------
SPEAKERS_CSV = os.path.join(ROOT, "analysis", "wsc_speakers.csv")


def build_speakers():
    txt = subprocess.run(["textutil", "-convert", "txt", "-stdout",
                          os.path.join(ROOT, "WSCGuide 1.doc")],
                         capture_output=True, text=True).stdout
    rows = []
    entry_re = re.compile(r"^([A-Z]{3}\d{3}[A-Z]?) \(\d+ words\)", re.M)
    starts = [(m.start(), m.group(1)) for m in entry_re.finditer(txt)]
    for i, (pos, fid) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else min(len(txt), pos + 3000)
        chunk = txt[pos:end]
        for m in re.finditer(r"\b([A-Z]{2,3}) is (?:an? )?(.*?)\b(male|female)\b(?: aged ([\d+\-]+))?", chunk):
            eth_raw = m.group(2).strip()
            low = eth_raw.lower()
            eth = "Maori" if "maori" in low else "Pakeha" if "pakeha" in low else (
                "unknown" if not low else "Other")
            rows.append({"file": fid, "speaker": m.group(1), "ethnicity_raw": eth_raw,
                         "ethnicity": eth, "gender": m.group(3), "age": m.group(4) or ""})
    with open(SPEAKERS_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "speaker", "ethnicity_raw", "ethnicity", "gender", "age"])
        w.writeheader()
        w.writerows(rows)


def load_speakers():
    if not os.path.exists(SPEAKERS_CSV):
        build_speakers()
    return {(r["file"], r["speaker"]): r["ethnicity"] for r in csv.DictReader(open(SPEAKERS_CSV))}

# ---------------------------------------------------------------------------
# 5. Corpus readers -> list of texts: (text_id, register, tokens)
#    token = dict(w=surface, n=normalised, cap=bool, indig=stretch_len, spk=speaker)
# ---------------------------------------------------------------------------
def read_wsc():
    texts = []
    for path in sorted(glob.glob(os.path.join(ROOT, "WSC 1", "*.TXT"))):
        tid = os.path.basename(path)[:-4]
        reg = WSC_REGISTER.get(tid[:3])
        if reg is None:
            continue
        raw = open(path, encoding="latin-1").read()
        for pat in [r"<&>.*?</&>", r"<O>.*?</O>", r"<unclear>.*?</unclear>", r"<\.>.*?</\.>"]:
            raw = re.sub(pat, " ", raw, flags=re.S | re.I)
        toks, stretch, stretches, spk, unc = [], None, [], "", False
        for m in re.finditer(r"<[^>]*>|" + TOKEN_RE, raw):
            s = m.group(0)
            if s.startswith("<"):
                low = s.lower()
                if low.startswith("<wsc#"):
                    parts = s[1:-1].split(":")
                    spk = parts[-1] if len(parts) >= 3 else ""
                elif low.startswith("<indig"):
                    stretch = []
                elif low.startswith("</indig"):
                    if stretch is not None:
                        stretches.append(stretch)
                    stretch = None
                elif low == "<?>":          # transcriber unsure of these words
                    unc = True
                elif low == "</?>":
                    unc = False
                continue
            tok = {"w": s, "n": norm_tok(s), "cap": False, "indig": 0, "spk": spk, "unc": unc}
            if stretch is not None:
                stretch.append(tok)
            toks.append(tok)
        for st in stretches:
            for tok in st:
                tok["indig"] = len(st)
        texts.append((tid, reg, toks))
    return texts


def clean_wwc(s):
    s = re.sub(r"\*\*\[.*?\*\*\]", " ", s, flags=re.S)   # comment tags
    s = re.sub(r"\*\?\d+", "", s)                        # diacritic codes (macron = *?1)
    s = re.sub(r"[\\*{]\d", " ", s)                       # font / foreign / deviant codes
    s = re.sub(r"[*|^{}\\]", " ", s)
    return s


def read_wwc():
    texts = []
    for sec in "ABCDEFGHJKL":
        lines = defaultdict(list)
        for line in open(os.path.join(ROOT, "WWC 3", f"Section{sec}.txt"), encoding="latin-1"):
            m = re.match(r"([A-L]\d\d) \d\d\d ?(.*)", line)
            if m:
                lines[m.group(1)].append(m.group(2))
        for tid, ls in lines.items():
            text = clean_wwc("\n".join(ls))
            toks, prev_end = [], True
            for m in re.finditer(TOKEN_RE + r"|[.!?:]|\n\s+", text):
                s = m.group(0)
                if not s[0].isalpha():
                    prev_end = True
                    continue
                toks.append({"w": s, "n": norm_tok(s), "indig": 0, "spk": "",
                             "cap": s[0].isupper() and not prev_end})
                prev_end = False
            texts.append((tid, WWC_REGISTER[sec], toks))
    return texts

# ---------------------------------------------------------------------------
# 6. Matching
# ---------------------------------------------------------------------------
def match_at(toks, i):
    t0 = toks[i]["n"]
    for b0 in base_forms(t0):
        for key in FIRST.get(b0, []):
            n = len(key)
            if i + n > len(toks):
                continue
            if n == 1:
                return FORMS[key], 1
            window = [toks[i + k]["n"] for k in range(n)]
            if window[:-1] == list(key[:-1]) and key[-1] in base_forms(window[-1]):
                return FORMS[key], n
    return None


MAORI_SHAPE = re.compile(r"^(?:(?:ng|wh|[hkmnprtw])?[aeiou])+$")
_ENGLISH = None
STRETCH_FLAG = "many Maori-looking words nearby (quoted Maori, a name, or a code-switch? check)"


def maori_looking(n):
    """on the list, a Maori function word, or Maori spelling and not an English dictionary word."""
    global _ENGLISH
    if _ENGLISH is None:
        p = "/usr/share/dict/words"
        _ENGLISH = {w.strip().lower() for w in open(p, encoding="latin-1")} if os.path.exists(p) else set()
    if n in MARKERS or (n,) in FORMS:
        return True
    return len(n) >= 3 and bool(MAORI_SHAPE.match(n)) and n not in _ENGLISH


def find_hits(corpus, texts, speakers):
    hits = []
    for tid, reg, toks in texts:
        i = 0
        while i < len(toks):
            m = match_at(toks, i)
            if not m:
                i += 1
                continue
            lemma, n = m
            e = ENTRIES[lemma]
            span = toks[i:i + n]
            tagged = span[0]["indig"] > 0 if corpus == "WSC" else False
            if e["target"] == "TAG" and not tagged:
                i += n
                continue
            prev = toks[i - 1]["n"] if i > 0 else ""
            nxt = toks[i + n]["n"] if i + n < len(toks) else ""

            auto_ex = ""
            if corpus == "WWC" and lemma == "pa" and span[0]["w"] == "PA" and prev not in ("of", "the", "a"):  # "ADAPTATION OF PA CONSTRUCTION" heading = pa
                auto_ex = "Press Association dateline"
            elif lemma == "aroha" and prev == "te" and (corpus == "WSC" or span[0]["w"][0].isupper()):
                auto_ex = "Te Aroha (place name)"
            elif lemma == "pa" and span[0]["n"] == "pas" and (
                    corpus == "WSC" or prev in ("faux", "ne", "parle", "a") or nxt in ("de", "d")):
                auto_ex = "'pas' (French / not pa)"
            elif lemma == "rata" and prev == "pro":
                auto_ex = "'pro rata'"

            flags = [e["flag"]] if e["flag"] else []
            if prev == "te" and not lemma.startswith("te "):
                flags.append("after 'te' (name or Maori phrase?)")
            if corpus == "WWC" and span[0]["cap"] and not (is_ethnonym(lemma) or is_proper(lemma)):
                flags.append("capitalised mid-sentence (name?)")
            tribal = prev in ("ngati", "ngai") or (i > 1 and toks[i - 2]["n"] == "te" and prev == "ati")
            if tribal:
                flags.append("part of tribal name (Ngati X)")
            codeswitch = "code-switch" in e["flag"]
            if corpus == "WSC" and span[0]["indig"] >= n + 2:
                flags.append("inside tagged Maori stretch (code-switch)")
                codeswitch = True
            neigh = [t["n"] for t in toks[max(0, i - 3):i] + toks[i + n:i + n + 3]]
            if sum(w in MARKERS for w in neigh) >= 2:
                flags.append("Maori function words nearby (code-switch?)")
                codeswitch = True

            # no WSC tag to go on (writing, or untagged speech): many Maori-looking neighbours
            # may mean a quotation, a name or a code-switch the marker rule missed. Check only.
            if not codeswitch and not tagged and sum(maori_looking(w) for w in neigh) >= 3:
                flags.append(STRETCH_FLAG)

            spk = span[0]["spk"]
            eth = speakers.get((tid, spk), "unknown") if corpus == "WSC" else ""
            hits.append({
                "hit_id": f"{tid}:{i}", "corpus": corpus, "register": reg, "text": tid,
                "speaker": spk, "ethnicity": eth,
                "lemma": lemma, "category": e["category"], "form": " ".join(t["w"] for t in span),
                "left": " ".join(t["w"] for t in toks[max(0, i - 8):i]),
                "right": " ".join(t["w"] for t in toks[i + n:i + n + 8]),
                "wsc_indig_tag": ("Y" if tagged else "N") if corpus == "WSC" else "",
                "ethnonym": "Y" if is_ethnonym(lemma) else "",
                "proper": "Y" if is_proper(lemma) or tribal else "",
                "codeswitch": "Y" if codeswitch else "",
                "flags": "; ".join(dict.fromkeys(flags)),
                "uncertain": "Y" if any(t.get("unc") for t in span) else "",
                "auto_exclude": auto_ex, "keep": "",
            })
            i += n
    return hits

# ---------------------------------------------------------------------------
# 7. Statistics
# ---------------------------------------------------------------------------
def g2(a, c, b, d):
    e1, e2 = c * (a + b) / (c + d), d * (a + b) / (c + d)
    s = (a * math.log(a / e1) if a else 0) + (b * math.log(b / e2) if b else 0)
    return 2 * s


def p_from_g2(x):
    return math.erfc(math.sqrt(x / 2)) if x > 0 else 1.0


def log_ratio(a, c, b, d):
    return math.log2(((a or 0.5) / c) / ((b or 0.5) / d))


def stars(p):
    return "***" if p < .001 else "**" if p < .01 else "*" if p < .05 else "ns"

# ---------------------------------------------------------------------------
# 8. Main
# ---------------------------------------------------------------------------
SCEN = {"all": lambda h: True,
        "no_eth": lambda h: not h["ethnonym"],
        "core": lambda h: not (h["ethnonym"] or h["proper"] or h["codeswitch"] or h.get("other") or h["uncertain"]),
        "core_listed": lambda h: SCEN["core"](h) and not found_in_corpus(h["lemma"])}

# Words that came onto the list only because they turned up in the corpora (WSC <indig> tags: TG;
# the Te Aka sweep of unlisted words: CORPUS), not from an outside dictionary / glossary list.
# core_listed = core without them, so results can be shown with and without nonce borrowings.
CORPUS_ONLY = {"TG", "CORPUS"}


def found_in_corpus(lemma):
    src = {x for x in ENTRIES[lemma]["source"].split(";") if x}
    if ENTRIES[lemma]["target"] == "SENSE":               # "moko (tattoo)": use the main word's source
        base = lemma.split(" (")[0]
        src = {x for x in ENTRIES.get(base, ENTRIES[lemma])["source"].split(";") if x}
    return bool(src) and src <= CORPUS_ONLY

# How hits hand-labelled "other" (e.g. mentions: "he uses the word hoe") are counted.
#   noncore  counted in all / no_eth, excluded from core (default)
#   drop     removed from every count
#   core     treated like ordinary loanwords
# Override per run:  python3 analysis/loanwords.py --other=drop
OTHER_MODE = "noncore"
for _a in sys.argv[1:]:
    if _a.startswith("--other="):
        OTHER_MODE = _a.split("=", 1)[1]
if OTHER_MODE not in ("noncore", "drop", "core"):
    sys.exit(f"--other must be noncore, drop or core (got {OTHER_MODE!r})")


def main():
    speakers = load_speakers()
    wsc, wwc = read_wsc(), read_wwc()
    size, ntexts, eth_size = Counter(), Counter(), Counter()
    sec_size = Counter()
    for tid, reg, toks in wsc + wwc:
        size[reg] += len(toks)
        ntexts[reg] += 1
    for tid, reg, toks in wsc:
        for t in toks:
            eth_size[(reg, speakers.get((tid, t["spk"]), "unknown"))] += 1
    for tid, reg, toks in wwc:
        sec_size["KL" if tid[0] in "KL" else tid[0]] += len(toks)
    size["SPEECH"] = sum(size[r] for r in REGISTERS if r.startswith("S"))
    size["WRITING"] = sum(size[r] for r in REGISTERS if r.startswith("W"))
    ntexts["SPEECH"] = sum(ntexts[r] for r in REGISTERS if r.startswith("S"))
    ntexts["WRITING"] = sum(ntexts[r] for r in REGISTERS if r.startswith("W"))

    hits = find_hits("WSC", wsc, speakers) + find_hits("WWC", wwc, speakers)
    with open(os.path.join(OUT, "hits.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(hits[0].keys()))
        w.writeheader()
        w.writerows(hits)

    n_raw = len(hits)
    auto = Counter(h["auto_exclude"] for h in hits if h["auto_exclude"])
    hits = [h for h in hits if not h["auto_exclude"]]
    checked = os.path.join(OUT, "hits_checked.csv")
    dropped = relabelled = others = sensed = uncertain = 0
    dec = {}
    if os.path.exists(checked):
        # written by label_server.py (or by hand: keep=N drops a row)
        dec = {r["hit_id"]: r for r in csv.DictReader(open(checked, encoding="utf-8"))}
    if True:
        kept = []
        for h in hits:
            r = dec.get(h["hit_id"])
            lab = (r.get("label") or "").strip() if r else ""
            others += lab == "other"
            if r and ((r.get("keep") or "").strip().upper() == "N" or lab in ("drop", "name")):
                dropped += 1
                continue
            # WSC <?> = transcriber unsure of the word. We cannot tell which word it is, so it is
            # never analysed by meaning (never core), but it still counts in the all / no_eth totals.
            if h["uncertain"]:
                uncertain += 1
            sense = (r.get("sense") or "").strip() if r else ""
            if sense in SENSES.get(h["lemma"], []):         # e.g. moko -> moko (tattoo)
                h["lemma"], h["category"] = sense, ENTRIES[sense]["category"]
                h["ethnonym"] = "Y" if is_ethnonym(sense) else ""   # e.g. kiwi (bird) is not an ethnonym
                sensed += 1
            if lab in ("loan", "proper", "codeswitch"):      # manual decision overrides the automatic one
                h["proper"] = "Y" if lab == "proper" else ""
                h["codeswitch"] = "Y" if lab == "codeswitch" else ""
                h["flags"] = ""                                # checked, no longer needs review
                relabelled += 1
            elif lab == "other":
                mode = (r.get("include") or "").strip() or OTHER_MODE   # per-hit choice wins
                if mode == "drop":
                    continue
                h["other"] = "Y" if mode == "noncore" else ""
                h["flags"] = ""
            kept.append(h)
        hits = kept

    mode = lambda h: "SPEECH" if h["corpus"] == "WSC" else "WRITING"
    cols = REGISTERS + ["SPEECH", "WRITING"]
    per10k = lambda n, r: round(n / size[r] * 10000, 2) if size[r] else 0

    cnt = defaultdict(lambda: defaultdict(Counter))      # scen -> lemma -> reg
    txt = defaultdict(lambda: defaultdict(set))          # lemma -> reg -> texts
    cat = defaultdict(lambda: defaultdict(Counter))      # scen -> cat -> reg
    agg = defaultdict(Counter)                           # scen -> reg
    text_hits = defaultdict(Counter)                     # scen -> text -> n
    sec = defaultdict(Counter)                           # scen -> WWC section
    eth = defaultdict(Counter)                           # scen -> (reg, eth)
    for h in hits:
        for s, keep in SCEN.items():
            if not keep(h):
                continue
            for r in (h["register"], mode(h)):
                cnt[s][h["lemma"]][r] += 1
                cat[s][h["category"]][r] += 1
                agg[s][r] += 1
            text_hits[s][h["text"]] += 1
            if h["corpus"] == "WWC":
                sec[s]["KL" if h["text"][0] in "KL" else h["text"][0]] += 1
            else:
                eth[s][(h["register"], h["ethnicity"])] += 1
        for r in (h["register"], mode(h)):
            txt[h["lemma"]][r].add(h["text"])

    # ---- tables ----
    with open(os.path.join(OUT, "register_sizes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["register", "words", "texts"])
        for r in cols:
            w.writerow([r, size[r], ntexts[r]])
        for s_ in SECTIONS:
            w.writerow([f"WWC section {s_}", sec_size[s_], ""])

    with open(os.path.join(OUT, "word_by_register.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lemma", "category", "ethnonym", "proper", "total", "registers_present(of 7)"]
                   + [f"{r} n" for r in cols] + [f"{r} per10k" for r in cols]
                   + [f"{r} texts" for r in cols])
        c_all = cnt["all"]
        for lemma in sorted(c_all, key=lambda l: -(c_all[l]["SPEECH"] + c_all[l]["WRITING"])):
            c = c_all[lemma]
            w.writerow([lemma, ENTRIES[lemma]["category"], "Y" if is_ethnonym(lemma) else "",
                        "Y" if is_proper(lemma) else "", c["SPEECH"] + c["WRITING"],
                        sum(1 for r in REGISTERS if c[r])]
                       + [c[r] for r in cols] + [per10k(c[r], r) for r in cols]
                       + [len(txt[lemma][r]) for r in cols])

    cats = sorted({e["category"] for e in ENTRIES.values()})
    with open(os.path.join(OUT, "category_by_register.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["scenario", "category"] + [f"{r} n" for r in cols] + [f"{r} per10k" for r in cols])
        for s in SCEN:
            for k in cats + ["TOTAL"]:
                src = agg[s] if k == "TOTAL" else cat[s][k]
                w.writerow([s, k] + [src[r] for r in cols] + [per10k(src[r], r) for r in cols])

    eths = ["Maori", "Pakeha", "Other", "unknown"]
    with open(os.path.join(OUT, "speech_by_ethnicity.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["register", "ethnicity", "words", "all n", "all per10k", "core n", "core per10k"])
        for r in REGISTERS[:3] + ["SPEECH"]:
            for e in eths:
                regs = REGISTERS[:3] if r == "SPEECH" else [r]
                words = sum(eth_size[(x, e)] for x in regs)
                a = sum(eth["all"][(x, e)] for x in regs)
                c = sum(eth["core"][(x, e)] for x in regs)
                w.writerow([r, e, words, a, round(a / words * 1e4, 2) if words else "",
                            c, round(c / words * 1e4, 2) if words else ""])

    # ---- tests ----
    rows = []

    def test(label, a, ra, b, rb, sa=None, sb=None):
        sa, sb = sa or size[ra], sb or size[rb]
        G = g2(a, sa, b, sb)
        p = p_from_g2(G)
        emin = min(sa, sb) * (a + b) / (sa + sb)
        rows.append([label, ra, a, round(a / sa * 1e4, 2), rb, b, round(b / sb * 1e4, 2),
                     round(G, 2), f"{p:.2g}", stars(p), round(log_ratio(a, sa, b, sb), 2),
                     "low expected count" if emin < 5 else ""])
    pairs = [("SPEECH", "WRITING"),
             ("S-formal", "S-informal"), ("S-semiformal", "S-informal"), ("S-formal", "S-semiformal"),
             ("W-official/academic", "W-press"), ("W-official/academic", "W-general"),
             ("W-official/academic", "W-fiction"), ("W-press", "W-fiction"), ("W-general", "W-fiction"),
             ("S-formal", "W-official/academic"), ("S-informal", "W-fiction")]
    for s in SCEN:
        for ra, rb in pairs:
            test(f"{s}: total", agg[s][ra], ra, agg[s][rb], rb)
    for k in cats:
        if k in ("function",):
            continue
        for ra, rb in pairs:
            test(f"core: {k}", cat["core"][k][ra], ra, cat["core"][k][rb], rb)
    # Pākehā speakers only (controls for speaker ethnicity)
    for ra, rb in pairs[1:4]:
        a, b = eth["core"][(ra, "Pakeha")], eth["core"][(rb, "Pakeha")]
        test("core, Pakeha speakers only", a, ra, b, rb, eth_size[(ra, "Pakeha")], eth_size[(rb, "Pakeha")])
    for lemma, c in cnt["all"].items():
        if c["SPEECH"] + c["WRITING"] >= 15:
            test(f"word: {lemma}", c["SPEECH"], "SPEECH", c["WRITING"], "WRITING")
    with open(os.path.join(OUT, "tests.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["measure", "A", "A n", "A per10k", "B", "B n", "B per10k", "G2", "p", "sig",
                    "log2 ratio (A/B)", "note"])
        w.writerows(rows)

    # ---- summary ----
    L = []
    L.append(f"Word list: {sum(e['target'] != 'SENSE' for e in ENTRIES.values())} counted entries "
             f"({sum(e['target'] == 'TAG' for e in ENTRIES.values())} WSC-tag-only; "
             f"{sum(e['target'] == 'SENSE' for e in ENTRIES.values())} sense splits)")
    L.append(f"Raw matches: {n_raw}; auto-excluded: {sum(auto.values())} {dict(auto)}; "
             f"uncertain transcription <?> counted but kept out of core: {uncertain}; manually dropped: {dropped}; manually confirmed/reclassified: {relabelled}; "
             f"labelled 'other': {others} (per-hit choice where given, else {OTHER_MODE}); "
             f"assigned a sense: {sensed}; kept: {len(hits)}")
    L.append(f"  of kept: ethnonym {sum(1 for h in hits if h['ethnonym'])}, proper noun "
             f"{sum(1 for h in hits if h['proper'])}, code-switch {sum(1 for h in hits if h['codeswitch'])}, "
             f"other flags to check {sum(1 for h in hits if h['flags'] and not (h['ethnonym'] or h['proper'] or h['codeswitch']))}")
    L.append("")
    L.append(f"{'register':21}{'words':>9}{'texts':>6}{'all':>6}{'/10k':>7}{'no_eth':>7}{'/10k':>7}"
             f"{'core':>6}{'/10k':>7}{'c_listed':>9}{'/10k':>7}{'core types':>11}{'%texts>=1':>10}")
    for r in cols:
        rt = [t for t, rg, _ in wsc + wwc if rg == r or (r == "SPEECH" and rg.startswith("S"))
              or (r == "WRITING" and rg.startswith("W"))]
        withhit = sum(1 for t in rt if text_hits["core"][t])
        types = sum(1 for l in cnt["core"] if cnt["core"][l][r])
        L.append(f"{r:21}{size[r]:>9}{ntexts[r]:>6}"
                 + "".join(f"{agg[s][r]:>{ {'no_eth': 7, 'core_listed': 9}.get(s, 6)}}{per10k(agg[s][r], r):>7}" for s in SCEN)
                 + f"{types:>11}{round(100 * withhit / len(rt)) if rt else 0:>9}%")
    L.append("")
    L.append("WWC by section (core per 10k): " + ", ".join(
        f"{s_} {round(sec['core'][s_] / sec_size[s_] * 1e4, 2)}" for s_ in SECTIONS))
    L.append("")
    L.append("Core rate per 10k by category:")
    L.append(f"{'category':10}" + "".join(f"{r.replace('S-', 'S:').replace('W-', 'W:')[:11]:>12}" for r in cols))
    for k in cats:
        if any(cat["all"][k][r] for r in cols):
            L.append(f"{k:10}" + "".join(f"{per10k(cat['core'][k][r], r):>12}" for r in cols))
    L.append("")
    L.append("Speech by speaker ethnicity (core per 10k; words in brackets):")
    for r in REGISTERS[:3]:
        L.append(f"  {r:14}" + "  ".join(
            f"{e} {round(eth['core'][(r, e)] / eth_size[(r, e)] * 1e4, 2) if eth_size[(r, e)] else '-'}"
            f" ({eth_size[(r, e)]})" for e in eths))
    L.append("")
    L.append("Key tests:")
    for row in rows:
        if row[0] in ("core: total", "core_listed: total", "no_eth: total", "core, Pakeha speakers only"):
            L.append(f"  [{row[0]}] {row[1]} {row[3]} vs {row[4]} {row[6]} per10k: "
                     f"G2={row[7]} p={row[8]} {row[9]} LR={row[10]} {row[11]}")
    L.append("")
    L.append("Top 30 lemmas (all scenario): speech / writing, registers present of 7, texts")
    c_all = cnt["all"]
    for lemma in sorted(c_all, key=lambda l: -(c_all[l]["SPEECH"] + c_all[l]["WRITING"]))[:30]:
        c = c_all[lemma]
        L.append(f"  {lemma:16}{c['SPEECH']:>5} /{c['WRITING']:>5}   in {sum(1 for r in REGISTERS if c[r])}/7"
                 f"   texts {len(txt[lemma]['SPEECH']) + len(txt[lemma]['WRITING'])}")
    open(os.path.join(OUT, "summary.txt"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
