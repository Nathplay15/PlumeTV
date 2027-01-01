"""A pretend internet and home network, so tests and screenshots run
offline. Shapes follow the public API documentation of each service."""
import io
import json
import time
import urllib.error
import urllib.parse
from email.message import Message

NAMES = ["France Info TV", "Arte Démo", "Canal Nature", "Ciné Classique",
         "Musique Live", "Sport Démo", "Jeunesse TV", "Le Monde Animal"]
FILMS = [("Big Buck Bunny", 2008), ("Sintel", 2010), ("Tears of Steel", 2012),
         ("Cosmos Laundromat", 2015), ("Spring", 2019), ("Charge", 2022),
         ("Agent 327", 2017), ("Elephants Dream", 2006)]


def playlist():
    lines = ['#EXTM3U url-tvg="http://tv.test/guide.xml"']
    for n, name in enumerate(NAMES):
        group = "Documentaires" if n in (2, 7) else "Généralistes"
        extra = ' catchup="shift" catchup-days="3"' if n == 0 else ""
        lines += [f'#EXTINF:-1 tvg-id="c{n}" group-title="{group}"{extra},'
                  f'{name}', f"http://tv.test/stream/{n}.m3u8"]
    return "\n".join(lines)


def guide():
    now = int(time.time()) // 3600 * 3600
    out = ["<tv>"]
    shows = ["Le journal", "Océans secrets", "Un été en train",
             "La grande évasion", "Concert du soir"]
    for ch in range(len(NAMES)):
        for h in range(-24, 24):
            a, b = (time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(
                now + x * 3600)) for x in (h, h + 1))
            out.append(f'<programme channel="c{ch}" start="{a}" stop="{b}">'
                       f"<title>{shows[(h + ch) % 5]}</title></programme>")
    return "".join([*out, "</tv>"])


SOUNDS = [{"Type": "Audio", "Index": 0, "Language": "eng", "Codec": "ac3",
           "IsDefault": True},
          {"Type": "Audio", "Index": 1, "Language": "fre", "Codec": "ac3"}]


def jelly_items():
    return [{"Id": f"f{n}", "Name": name, "Type": "Movie",
             "ProductionYear": year, "RunTimeTicks": 6000 * 10**7,
             "BackdropImageTags": ["b"],
             "ImageTags": {"Primary": "x"}, "MediaStreams": [
                 *SOUNDS, {"Type": "Subtitle", "Index": 2, "Codec": "subrip",
                           "Language": "fre"},
                 {"Type": "Subtitle", "Index": 3, "Codec": "subrip",
                  "Language": "eng"}], "Overview":
             "Un court métrage libre de la Blender Foundation.",
             "UserData": {"PlaybackPositionTicks":
                          2400 * 10**7 if n < 3 else 0}}
            for n, (name, year) in enumerate(FILMS)]


def forecast():
    day = time.strftime("%Y-%m-%d")
    days = [time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400 * i))
            for i in range(7)]
    return {"current": {"time": time.strftime("%Y-%m-%dT%H:00"),
                        "temperature_2m": 18.4, "weather_code": 2,
                        "is_day": 1},
            "hourly": {"time": [f"{d}T{h:02d}:00" for d in days
                                for h in range(24)],
                       "temperature_2m": [12 + abs(12 - h % 24) * -.5 + 8
                                          for h in range(168)],
                       "weather_code": [0, 2, 3, 61] * 42},
            "daily": {"time": days, "weather_code": [0, 2, 3, 61, 95, 71, 45],
                      "temperature_2m_max": [21, 22, 19, 17, 18, 20, 23],
                      "temperature_2m_min": [11, 12, 10, 9, 8, 10, 12]},
            "_day": day}


def picture(seed):
    from PIL import Image
    hue = sum(map(ord, seed)) * 37 % 255
    im = Image.new("HSV", (300, 450), (hue, 150, 150))
    for y in range(450):
        im.paste((((hue + y // 6) % 255), 170, 60 + y // 3), (0, y, 300,
                                                              y + 1))
    out = io.BytesIO()
    im.convert("RGB").save(out, "JPEG")
    return out.getvalue()


ACCEPTED = set()  # codes that somebody typed on a phone


def plex(u, data):
    if u.netloc == "plex.tv":
        if u.path == "/api/v2/pins":
            return {"id": 7, "code": "K7QX", "authToken": None}
        if u.path == "/api/v2/pins/7":
            return {"id": 7, "code": "K7QX",
                    "authToken": "tok" if "plex" in ACCEPTED else None}
        return [{"name": "Player", "provides": "player"},
                {"name": "NAS", "provides": "server", "owned": True,
                 "accessToken": "srv", "connections": [
                     {"uri": "https://far.test:32400", "local": False,
                      "relay": False, "address": "9.9.9.9", "port": 32400},
                     {"uri": "https://near.test:32400", "local": True,
                      "relay": False, "address": "plex.test",
                      "port": 32400}]}]
    q = dict(urllib.parse.parse_qsl(u.query))
    PLEX.append((u.path, q))
    if u.path == "/library/sections":
        return {"MediaContainer": {"Directory": [
            {"key": "1", "title": "Films", "type": "movie"}]}}
    if u.path.endswith("/decision"):  # as a real server answers
        known = q.get("X-Plex-Client-Profile-Name") == "Generic"
        return {"MediaContainer": {
            "transcodeDecisionCode": 1001 if known else 4005,
            "transcodeDecisionText": "No conversion profile found"}}
    if u.path.endswith("/allLeaves"):
        return {"MediaContainer": {"Metadata": [
            plex_episode(n) for n in range(20, 24)]}}
    n = u.path.rsplit("/", 1)[-1]
    if n.isdigit() and int(n) >= 20:
        return {"MediaContainer": {"Metadata": [plex_episode(int(n))]}}
    films = [plex_film(n, *film) for n, film in enumerate(FILMS)]
    return {"MediaContainer": {"Metadata": [films[int(n)]] if n.isdigit()
                               else films}}


PLEX = []  # what the server was asked


def plex_film(n, name, year):
    return {"ratingKey": str(n), "key": f"/library/metadata/{n}",
            "type": "movie", "title": name, "year": year, "duration": 6000000,
            "viewOffset": 2400000 if n == 1 else 0,
            "thumb": f"/library/metadata/{n}/thumb/1", "art": "/art",
            "Media": [{
                "videoCodec": "hevc" if n else "h264", "height": 1080,
                "Part": [{"id": 50 + n, "key": f"/library/parts/{n}/file.mkv",
                          "Stream": [
                              {"id": 1, "streamType": 1, "codec": "h264"},
                              {"id": 2, "streamType": 2, "codec": "ac3",
                               "languageCode": "eng", "default": True},
                              {"id": 3, "streamType": 2, "codec": "ac3",
                               "languageCode": "fra"},
                              {"id": 4, "streamType": 3, "codec": "srt",
                               "languageCode": "fra"},
                              {"id": 5, "streamType": 3, "codec": "srt",
                               "languageCode": "deu",
                               "key": "/library/streams/5"}]}]}]}


def plex_episode(n):
    """20 is an extra, then three episodes of season 1."""
    return {**plex_film(0, f"Épisode {n - 20}", 2020), "ratingKey": str(n),
            "key": f"/library/metadata/{n}", "type": "episode",
            "index": max(1, n - 20), "parentIndex": int(n > 20),
            "grandparentTitle": "Série", "grandparentRatingKey": "9"}


ARTE = ["Les secrets du Pacifique", "Une nuit à l'opéra", "Karambolage",
        "Le dernier phare", "Villes invisibles", "28 minutes"]


def arte(u):
    """One of its rows failed, as it happens: the page is not JSON."""
    if "/player/v2/config/" in u.path:
        return {"data": {"attributes": {"streams": [
            {"url": "https://arte-cmafhls.test/a/master.m3u8"}]}}}
    videos = [{"programId": f"12345{n}-000-A", "title": name,
               "subtitle": "Documentaire" if n % 2 else None,
               "duration": 3000 + n * 60, "kind": {"isCollection": False},
               "teaserText": "Un voyage de l'autre côté du monde, filmé "
               "pendant deux ans par une équipe de passionnés.",
               "mainImage": {"url": f"http://img.test/arte{n}-__SIZE__.jpg"}}
              for n, name in enumerate(ARTE)]
    page = {"zones": [
        {"code": "teaser_TV", "title": "", "content": {"data": videos[:1]}},
        {"code": "highlights_HOME", "title": "À la une",
         "content": {"data": videos + [{"kind": {"isCollection": True}}]}},
        {"code": "late", "title": "Plus tard", "content": "BROKEN"}]}
    return json.dumps(page).replace(
        '"BROKEN"', "\n429 - Too Many Requests\n")


LAMPS = {"light.salon": "on", "light.cuisine": "off", "scene.cinema": "",
         "scene.fin": "", "cover.volet_salon": "open", "sensor.pluie": "3"}


def home_assistant(u, data):
    if u.path.startswith("/api/services/"):
        entity = json.loads(data)["entity_id"]
        if entity.startswith("light."):
            LAMPS[entity] = "off" if LAMPS[entity] == "on" else "on"
        PRESSED.append(entity)
        return []
    if u.path == "/api/states":
        return [{"entity_id": k, "state": v, "attributes": {
            "friendly_name": k.split(".")[1].replace("_", " ").title()}}
            for k, v in LAMPS.items()]
    return {"message": "API running."}


PRESSED = []


def answer(url, data):
    u = urllib.parse.urlsplit(url)
    if u.netloc == "api.arte.tv":
        return arte(u)
    if u.netloc == "ha.test:8123":
        return home_assistant(u, data)
    if u.netloc in ("plex.tv", "plex.test:32400"):
        return plex(u, data)
    if u.netloc == "tv.test":
        return guide() if "guide" in u.path else playlist()
    if "radio-browser" in u.netloc:
        return [{"stationuuid": f"s{n}{u.path[-4:]}", "name": f"Radio {x}",
                 "url_resolved": f"http://radio.test/{x}", "tags": "jazz",
                 "favicon": f"http://img.test/{x}.jpg"}
                for n, x in enumerate(["Alpha", "Bleue", "Cité", "Delta"])]
    if u.netloc == "geocoding-api.open-meteo.com":
        if "Nulle" in u.query:
            return {}
        return {"results": [{"name": "Paris", "latitude": 48.8,
                             "longitude": 2.3}]}
    if u.netloc == "api.open-meteo.com":
        return forecast()
    if u.netloc == "jelly.test:8096":
        if u.path.endswith("/PlaybackInfo"):
            return {"PlaySessionId": "ps", "MediaSources": [{
                "Id": "src", "SupportsDirectPlay": "/f0/" in u.path,
                "TranscodingUrl": "/videos/x/master.m3u8?ApiKey=t&"
                "VideoBitrate=39000000", "MediaStreams": [
                    {"Type": "Subtitle", "Index": 2, "IsExternal": True,
                     "Language": "fre", "Codec": "subrip",
                     "DeliveryUrl": "/Videos/x/fr.subrip"},
                    {"Type": "Subtitle", "Index": 3, "IsExternal": True,
                     "Language": "eng", "Codec": "subrip",
                     "DeliveryUrl": "/Videos/x/en.srt"}, *SOUNDS]}]}
        if "AuthenticateByName" in u.path:
            if json.loads(data)["Pw"] != "secret":
                raise urllib.error.HTTPError(url, 401, "no", Message(), None)
            return {"AccessToken": "tok", "User": {"Id": "u1"}}
        if "QuickConnect/Initiate" in u.path:
            return {"Code": "482913", "Secret": "s3"}
        if "QuickConnect/Connect" in u.path:
            return {"Authenticated": "jellyfin" in ACCEPTED}
        if "WithQuickConnect" in u.path:
            return {"AccessToken": "tok", "User": {"Id": "u1"}}
        if "Images" in u.path:
            return picture(u.path)
        if u.path.endswith("/Views"):
            return {"Items": [{"Id": "v1", "Name": "Films",
                               "IsFolder": True}]}
        if u.path.endswith("/Latest"):
            return jelly_items()
        if u.path.endswith("/Resume"):
            return {"Items": jelly_items()[:3]}
        if "/Items/f" in u.path:
            return jelly_items()[int(u.path[-1])]
        return {"Items": jelly_items()}
    if u.netloc == "img.test":
        return picture(u.path)
    if u.netloc == "itunes.apple.com" and "/rss/" in u.path:
        return {"feed": {"entry": [{"id": {"attributes": {"im:id": "1"}}}]}}
    if u.netloc == "itunes.apple.com":
        return {"results": [{"collectionId": 1, "collectionName": "Sciences",
                             "feedUrl": "http://pod.test/feed",
                             "artworkUrl600": "http://img.test/p.jpg"}]}
    if u.netloc == "pod.test":
        return ("<rss><channel><title>Sciences</title><item><title>Ép. 1"
                "</title><enclosure url='http://pod.test/1.mp3'/>"
                "</item></channel></rss>")
    raise OSError(f"no network: {u.netloc}")


class Response(io.BytesIO):
    headers = Message()


def opener(request, timeout=None):
    url = getattr(request, "full_url", request)
    out = answer(url, getattr(request, "data", None))
    if isinstance(out, (dict, list)):
        out = json.dumps(out)
    return Response(out.encode() if isinstance(out, str) else out)
