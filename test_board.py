"""python3 -m unittest test_board   (builds a tiny board in a temporary folder; needs no export and no network)"""
import datetime as dt
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["BOARD_FILE"] = str(Path(TMP.name) / "board.sqlite")
os.environ["BOARD_SKIP"] = str(Path(TMP.name) / "skip.txt")
Path(os.environ["BOARD_SKIP"]).write_text("some reposter\n")
import build  # noqa: E402
import geo  # noqa: E402
import server  # noqa: E402
import techs  # noqa: E402

TODAY = dt.date(2026, 12, 28)
TEXT = "We run Kubernetes and build agents with LangChain in Python. " * 40


def ad(i, **kw):
    return {"id": i, "title": f"Software Engineer {i}", "organization": f"Firm {i}", "url": f"https://example.com/{i}",
            "connector_text_ok": True, "last_seen_at": "2026-12-28T01:00:00", "date_posted": "2026-12-20",
            "countries_derived": ["Germany"], "cities_derived": ["Munich"], "description_text": TEXT, **kw}


def setUpModule():
    ads = [ad(i) for i in range(1, 31)] + [
        ad(40, title='Developer <script>alert(1)</script>', organization='A"><b>x', cities_derived=["Berlin"],
           description_text="Plain <img src=x onerror=alert(1)> C++ work. " * 20),
        ad(41, title="Data Engineer", countries_derived=["France"], cities_derived=["Milano"], description_text="Go to market. " * 40)]
    build.write(server.FILE, build.order([build.tag(build.to_job(a, TODAY)) for a in ads]), "2026-12-28")
    global SRV
    SRV = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=SRV.serve_forever, daemon=True).start()


def tearDownModule():
    SRV.shutdown()
    SRV.server_close()
    TMP.cleanup()


def get(path, headers={}, method="GET"):
    c = http.client.HTTPConnection("127.0.0.1", SRV.server_address[1], timeout=5)
    c.request(method, path, headers=headers)
    r = c.getresponse()
    body = r.read().decode()
    c.close()
    return r.status, body, r.headers


class Selection(unittest.TestCase):
    def test_keeps_a_normal_tech_job(self):
        self.assertIsNotNone(build.to_job(ad(1), TODAY))

    def test_drops(self):
        for why, kw in {"text not allowed": {"connector_text_ok": False}, "not tech": {"title": "Nurse"},
                        "not seen lately": {"last_seen_at": "2026-12-20"}, "old": {"date_posted": "2026-01-01"},
                        "expired": {"date_valid_through": "2026-12-01"}, "unsafe link": {"url": "javascript:alert(1)"},
                        "portal handle": {"organization": "oraclecloud:xyz"}, "contact data": {"description_text": TEXT + " a.b@c.de"},
                        "re-poster": {"organization": "Some Reposter"}}.items():
            with self.subTest(why):
                self.assertIsNone(build.to_job(ad(1, **kw), TODAY))

    def test_same_title_in_two_cities_is_one_job(self):
        a = [build.tag(build.to_job(ad(i, title="Developer", organization="X Corp", cities_derived=[c]), TODAY))
             for i, c in ((1, "Munich"), (2, "Berlin"))]
        out = build.order(a)
        self.assertEqual([len(j["others"]) for j in out], [1])

    def test_other_country_or_workplace_stays_its_own_job(self):
        a = [build.tag(build.to_job(ad(i, title="Developer", organization="X Corp", cities_derived=[c], countries_derived=[l],
                                       ai_work_arrangement=w), TODAY))
             for i, c, l, w in ((1, "Munich", "Germany", None), (2, "Paris", "France", None), (3, "Munich", "Germany", "Remote Solely"))]
        self.assertEqual(len(build.order(a)), 3)

    def test_dotnet_titles_and_names_without_capitals(self):
        self.assertTrue(build.is_tech("Senior .NET Engineer") and build.is_tech(".NET Architect"))
        self.assertEqual([build.employer(n) for n in ("1&amp;1", "楽天", "example-agency", "x:y")], ["1&1", "楽天", None, None])


class Map(unittest.TestCase):
    def test_every_spelling_finds_the_city(self):
        p = geo.Places()
        for country, names in {"Switzerland": ("Zurich", "Zürich", "Zuerich"), "Germany": ("Cologne", "Köln", "Koln"),
                               "United States": ("New York", "New York City")}.items():
            self.assertEqual(len({p.find(n, None, country) for n in names}), 1, names)
        for n in ("Düsseldorf", "Frankfurt", "Hannover", "München"):
            self.assertIsNotNone(p.find(n, None, "Germany"), n)
        self.assertIsNone(p.find("Nowhere", None, "Germany"))


class Technologies(unittest.TestCase):
    def test_everyday_words_do_not_count(self):
        t = techs.load()
        self.assertEqual(techs.find(t, "Go to market, react swiftly, a spark of joy, net income, cursor position"), [])
        self.assertEqual(set(techs.find(t, "C++, C#, .NET, Kubernetes")), {"cpp", "csharp", "dotnet", "kubernetes"})
        self.assertEqual(techs.find(t, "You write Golang services"), ["go"])
        self.assertEqual(techs.find(t, "the Model Context Protocol"), ["mcp"])


class Pages(unittest.TestCase):
    def test_technology_address_shows_only_that_technology(self):
        status, body, _ = get("/kubernetes")
        self.assertEqual(status, 200)
        self.assertIn("<h1>Kubernetes jobs</h1>", body)
        self.assertIn("30 open jobs", body)
        self.assertNotIn("Data Engineer", body)
        self.assertIn("1 open job<", get("/cpp")[1])

    def test_other_spellings_redirect(self):
        for a, b in (("/k8s", "/kubernetes"), ("/Kubernetes", "/kubernetes"), ("/kubernetes/", "/kubernetes"), ("/search?q=a", "/?q=a"),
                     ("/c%2B%2B?days=7", "/cpp?days=7")):
            status, _, h = get(a)
            self.assertEqual((status, h["Location"]), (301, b))

    def test_redirect_never_leaves_the_site(self):
        for p in ("//evil.com/kubernetes", "/%0d%0aSet-Cookie:x", "//evil.com", "/\\evil.com"):
            _, _, h = get(p)
            self.assertFalse((h["Location"] or "/").startswith(("//", "http", "/\\")), p)
            self.assertIsNone(h["Set-Cookie"])

    def test_filters(self):
        self.assertIn("1 open job<", get("/?where=milano")[1])
        self.assertIn("30 open jobs", get("/kubernetes?where=m%C3%BCnchen")[1])
        self.assertIn("1 open job<", get("/?where=Milan")[1])
        self.assertIn("1 open job<", get("/?country=France")[1])
        self.assertIn("No jobs match", get("/kubernetes?country=France")[1])
        self.assertIn("30 open jobs", get("/kubernetes?q=soft")[1])

    def test_map_counts_match_the_list(self):
        pins = {p[3]: p for p in json.loads(get("/map.json?tech=kubernetes")[1])}
        self.assertEqual({k: p[2] for k, p in pins.items()}, {"Munich, Germany": 30})
        self.assertIn("30 open jobs", get("/kubernetes?where=Munich,+Germany")[1])
        self.assertIn("No jobs match", get("/kubernetes?where=Milan,+Italy")[1])

    def test_map_marks_the_chosen_place(self):
        def chosen(query):
            return {p[3].split(",")[0] for p in json.loads(get("/map.json?" + query)[1]) if p[5]}
        self.assertEqual(chosen("where=m%C3%BCnchen"), {"Munich"})
        self.assertEqual(chosen("where=Bavaria"), {"Munich"})
        self.assertEqual(chosen("where=deutschland"), {"Munich", "Berlin"})
        self.assertEqual(chosen("where=berlin+deutschland"), {"Berlin"})
        self.assertEqual(chosen("country=Germany"), {"Munich", "Berlin"})
        self.assertEqual(len(chosen("")), 2)       # the third city is not in that country, so it has no dot

    def test_first_job_is_open_beside_the_list(self):
        body = get("/kubernetes")[1]
        first = body.index('class="job-title-link"')
        title = body[body.index(">", first) + 1:body.index("</a>", first)]
        self.assertIn(f'<article class="detail"><h2>{title}</h2>', body)

    def test_hostile_input(self):
        for q in ('"', "' OR 1=1 --", '" OR words:*', "%00", "NEAR(", "*", "<script>alert(1)</script>", "x" * 5000, "%ff%fe"):
            for key in ("q", "where", "country", "page", "days", "kind"):
                status, body, _ = get(f"/?{key}=" + server.urllib.parse.quote(q, safe="%"))
                self.assertIn(status, (200, 404), (key, q))
                self.assertNotIn("<script>alert", body)

    def test_many_fields_and_long_text(self):
        self.assertEqual(get("/kubernetes?" + "a&" * 50)[0], 200)
        start = dt.datetime.now()
        build.to_job(ad(1, description_text="a" * 500_000), TODAY)
        self.assertLess((dt.datetime.now() - start).total_seconds(), 1)

    def test_ad_text_is_escaped(self):
        for p in ("/job/40", "/cpp"):
            body = get(p)[1]
            self.assertNotIn("<script>alert", body)
            self.assertNotIn("<img src=x", body)
            self.assertNotIn("<b>x", body)

    def test_missing_pages(self):
        for p in ("/nonsense", "/job/999", "/job/abc", "/static/../server.py", "/static/x", "/kubernetes?page=99", "/.env"):
            self.assertEqual(get(p)[0], 404, p)

    def test_headers(self):
        _, _, h = get("/")
        self.assertIn("noindex", h["X-Robots-Tag"])
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        status, _, h = get("/langchain?days=7", {"CF-Visitor": '{"scheme":"http"}'})
        self.assertEqual((status, h["Location"]), (301, "https://tech-jobs.employer-atlas.com/langchain?days=7"))
        self.assertEqual(get("/", method="HEAD")[:2], (200, ""))

    def test_new_file_is_picked_up_without_restart(self):
        old = server.FILE.with_name("old")
        os.link(server.FILE, old)
        new = server.FILE.with_name("new")
        build.write(new, build.order([build.tag(build.to_job(ad(77), TODAY))]), "2026-12-28")
        os.replace(new, server.FILE)
        try:
            self.assertIn("1 open job<", get("/")[1])
        finally:
            os.replace(old, server.FILE)
        self.assertIn("32 open jobs", get("/")[1])


if __name__ == "__main__":
    unittest.main()
