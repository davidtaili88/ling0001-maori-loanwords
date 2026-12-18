"""
Hand-labelling tool for the loanword hits.

    python3 analysis/label_server.py          # opens http://127.0.0.1:8765

Every label is saved immediately to analysis/output/hits_checked.csv, which
loanwords.py reads on its next run (there is also a "Re-run analysis" button).

Labels
    loan        genuine Māori loanword          -> counted, in core
    proper      place / iwi / organisation name -> counted, excluded from core
    name        personal name                   -> dropped from all counts
    codeswitch  part of a Māori-language stretch -> counted, excluded from core
    drop        not Māori / false match         -> dropped from all counts
    unsure      look again later                -> automatic treatment kept
    (any label) a word with several meanings (e.g. moko) also gets a `sense`,
                one of its "word (meaning)" entries in target_loanwords.csv
    other       doesn't fit (e.g. a mention)    -> per-hit choice in `include`
                                                   (core / noncore / drop); if left blank,
                                                   loanwords.py --other=noncore|drop|core decides

"Join into one unit" (button on each card, key U) adds the selected words to
target_loanwords.csv as one entry (source SITE), re-runs the analysis and the
multi-word sweep, and moves labels onto the new hits.  Backup of the list before
the last join: target_loanwords.csv.before_site_join.
"""
import csv, datetime, json, os, re, shutil, subprocess, sys, threading, unicodedata, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from loanwords import read_wsc, read_wwc, norm_tok, base_forms, ROOT, OUT  # noqa: E402

HITS = os.path.join(OUT, "hits.csv")
CHECKED = os.path.join(OUT, "hits_checked.csv")
LIST = os.path.join(ROOT, "analysis", "target_loanwords.csv")
UI = os.path.join(HERE, "label_ui.html")
PORT = 8765
CTX = 40                      # words of context either side
LABELS = {"loan", "proper", "name", "codeswitch", "drop", "unsure", "other"}
DROP_LABELS = {"drop", "name"}
FIELDS = ["hit_id", "keep", "label", "include", "sense", "note", "corpus", "register", "text",
          "lemma", "form", "labelled_at"]
senses = {}                   # word -> list of its "word (meaning)" entries (target SENSE)
INCLUDE = {"", "core", "noncore", "drop"}   # per-hit choice for label "other" ("" = use --other)

lock = threading.RLock()
labels = {}                   # hit_id -> row dict (FIELDS)
by_id = {}                    # hit_id -> hit row from hits.csv
payload = b""
WORDS, SPKS = {}, {}          # text id -> tokens / speakers (read once)


def group_of(h):
    if h.get("uncertain"):
        return "uncertain"
    if h["ethnonym"]:
        return "ethnonym"
    if h["codeswitch"]:
        return "codeswitch"
    if h["proper"]:
        return "proper"
    if h["flags"]:
        return "flagged"
    return "clean"


def load():
    """(re)read word list, hits and labels.  Called at start and after joining a unit."""
    global payload
    senses.clear(); by_id.clear(); labels.clear()
    entries = {r["lemma"]: r for r in csv.DictReader(open(LIST, encoding="utf-8"))}
    for lemma, r in entries.items():
        if r["target"] == "SENSE":
            senses.setdefault(lemma.split(" (")[0], []).append(lemma)
    hits = [h for h in csv.DictReader(open(HITS, encoding="utf-8")) if not h["auto_exclude"]]
    if os.path.exists(CHECKED):
        for r in csv.DictReader(open(CHECKED, encoding="utf-8")):
            lab = (r.get("label") or "").strip()
            if not lab and (r.get("keep") or "").strip().upper() == "N":
                lab = "drop"                     # old-style manual file
            if lab:
                labels[r["hit_id"]] = {k: r.get(k, "") or "" for k in FIELDS} | {"label": lab}

    multi = {}                                   # hit_id -> candidate phrase from multiword_sweep.py
    mpath = os.path.join(OUT, "multiword_candidates.csv")
    if os.path.exists(mpath):
        for r in csv.DictReader(open(mpath, encoding="utf-8")):
            for hid in r["hit_ids"].split():
                multi[hid] = {"phrase": r["phrase"], "why": r["why_joined"], "hits": int(r["hits"]),
                              "decision": r.get("decision", "")}

    if not WORDS:
        print("Reading corpora for wider context (a few seconds)...")
        for tid, reg, toks in read_wsc() + read_wwc():
            WORDS[tid] = [t["w"] for t in toks]
            SPKS[tid] = [t["spk"] for t in toks]
    words, spks = WORDS, SPKS

    rows = []
    for h in hits:
        by_id[h["hit_id"]] = h
        tid, i = h["hit_id"].rsplit(":", 1)
        i, n = int(i), len(h["form"].split())
        ws, ss = words[tid], spks[tid]
        lo, hi = max(0, i - CTX), min(len(ws), i + n + CTX)
        turns = []                               # [offset, speaker] at each speaker change
        if h["corpus"] == "WSC":
            prev = None
            for k in range(lo, hi):
                if ss[k] != prev:
                    turns.append([k - lo, ss[k]])
                    prev = ss[k]
        m = multi.get(h["hit_id"])
        if m:                                    # where the phrase sits in the context window
            key = m["phrase"].split()
            norm = [re.sub(r"'s$|s'$", "", norm_tok(w)) for w in ws]
            for a in range(max(0, i - 3), i + 1):
                if norm[a:a + len(key)] == key:
                    m = m | {"at": a - lo, "n": len(key)}
                    break
        e = entries.get(h["lemma"], {})
        rows.append({
            "id": h["hit_id"], "corpus": h["corpus"], "register": h["register"],
            "text": tid, "speaker": h["speaker"], "ethnicity": h["ethnicity"],
            "lemma": h["lemma"], "mac": e.get("macron_spelling", ""), "gloss": e.get("gloss", ""),
            "eng": e.get("english_equiv", ""), "category": h["category"], "form": h["form"],
            "tagged": h["wsc_indig_tag"], "flags": h["flags"], "group": group_of(h),
            "ctx": ws[lo:hi], "at": i - lo, "n": n, "turns": turns, "multi": m,
            "senses": [{"id": s, "gloss": entries[s]["gloss"], "category": entries[s]["category"]}
                       for s in senses.get(h["lemma"], [])],
        })
    cats = sorted({e["category"] for e in entries.values() if e["target"] in ("Y", "TAG")})
    payload = json.dumps({"hits": rows, "file": os.path.relpath(CHECKED, ROOT), "categories": cats},
                         ensure_ascii=False).encode("utf-8")
    print(f"{len(rows)} hits loaded, {len(labels)} already labelled.")


def save():
    tmp = CHECKED + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for hid in sorted(labels):
            w.writerow(labels[hid])
    os.replace(tmp, CHECKED)


def set_labels(ids, label, note, include=None, sense=None):
    now = datetime.datetime.now().isoformat(timespec="seconds")
    with lock:
        for hid in ids:
            h = by_id.get(hid)
            if h is None:
                continue
            if not label:
                labels.pop(hid, None)
                continue
            old = labels.get(hid, {})
            if label != "other":
                inc = ""
            elif include is None:
                inc = old.get("include", "") if old.get("label") == "other" else ""
            else:
                inc = include
            dropped = label in DROP_LABELS or (label == "other" and inc == "drop")
            sns = old.get("sense", "") if sense is None else sense
            if sns not in senses.get(h["lemma"], []):
                sns = ""
            labels[hid] = {
                "hit_id": hid, "keep": "N" if dropped else "Y", "label": label, "include": inc,
                "sense": sns,
                "note": old.get("note", "") if note is None else note,
                "corpus": h["corpus"], "register": h["register"], "text": h["text"],
                "lemma": h["lemma"], "form": h["form"], "labelled_at": now,
            }
        save()
        return len(labels)


def strip_macrons(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def run_py(script, *args):
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                       cwd=ROOT, capture_output=True, text=True, timeout=900)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stdout + "\n" + r.stderr)


def join_unit(d):
    """Join the hit `id` with neighbouring words (ctx offsets start..end) into one word-list
    entry, re-run the analysis and move labels onto the new hits.  Returns (code, dict)."""
    hid, label = d.get("id", ""), d.get("label", "")
    h = by_id.get(hid)
    if h is None:
        return 400, {"error": "this hit no longer exists (it was probably already joined). Reload the page."}
    if label not in LABELS:
        return 400, {"error": "choose a label for this hit"}
    tid, i = hid.rsplit(":", 1)
    i, n = int(i), len(h["form"].split())
    lo = max(0, i - CTX)
    try:
        a, b = lo + int(d["start"]), lo + int(d["end"])
    except (KeyError, ValueError, TypeError):
        return 400, {"error": "bad selection"}
    if not (a <= i and b >= i + n and 2 <= b - a <= 6):
        return 400, {"error": "select 2-6 neighbouring words that include the highlighted hit"}
    sel = [norm_tok(w) for w in WORDS[tid][a:b]]
    mac = " ".join((d.get("mac") or " ".join(WORDS[tid][a:b])).split())
    key = [norm_tok(w) for w in strip_macrons(mac).split()]
    if len(key) != len(sel) or key[:-1] != sel[:-1] or key[-1] not in base_forms(sel[-1]):
        return 400, {"error": f"the spelling '{mac}' does not match the selected words '{' '.join(sel)}'"}
    # plural / possessive typed (te huhus): store the base form, so the singular matches too
    base = [f for f in base_forms(key[-1]) if f.isalpha()]
    key[-1] = min(base, key=len) if base else key[-1]
    lemma = " ".join(key)
    category = d.get("category", "")
    rows = list(csv.DictReader(open(LIST, encoding="utf-8")))
    if category not in {r["category"] for r in rows}:
        return 400, {"error": "choose a category"}
    if any(r["lemma"] == lemma for r in rows):
        return 400, {"error": f"'{lemma}' is already on the word list"}
    other = d.get("other", "noncore") if d.get("other") in ("noncore", "drop", "core") else "noncore"
    with lock:
        save()
        old = dict(labels)
        shutil.copy(LIST, LIST + ".before_site_join")
        fields = list(rows[0].keys())
        with open(LIST, "a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=fields).writerow({
                "lemma": lemma, "macron_spelling": mac, "variants": "", "category": category,
                "gloss": (d.get("gloss") or "").strip(), "english_equiv": "",
                "flag": f"joined on labelling site from {hid}",
                "proper_noun": "Y" if category == "proper" or label in ("proper", "name") else "N",
                "source": "SITE", "target": "Y"})
        ok, out = run_py("loanwords.py", f"--other={other}")
        if not ok:
            shutil.copy(LIST + ".before_site_join", LIST)
            run_py("loanwords.py", f"--other={other}")
            return 500, {"error": "analysis failed; word list restored", "output": out}
        run_py("multiword_sweep.py")
        load()                                          # new hits, labels from file
        new = [x for x in by_id.values() if x["lemma"] == lemma]
        now = datetime.datetime.now().isoformat(timespec="seconds")
        target, carried = f"{tid}:{a}", 0
        for x in new:
            t2, a2 = x["hit_id"].rsplit(":", 1)
            parts = [f"{t2}:{k}" for k in range(int(a2), int(a2) + len(x["form"].split()))]
            prev = [old[p] for p in parts if p in old]
            for p in parts:
                if p != x["hit_id"]:
                    labels.pop(p, None)
            if x["hit_id"] == target:
                lab, note = label, (d.get("note") or "").strip()
            elif prev:
                lab, note = prev[0]["label"], (prev[0].get("note", "") + f" | carried over from '{prev[0].get('form','')}' when '{lemma}' was joined").strip(" |")
                carried += 1
            else:
                continue
            dropped = lab in DROP_LABELS
            labels[x["hit_id"]] = {
                "hit_id": x["hit_id"], "keep": "N" if dropped else "Y", "label": lab, "include": "",
                "sense": "", "note": note, "corpus": x["corpus"], "register": x["register"],
                "text": x["text"], "lemma": x["lemma"], "form": x["form"], "labelled_at": now}
        save()
    summary = [l for l in out.splitlines() if l.startswith(("Word list", "Raw matches"))]
    return 200, {"ok": True, "lemma": lemma, "new_id": target if target in by_id else "",
                 "occurrences": len(new), "carried": carried, "total": len(labels),
                 "output": "\n".join(summary)}


class Handler(BaseHTTPRequestHandler):
    def send(self, body, ctype="application/json", code=200, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send(open(UI, "rb").read(), "text/html; charset=utf-8")
        elif self.path == "/api/data":
            self.send(payload)
        elif self.path == "/api/labels":
            with lock:
                self.send(json.dumps(labels, ensure_ascii=False).encode("utf-8"))
        elif self.path == "/api/export":
            with lock:
                save()
                body = open(CHECKED, "rb").read()
            self.send(body, "text/csv; charset=utf-8",
                      extra={"Content-Disposition": "attachment; filename=hits_checked.csv"})
        else:
            self.send(b'{"error":"not found"}', code=404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
        try:
            data = json.loads(body or b"{}")
        except json.JSONDecodeError:
            return self.send(b'{"error":"bad json"}', code=400)
        if self.path == "/api/label":
            label = data.get("label", "")
            if label and label not in LABELS:
                return self.send(b'{"error":"unknown label"}', code=400)
            include = data.get("include")
            if include is not None and include not in INCLUDE:
                return self.send(b'{"error":"bad include"}', code=400)
            total = set_labels(data.get("ids", []), label, data.get("note"), include, data.get("sense"))
            self.send(json.dumps({"ok": True, "total": total}).encode())
        elif self.path == "/api/join":
            code, res = join_unit(data)
            self.send(json.dumps(res, ensure_ascii=False).encode("utf-8"), code=code)
        elif self.path == "/api/rerun":
            mode = data.get("other", "noncore")
            if mode not in ("noncore", "drop", "core"):
                return self.send(b'{"error":"bad other mode"}', code=400)
            r = subprocess.run([sys.executable, os.path.join(HERE, "loanwords.py"), f"--other={mode}"],
                               cwd=ROOT, capture_output=True, text=True, timeout=900)
            out = r.stdout if r.returncode == 0 else r.stdout + "\n" + r.stderr
            self.send(json.dumps({"ok": r.returncode == 0, "output": out}).encode())
        else:
            self.send(b'{"error":"not found"}', code=404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    load()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Labelling tool running at {url}  (Ctrl+C to stop)")
    print(f"Labels save to {os.path.relpath(CHECKED, ROOT)}")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. Labels are saved.")
