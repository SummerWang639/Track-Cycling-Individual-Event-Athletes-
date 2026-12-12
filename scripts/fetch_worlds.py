#!/usr/bin/env python3
"""
Scrape the medallists of the 2012-2026 UCI Track Cycling World Championships (elite)
and retrieve their exact dates of birth from Wikidata.

Python standard library only. Requires internet access (en.wikipedia.org and www.wikidata.org).
Run it directly from IDLE with F5, or from the command line:
    python fetch_worlds.py
    python fetch_worlds.py --years 2021-2026
    python fetch_worlds.py --selftest        (offline; checks the parsing logic on mock pages)

Before running, replace CONTACT below with your own e-mail address (required by the
Wikimedia user-agent policy; it is only sent in the request header, nowhere else).

Output (all written to the script's folder):
    medals_2012_2026.csv   one row per athlete per medal in one event
    problems.txt           entries with no birth date, no page, or suspected anomalies
    wiki_cache/            response cache; a re-run after an interruption reuses it
                           and does not repeat requests
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from html.parser import HTMLParser

CONTACT = "your_email@example.com"  # <-- replace with your own e-mail address

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "wiki_cache")
WIKI_API = "https://en.wikipedia.org/w/api.php"
WD_API = "https://www.wikidata.org/w/api.php"


# --------------------------------------------------------------- network ----
def http_json(base, params):
    url = base + "?" + urllib.parse.urlencode(params)
    os.makedirs(CACHE, exist_ok=True)
    fn = os.path.join(CACHE, hashlib.sha1(url.encode("utf-8")).hexdigest() + ".json")
    if os.path.exists(fn):
        with open(fn, encoding="utf-8") as f:
            return json.load(f)
    last = None
    for attempt in range(5):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": f"TrackAgeStudy/0.1 ({CONTACT})"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode("utf-8"))
            with open(fn, "w", encoding="utf-8") as f:
                json.dump(data, f)
            time.sleep(0.4)
            return data
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(3 * (attempt + 1))
            else:
                break
        except Exception as e:  # timeout, network failure, etc.
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Request failed: {url[:140]} ... {last}")


def get_page_html(title):
    d = http_json(WIKI_API, {"action": "parse", "page": title, "prop": "text",
                             "redirects": 1, "format": "json", "formatversion": 2})
    if "error" in d:
        return None
    return d["parse"]["text"]


# -------------------------------------------------------------- parsing ----
class MedalParser(HTMLParser):
    """Collect every wikitable on the page; for each table record the nearest preceding heading and all rows/cells."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.heading = ""
        self._hbuf = None
        self._tab = None
        self._row = None
        self._cell = None
        self._a = None
        self._depth = 0
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("h2", "h3", "h4"):
            self._hbuf = ""
        elif tag == "table":
            if self._tab is None:
                if "wikitable" in (a.get("class") or ""):
                    self._tab = {"heading": self.heading, "rows": []}
                    self._depth = 1
            else:
                self._depth += 1
        elif self._tab is not None:
            if tag == "tr":
                self._row = []
            elif tag in ("td", "th") and self._row is not None:
                try:
                    span = max(1, int(re.sub(r"\D", "", a.get("colspan") or "1") or 1))
                except ValueError:
                    span = 1
                self._cell = {"th": tag == "th", "text": "", "links": [], "span": span}
            elif tag == "a" and self._cell is not None:
                self._a = {"href": a.get("href") or "", "text": ""}
            elif tag in ("style", "script"):
                self._skip += 1
            elif tag == "br" and self._cell is not None:
                self._cell["text"] += " "

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self._hbuf is not None:
            self.heading = self._hbuf.strip()
            self._hbuf = None
        elif tag == "table" and self._tab is not None:
            self._depth -= 1
            if self._depth == 0:
                self.tables.append(self._tab)
                self._tab = self._row = self._cell = self._a = None
        elif self._tab is not None:
            if tag == "a" and self._a is not None and self._cell is not None:
                if self._a["text"].strip():  # links around flag images have no text and are ignored
                    self._cell["links"].append(self._a)
                self._a = None
            elif tag in ("td", "th") and self._cell is not None and self._row is not None:
                self._row.append(self._cell)
                self._cell = None
            elif tag == "tr" and self._row is not None:
                self._tab["rows"].append(self._row)
                self._row = None
            elif tag in ("style", "script") and self._skip:
                self._skip -= 1

    def handle_data(self, data):
        if self._hbuf is not None:
            self._hbuf += data
        if self._cell is not None and not self._skip:
            self._cell["text"] += data
            if self._a is not None:
                self._a["text"] += data


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def gender_of(text, fallback_heading):
    for src in (text, fallback_heading):
        low = (src or "").lower()
        if re.search(r"women|female", low):
            return "F"
        if re.search(r"\bmen\b|\bmale\b|men's", low):
            return "M"
    return "?"


EVENT_ALIASES = {
    "pursuit": "Individual pursuit", "individual pursuit": "Individual pursuit",
    "scratch race": "Scratch", "scratch": "Scratch",
    "elimination race": "Elimination", "elimination": "Elimination",
    "points race": "Points race", "olympic sprint": "Team sprint",
    "team sprint": "Team sprint", "team pursuit": "Team pursuit",
    "1 km time trial": "1 km time trial", "500 m time trial": "500 m time trial",
    "sprint": "Sprint", "keirin": "Keirin", "omnium": "Omnium", "madison": "Madison",
}


def strip_gender(ev):
    ev = re.sub(r"\[[^\]]*\]", "", ev)                  # footnotes [9] [O] [N]
    ev = re.sub(r"(?i)\s*\bdetails\b\s*$", "", ev)      # trailing "details" link
    ev = clean(re.sub(r"(?i)\b(women'?s?|men'?s?)\b", "", ev))
    return EVENT_ALIASES.get(ev.lower(), ev[:1].upper() + ev[1:])


def covering(row, pos, target):
    """Return the cell covering expanded column `target` (handles colspan)."""
    for cell, p in zip(row, pos):
        if p <= target < p + cell.get("span", 1):
            return cell
    return None


def positions(row):
    pos, c = [], 0
    for cell in row:
        pos.append(c)
        c += cell.get("span", 1)
    return pos, c


def athletes_in(cell):
    """Return [(title, display_text, kind)], where kind is 'link' or 'redlink'."""
    out, seen = [], set()
    for ln in cell["links"]:
        href, txt = ln["href"], clean(ln["text"])
        title, kind = None, None
        if href.startswith("/wiki/"):
            rest = href[6:]
            if ":" in rest or "#" in rest:
                continue
            title = urllib.parse.unquote(rest).replace("_", " ")
            kind = "link"
        elif "redlink=1" in href:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            title = (qs.get("title") or [txt])[0]
            kind = "redlink"
        if title and title not in seen:
            seen.add(title)
            out.append((title, txt, kind))
    return out


def extract_medals(html, year):
    p = MedalParser()
    p.feed(html)
    out = []
    for tab in p.tables:
        rows = tab["rows"]
        hi, hdr = None, None
        for i, r in enumerate(rows[:4]):
            texts = [clean(c["text"]).lower() for c in r]
            if (r and all(c["th"] for c in r)
                    and any(t.startswith("gold") for t in texts)
                    and any(t.startswith("silver") for t in texts)
                    and any(t.startswith("bronze") for t in texts)
                    and any(("event" in t or "discipline" in t) for t in texts)):
                hi, hdr = i, texts
                break
        if hdr is None:
            continue  # not a medal-summary table (e.g. a per-nation medal table)
        hpos, hwidth = positions(rows[hi])
        ix = {k: next(j for j, t in enumerate(hdr) if t.startswith(k))
              for k in ("gold", "silver", "bronze")}
        iev = next(j for j, t in enumerate(hdr) if ("event" in t or "discipline" in t))
        prev_event, section = "", ""
        for r in rows[hi + 1:]:
            if not r:
                continue
            rtext = clean(" ".join(c["text"] for c in r))
            # separator row (e.g. "Men's events" / "Women's events"): only 1-2 cells
            if len(r) <= 2 and re.search(r"(?i)\b(women|men)\b", rtext) and len(rtext) < 40:
                section = rtext
                continue
            if all(c["th"] for c in r):
                continue
            rpos, rwidth = positions(r)
            if rwidth == hwidth:  # align by expanded column position (colspan-safe)
                ev_cell = covering(r, rpos, hpos[iev])
                meds = {k: covering(r, rpos, hpos[ix[k]]) for k in ("gold", "silver", "bronze")}
                if ev_cell is None or any(v is None for v in meds.values()):
                    continue
                ev_text = clean(ev_cell["text"])
            elif len(r) >= 4:
                ev_text = clean(r[0]["text"])
                meds = dict(zip(("gold", "silver", "bronze"), r[-3:]))
            elif len(r) == 3:
                ev_text = prev_event
                meds = dict(zip(("gold", "silver", "bronze"), r))
            else:
                continue
            prev_event = ev_text
            g = gender_of(ev_text, section or tab["heading"])
            for medal, cell in meds.items():
                for title, txt, kind in athletes_in(cell):
                    out.append({"year": year, "gender": g, "event_raw": ev_text,
                                "event": strip_gender(ev_text), "medal": medal,
                                "title": title, "display": txt, "kind": kind})
    return out


# ------------------------------------------------------------ Wikidata ----
def resolve_qids(titles):
    mapping = {}
    titles = sorted(titles)
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        d = http_json(WIKI_API, {"action": "query", "titles": "|".join(batch),
                                 "prop": "pageprops", "ppprop": "wikibase_item",
                                 "redirects": 1, "format": "json", "formatversion": 2})
        q = d.get("query", {})
        norm = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir = {r["from"]: r["to"] for r in q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for t in batch:
            t1 = norm.get(t, t)
            t2 = redir.get(t1, t1)
            pg = pages.get(t2)
            if pg and not pg.get("missing"):
                mapping[t] = (pg.get("pageprops") or {}).get("wikibase_item")
            else:
                mapping[t] = None
        print(f"  Pages resolved {min(i + 50, len(titles))}/{len(titles)}")
    return mapping


def parse_time(tv):
    m = re.match(r"([+-])(\d{4,})-(\d\d)-(\d\d)", tv or "")
    if not m:
        return None
    y = int(m.group(2)) * (-1 if m.group(1) == "-" else 1)
    return y, int(m.group(3)), int(m.group(4))


def fetch_people(qids):
    info = {}
    qids = sorted(set(q for q in qids if q))
    for i in range(0, len(qids), 50):
        d = http_json(WD_API, {"action": "wbgetentities", "ids": "|".join(qids[i:i + 50]),
                               "props": "claims", "format": "json"})
        for qid, ent in d.get("entities", {}).items():
            cl = ent.get("claims", {})
            inst = [c.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
                    for c in cl.get("P31", [])]
            birth = None
            for c in cl.get("P569", []):
                v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                if v and "time" in v:
                    pt = parse_time(v["time"])
                    if pt:
                        birth = {"y": pt[0], "m": pt[1], "d": pt[2],
                                 "prec": v.get("precision")}
                        break
            info[qid] = {"human": "Q5" in inst, "birth": birth}
        print(f"  Wikidata fetched {min(i + 50, len(qids))}/{len(qids)}")
    return info


# -------------------------------------------------------------- main flow --
def run(years, out_dir):
    all_rows, problems = [], []
    per_year = {}
    for y in years:
        title = f"{y} UCI Track Cycling World Championships"
        print(f"[{y}] Reading {title}")
        html = get_page_html(title)
        if not html:
            problems.append(f"{y}: page not found {title}")
            continue
        rows = extract_medals(html, y)
        events = {(r["gender"], r["event"]) for r in rows}
        per_year[y] = (len(events), len(rows))
        print(f"    events {len(events)}, medal-athlete rows {len(rows)}")
        if len(events) < 18:
            problems.append(f"{y}: only {len(events)} events parsed, fewer than expected (about 18-22); "
                            f"the page structure may have changed, please check manually")
        if any(r["gender"] == "?" for r in rows):
            problems.append(f"{y}: events whose gender could not be determined: " + "; ".join(
                sorted({r['event_raw'] for r in rows if r['gender'] == '?'})))
        all_rows.extend(rows)

    titles = {r["title"] for r in all_rows if r["kind"] == "link"}
    print(f"{len(all_rows)} rows and {len(titles)} distinct links in total; resolving Wikidata ...")
    qmap = resolve_qids(titles)
    info = fetch_people(qmap.values())

    out = []
    for r in all_rows:
        status, qid, b = "ok", None, None
        if r["kind"] == "redlink":
            status = "redlink (no Wikipedia page)"
        else:
            qid = qmap.get(r["title"])
            if not qid:
                status = "no_wikidata"
            else:
                inf = info.get(qid)
                if not inf or not inf["human"]:
                    status = "not_human"  # national team / page is not a person; exclude from analysis
                elif not inf["birth"]:
                    status = "no_birth_date"
                else:
                    b = inf["birth"]
        by = b["y"] if b else ""
        full = (b and b["m"] and b["d"])
        bdate = f"{b['y']:04d}-{b['m']:02d}-{b['d']:02d}" if full else ""
        out.append({
            "year": r["year"], "gender": r["gender"], "event": r["event"],
            "medal": r["medal"], "athlete": r["title"] if r["kind"] == "link" else r["display"],
            "wikidata_id": qid or "", "birth_year": by, "birth_date": bdate,
            "birth_precision": b["prec"] if b else "",
            "age_calendar": (r["year"] - by) if b else "",
            "status": status,
        })

    path = os.path.join(out_dir, "medals_2012_2026.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else ["year"])
        w.writeheader()
        w.writerows(out)

    cnt = Counter(o["status"] for o in out)
    bad = defaultdict(set)
    for o in out:
        if o["status"] not in ("ok", "not_human"):
            bad[o["status"]].add((o["athlete"], o["year"], o["event"]))
    with open(os.path.join(out_dir, "problems.txt"), "w", encoding="utf-8") as f:
        f.write("== Overview ==\n")
        for y, (ne, nr) in sorted(per_year.items()):
            f.write(f"{y}: events {ne}, rows {nr}\n")
        f.write(f"\nStatus counts: {dict(cnt)}\n")
        f.write("\n== Page-level problems ==\n" + "\n".join(problems) + "\n")
        for st, items in bad.items():
            f.write(f"\n== {st} ({len(items)}) ==\n")
            for a, y, ev in sorted(items):
                f.write(f"{y}  {ev}  {a}\n")
    print("\nDone.")
    print("Status counts:", dict(cnt))
    print("Output:", path)
    print("Problem list:", os.path.join(out_dir, "problems.txt"))
    return out


# ------------------------------------------------------------- self-test -----
SAMPLE = """
<h2>Medal summary</h2>
<h3>Men's events</h3>
<table class="wikitable"><tbody>
<tr><th>Event</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>
<tr><td>Sprint</td>
 <td><span class="flagicon"><a href="/wiki/Netherlands" title="Netherlands"><img src="x.png"></a></span>
     <a href="/wiki/Harrie_Lavreysen" title="Harrie Lavreysen">Harrie Lavreysen</a><sup><a href="#cite_note-1">[1]</a></sup></td>
 <td><a href="/wiki/Netherlands">Netherlands</a> <a href="/wiki/Ed_Clancy">Ed Clancy</a></td>
 <td><a href="/w/index.php?title=Nobody_Page&amp;action=edit&amp;redlink=1" class="new">Nobody Page</a></td></tr>
<tr><td>Team sprint</td>
 <td><a href="/wiki/Netherlands">Netherlands</a><br><a href="/wiki/Harrie_Lavreysen">Harrie Lavreysen</a><br><a href="/wiki/No_Birth_Guy">No Birth Guy</a></td>
 <td><a href="/wiki/Great_Britain">Great Britain</a></td>
 <td><a href="/wiki/Germany">Germany</a></td></tr>
</tbody></table>
<h3>Women's events</h3>
<table class="wikitable"><tbody>
<tr><th>Event</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>
<tr><td>Women's sprint</td><td><a href="/wiki/Ed_Clancy">Ed Clancy</a></td><td><a href="/wiki/Harrie_Lavreysen">Harrie Lavreysen</a></td><td><a href="/wiki/No_Birth_Guy">No Birth Guy</a></td></tr>
</tbody></table>
<h2>Medal table</h2>
<table class="wikitable"><tbody>
<tr><th>Rank</th><th>Nation</th><th>Gold</th><th>Silver</th><th>Bronze</th><th>Total</th></tr>
<tr><td>1</td><td><a href="/wiki/Netherlands">Netherlands</a></td><td>5</td><td>1</td><td>0</td><td>6</td></tr>
</tbody></table>
"""

_ROW = ("<tr><td>{ev}</td><td><a href=\"/wiki/A_One\">A One</a></td><td>10.1</td>"
        "<td><a href=\"/wiki/B_Two\">B Two</a></td><td>10.2</td>"
        "<td><a href=\"/wiki/C_Three\">C Three</a></td><td>10.3</td></tr>")
SAMPLE2 = ("<table class=\"wikitable\"><tr><th>Event</th><th colspan=\"2\">Gold</th>"
           "<th colspan=\"2\">Silver</th><th colspan=\"2\">Bronze</th></tr>"
           "<tr><td colspan=\"7\">Men's events</td></tr>" + _ROW.format(ev="Sprint[8] details") +
           "<tr><td colspan=\"7\">Women's events</td></tr>" +
           _ROW.format(ev="Scratch Race[O] details") +
           _ROW.format(ev="Pursuit[N][19] details") + "</table>")

FAKE_PAGES = {"Harrie Lavreysen": "Q1", "Netherlands": "Q2", "Ed Clancy": "Q3",
              "No Birth Guy": "Q4", "Great Britain": "Q5", "Germany": "Q6"}
FAKE_ENT = {
    "Q1": {"human": True, "t": "+1997-03-14T00:00:00Z", "p": 11},
    "Q2": {"human": False},
    "Q3": {"human": True, "t": "+1985-03-12T00:00:00Z", "p": 11},
    "Q4": {"human": True},
    "Q5": {"human": False}, "Q6": {"human": False},
}


def fake_http(base, params):
    act = params["action"]
    if act == "parse":
        return {"parse": {"text": SAMPLE}}
    if act == "query":
        pages = []
        for t in params["titles"].split("|"):
            if t in FAKE_PAGES:
                pages.append({"title": t, "pageprops": {"wikibase_item": FAKE_PAGES[t]}})
            else:
                pages.append({"title": t, "missing": True})
        return {"query": {"pages": pages}}
    if act == "wbgetentities":
        ents = {}
        for q in params["ids"].split("|"):
            e = FAKE_ENT[q]
            claims = {"P31": [{"mainsnak": {"datavalue": {"value": {
                "id": "Q5" if e["human"] else "Q6256"}}}}]}
            if e.get("t"):
                claims["P569"] = [{"mainsnak": {"datavalue": {"value": {
                    "time": e["t"], "precision": e["p"]}}}}]
            ents[q] = {"claims": claims}
        return {"entities": ents}
    raise ValueError(act)


def selftest():
    global http_json
    http_json = fake_http
    out_dir = os.path.join(HERE, "selftest_out")
    os.makedirs(out_dir, exist_ok=True)
    import builtins
    orig = builtins.print
    rows = run([2021], out_dir)
    got = {(r["gender"], r["event"], r["medal"], r["athlete"], r["status"], r["age_calendar"])
           for r in rows}
    want = {
        ("M", "Sprint", "gold", "Harrie Lavreysen", "ok", 24),
        ("M", "Sprint", "silver", "Ed Clancy", "ok", 36),
        ("M", "Sprint", "silver", "Netherlands", "not_human", ""),
        ("M", "Sprint", "bronze", "Nobody Page", "redlink (no Wikipedia page)", ""),
        ("M", "Team sprint", "gold", "No Birth Guy", "no_birth_date", ""),
        ("F", "Sprint", "gold", "Ed Clancy", "ok", 36),
        ("F", "Sprint", "silver", "Harrie Lavreysen", "ok", 24),
    }
    # Old page layout: each medal spans two columns (colspan=2), gender comes from separator rows, event names carry footnotes
    rows2 = extract_medals(SAMPLE2, 2012)
    got2 = {(r["gender"], r["event"], r["medal"], r["title"]) for r in rows2}
    want2 = {
        ("M", "Sprint", "gold", "A One"), ("M", "Sprint", "silver", "B Two"),
        ("M", "Sprint", "bronze", "C Three"),
        ("F", "Scratch", "gold", "A One"), ("F", "Scratch", "silver", "B Two"),
        ("F", "Scratch", "bronze", "C Three"),
        ("F", "Individual pursuit", "gold", "A One"),
    }
    if want2 - got2:
        orig_print = print
        orig_print("Missing in old layout:", want2 - got2)
        sys.exit(1)
    missing = want - got
    # National teams are kept as not_human rows; flags (text-less links) and [1] citations must not appear
    bad = [r for r in rows if r["athlete"] in ("[1]", "")]
    ntab = sum(1 for r in rows if r["athlete"] == "Netherlands" and r["event"] == "")
    orig("Missing expected rows:", missing or "none")
    orig("Anomalous rows:", bad or "none")
    orig("Total rows:", len(rows), "(the per-nation medal table outside the medal summary must not produce rows)")
    ok = not missing and not bad
    orig("SELFTEST", "PASSED" if ok else "FAILED")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", default="2012-2026", help="e.g. 2012-2026 or 2021-2026")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return
    if CONTACT == "your_email@example.com":
        print("Note: first replace CONTACT at the top of the script with your own e-mail address, then run again.")
        return
    a, _, b = args.years.partition("-")
    years = list(range(int(a), int(b or a) + 1))
    run(years, HERE)


if __name__ == "__main__":
    main()
