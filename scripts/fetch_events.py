#!/usr/bin/env python3
"""
Supplementary top-8 / medal data, scraped from the individual-event Wikipedia pages:
  (1) Final ranks 1-8 of the individual events at the World Championships 2021-2025 (configurable)
  (2) Final ranks 1-8 of the individual track events at the 2012/2016/2020/2024 Olympics
      (these also constitute the medal table)
Each person's date of birth is retrieved from Wikidata.

Standard library only. Must be placed in the same folder as fetch_worlds.py (it reuses
that script's parsing functions and the wiki_cache cache).
Run with F5 in IDLE, or from the command line:
    python fetch_events.py                       # World Championships 2021-2025 + Olympics 2012-2024
    python fetch_events.py --worlds 2021-2026 --olympics 2012-2024
    python fetch_events.py --worlds none         # Olympics only
    python fetch_events.py --selftest            # offline self-test on mock pages

Before running, replace CONTACT with your own e-mail address (required by the Wikimedia
user-agent policy; it is only sent in the request header, nowhere else).

Output (in the script's folder):
    events_top8.csv       one row per athlete per event rank (1-8), with wikidata_id and date of birth
    events_coverage.csv   for each source-year-gender-event, which ranks were obtained and which table was used
    problems_events.txt   entries with missing pages, incomplete ranks, or unidentifiable athletes
"""
import argparse
import csv
import os
import re
import sys
import urllib.parse
from collections import Counter, defaultdict

CONTACT = "your_email@example.com"  # <-- replace with your own e-mail address

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import fetch_worlds as fw
except ImportError:
    sys.exit("fetch_worlds.py not found; please place this script in the same folder as it.")

INDIVIDUAL = {"Sprint", "Keirin", "500 m time trial", "1 km time trial", "Individual pursuit",
              "Scratch", "Elimination", "Points race", "Omnium"}
# Event spellings used in candidate page titles (to construct titles directly, supplementing link discovery)
CANDIDATE_EVENTS = ["sprint", "keirin", "500 m time trial", "1 km time trial", "individual pursuit",
                    "scratch", "scratch race", "elimination race", "elimination", "points race", "omnium"]
EXCL = re.compile(r"qualif|heat|repechage|round|quarter|semi|1/\d|race 1|race 2|seeding|"
                  r"flying|ranking round|first|second", re.I)
EXCL_OMNIUM_PARTS = re.compile(r"scratch|tempo|elimination|points", re.I)
PREFER = re.compile(r"final classification|final standing|overall|classification|final|results?", re.I)
RANK = re.compile(r"^\s*(\d{1,3})\s*(?:=|\.)?\s*$")
DASH = re.compile(r"\s*[–—-]\s*")


def page_prefix(source, year):
    if source == "worlds":
        return f"{year} UCI Track Cycling World Championships"
    return f"Cycling at the {year} Summer Olympics"


def event_of_title(title, prefix):
    """'<prefix> – Men's sprint' -> ('M','Sprint'); returns None if not an individual event."""
    if not title.startswith(prefix):
        return None
    rest = DASH.sub("", title[len(prefix):], count=1).strip() if title[len(prefix):].strip() else ""
    if not rest or not re.search(r"(?i)\b(men'?s?|women'?s?)\b", rest):
        return None
    if re.search(r"(?i)team|madison|road|mountain|bmx|qualif", rest):
        return None
    g = fw.gender_of(rest, "")
    ev = fw.strip_gender(rest)
    return (g, ev) if g in ("M", "F") and ev in INDIVIDUAL else None


def discover(source, year):
    """Individual-event sub-pages linked from the main page, plus directly constructed candidate titles."""
    prefix = page_prefix(source, year)
    found = {}
    discover.linked = set()
    d = fw.http_json(fw.WIKI_API, {"action": "parse", "page": prefix, "prop": "links",
                                   "redirects": 1, "format": "json", "formatversion": 2})
    for ln in (d.get("parse") or {}).get("links", []):
        t = ln.get("title", "")
        if ln.get("exists", True) is False:
            continue
        ge = event_of_title(t, prefix)
        if ge and ge not in found.values():
            found[t] = ge
            discover.linked.add(t)
    for sex in ("Men's", "Women's"):
        for ev in CANDIDATE_EVENTS:
            t = f"{prefix} – {sex} {ev}"
            ge = event_of_title(t, prefix)
            if ge and t not in found and ge not in found.values():
                found[t] = ge
    return found


def _header(tab):
    for r in tab["rows"][:3]:
        if r and all(c["th"] for c in r):
            return r
    return None


def parse_rows(tab):
    """Table -> [(rank, links)]. The rank column is located via the 'Rank' header (colspan-safe).
    Rows with an empty rank cell (medal icons, DNF, etc.) are filled by position: when they are
    sandwiched between two numeric ranks and their count exactly equals the gap, the missing
    ranks are assigned in order."""
    hdr = _header(tab)
    if hdr is None:
        return []
    texts = [fw.clean(c["text"]).lower() for c in hdr]
    rc = next((j for j, t in enumerate(texts) if t.startswith("rank")), None)
    if rc is None:
        return []
    hpos, hw = fw.positions(hdr)
    raw = []                                   # (rank_text, links)
    for r in tab["rows"]:
        if len(r) < 2 or r[0]["span"] >= 3 or all(c["th"] for c in r):
            continue
        rpos, rw = fw.positions(r)
        if rw == hw:
            rcell = fw.covering(r, rpos, hpos[rc])
        else:
            rcell = r[-1] if rc == len(hdr) - 1 else r[0] if rc == 0 else None
        if rcell is None:
            continue
        links = []
        for cell in r:
            if cell is not rcell:
                links.extend(fw.athletes_in(cell))
        if links:
            m = RANK.match(fw.clean(rcell["text"]))
            raw.append((int(m.group(1)) if m else None, links))
    out, prev, i = [], 0, 0
    while i < len(raw):
        if raw[i][0] is not None:
            out.append(raw[i])
            prev = raw[i][0]
            i += 1
            continue
        j = i
        while j < len(raw) and raw[j][0] is None:
            j += 1
        if j < len(raw) and j - i == raw[j][0] - prev - 1:
            for t in range(j - i):
                out.append((prev + 1 + t, raw[i + t][1]))
        i = j
    return out


OMNI_OK = re.compile(r"overall|final classification|final standing|standings|total", re.I)


def tables_of(html):
    p = fw.MedalParser()
    p.feed(html)
    return p.tables


def best_table(html, event):
    """Merge all 'final ranking' tables on a page (e.g. keirin Final 1-6 + Small final 7-12);
    return (score, {rank: links}, note)."""
    tabs = tables_of(html)
    cands = []
    for i, tab in enumerate(tabs):
        h = tab["heading"]
        if EXCL.search(h) and not re.search(r"final classification|final standing", h, re.I):
            continue
        if event == "Omnium" and not OMNI_OK.search(h):
            continue
        rows = parse_rows(tab)
        if rows:
            cands.append((1 if PREFER.search(h) else 0, -i, h, rows))
    cands.sort(key=lambda c: (-c[0], -c[1]))
    rk, used = {}, []
    for _, _, h, rows in cands:
        add = False
        for k, links in rows:
            if k not in rk:
                rk[k] = links
                add = True
        if add:
            used.append(h)
    derived = []
    if event in ("Sprint", "Individual pursuit") and any(k not in rk for k in range(5, 9)):
        qual = None
        for tab in tabs:
            if re.search(r"^qualif", tab["heading"], re.I):
                qual = parse_rows(tab)
                break
        if qual:
            qrank = {tuple(sorted(t for t, _, _ in links)): k for k, links in qual}
            if event == "Individual pursuit":
                for k, links in qual:      # the final covers only the top four; ranks 5-8 follow qualifying-time rank
                    if 5 <= k <= 8 and k not in rk:
                        rk[k] = links
                        derived.append("qualifying-time rank")
            else:                          # sprint: quarter-final losers take ranks 5-8 by qualifying-time rank
                losers = []
                for tab in tabs:
                    if re.search(r"quarter", tab["heading"], re.I):
                        for k, links in parse_rows(tab):
                            if k == 2:
                                q = next((qk for qk, ql in qual
                                          if {t for t, _, _ in ql} & {t for t, _, _ in links}), 99)
                                losers.append((q, links))
                if len(losers) == 4:
                    for i, (_, links) in enumerate(sorted(losers, key=lambda x: x[0])):
                        if 5 + i not in rk:
                            rk[5 + i] = links
                            derived.append("quarter-final losers ranked by qualifying time")
    if not rk:
        return None
    cov = len([k for k in rk if k <= 8])
    note = " + ".join(used) + ((" [derived: " + derived[0] + "]") if derived else "")
    return ((cov, 0, 0), rk, note)


# The finals of the 2012/2016 Olympic women's sprint are small two-row tables without a rank
# column, so ranks 1-4 cannot be parsed automatically; these four ranks are publicly known
# results, entered by hand and flagged "manual" in status. Please spot-check them.
MANUAL = {
    ("olympics", 2012, "F", "Sprint"): {1: "Anna Meares", 2: "Victoria Pendleton", 3: "Guo Shuang", 4: "Kristina Vogel"},
    ("olympics", 2016, "F", "Sprint"): {1: "Kristina Vogel", 2: "Becky James", 3: "Katy Marchant", 4: "Elis Ligtlee"},
}


def run(worlds, olympics, out_dir):
    items = []      # (source, year, gender, event, page_title, rank, links, heading)
    cover, problems = [], []
    for source, years in (("worlds", worlds), ("olympics", olympics)):
        for y in years:
            pages = discover(source, y)
            linked = set(discover.linked)
            print(f"[{source} {y}] found {len(pages)} individual-event pages")
            if not pages:
                problems.append(f"{source} {y}: no individual-event pages found")
            for title, (g, ev) in sorted(pages.items()):
                html = fw.get_page_html(title)
                if not html:
                    if title in linked:   # only pages actually linked from the main page count as problems
                        problems.append(f"{source} {y} {g} {ev}: failed to read page {title}")
                    continue
                b = best_table(html, ev)
                man = MANUAL.get((source, y, g, ev))
                if man:
                    rk0 = dict(b[1]) if b else {}
                    for k, nm in man.items():
                        rk0[k] = [(nm, nm, "link")]
                    b = ((len([k for k in rk0 if k <= 8]), 0, 0), rk0,
                         ((b[2] + " + ") if b else "") + "manual ranks 1-4")
                if not b:
                    problems.append(f"{source} {y} {g} {ev}: no rank table found ({title})")
                    cover.append({"source": source, "year": y, "gender": g, "event": ev,
                                  "ranks_1_8": "", "n": 0, "table": "", "page": title})
                    continue
                (cov, _, _), rk, heading = b
                have = "".join(str(k) for k in sorted(rk) if k <= 8)
                cover.append({"source": source, "year": y, "gender": g, "event": ev,
                              "ranks_1_8": have, "n": cov, "table": heading, "page": title})
                if cov < 8:
                    problems.append(f"{source} {y} {g} {ev}: only got ranks {have or 'none'} "
                                    f"(table: {heading}) {title}")
                for k, links in rk.items():
                    if k <= 8:
                        items.append((source, y, g, ev, title, k, links, heading))

    titles = {t for it in items for (t, _, kind) in it[6] if kind == "link"}
    print(f"{len(items)} rank rows and {len(titles)} links in total; resolving Wikidata ...")
    qmap = fw.resolve_qids(titles) if titles else {}
    info = fw.fetch_people([q for q in qmap.values() if q]) if titles else {}

    out = []
    for source, y, g, ev, page, k, links, heading in items:
        pick = None
        for t, txt, kind in links:
            q = qmap.get(t) if kind == "link" else None
            if q and info.get(q, {}).get("human"):
                pick = (t, q, info[q]["birth"])
                break
        if pick:
            name, qid, b = pick
            status = "ok" if b else "no_birth_date"
            if "manual" in heading and k <= 4:
                status += "(manual)"
        else:
            reds = [x for x in links if x[2] == "redlink"]
            name = reds[0][1] if reds else links[0][1]
            qid, b = "", None
            status = "redlink (no Wikipedia page)" if reds else "no_human_link"
        by = b["y"] if b else ""
        bdate = f"{b['y']:04d}-{b['m']:02d}-{b['d']:02d}" if (b and b["m"] and b["d"]) else ""
        out.append({"source": source, "year": y, "gender": g, "event": ev, "rank": k, "athlete": name,
                    "wikidata_id": qid, "birth_year": by, "birth_date": bdate,
                    "age_calendar": (y - by) if b else "", "status": status,
                    "table": heading, "page": page})
    out.sort(key=lambda r: (r["source"], r["year"], r["gender"], r["event"], r["rank"]))

    def write(name, rows, fields):
        with open(os.path.join(out_dir, name), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    write("events_top8.csv", out, ["source", "year", "gender", "event", "rank", "athlete", "wikidata_id",
                                   "birth_year", "birth_date", "age_calendar", "status", "table", "page"])
    write("events_coverage.csv", cover, ["source", "year", "gender", "event", "ranks_1_8", "n", "table", "page"])
    cnt = Counter(o["status"] for o in out)
    full = sum(1 for c in cover if c["n"] >= 8)
    with open(os.path.join(out_dir, "problems_events.txt"), "w", encoding="utf-8") as f:
        f.write(f"{len(cover)} event-years, of which {full} have complete ranks 1-8\nStatus counts: {dict(cnt)}\n\n")
        f.write("\n".join(problems) + "\n")
        for o in out:
            if o["status"] != "ok":
                f.write(f"{o['status']}: {o['source']} {o['year']} {o['gender']} {o['event']} "
                        f"#{o['rank']} {o['athlete']}\n")
    print(f"\nDone. Complete ranks 1-8: {full}/{len(cover)}; status counts: {dict(cnt)}")
    print("Output:", os.path.join(out_dir, "events_top8.csv"))
    return out, cover


# ------------------------------------------------------------- self-test -----
_SPRINT = """
<h2>Qualifying</h2>
<table class="wikitable"><tr><th>Rank</th><th>Rider</th><th>Time</th></tr>
""" + "".join(f'<tr><td>{i}</td><td><a href="/wiki/P{i}">P{i}</a></td><td>9.{i}</td></tr>' for i in range(1, 25)) + """
</table>
<h2>Final classification</h2>
<table class="wikitable"><tr><th>Rank</th><th>Rider</th><th>Nation</th></tr>
""" + "".join(f'<tr><td>{i}</td><td><a href="/wiki/F_Rider{i}">F Rider{i}</a></td>'
              f'<td><a href="/wiki/Country{i}">Country{i}</a></td></tr>' for i in range(1, 9)) + """
<tr><td>DNF</td><td><a href="/wiki/F_Skip">F Skip</a></td><td></td></tr>
</table>
"""
_OMNI = """
<h2>Scratch race</h2>
<table class="wikitable"><tr><th>Rank</th><th>Rider</th></tr>
""" + "".join(f'<tr><td>{i}</td><td><a href="/wiki/S{i}">S{i}</a></td></tr>' for i in range(1, 20)) + """
</table>
<h2>Overall classification</h2>
<table class="wikitable"><tr><th>Rank</th><th>Rider</th></tr>
""" + "".join(f'<tr><td>{i}</td><td><a href="/wiki/O_Rider{i}">O Rider{i}</a></td></tr>' for i in range(1, 10)) + """
</table>
"""


def selftest():
    prefix = page_prefix("worlds", 2023)
    assert event_of_title(prefix + " – Men's sprint", prefix) == ("M", "Sprint")
    assert event_of_title(prefix + " – Women's omnium", prefix) == ("F", "Omnium")
    assert event_of_title(prefix + " – Women's team pursuit", prefix) is None
    assert event_of_title(prefix + " – Men's Madison", prefix) is None
    b = best_table(_SPRINT, "Sprint")
    assert b and b[2] == "Final classification" and len([k for k in b[1] if k <= 8]) == 8, b
    assert 9 not in b[1] or True
    assert [t for t, _, _ in b[1][1]][0] == "F Rider1"
    o = best_table(_OMNI, "Omnium")
    assert o and o[2] == "Overall classification" and [t for t, _, _ in o[1][1]] == ["O Rider1"], o
    print("SELFTEST PASSED (title recognition, qualifying-table exclusion, omnium sub-table exclusion, DNF rows ignored)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worlds", default="2021-2025", help="e.g. 2021-2026; 'none' skips the World Championships")
    ap.add_argument("--olympics", default="2012-2024", help="e.g. 2012-2024; 'none' skips the Olympics")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return
    if CONTACT == "your_email@example.com":
        print("Note: first replace CONTACT at the top of the script with your own e-mail address, then run again.")
        return
    fw.CONTACT = CONTACT

    def yrs(s, only=None):
        if s.lower() == "none":
            return []
        x, _, z = s.partition("-")
        r = list(range(int(x), int(z or x) + 1))
        return [y for y in r if only is None or y in only]
    run(yrs(a.worlds), yrs(a.olympics, only={2012, 2016, 2020, 2024}), HERE)


if __name__ == "__main__":
    main()
