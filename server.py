#!/usr/bin/env python3
"""tech-jobs.employer-atlas.com: a small tech job board, one address per technology (/kubernetes).

Reads one data file made by build.py; it has no database connection. Bound to localhost behind the
Cloudflare tunnel. BOARD_FILE is opened again when build.py replaces it, so a new board needs no restart.
Every response carries noindex (the ads belong to the employers). No request log; only a number per day and
technology of the visits that came from GitHub (class Clicks).
/envoy.svg and /envoy-dark.svg are the charts from charts/, made to be shown in a README.
"""
import datetime as dt
import functools
import hashlib
import html
import http.server
import json
import os
import queue
import re
import sqlite3
import threading
import urllib.parse
from pathlib import Path

import geo
import techs

HERE = Path(__file__).resolve().parent
FILE = Path(os.path.expanduser(os.environ.get("BOARD_FILE", "~/employer-atlas/tech-jobs/board.sqlite")))
PORT = int(os.environ.get("BOARD_PORT", "8794"))
HOST = os.environ.get("BOARD_HOST", "tech-jobs.employer-atlas.com")
SOURCE = "https://github.com/EmployerAtlas/tech-jobs"
ATLAS = "https://employer-atlas.com"
PER_PAGE, MAX_PAGES = 20, 25     # a board to browse, not a way to download the whole data set
MAX_QUERY = 100
WORKPLACES = ("Remote", "Hybrid", "On-site")
KINDS = ("Full-time", "Part-time", "Contract", "Temporary", "Internship")
POPULAR = ("python kubernetes aws langchain react typescript java go rust terraform mcp langgraph claude-code postgresql "
           "docker pytorch spark kafka snowflake cpp").split()
CSP = ("default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; script-src 'self'; base-uri 'none'; "
       "form-action 'self'; connect-src 'self'; frame-ancestors 'none'")
STATIC = {"board.css": "text/css; charset=utf-8", "board.js": "text/javascript; charset=utf-8",
          "dm-sans.woff2": "font/woff2", "icon.svg": "image/svg+xml", "map.js": "text/javascript; charset=utf-8", "world.json": "application/json"}
CHARTS = {f.name: f.read_bytes() for f in (HERE / "charts").glob("*.svg")}
CHART_CSP = "default-src 'none'; style-src 'unsafe-inline'; font-src data:"      # a chart carries its own style and font
# A changed file gets a new address, so no browser mixes old styles with new pages.
VERSION = hashlib.sha256(b"".join((HERE / "static" / f).read_bytes() for f in sorted(STATIC))).hexdigest()[:8]
esc = functools.partial(html.escape, quote=True)


class Board:
    """The current data file, read through a few connections; a replaced file is noticed by its inode."""
    READERS, PATIENCE = 6, 3    # searches at the same time; seconds a visitor waits before "busy"
    lock = threading.Lock()
    current = None

    @classmethod
    def get(cls):
        ino = FILE.stat().st_ino
        with cls.lock:
            if cls.current is None or cls.current.ino != ino:
                cls.current = cls(ino)
            return cls.current

    def __init__(self, ino):
        self.ino = ino
        self.readers = queue.Queue()
        for _ in range(self.READERS):
            db = sqlite3.connect(f"file:{FILE}?mode=ro&immutable=1", uri=True, check_same_thread=False)
            db.row_factory = sqlite3.Row
            self.readers.put(db)
        self.meta = dict(self.all("SELECT k, v FROM meta"))
        self.techs = {r["slug"]: r for r in self.all("SELECT * FROM tech ORDER BY n DESC, name")}
        self.pins = functools.lru_cache(64)(self._pins)
        self.search = functools.lru_cache(2048)(self._search)

    def all(self, sql, args=()):
        db = self.readers.get(timeout=self.PATIENCE)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            self.readers.put(db)

    def matches(self, slug, q, where, workplace, kind, days):
        """The SQL behind "FROM job" for these filters, and its parameters."""
        joins, conds, args = "", [], []
        if slug:
            joins += " JOIN tag ON tag.seq = job.seq AND tag.slug = ?"
            args.append(slug)
        match = []
        if words(q):
            match.append("(" + " AND ".join(f'{{title org}} : "{w}"*' for w in words(q)) + ")")
        pin = self.all("SELECT pin FROM pin WHERE label = ?", (where,)) if where else []
        if pin:                     # a place chosen on the map: exactly that city
            joins += " JOIN spot ON spot.seq = job.seq AND spot.pin = ?"
            args.append(pin[0][0])
        elif words(where):
            match.append("(" + " AND ".join(spelled(w) for w in words(where)) + ")")
        if match:
            joins += " JOIN find ON find.rowid = job.seq"
            conds.append("find MATCH ?")
        elif q or (where and not pin):     # only punctuation typed: nothing can match it
            conds.append("0")
        params = args + ([" AND ".join(match)] if match else [])
        for column, value in (("workplace", workplace), ("kind", kind)):
            if value:
                conds.append(f"job.{column} = ?")
                params.append(value)
        if days:
            conds.append("job.posted >= date(?, ?)")
            params += [self.meta["updated"], f"-{days} days"]
        return joins + " WHERE " + " AND ".join(conds or ["1"]), params

    def _pins(self, slug, q, workplace, kind, days):
        """Every city with a job for these filters: [x, y, jobs, label, country, the words that find it]"""
        tail, params = self.matches(slug, q, "", workplace, kind, days)
        return [list(r) for r in self.all(
            "SELECT pin.x, pin.y, c.n, pin.label, pin.country, pin.words FROM (SELECT place.pin, count(*) n FROM job"
            f" CROSS JOIN spot place ON place.seq = job.seq{tail} GROUP BY 1) c JOIN pin USING (pin) ORDER BY c.n DESC", params)]

    def _search(self, slug, q, where, country, workplace, kind, days, page):
        """(number of matches, countries with counts, the jobs of one page)"""
        tail, params = self.matches(slug, q, where, workplace, kind, days)
        by_country = {r[0]: r[1] for r in self.all(
            f"SELECT job.country, count(*) FROM job{tail} GROUP BY 1 ORDER BY 2 DESC, 1", params)}
        if country:
            tail += " AND job.country = ?"
            params.append(country)
            total = by_country.get(country, 0)
        else:
            total = sum(by_country.values())
        best = []                   # best matches first, then the newest
        if slug:
            best.append("tag.level DESC")
        if words(q):                # words in the title count more than in the employer's name
            best.append("job.seq IN (SELECT rowid FROM find WHERE find MATCH ?) DESC")
            params.append(" AND ".join(f'title : "{w}"*' for w in words(q)))
        if best and not (where or country or workplace or kind or days):
            best.append("job.again")        # the same job in another country comes after the other jobs
        rows = self.all(f"SELECT job.* FROM job{tail} ORDER BY {', '.join(best + ['job.seq'])} LIMIT ? OFFSET ?",
                        params + [PER_PAGE, (page - 1) * PER_PAGE])
        return total, {k: v for k, v in by_country.items() if k}, rows

    def job(self, number):
        rows = self.all("SELECT * FROM job WHERE id = ?", (number,))
        return rows[0] if rows else None


class Clicks:
    """How many visits came from GitHub: one number per day, technology and source, nothing about the visitor.
    readme: the link carried ?ref=readme; github: any other link on github.com; bot: a program followed one of them."""
    FILE = Path(os.path.expanduser(os.environ.get("CLICKS_FILE", FILE.with_name("clicks.sqlite"))))
    BOT = re.compile(r"bot|crawl|spider|slurp|preview|headless|python|curl|wget|http|monitor|scan|fetch", re.I)

    @classmethod
    def count(cls, slug, query, headers):
        marked = "ref=readme" in query.split("&")
        if not marked and not re.match(r"https://(?:[\w-]+\.)?github\.com(?:/|$)", headers.get("Referer") or ""):
            return
        # Reloading a page or loading it ahead is not another visit.
        if re.search(r"max-age=0|no-cache", headers.get("Cache-Control") or "") or "prefetch" in (headers.get("Sec-Purpose") or ""):
            return
        agent = headers.get("User-Agent") or ""
        source = "bot" if cls.BOT.search(agent) or not agent else "readme" if marked else "github"
        try:
            db = sqlite3.connect(cls.FILE, timeout=1)
            try:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS clicks(day, slug, source, n INTEGER, PRIMARY KEY(day, slug, source))")
                    db.execute("INSERT INTO clicks VALUES(?,?,?,1) ON CONFLICT DO UPDATE SET n = n + 1",
                               (dt.date.today().isoformat(), slug or "home", source))
            finally:
                db.close()
        except sqlite3.Error as e:      # a lost count must not cost the visitor the page
            print(f"click not counted: {type(e).__name__}", flush=True)


def words(text):
    return re.findall(r"\w+", text)[:8]


def spelled(word):
    """The place as typed or in English: the ads use both (Milano and Milan)."""
    english = geo.CITIES.get(geo.plain(word))
    return f'(place : "{word}"*' + (f' OR place : "{english}"' if english else "") + ")"


# ---------------------------------------------------------------- pages

def page(title, body, description="", wide=False):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="robots" content="noindex,follow">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:site_name" content="Employer Atlas Tech Jobs">
<link rel="icon" type="image/svg+xml" href="/static/icon.svg">
<link rel="stylesheet" href="/static/board.css?v={VERSION}">
<script src="/static/board.js?v={VERSION}" defer></script>
<script src="/static/map.js?v={VERSION}" defer></script>
</head>
<body>
<nav class="top-nav">
  <a class="logo" href="/">TechJobs</a>
  <div class="nav-links"><a href="/technologies">Technologies</a><a class="github" href="{SOURCE}" target="_blank" rel="noopener">{GITHUB}<span>Feedback welcome!</span></a></div>
</nav>
<main{' class="wide-page"' if wide else ''}>
{body}
</main>
<footer class="site-footer"><div class="footer-inner">
  <div class="footer-col"><h2>TechJobs</h2><p>Tech jobs read from employers’ own career sites by <a class="inline" href="{ATLAS}/">Employer Atlas</a>. A selection, not every open job. You apply on the employer’s page. City positions: <a class="inline" href="https://www.geonames.org/">GeoNames</a>, CC BY 4.0.</p></div>
  <div class="footer-col"><h2>Browse</h2><a href="/">All jobs</a><a href="/technologies">Technologies</a><a href="{SOURCE}" target="_blank" rel="noopener">Source code</a></div>
  <div class="footer-col"><h2>Legal</h2><a href="{ATLAS}/legal-notice">Legal notice</a><a href="{ATLAS}/privacy">Privacy</a><a href="{ATLAS}/contact">Contact or remove a job</a></div>
</div></footer>
</body>
</html>
"""


GITHUB = ('<svg viewBox="0 0 16 16" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M8 0c4.42 0 8 3.58 8 8a8.013 '
          '8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 '
          '0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03'
          '-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07'
          '-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 '
          '1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z"/></svg>')


def chip(tech, count=True):
    n = f" <span>{tech['n']:,}</span>" if count else ""
    return f'<a class="tag" href="/{tech["slug"]}">{esc(tech["name"])}{n}</a>'


def search_bar(action, q="", where=""):
    return f"""<form class="search-bar" action="{action}" role="search" id="search">
  <input type="search" name="q" value="{esc(q)}" maxlength="{MAX_QUERY}" placeholder="Job title or employer" aria-label="Job title or employer">
  <input type="search" name="where" value="{esc(where)}" maxlength="{MAX_QUERY}" placeholder="City or country" aria-label="City or country">
  <button class="btn-primary">Search</button>
</form>"""


def technologies(board):
    groups = {}
    for t in board.techs.values():
        if t["n"]:
            groups.setdefault(t["cat"], []).append(t)
    body = '<div class="results-wrap wide"><h1>Technologies</h1><p class="results-summary">The number is how many open jobs name the technology.</p>'
    for cat in sorted(groups, key=lambda c: -sum(t["n"] for t in groups[c])):
        body += f'<section class="tech-group"><h2>{esc(cat)}</h2><div class="job-tags">{"".join(map(chip, groups[cat]))}</div></section>'
    return page("Technologies | Employer Atlas Tech Jobs", body + "</div>", "Open tech jobs for every technology.")


def place_of(j):
    text = ", ".join(filter(None, (j["city"], j["region"], j["country"])))
    n = len(json.loads(j["others"] or "{}"))
    if n:
        text += f" and {n} more place{'s' if n > 1 else ''}"
    return " · ".join(filter(None, (text, j["workplace"])))


def day(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[int(m) - 1]} {y}"


def card(board, j, slug, shown=False):
    names = j["techs"].split()
    names = ([slug] if slug in names else []) + [s for s in names if s != slug]
    tags = "".join(chip(board.techs[s], count=False) for s in names[:6])
    more = f'<span class="more">+{len(names) - 6}</span>' if len(names) > 6 else ""
    pay = f'<p class="job-salary">{esc(j["pay"])}</p>' if j["pay"] else ""
    tags = f'<div class="job-tags">{tags}{more}</div>' if tags else ""
    return f"""<li class="job-card{' on' if shown else ''}"><div class="job-card-top"><a class="job-title-link" href="/job/{j['id']}">{esc(j['title'])}</a><span class="job-date">{day(j['posted'])}</span></div>
<p class="job-company">{esc(j['org'])}</p><p class="job-location">{esc(place_of(j))}</p>{pay}{tags}</li>"""


def options(any_label, values, chosen):
    out = f'<option value="">{any_label}</option>'
    for value, label in values:
        out += f'<option value="{esc(value)}"{" selected" if value == chosen else ""}>{esc(label)}</option>'
    return out


def results(board, slug, f):
    if f["page"] > MAX_PAGES:
        return None
    tech = board.techs[slug] if slug else None
    total, countries, rows = board.search(slug, f["q"], f["where"], f["country"], f["workplace"], f["kind"],
                                          f["days"], f["page"])
    path = f"/{slug}" if slug else "/"
    pages = min(MAX_PAGES, -(-total // PER_PAGE))
    if f["page"] > max(1, pages):
        return None

    def link(n):
        kept = {k: v for k, v in f.items() if v and k != "page"}
        if n > 1:
            kept["page"] = n
        return esc(path + ("?" + urllib.parse.urlencode(kept) if kept else ""))
    name = f"{tech['name']} jobs" if tech else "Tech jobs"
    if f["country"] and f["country"] not in countries:
        countries = {**countries, f["country"]: 0}
    filters = f"""<div class="filters">
<label>Country<select name="country" form="search">{options('All countries', [(c, f'{c} ({n:,})') for c, n in countries.items()], f['country'])}</select></label>
<label>Workplace<select name="workplace" form="search">{options('Any', [(w, w) for w in WORKPLACES], f['workplace'])}</select></label>
<label>Job type<select name="kind" form="search">{options('Any', [(k, k) for k in KINDS], f['kind'])}</select></label>
<label>Posted<select name="days" form="search">{options('Any time', [('7', 'Last 7 days'), ('30', 'Last 30 days')], str(f['days'] or ''))}</select></label>
</div>"""
    active = any(f[k] for k in ("q", "where", "country", "workplace", "kind", "days"))
    clear = f' <a href="{path}">Clear filters</a>' if active else ""
    other = ' <a href="/">Show all technologies</a>' if tech else ""
    named = board.techs.get(slug_for(board, f["q"].lower())) if f["q"] and not tech else None
    if named and named["n"]:        # the box searches titles and employers; the technology page knows the whole ad
        other = f' <a href="/{named["slug"]}">{named["n"]:,} job{" names" if named["n"] == 1 else "s name"} {esc(named["name"])}</a>'
    if rows:
        listing = f'<ul class="jobs-list">{"".join(card(board, j, slug, i == 0) for i, j in enumerate(rows))}</ul>'
    else:
        listing = '<div class="empty-state"><p>No jobs match.</p><p>Try fewer words or clear the filters.</p></div>'
    nav = ""
    if pages > 1:
        shown = sorted({1, pages, *range(max(1, f["page"] - 2), min(pages, f["page"] + 2) + 1)})
        last = 0
        for n in shown:
            if n - last > 1:
                nav += '<span class="page-ellipsis">…</span>'
            nav += (f'<span class="page-btn active" aria-current="page">{n}</span>' if n == f["page"]
                    else f'<a class="page-btn" href="{link(n)}">{n}</a>')
            last = n
        nav = f'<nav class="pagination" aria-label="Pages">{nav}</nav>'
        if f["page"] == pages and total > pages * PER_PAGE:
            nav += f'<p class="hint">These are the {"best" if slug or f["q"] else "newest"} matches. Use the filters to see others.</p>'
    count = f"{total:,} open job{'' if total == 1 else 's'}"
    chips = "" if tech else (f'<div class="job-tags popular">{"".join(chip(board.techs[s]) for s in POPULAR[:12] if s in board.techs)}'
                             '<a href="/technologies">All technologies</a></div>')
    data = urllib.parse.urlencode({"tech": slug, **{k: v for k, v in f.items() if v and k != "page"}})
    body = f"""<div class="board">
<div class="head"><h1>{esc(name)}</h1>
{search_bar(path, f['q'], f['where'])}
{filters}{chips}
<p class="results-summary"><strong>{count}</strong>{clear}{other}</p></div>
<aside class="side"><div class="map" data-src="/map.json?{esc(data)}" data-place="{esc(f['where'])}" data-country="{esc(f['country'])}"></div>
<div class="pane" aria-live="polite">{article(board, rows[0], 'h2') if rows else ''}</div></aside>
<div class="list">{listing}{nav}</div></div>"""
    return page(f"{name} | Employer Atlas", body, wide=True, description=f"{count}{' that name ' + tech['name'] if tech else ''}, from employers’ own career sites.")


def article(board, j, h):
    """The job itself; h is the heading level, because it is also shown beside the list."""
    sub = f"h{int(h[1]) + 1}"
    fields = "".join(f'<div><dt>{k}</dt><dd>{esc(v)}</dd></div>' for k, v in (
        ("Location", place_of({**dict(j), "workplace": None})), ("Workplace", j["workplace"]), ("Job type", j["kind"]),
        ("Salary", j["pay"]), ("Posted", day(j["posted"]))) if v)
    tags = "".join(chip(board.techs[s], count=False) for s in j["techs"].split())
    tags = f'<section class="detail-section"><{sub}>Technologies in this ad</{sub}><div class="job-tags">{tags}</div></section>' if tags else ""
    others = sorted(json.loads(j["others"] or "{}").items())
    others = "".join(f'<li><a href="{esc(u)}" target="_blank" rel="noopener nofollow">{esc(c)}</a></li>' for c, u in others)
    others = f'<section class="detail-section"><{sub}>Same job in other places</{sub}><ul class="places">{others}</ul></section>' if others else ""
    cut = '<p class="hint">This is the start of the ad. The full text is on the employer’s page.</p>' if j["excerpt"].endswith("…") else ""
    return f"""<article class="detail"><{h}>{esc(j['title'])}</{h}><p class="detail-company">{esc(j['org'])}</p>
<a class="btn-apply" href="{esc(j['url'])}" target="_blank" rel="noopener nofollow">Apply on the employer’s page</a>
<dl class="detail-section detail-grid">{fields}</dl>{others}{tags}
<section class="detail-section"><{sub}>About the job</{sub}><div class="text">{esc(j['excerpt'])}</div>{cut}</section></article>"""


def detail(board, j):
    body = f'<div class="results-wrap">{article(board, j, "h1")}</div>'
    return page(f"{j['title']} at {j['org']}", body, f"{j['org']}, {place_of(j)}")


def missing(board, heading, text):
    chips = "".join(chip(board.techs[s]) for s in POPULAR[:10] if s in board.techs)
    return page(heading, f'<div class="results-wrap"><h1>{esc(heading)}</h1><p>{esc(text)}</p>{search_bar("/")}<div class="job-tags">{chips}</div></div>')


def mark(pins, where, country):
    """Add 1 to every city inside the chosen place, 0 to the others."""
    exact = any(p[3] == where for p in pins)
    typed = [(w, geo.CITIES.get(w, w)) for w in geo.plain(where).split()[:8]]

    def inside(label, land, have):
        if country and land != country or exact and label != where:
            return False
        return exact or all(any(f" {w}" in f" {have}" for w in pair) for pair in typed)
    return [[*p[:5], int(inside(*p[3:]))] for p in pins]


def filters_of(query):
    p = urllib.parse.parse_qs("&".join(query.split("&")[:20]))

    def one(k):
        return " ".join(p.get(k, [""])[0].replace("\0", "").split())[:MAX_QUERY]
    number = one("page")
    return {"q": one("q"), "where": one("where"), "country": one("country"),
            "workplace": one("workplace") if one("workplace") in WORKPLACES else "",
            "kind": one("kind") if one("kind") in KINDS else "",
            "days": int(one("days")) if one("days") in ("7", "30") else 0,
            "page": min(int(number), 10_000) if re.fullmatch(r"[0-9]{1,6}", number) and int(number) else 1}


def slug_for(board, name):
    return name if not name or name in board.techs else techs.ALIASES.get(name) or techs.slug_of(name)


def answer(path, query):
    """(status, body or redirect address)"""
    board = Board.get()
    name = urllib.parse.unquote(path).strip("/").lower()
    if name == "search":
        return 301, "/" + ("?" + query if query else "")
    if name == "map.json":
        f = filters_of(query)
        slug = urllib.parse.parse_qs(query).get("tech", [""])[0]
        pins = board.pins(slug if slug in board.techs else "", f["q"], f["workplace"], f["kind"], f["days"])
        return 200, json.dumps(mark(pins, f["where"], f["country"]), ensure_ascii=False, separators=(",", ":"))
    if name == "technologies":
        return 200, technologies(board)
    m = re.fullmatch(r"job/([0-9]{1,15})", name)
    if m:
        j = board.job(int(m[1]))
        return (200, detail(board, j)) if j else (404, missing(
            board, "This job is no longer listed", "Closed jobs leave the board every day. Search for a similar one."))
    slug = slug_for(board, name)
    if slug and slug not in board.techs:
        return 404, missing(board, "Page not found", "We have no page for this technology. Try a search or one of these.")
    want = f"/{slug}"
    if path != want:
        return 301, want + ("?" + query if query else "")
    body = results(board, slug, filters_of(query))
    return (200, body) if body else (404, missing(board, "Page not found", "This page of results does not exist."))


# ---------------------------------------------------------------- web server

class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 20
    server_version, sys_version = "board", ""

    def log_message(self, *args):
        pass

    def reply(self, status, body=b"", kind="text/html; charset=utf-8", cache="public, max-age=300", location=None, csp=CSP):
        self.send_response(status)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", cache),
                     ("X-Robots-Tag", "noindex, follow"), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "strict-origin-when-cross-origin"), ("Content-Security-Policy", csp)):
            self.send_header(k, v)
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        try:
            if '"scheme":"http"' in (self.headers.get("CF-Visitor") or ""):
                return self.reply(301, location=f"https://{HOST}/{self.path.lstrip('/')}")
            if path == "/robots.txt":
                return self.reply(200, b"User-agent: *\nDisallow: /map.json\nDisallow: /job/\n", "text/plain; charset=utf-8")
            if path.startswith("/static/"):
                name = path[8:]
                if name not in STATIC:
                    return self.reply(404)
                return self.reply(200, (HERE / "static" / name).read_bytes(), STATIC[name], "public, max-age=3600")
            if path[1:] in CHARTS:
                return self.reply(200, CHARTS[path[1:]], "image/svg+xml", "public, max-age=21600", csp=CHART_CSP)
            status, body = answer(path, query)
            if status == 200 and self.command == "GET" and path[1:] in ("", *Board.get().techs):
                Clicks.count(path[1:], query, self.headers)
            if status == 301:
                return self.reply(301, location=body)
            return self.reply(status, body.encode(), "application/json" if body.startswith("[") else "text/html; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except queue.Empty:
            self.reply(503, b"The board is busy. Please try again in a minute.", "text/plain; charset=utf-8", "no-store")
        except Exception as e:      # the type only: a search text must not reach the journal
            print(f"error {type(e).__name__}", flush=True)
            self.reply(500, b"Something went wrong. Please try again.", "text/plain; charset=utf-8", "no-store")

    do_HEAD = do_GET


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


if __name__ == "__main__":
    Board.get()
    Server(("127.0.0.1", PORT), Handler).serve_forever()
