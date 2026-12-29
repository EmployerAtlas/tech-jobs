#!/usr/bin/env python3
"""Build the tech job board's data file from the newest daily full export of the public feed.

The export already has agencies removed, contact data masked and removal requests applied. README.md lists its
fields. This script never opens a database connection. It keeps tech jobs
whose text we may show (connector_text_ok), seen online in the last SEEN_DAYS and posted in the last
POSTED_DAYS, tags each with the technologies its full text names, and stores a short excerpt only.

    python3 build.py OUT.sqlite --exports FOLDER|--export FILE [--workers N] [--min-jobs N]

The file is written next to OUT and moved over it at the end, so a failed build changes nothing.
"""
import argparse
import collections
import datetime as dt
import gzip
import hashlib
import html
import json
import multiprocessing
import os
import re
import sqlite3
import sys
from pathlib import Path

import geo
import techs

HERE = Path(__file__).resolve().parent
SEEN_DAYS, POSTED_DAYS = 3, 120
MIN_JOBS = 10_000           # fewer means something upstream broke: keep the old board
MAX_EXPORT_AGE_H = 72
MIN_TEXT, EXCERPT = 300, 1500
RULES = json.loads((HERE / "title_rules.json").read_text())
TECH_TITLE, NOT_TECH = re.compile(RULES["include"]), re.compile(RULES["exclude"])
WORKPLACE = {"On-site": "On-site", "Hybrid": "Hybrid", "Remote Solely": "Remote", "Remote OK": "Remote"}
TYPES = {"FULL_TIME": "Full-time", "PART_TIME": "Part-time", "CONTRACTOR": "Contract",
         "TEMPORARY": "Temporary", "INTERN": "Internship"}
UNITS = {"YEAR": "year", "MONTH": "month", "WEEK": "week", "DAY": "day", "HOUR": "hour"}
MASK = re.compile(r"\[(?:EMAIL|PHONE|NAME|CONTACT|REDACTED)[A-Z_ ]*\]")
NOT_A_JOB = re.compile(r"resume drop|talent (?:pool|community|network)|general (?:application|interest)|"
                       r"future opportunit|expression of interest|initiativbewerbung|speculative|\btest job\b", re.I)
# Names of re-posters that are not the employer, one per line; the file is optional.
SKIP = [n.strip().lower() for n in Path(os.environ.get("BOARD_SKIP", HERE / "private/skip_employers.txt")).read_text().splitlines()
        if n.strip()] if Path(os.environ.get("BOARD_SKIP", HERE / "private/skip_employers.txt")).exists() else []
NOT_EMPLOYER = re.compile(r"(?:" + "|".join(map(re.escape, SKIP)) + r")\b" if SKIP else r"(?!)", re.I)
AGENCY = re.compile(r"recruit|staffing|personnel|talent|\bVC\b|ventures|\bcapital\b", re.I)
CONTACT = re.compile(r"[\w.+-]@[\w-]{1,64}\.\w")
MAX_TEXT = 60_000           # longer is not an ad but a pasted file
# Yearly pay outside this range is a parsing slip (a monthly figure, a placeholder, a typo).
YEAR_RANGE = {"USD": (8e3, 2e6), "EUR": (8e3, 1e6), "GBP": (8e3, 1e6), "CAD": (1e4, 2e6), "AUD": (1e4, 2e6),
              "CHF": (1e4, 1e6), "SGD": (8e3, 2e6)}
SIGN = {"USD": "$", "EUR": "€", "GBP": "£"}
TECHS = techs.load()
PLACES = geo.Places()
OLD_NAMES = {new: old for old, new in geo.COUNTRIES.items()}


def first(v):
    return v[0] if isinstance(v, list) and v else None


def employer(name):
    """The employer's name, or None for portal handles such as 'exampleagency' or 'oraclecloud:xyz'.
    A short all-lowercase word is a real name written small ('sysdig'): it gets a capital."""
    name = re.sub(r" internal$", "", " ".join(html.unescape(name or "").split()), flags=re.I)     # an internal career page
    if re.fullmatch(r"[a-z]{4,12}", name):
        return name.capitalize()
    handle = ":" in name or (name == name.lower() and name != name.upper())     # 1&1 and 楽天 have no capitals to miss
    return name if name and not handle and len(name) <= 80 else None


def excerpt(text):
    text = MASK.sub("(see the employer's page)", text.replace("\r", ""))
    text = re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n\s*(\n\s*)*", "\n\n", text)).strip()
    if len(text) <= EXCERPT:
        return text
    cut = text[:EXCERPT]
    end = max(cut.rfind(". "), cut.rfind("\n"))
    return (cut[:end + 1] if end > EXCERPT * 0.6 else cut[:cut.rfind(" ")]).rstrip() + " …"


def pay_of(o):
    """A readable pay range, or None when a part is missing or the figure cannot be right."""
    lo, hi = float(o.get("ai_salary_min_value") or 0), float(o.get("ai_salary_max_value") or 0)
    unit, cur = UNITS.get(o.get("ai_salary_unit_text") or ""), o.get("ai_salary_currency")
    hi = hi or lo
    if not (cur and unit and 0 < lo <= hi <= lo * 5):
        return None
    if unit == "year":
        low, high = YEAR_RANGE.get(cur, (1e3, 1e9))
        if lo < low or hi > high:
            return None
    if cur in YEAR_RANGE and ((unit == "hour" and not 3 <= lo <= hi <= 500) or (unit == "month" and lo < 200)):
        return None
    sign = SIGN.get(cur, cur + " ")

    def money(v):
        return f"{sign}{v:,.2f}".removesuffix(".00") if unit == "hour" else f"{sign}{v:,.0f}"
    return (f"{money(lo)} – {money(hi)}" if hi > lo else money(lo)) + f" per {unit}"


def place(o):
    country, city, region = (first(o.get(k)) for k in ("countries_derived", "cities_derived", "regions_derived"))
    if city and re.search(r"[\d()/|]|\bUSA?\b| - |\b(?:remote|building|tower|floor|office|campus|multiple|various)\b",
                          city, re.I):
        city = None
    if region and (not city or region == city or re.search(r"[\d()/|]", region)):
        region = None
    return city, region, geo.COUNTRIES.get(country, country)


def is_tech(title):
    return bool(TECH_TITLE.search(title)) and not NOT_TECH.search(title)


def to_job(o, today):
    """The public record without its technologies, or None when the job does not belong on the board."""
    title, org = " ".join(html.unescape(o.get("title") or "").split()), employer(o.get("organization"))
    if not is_tech(title) or not o.get("connector_text_ok"):
        return None
    if (o.get("last_seen_at") or "") < (today - dt.timedelta(days=SEEN_DAYS)).isoformat():
        return None
    until = o.get("date_valid_through") or ""
    if until and until[:10] < today.isoformat():
        return None
    posted = (o.get("date_posted") or o.get("date_created") or "")[:10]
    if not (today - dt.timedelta(days=POSTED_DAYS)).isoformat() <= posted <= today.isoformat():
        return None
    text, url = (o.get("description_text") or "")[:MAX_TEXT], o.get("url") or ""
    if len(text) < MIN_TEXT or not url.startswith("https://") or not org or NOT_EMPLOYER.match(org):
        return None
    if not 4 <= len(title) <= 140 or CONTACT.search(title + text) or NOT_A_JOB.search(title):
        return None
    city, region, country = place(o)
    workplace = WORKPLACE.get(o.get("ai_work_arrangement") or "")
    if not country and workplace != "Remote":
        return None
    kind = TYPES.get(first(o.get("ai_employment_type")) or first(o.get("employment_type")) or "")
    return {"id": o["id"], "title": title, "org": org, "city": city, "region": region, "country": country,
            "workplace": workplace, "kind": kind, "pay": pay_of(o), "posted": posted, "url": url,
            "excerpt": excerpt(text), "text": text, "handle": not re.search("[A-Z]", o["organization"])}


def tag(job):
    text = job.pop("text")
    job["techs"] = techs.levels(TECHS, job["title"], text)
    job["same"] = hashlib.blake2b(" ".join(text.split()).encode(errors="replace"), digest_size=16).digest()
    return job


def one_name(jobs):
    """The same title with the same text under two employer names (a brand and its owner, or the short code of a
    career portal) is one job: all copies get one name, a real one before a code or an agency."""
    ads = collections.Counter(j["org"] for j in jobs)
    names = collections.defaultdict(set)
    for j in jobs:
        names[j["title"].casefold(), j["same"]].add((not j["handle"], not AGENCY.search(j["org"]), ads[j["org"]], j["org"]))
    for j in jobs:
        j["org"] = max(names[j["title"].casefold(), j["same"]])[3]


def is_copy(j, shown):
    """Same employer, title and country: also the same job? A missing workplace is unknown, not different."""
    return j["workplace"] == shown["workplace"] or j["same"] == shown["same"] and not (j["workplace"] and shown["workplace"])


def order(jobs):
    """Newest day first; within a day every employer's best job comes before anyone's second.
    The same title at the same employer is kept once per country and workplace (the newest). Its other cities
    stay with it, each with its own link. "again" marks the ones that differ only in country or workplace."""
    jobs = list(jobs)
    one_name(jobs)
    seen, unique = collections.defaultdict(list), []
    for j in sorted(jobs, key=lambda j: (j["posted"], j["id"]), reverse=True):
        where = (j["city"], j["region"], j["country"])
        group = seen[j["org"].casefold(), j["title"].casefold()]
        shown = next((s for s in group if s["country"] == j["country"] and is_copy(j, s)), None)
        if not shown:
            j["again"] = bool(group)
            group.append(j)
            j["others"] = {}
            j["pins"] = {PLACES.find(*where)} if j["city"] else set()
            unique.append(j)
            continue
        if j["same"] == shown["same"]:
            for k in ("workplace", "kind", "pay"):
                shown[k] = shown[k] or j[k]
        if j["city"] and j["city"] != shown["city"]:
            shown["others"].setdefault(j["city"], j["url"])
            shown["pins"].add(PLACES.find(*where))
    turn = collections.Counter()
    ranked = []
    for j in sorted(unique, key=lambda j: (bool(j["pay"]) + bool(j["workplace"]) + bool(j["kind"]), j["id"]),
                    reverse=True):
        k = (j["posted"], j["org"].casefold())
        turn[k] += 1
        ranked.append((j["posted"], -turn[k], j["id"], j))
    return [r[3] for r in sorted(ranked, key=lambda r: r[:3], reverse=True)]


def write(path, jobs, updated):
    path.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE job(seq INTEGER PRIMARY KEY, id INTEGER UNIQUE, title, org, city, region, country, workplace,
                         kind, pay, posted, url, excerpt, techs, others, again INTEGER);
        CREATE TABLE tag(slug TEXT, seq INTEGER, level INTEGER, PRIMARY KEY(slug, seq)) WITHOUT ROWID;
        CREATE TABLE pin(pin INTEGER PRIMARY KEY, label UNIQUE, country, x REAL, y REAL, words);
        CREATE TABLE spot(pin INTEGER, seq INTEGER, PRIMARY KEY(pin, seq)) WITHOUT ROWID;
        CREATE TABLE tech(slug TEXT PRIMARY KEY, name, cat, n INTEGER);
        CREATE TABLE meta(k TEXT PRIMARY KEY, v);
        CREATE VIRTUAL TABLE find USING fts5(title, org, place, content='', prefix='1 2 3', tokenize='unicode61 remove_diacritics 2');
    """)
    n, pins = collections.Counter(), {}
    for seq, j in enumerate(jobs, 1):
        db.execute("INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (seq, j["id"], j["title"], j["org"], j["city"], j["region"], j["country"], j["workplace"],
                    j["kind"], j["pay"], j["posted"], j["url"], j["excerpt"], " ".join(j["techs"]), json.dumps(j["others"]) if j["others"] else None,
                    int(j["again"])))
        db.executemany("INSERT INTO tag VALUES(?,?,?)", [(s, seq, n) for s, n in j["techs"].items()])
        db.execute("INSERT INTO find(rowid, title, org, place) VALUES(?,?,?,?)",
                   (seq, j["title"], j["org"], " ".join(filter(None, (j["city"], j["region"], j["country"], *j["others"],
                                                                         OLD_NAMES.get(j["country"]))))))
        n.update(list(j["techs"]))        # the names, not their levels
        for label, region, x, y in filter(None, j["pins"]):
            if label not in pins:
                pins[label] = len(pins) + 1
                db.execute("INSERT INTO pin VALUES(?,?,?,?,?,?)",
                           (pins[label], label, j["country"], x, y,
                            geo.plain(" ".join((label, region, OLD_NAMES.get(j["country"], ""))))))
            db.execute("INSERT INTO spot VALUES(?,?)", (pins[label], seq))
    db.executemany("INSERT INTO tech VALUES(?,?,?,?)", [(t["slug"], t["name"], t["cat"], n[t["slug"]]) for t in TECHS])
    meta = {"updated": updated, "jobs": len(jobs), "employers": len({j["org"].casefold() for j in jobs}),
            "countries": len({j["country"] for j in jobs if j["country"]})}
    db.executemany("INSERT INTO meta VALUES(?,?)", meta.items())
    db.execute("CREATE INDEX spot_seq ON spot(seq, pin)")
    db.execute("CREATE INDEX job_country ON job(country, seq)")
    db.execute("ANALYZE")
    db.commit()
    db.close()
    return meta, n


def candidates(export, today):
    with (gzip.open if export.suffix == ".gz" else open)(export, "rb") as fh:
        for line in fh:
            # Cheap checks on the raw line first: most of the 4 million jobs are not tech jobs.
            if b'"connector_text_ok": false' in line[-60:] or b'"connector_text_ok":false' in line[-60:]:
                continue
            job = to_job(json.loads(line), today)
            if job:
                yield job


def newest_export(folder):
    # A manifest is written after its data file, so an export without one is still being written.
    done = sorted(p for p in folder.glob("full-*.jsonl.gz")
                  if p.with_name(p.name.replace(".jsonl.gz", ".manifest.json")).exists())
    return done[-1] if done else sys.exit("no complete full export found")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--export", type=Path)
    source.add_argument("--exports", type=Path, help="folder with full-*.jsonl.gz and their manifests")
    ap.add_argument("--min-jobs", type=int, default=MIN_JOBS)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    export = a.export or newest_export(a.exports)
    written = dt.datetime.fromtimestamp(export.stat().st_mtime)
    if dt.datetime.now() - written > dt.timedelta(hours=MAX_EXPORT_AGE_H):
        sys.exit(f"export {export.name} is older than {MAX_EXPORT_AGE_H} hours: board not rebuilt")
    with multiprocessing.Pool(a.workers) as pool:
        jobs = order(pool.imap_unordered(tag, candidates(export, written.date()), chunksize=50))
    if len(jobs) < a.min_jobs:
        sys.exit(f"only {len(jobs)} jobs qualify (minimum {a.min_jobs}): board not rebuilt")
    out = a.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".new")
    meta, n = write(tmp, jobs, written.date().isoformat())
    if out.exists():
        prev = out.with_name(out.name + ".prev")
        prev.unlink(missing_ok=True)
        os.link(out, prev)
    os.replace(tmp, out)
    print(json.dumps({**meta, "without_technology": sum(not j["techs"] for j in jobs), "top": n.most_common(15)}))


if __name__ == "__main__":
    main()
