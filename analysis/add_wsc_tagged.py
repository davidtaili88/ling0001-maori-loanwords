"""
Add every <indig=Maori>-tagged item in WSC to analysis/target_loanwords.csv.

Single tagged words not yet on the list are added (source TG) using the
classifications below. Multi-word tagged stretches (2-4 words) are added as
'phrase' entries flagged as likely code-switching, unless they are made only of
words already on the list (those are already counted word by word).

    python3 analysis/add_wsc_tagged.py
"""
import csv, glob, os, re, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loanwords import norm_tok, base_forms, ROOT

LIST = os.path.join(ROOT, "analysis", "target_loanwords.csv")

# hand classification of tagged single words (from reading their WSC contexts)
# lemma: (macron spelling, category, gloss, flag, proper_noun, target)
SINGLE = {
    "irirangi":      ("irirangi", "culture", "radio", "", "N", "Y"),
    "whakatauaki":   ("whakataukī", "culture", "proverb", "", "N", "Y"),
    "patere":        ("pātere", "culture", "chant (WSC has English plural 'pateres')", "", "N", "Y"),
    "uri":           ("uri", "people", "descendants", "", "N", "Y"),
    "mokai":         ("mōkai", "people", "pet / slave", "", "N", "Y"),
    "whai":          ("whai", "culture", "string game / to pursue", "", "N", "Y"),
    "ti":            ("tī", "nature", "cabbage tree", "", "N", "Y"),
    "kau":           ("kau", "other", "to swim / cow / only", "several senses", "N", "Y"),
    "rewanga":       ("rewanga", "food", "possibly rēwena bread (check)", "gloss unverified", "N", "Y"),
    "rokaroka":      ("rokaroka", "other", "farm implement (check)", "gloss unverified", "N", "Y"),
    "tiritaua":      ("tiritaua", "culture", "process term (check)", "gloss unverified", "N", "Y"),
    "koho":          ("koho", "food", "shellfish? (check)", "gloss unverified", "N", "Y"),
    "ngawe":         ("ngawe", "other", "unclear (check)", "gloss unverified", "N", "Y"),
    "powhanga":      ("powhanga", "other", "unclear (check)", "gloss unverified", "N", "Y"),
    "makarere":      ("makarere", "other", "unclear (check)", "gloss unverified", "N", "Y"),
    "ngapua":        ("ngapua", "other", "unclear; possibly a name (check)", "gloss unverified", "N", "Y"),
    "kimihia":       ("Kimihia", "proper", "name of a training scheme", "proper noun", "Y", "Y"),
    "muriwhenua":    ("Muriwhenua", "proper", "tribal region / land claim", "proper noun", "Y", "Y"),
    "hamoa":         ("Hāmoa", "proper", "Samoa", "proper noun", "Y", "Y"),
    "pukeahu":       ("Pukeahu", "proper", "place name (Wellington)", "proper noun", "Y", "Y"),
    "ruatoki":       ("Rūātoki", "proper", "place name", "proper noun", "Y", "Y"),
    "kopukorekore":  ("Kopukorekore", "proper", "programme name", "proper noun", "Y", "Y"),
    "tutunihunga":   ("Tutunihunga", "proper", "name / title", "proper noun", "Y", "Y"),
    # English homographs: count only where WSC tags them as Māori
    "mate":          ("mate", "other", "death / sick", "English homograph — counted only where WSC-tagged", "N", "TAG"),
    "hope":          ("hope", "other", "waist / main body of army", "English homograph — counted only where WSC-tagged", "N", "TAG"),
    "ata":           ("ata", "other", "morning / reflection", "English homograph — counted only where WSC-tagged", "N", "TAG"),
    "pae":           ("pae", "other", "horizon / perch / ridge", "English homograph — counted only where WSC-tagged", "N", "TAG"),
    "ma":            ("mā", "function", "white / for / and", "code-switch marker only", "N", "N"),
}
# tagged forms that are truncations / inflections of existing lemmas
VARIANTS = {"kohikohinga": ["kohikohing"], "mihi": ["mihied"], "hui": ["hui've"],
            "kaimoana": ["kaimo"], "tino rangatiratanga": ["tino rangatira"],
            "te moananui a kiwa": ["moana nui a kiwa"]}
# tagged multi-word names
PROPER_PHRASES = {
    "te ati awa": "Te Āti Awa (iwi)", "ngati kotahitanga": "name of a group",
    "ngati ranana": "London Māori club", "te whare rokiroki": "name of an institution",
    "te upoko": "Te Upoko (o te Ika), radio station", "rapata wahawaha": "personal name / title",
    "weitama whaikai": "personal name", "te ropu wahine o aotearoa": "organisation name",
    "te reo o te pipiwharauroa": "programme name", "te pou o mangatawhiri": "name",
    "manatu maori hui": "Ministry of Māori Affairs hui",
}
# tagged multi-word items that are fixed expressions rather than code-switches
LEXICALISED = {
    "nau mai haere mai": ("greeting", "welcome (formal)"),
    "kia tupato": ("greeting", "be careful"),
    "kaiarahi reo": ("people", "Māori language teacher / assistant"),
    "pou tokomanawa": ("culture", "central post of a meeting house"),
}
SKIP_TOKENS = {"word", "er", "oh", "kaup", "schol", "c", "t", "tut", "k", "waira"}


def main():
    rows = list(csv.DictReader(open(LIST)))
    fields = list(rows[0].keys())
    by_lemma = {r["lemma"]: r for r in rows}
    listed, lemmas = set(), set()
    for r in rows:
        for f in [r["lemma"]] + [v for v in r["variants"].split(";") if v]:
            lemmas.add(" ".join(norm_tok(w) for w in f.split()))
            listed.update(norm_tok(w) for w in f.split())

    single, multi = Counter(), Counter()
    for p in glob.glob(os.path.join(ROOT, "WSC 1", "*.TXT")):
        raw = open(p, encoding="latin-1").read()
        for m in re.finditer(r"<indig=maori>(.*?)</indig=maori>", raw, flags=re.S | re.I):
            inner = re.sub(r"<[^>]*>", " ", m.group(1))
            toks = [norm_tok(t) for t in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)*", inner)]
            toks = [re.sub(r"'s$", "", t) for t in toks]
            if not toks:
                continue
            (single if len(toks) == 1 else multi)[" ".join(toks)] += 1

    added, unclassified = [], []

    def add(lemma, mac, cat, gloss, flag, proper, target, src="TG"):
        if lemma in by_lemma:
            return
        r = dict(lemma=lemma, macron_spelling=mac, variants="", category=cat, gloss=gloss,
                 english_equiv="", flag=flag, proper_noun=proper, source=src, target=target)
        rows.append(r)
        by_lemma[lemma] = r
        lemmas.add(lemma)
        listed.update(lemma.split())
        added.append(lemma)

    for lemma, forms in VARIANTS.items():
        r = by_lemma.get(lemma)
        if r:
            have = [v for v in r["variants"].split(";") if v]
            r["variants"] = ";".join(have + [f for f in forms if f not in have])
            listed.update(w for f in forms for w in f.split())

    for w, n in single.most_common():
        if w in SKIP_TOKENS or any(b in listed for b in base_forms(w)):
            continue
        key = next((b for b in base_forms(w) if b in SINGLE), None)
        if key:
            add(key, *SINGLE[key])
        else:
            unclassified.append((w, n))

    for phrase, n in multi.most_common():
        toks = phrase.split()
        if not 2 <= len(toks) <= 4 or set(toks) & SKIP_TOKENS:
            continue
        if phrase in lemmas or any(phrase.startswith(l + " ") or phrase.startswith("te " + l)
                                   for l in lemmas if " " in l or len(l) > 3):
            continue
        if phrase in LEXICALISED:
            cat, gloss = LEXICALISED[phrase]
            add(phrase, phrase, cat, gloss, "", "N", "Y")
        elif phrase in PROPER_PHRASES:
            add(phrase, phrase.title(), "proper", PROPER_PHRASES[phrase], "proper noun", "Y", "Y")
        elif all(t in listed for t in toks):
            continue          # already counted word by word
        else:
            add(phrase, phrase, "phrase", f"tagged Māori phrase (x{n} in WSC)",
                "multi-word Māori stretch — likely code-switch", "N", "Y")

    with open(LIST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"added {len(added)} entries; list now {len(rows)} rows "
          f"({sum(r['target'] == 'Y' for r in rows)} Y, {sum(r['target'] == 'TAG' for r in rows)} TAG-only)")
    print("added:", ", ".join(added))
    if unclassified:
        print("UNCLASSIFIED tagged words (add to SINGLE):", unclassified)


if __name__ == "__main__":
    main()
