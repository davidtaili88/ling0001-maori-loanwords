# Māori loanwords in New Zealand English speech and writing

Code and data for my LING0001 final project. The project compares how often Māori loanwords are used in the Wellington Corpus of Spoken New Zealand English (WSC) and the Wellington Corpus of Written New Zealand English (WWC), across registers and speaker ethnicity.

## What's here

```
analysis/
  loanwords.py            main analysis: finds every listed word in both corpora, applies the
                          hand labels, and computes rates per 10,000 words and G² tests
  robustness.py           checks with the text or speaker as the unit (Mann-Whitney, Fisher),
                          results without the top texts or speakers, and category tests
  verify_numbers.py       independent re-check of the reported G² values and raw counts
  label_server.py         the labelling tool (a local web page) used to label every hit by hand
  label_ui.html           the page served by label_server.py

  target_loanwords.csv    the word list: 398 counted entries, with macron spelling, variants,
                          meaning category, gloss and source
  wsc_speakers.csv        speaker ethnicity for each WSC speaker, taken from the WSC guide
  maori_placenames.csv    NZHistory list of 1,000 Māori place names (one source for the list)

  Word-list building (run once while compiling the list):
  add_wsc_tagged.py       adds words that WSC's transcribers tagged as Māori
  sweep_candidates.py     finds Māori-looking words in the corpora that are not on the list
  teaka_check.py          looks those candidates up in Te Aka Māori Dictionary
  teaka_review.py         prints their corpus contexts for checking by hand
  multiword_sweep.py      finds multi-word units (e.g. "te kaha") counted as separate words

analysis/output/
  hits_checked.csv        every hit with its hand label: the main labelled dataset
  hits.csv                every match with context, speaker and register
  bulk_label_decisions.txt  the reason for every non-default label in the bulk labelling pass
  summary.txt             headline numbers
  tests.csv               all G² tests with effect sizes
  robustness.txt          output of robustness.py
  verify_numbers.txt      output of verify_numbers.py
  word_by_register.csv, category_by_register.csv, register_sizes.csv,
  speech_by_ethnicity.csv           tables behind the results
  candidates_not_in_list.csv, teaka_candidates.csv, teaka_review.txt,
  multiword_candidates.csv          working files from building the word list
```

## The corpora are not included

WSC and WWC are licensed corpora, so they are not in this repository. To re-run the analysis, place them in the project folder as:

```
WSC 1/    the WSC transcript files
WWC 3/    the WWC text files
```

## How to run

Requires Python 3 with `numpy` and `scipy`. Run from the project folder:

```
python3 analysis/loanwords.py        # main results  -> analysis/output/summary.txt, tests.csv, ...
python3 analysis/robustness.py       # robustness checks -> analysis/output/robustness.txt
python3 analysis/verify_numbers.py   # cross-checks -> analysis/output/verify_numbers.txt
python3 analysis/label_server.py     # labelling tool at http://127.0.0.1:8765
```

Each script takes a few seconds, and every number in the write-up can be regenerated from them.
