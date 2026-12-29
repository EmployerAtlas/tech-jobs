"""Where a city is on the map, and the spellings a visitor may type."""
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
# typed or written in an ad -> the name in places.txt
CITIES = {"munchen": "munich", "koln": "cologne", "wien": "vienna", "nurnberg": "nuremberg", "genf": "geneva",
          "geneve": "geneva", "praha": "prague", "warszawa": "warsaw", "milano": "milan", "roma": "rome",
          "lisboa": "lisbon", "kobenhavn": "copenhagen", "bruxelles": "brussels", "bangalore": "bengaluru",
          "deutschland": "germany", "usa": "united states", "us": "united states", "uk": "united kingdom"}
SAME_PLACE = {"new york": "new york city", "washington d c": "washington", "washington dc": "washington",
              "san francisco bay area": "san francisco", "bay area": "san francisco", "saint louis": "st louis",
              "raanana": "ra anana", "petah tikva": "petah tiqva", "frankfurt": "frankfurt am main", "hannover": "hanover"}
COUNTRIES = {"Czech Republic": "Czechia", "Turkey": "Türkiye"}


def plain(text):
    """Lower case, no accents, single spaces instead of punctuation."""
    text = "".join(c for c in unicodedata.normalize("NFD", (text or "").replace("ø", "o").replace("ł", "l"))
                   if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text.lower()))


def short(name):
    """One key for Muehlheim, Mühlheim and Muhlheim."""
    return re.sub(r"([aou])e", r"\1", name)


class Places:
    def __init__(self, path=HERE / "places.txt"):
        self.by_name, self.names = {}, {}
        for line in Path(path).read_text().splitlines():
            if line and line[0] != "#":
                city, region, country, x, y = line.split("|")
                self.by_name.setdefault((short(plain(city)), plain(country)), []).append((city, region, float(x), float(y)))
        # A city name that exists more than once in a country is written with its region.
        self.label = lambda name, city, region, country: ", ".join(
            filter(None, (city, region if len(self.by_name[name]) > 1 else "", country)))

    def find(self, city, region, country):
        """(label, region, x, y), or None when we do not know where the city is."""
        name, land = plain(city), plain(COUNTRIES.get(country, country))
        for n in (name, SAME_PLACE.get(name), CITIES.get(name)):
            spots = self.by_name.get((short(n), land)) if n else None
            if spots:
                spot = next((s for s in spots if region and plain(s[1]) == plain(region)), spots[0])
                return self.label((short(n), land), spot[0], spot[1], country), spot[1], spot[2], spot[3]
        return None
