import sys
import json
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from datetime import datetime

class HttpClient:
    def get_json(self, url, params=None, headers=None):
        q = "" if not params else ("?" + urlencode(params))
        h = {"User-Agent": "Inkle-TourismAgent/1.0"}
        if headers:
            h.update(headers)
        req = Request(url + q, headers=h)
        try:
            with urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def post_json(self, url, body, headers=None):
        h = {"User-Agent": "Inkle-TourismAgent/1.0", "Accept": "application/json"}
        if headers:
            h.update(headers)
        req = Request(url, data=body.encode("utf-8"), headers=h)
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

class Geocoder:
    def __init__(self, http):
        self.http = http

    def geocode(self, query):
        params = {"q": query, "format": "json", "limit": 1, "addressdetails": 0}
        headers = {"Referer": "https://inkle.local"}
        data = self.http.get_json("https://nominatim.openstreetmap.org/search", params, headers)
        if not data:
            return None
        item = data[0]
        name = item.get("display_name") or query
        try:
            lat = float(item["lat"]) if isinstance(item.get("lat"), str) else float(item.get("lat", 0))
            lon = float(item["lon"]) if isinstance(item.get("lon"), str) else float(item.get("lon", 0))
        except Exception:
            return None
        return {"name": name.split(",")[0], "lat": lat, "lon": lon}

class WeatherAgent:
    def __init__(self, http):
        self.http = http

    def weather(self, lat, lon):
        params = {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,precipitation",
            "hourly": "precipitation_probability",
            "timezone": "auto",
        }
        data = self.http.get_json("https://api.open-meteo.com/v1/forecast", params)
        if not data:
            return {"temperature_c": None, "precip_chance": 0}
        current = data.get("current", {})
        temp = current.get("temperature_2m")
        prob = 0
        hourly = data.get("hourly", {})
        times = hourly.get("time") or []
        probs = hourly.get("precipitation_probability") or []
        idx = None
        now_str = current.get("time")
        if now_str and times:
            try:
                tmap = {t: i for i, t in enumerate(times)}
                if now_str in tmap:
                    idx = tmap[now_str]
            except Exception:
                idx = None
        if idx is None and times:
            idx = 0
        if idx is not None and idx < len(probs):
            p = probs[idx]
            prob = int(p) if isinstance(p, (int, float)) else 0
        return {"temperature_c": temp, "precip_chance": prob}

class PlacesAgent:
    def __init__(self, http):
        self.http = http

    def places(self, lat, lon, limit=5):
        q = """
        [out:json][timeout:25];
        (
          node["tourism"~"^(attraction|museum|gallery|theme_park|viewpoint|zoo|aquarium|artwork)$"](around:15000,{lat},{lon});
          way["tourism"~"^(attraction|museum|gallery|theme_park|viewpoint|zoo|aquarium|artwork)$"](around:15000,{lat},{lon});
          relation["tourism"~"^(attraction|museum|gallery|theme_park|viewpoint|zoo|aquarium|artwork)$"](around:15000,{lat},{lon});
          node["amenity"~"^(park|planetarium|theatre)$"](around:15000,{lat},{lon});
          way["amenity"~"^(park|planetarium|theatre)$"](around:15000,{lat},{lon});
          node["leisure"~"^(park|garden|nature_reserve)$"](around:15000,{lat},{lon});
          way["leisure"~"^(park|garden|nature_reserve)$"](around:15000,{lat},{lon});
          node["historic"](around:15000,{lat},{lon});
          way["historic"](around:15000,{lat},{lon});
          relation["boundary"~"^(national_park|protected_area)$"](around:25000,{lat},{lon});
        );
        out tags;
        """.strip().format(lat=lat, lon=lon)
        headers = {"Content-Type": "text/plain"}
        data = self.http.post_json("https://overpass-api.de/api/interpreter", q, headers)
        if not data or not data.get("elements"):
            q2 = """
            [out:json][timeout:25];
            (
              node["tourism"](around:15000,{lat},{lon});
              way["tourism"](around:15000,{lat},{lon});
              relation["tourism"](around:15000,{lat},{lon});
              node["amenity"~"^(park|planetarium|theatre)$"](around:15000,{lat},{lon});
              way["amenity"~"^(park|planetarium|theatre)$"](around:15000,{lat},{lon});
              node["leisure"~"^(park|garden|nature_reserve)$"](around:15000,{lat},{lon});
              way["leisure"~"^(park|garden|nature_reserve)$"](around:15000,{lat},{lon});
              node["historic"](around:15000,{lat},{lon});
              way["historic"](around:15000,{lat},{lon});
              relation["historic"](around:15000,{lat},{lon});
            );
            out tags;
            """.strip().format(lat=lat, lon=lon)
            data = self.http.post_json("https://overpass-api.de/api/interpreter", q2, headers)
            if not data:
                return []
        names = []
        seen = set()
        for el in data.get("elements", []):
            tags = el.get("tags") or {}
            t = (tags.get("tourism") or "").lower()
            a = (tags.get("amenity") or "").lower()
            l = (tags.get("leisure") or "").lower()
            h = tags.get("historic")
            b = (tags.get("boundary") or "").lower()
            if t in {"hotel","guest_house","hostel","motel","apartment","camp_site"}:
                continue
            ok = False
            if t in {"attraction","museum","gallery","theme_park","viewpoint","zoo","aquarium","artwork"}:
                ok = True
            if a in {"park","planetarium","theatre"}:
                ok = True
            if l in {"park","garden","nature_reserve"}:
                ok = True
            if h:
                ok = True
            if b in {"national_park","protected_area"}:
                ok = True
            if not ok:
                continue
            name = tags.get("name")
            if name and name not in seen:
                seen.add(name)
                names.append(name)
                if len(names) >= limit:
                    break
        return names

class TourismAgent:
    def __init__(self):
        self.http = HttpClient()
        self.geocoder = Geocoder(self.http)
        self.weather_agent = WeatherAgent(self.http)
        self.places_agent = PlacesAgent(self.http)

    def parse_intent(self, text):
        t = text.lower()
        want_weather = any(k in t for k in ["temperature", "weather", "rain"])
        want_places = any(k in t for k in ["places", "visit", "plan my trip", "go"])
        if not (want_weather or want_places):
            want_places = True
        return want_weather, want_places

    def extract_place_hint(self, text):
        s = text.strip()
        patterns = [
            r"go to\s+(.+?)(?:,|\.|\?|$)",
            r"to\s+(.+?)(?:,|\.|\?|$)",
            r"in\s+(.+?)(?:,|\.|\?|$)",
        ]
        import re
        for p in patterns:
            m = re.search(p, s, flags=re.IGNORECASE)
            if m:
                hint = m.group(1).strip()
                return hint
        return s

    def respond(self, user_text):
        ww, pp = self.parse_intent(user_text)
        hint = self.extract_place_hint(user_text)
        loc = self.geocoder.geocode(hint)
        if not loc:
            return "I don’t know this place exists."
        name = loc["name"]
        lat = loc["lat"]
        lon = loc["lon"]
        parts = []
        if ww:
            w = self.weather_agent.weather(lat, lon)
            if w.get("temperature_c") is not None:
                parts.append(f"In {name} it’s currently {int(round(w['temperature_c']))}°C with a chance of {w['precip_chance']}% to rain.")
        if pp:
            places = self.places_agent.places(lat, lon, limit=5)
            if places:
                if ww:
                    parts.append("And these are the places you can go:")
                else:
                    parts.append(f"In {name} these are the places you can go,")
                parts.extend(places)
        return "\n".join(parts) if parts else f"In {name} I couldn’t find information."

def main():
    agent = TourismAgent()
    if len(sys.argv) > 1:
        text = " ".join(sys.argv[1:])
        print(agent.respond(text))
        return
    try:
        text = input().strip()
    except EOFError:
        text = ""
    print(agent.respond(text))

if __name__ == "__main__":
    main()