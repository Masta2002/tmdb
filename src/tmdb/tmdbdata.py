# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - pure data helpers (no enigma2 imports, unit-testable)
# This plugin is free software, you are allowed to modify it
# (if you keep the license), but you are not allowed to distribute/
# publish it without source code (this version and your modifications).
#######################################################################

from re import compile as re_compile, escape, findall, search, sub, I
from unicodedata import combining, normalize
from urllib.parse import urljoin

IMAGE_BASE = "https://image.tmdb.org/t/p/"
YOUTUBE_WATCH = "https://www.youtube.com/watch?v="
YOUTUBE_THUMB = "https://i.ytimg.com/vi/"

K_RESULTS = "results"
K_RELEASE = "release_date"
K_FIRST_AIR = "first_air_date"
K_AIR_DATE = "air_date"
K_COUNTRY = "iso_3166_1"
K_LANG = "iso_639_1"
K_CHARACTER = "character"
K_DEPARTMENT = "department"
K_PRIORITY = "display_priority"
K_PROVIDER = "provider_name"
K_PROFILE = "profile_path"
K_POSTER = "poster_path"
K_BACKDROP = "backdrop_path"
K_ORIGIN = "origin_country"
K_OVERVIEW = "overview"
K_VOTES = "vote_count"
K_AVERAGE = "vote_average"
K_SEASON_NO = "season_number"
K_EPISODE_NO = "episode_number"
K_DIRECTOR = "Director"
K_WRITING = "Writing"
K_OFFICIAL = "official"
K_TRAILER = "Trailer"
K_MEDIA = "media_type"
K_PERSON = "person"
K_MOVIE = "movie"
K_TITLE = "title"
K_ORIGINAL_TITLE = "original_title"
K_ORIGINAL_NAME = "original_name"
K_STATUS = "status"
K_RENT_BUY = "rent_buy"
K_EPISODES = "episodes"
UNKNOWN_DATE = "????-??-??"

CUTLIST = ('x264', 'x265', 'hevc', '720p', '1080p', '1080i', '2160p', '4k', 'uhd', 'PAL',
	'GERMAN', 'ENGLiSH', 'ITALIAN', 'iTA', 'ENG', 'WS', 'DVDRiP', 'UNRATED', 'RETAIL',
	'Web-DL', 'DL', 'LD', 'MiC', 'MD', 'DVDR', 'BDRiP', 'BLURAY', 'DTS', 'UNCUT', 'ANiME',
	'AC3MD', 'AC3', 'AC3D', 'TS', 'DVDSCR', 'COMPLETE', 'INTERNAL', 'DTSD', 'XViD', 'DIVX',
	'DUBBED', 'LINE.DUBBED', 'DD51', 'DVDR9', 'DVDR5', 'h264', 'AVC', 'WEBHDTVRiP',
	'WEBHDRiP', 'WEBRiP', 'WEBHDTV', 'WebHD', 'HDTVRiP', 'HDRiP', 'HDTV', 'ITUNESHD',
	'REPACK', 'SYNC', 'HDR', 'DV', 'AAC', 'EAC3', 'DDP5.1', 'ATMOS')

EPG_PREFIXES = ("new:", "live:", "movie:", "film:", "prima tv:", "primatv:", "1a tv:",
	"elokuva:", "kino:", "serie:", "telefilm:")

# Russian and Ukrainian EPGs: "Х/ф Title" (feature film), "Т/с Title" (series), also "х_ф" in the file name of a recording
CYRILLIC_PREFIX = (r'^(?:[хтмд]\s?[/_]\s?[фс]|(?:художественный|документальный|анимационный) фильм|телесериал|мультсериал|мультфильм)'
	r'(?![^\W_])[\s_.:-]*')

EPG_JUNK = (" Director's Cut", " director's cut", "[Uncut]", "Uncut", "Elokuva: ",
	"Uusi Kino: ", "Kino Klassikko: ", "Kino Suomi: ", "Kino: ")

VIDEO_EXT = ('.wmv', '.flv', '.ts', '.m2ts', '.mkv', '.avi', '.mpeg', '.mpg', '.iso', '.mp4', '.m4v', '.webm', '.mov')

# production year in an EPG text: "USA 1999", "D/F 2003", "Deutschland, 2019", "USA | 1999" (also with the box
# character U+2551 of EPG imports) or "Produktionsjahr: 1999". A bare number is no year of the film
# ("in Paris 1944"), so a country has to stand in front of it.
_EPG_COUNTRIES = ("USA|US|UK|GB|DDR|BRD|D|DE|A|AT|CH|F|FR|I|IT|E|ES|CDN|CA|AUS|AU|NZ|J|JP|S|SE|N|NO|DK|FIN|FI|NL|B|BE|PL|CZ|H|HU|IRL|IE|"
	"Deutschland|(?:West|Ost)deutschland|Österreich|Schweiz|Frankreich|Italien|Spanien|Portugal|Großbritannien|England|Irland|Schottland|"
	"Kanada|Australien|Neuseeland|Japan|China|Hongkong|Südkorea|Korea|Indien|Schweden|Norwegen|Dänemark|Finnland|Island|Niederlande|"
	"Belgien|Luxemburg|Polen|Tschechien|Tschechoslowakei|Slowakei|Ungarn|Rumänien|Bulgarien|Kroatien|Serbien|Jugoslawien|Griechenland|"
	"Türkei|Russland|Sowjetunion|UdSSR|Ukraine|Israel|Südafrika|Brasilien|Argentinien|Mexiko|Thailand|"
	"Germany|Austria|Switzerland|France|Italy|Italia|Spain|España|Canada|Australia|Ireland|Sweden|Norway|Denmark|Finland|Netherlands|"
	"Belgium|Poland|Polska|Hungary|Russia|Greece|Turkey|India|Mexico|Brazil|Francia|Germania|Suomi|Ruotsi|Yhdysvallat|Nederland")
_EPG_YEAR = r"((?:19|20)\d\d)(?!\d)"
EPG_YEAR_PATTERNS = (
	r"\b(?:Produktionsjahr|Production year|Jahr|Year|Anno|Rok|Vuosi)\s*:\s*" + _EPG_YEAR,
	r"\u2551\s*" + _EPG_YEAR,
	r"(?<![\w-])(?:" + _EPG_COUNTRIES + r")\.?[\s,|(\u2551]{1,4}" + _EPG_YEAR,
)

FILM_SECONDS = 70 * 60  # shorter events are hardly ever films

ALL_AGES = ("T", "G", "U", "TP", "ALL", "A", "AL")
VIDEO_RANK = {K_TRAILER: 0, "Teaser": 1, "Clip": 2, "Featurette": 3, "Behind the Scenes": 4}


# --------------------------------------------------------------------------
# text cleaning
# --------------------------------------------------------------------------

class IgnoredWords:
	"""Words and phrases of the setting "Ignored words", they are removed from a title before the search."""
	def __init__(self):
		self.setting = ""
		self.pattern = None

	def update(self, setting):
		"""setting: separated by commas"""
		if setting != self.setting:
			words = sorted({x.strip() for x in setting.split(",")} - {""}, key=len, reverse=True)  # "TV series" before "TV"
			self.pattern = re_compile(rf"(?<!\w)(?:{'|'.join(escape(x) for x in words)})(?!\w)", I) if words else None
			self.setting = setting

	def remove(self, text):
		return self.pattern.sub(" ", text) if self.pattern else text


ignored_words = IgnoredWords()


def _unless_empty(new, old):
	"""A title that consists of ignored words only is kept."""
	return new if any(x.isalnum() for x in new) else old


def clean_end(text):
	low = text.lower()
	for ext in VIDEO_EXT:
		if low.endswith(ext):
			return text[:-len(ext)]
	return text


def _strip_prefixes(words):
	while words and " ".join(words[:2]).lower() in EPG_PREFIXES:
		words = words[2:]
	while words and words[0].lower() in EPG_PREFIXES:
		words = words[1:]
	return words


def clean_text(text):
	"""Turn an EPG title / recording file name into a search string."""
	text = clean_end(str(text or ""))
	text = sub(r'^\d{8} \d{4} - [^-]+ - ', '', text)  # enigma2 recording "YYYYMMDD HHMM - Channel - Title"
	text = _unless_empty(ignored_words.remove(text), text).strip()
	text = _unless_empty(sub(CYRILLIC_PREFIX, '', text, flags=I), text)
	for word in CUTLIST:  # release tags only between separators: "The Complete Guide" keeps "Complete"
		text = sub(r'[-_.+]' + word + r'(?=[-_.+]|$)', '+', text, flags=I)
	# a year only in file name style ("Alien.1979.1080p", "Alien (1979)"): "Blade Runner 2049" keeps its number
	text = sub(r'(?:[._](?:19|20)\d\d|\((?:19|20)\d\d\))$', '', text.rstrip('-_.+ '))
	text = text.replace('.', ' ').replace('_', ' ').replace('+', ' ')
	text = text.replace(' - ', ' ')
	for junk in EPG_JUNK:
		text = text.replace(junk, "")
	text = sub(r'\[[^\]]*\]', ' ', text)  # [HD], [Sub-ITA] ...
	text = " ".join(_strip_prefixes(text.split()))
	match = search(r'S\d+E\d+', text, flags=I)
	if match:
		text = text[:match.start()]
	text = sub(r'\(\d{1,4}(?:/\d{1,3})?\)$', '', text.rstrip()).rstrip()  # "series name (234)", "film (1/3)"
	return text.strip(" -")


def extract_year(text):
	"""Year hint from an event/file name, e.g. 'Alien (1979)' or 'Alien.1979.1080p'."""
	text = sub(r'^\d{8} \d{4} - ', '', str(text or ""))  # recording "YYYYMMDD HHMM - ": 2015 is 20:15, not a year
	years = findall(r'(?:^|[\s.(\[_-])((?:19|20)\d\d)(?=[\s.)\]_-]|$)', text)
	return int(years[-1]) if years else None  # the last one: "Blade.Runner.2049.2017" is 2017


def is_episode(text, duration=0):
	"""Event of a series: its year is the one of the episode, not the start of the series. duration: seconds, 0 = unknown."""
	return 0 < duration < FILM_SECONDS or bool(search(r"\bS\d{1,2}\s?/?\s?E\d{1,3}\b|\b\d{1,2}\.\s?Staffel|\bStaffel \d|\bFolge \d|\bSeason \d|\bEpisode \d", text or "", flags=I))


def epg_year(text):
	"""Production year from the description of an event, None without one."""
	if is_episode(text):
		return None
	for pattern in EPG_YEAR_PATTERNS:
		match = search(pattern, text or "")
		if match:
			return int(match.group(1))
	return None


# --------------------------------------------------------------------------
# comparing titles
# --------------------------------------------------------------------------

def _fold(text):
	"""Lower case without accents: "Straße" -> "strasse", "Köln" -> "koln"."""
	return "".join(c for c in normalize("NFKD", str(text or "")) if not combining(c)).lower().replace("ß", "ss")


def title_keys(text):
	"""Forms of a title to compare: without accents, signs and spaces, and with "ae" for "ä" read as such."""
	key = "".join(c for c in _fold(text) if c.isalnum())
	return {key, sub(r"([aou])e", r"\1", key)} - {""}


def same_title(first, second):
	return bool(title_keys(first) & title_keys(second))


def search_variants(text):
	"""Other spellings for a search without results. TMDB ignores accents ("Lowenzahn" finds "Löwenzahn"),
	but it does not know "Loewenzahn", and "Berg-Doktor" does not find "Bergdoktor"."""
	joined = sub(r"(?<=\w)[-\u2010-\u2015](?=\w)", "", text)
	spaced = " ".join(sub(r"[^\w\s]", " ", text).split())
	variants = [joined, spaced]
	variants += [sub(r"([aouAOU])e", r"\1", x) for x in (text, joined)]
	return [x for x in unique(variants) if x != text]


def item_titles(item):
	return [item[k] for k in (K_TITLE, "name", K_ORIGINAL_TITLE, K_ORIGINAL_NAME) if item.get(k)]


def exact_matches(results, query, year=None, media=None):
	"""Movies and series with exactly this title; year: +-1, the channels and TMDB can differ."""
	found = []
	for item in results or []:
		if item.get(K_MEDIA) not in (K_MOVIE, "tv") or (media and item[K_MEDIA] != media):
			continue
		if not any(same_title(title, query) for title in item_titles(item)):
			continue
		date = item_date(item)[:4]
		# a series runs for years: the year of an event is the one of the episode
		if year and item[K_MEDIA] == K_MOVIE and not (date.isdigit() and abs(int(date) - year) <= 1):
			continue
		found.append(item)
	return found


# --------------------------------------------------------------------------
# events of the EPG
# --------------------------------------------------------------------------

FILM_WORDS = r"^\W*(?:spielfilm|fernsehfilm|kinofilm|tv-film|feature film|movie|film)\b"
SERIES_WORDS = r"^\W*(?:fernsehserie|tv-serie|krimiserie|comedyserie|serie|series|sitcom|telenovela)\b"


def event_is(names, movie, year, title, short, extended, duration):
	"""Is this event a broadcast of the movie or series? names: its titles, year: of the movie, duration: seconds."""
	short = short or ""
	keys = set().union(*(title_keys(x) for x in names))
	wanted = bool(title_keys(clean_text(title)) & keys or title_keys(title) & keys)
	if not wanted and not movie:  # "Tatort: Borowski und ..." is a broadcast of "Tatort"
		head = search(r"^(.+?)(?::\s| - | \u2013 )", title or "")
		wanted = bool(head and title_keys(head.group(1)) & keys)
	if not wanted:
		return False
	if not movie:
		return not search(FILM_WORDS, short, flags=I)
	text = f"{short}\n{extended or ''}"
	if search(SERIES_WORDS, short, flags=I) or is_episode(text) or 0 < duration < 40 * 60:
		return False
	made = epg_year(text)
	return not (made and year and abs(made - year) > 1)


EPISODE_NAME = r"(?:^|[^a-z0-9])(?:s\d{1,2}[ ._-]*e\d{1,4}|\d{1,2}x\d{2,3})(?!\d)"  # "S01E02", "1x02"
SEASON_FOLDER = r"^(?:staffel|season|stagione|saison|temporada|kausi|seizoen|sezon|s)[ ._-]*\d{1,2}$"


def video_facts(stem, folder, parent, title="", description=""):
	"""stem: file name without its extension, folder / parent: names of the folders above it, title / description: from the .meta file
	-> {"keys": forms of the titles it can have, "episode": bool, "film": bool, "year": int or None}"""
	name = title or stem
	found = search(EPISODE_NAME, stem, flags=I)
	season = search(SEASON_FOLDER, folder.strip(), flags=I)
	names = [name, clean_text(name)]
	if found:
		names.append(clean_text(stem[:found.start()]))
	if season or (found and not clean_text(stem[:found.start()])):  # "Dark/Staffel 1/01 - Title", "Dark/S01E01"
		names.append(clean_text(parent if season else folder))
	head = search(r"^(.+?)(?::\s| - | \u2013 )", name)
	if title and head:  # "Tatort: Borowski und ..." is an episode of "Tatort"
		names.append(head.group(1))
	exact = set().union(*(title_keys(x) for x in names[:2]))
	return {
		"keys": set().union(*(title_keys(x) for x in names)),
		"exact": exact,
		"episode": bool(found or season or is_episode(description) or search(SERIES_WORDS, description, flags=I)),
		"film": bool(search(FILM_WORDS, description, flags=I)),
		"year": extract_year(stem) or epg_year(description),
	}


def video_is(facts, media, year, names=()):
	"""Can this file be the movie or an episode of the series? year: of the title as text. The title itself was compared before."""
	year = int(year) if str(year).isdigit() else None
	made = facts["year"]
	if media == K_MOVIE:
		wanted = set().union(*(title_keys(x) for x in names))
		return not facts["episode"] and bool(wanted & facts["exact"]) and not (made and year and abs(made - year) > 1)
	return media == "tv" and not facts["film"] and (facts["episode"] or not (made and year and made < year - 1))


def service_key(ref):
	"""The same channel as DVB service and as IPTV entry: compared by service, transponder, network and namespace."""
	parts = ref.split(":")
	ids = parts[3:7]
	return ":".join(x.upper() for x in ids) if len(ids) == 4 and ids[0] not in ("", "0") else ref


# --------------------------------------------------------------------------
# recordings and movie files
# --------------------------------------------------------------------------

def image_size(quality, landscape=False):
	"""Smallest picture size of TMDB that is large enough for a quality like "500x750"."""
	if quality == "original":
		return quality
	width = int(quality.split("x", 1)[0])
	return next((f"w{w}" for w in ((300, 780, 1280) if landscape else (185, 342, 500, 780)) if w >= width), "original")


# --------------------------------------------------------------------------
# EIT file (description of a recording / movie file, read by enigma2's movie list)
# --------------------------------------------------------------------------

EIT_HEADER = 12
EIT_TEXT = 248  # bytes per descriptor text, its length is one byte


def _utf8_cut(text, limit):
	"""UTF-8 bytes of text, cut to limit without breaking a character."""
	return (text or "").encode("utf-8")[:limit].decode("utf-8", "ignore").encode("utf-8")


def _bcd(value):
	return value // 10 << 4 | value % 10


def eit_timing(start_day, start_time, duration):
	"""Bytes 2-9 of an event: days since 1970-01-01 and (h, m, s), both UTC, duration in seconds."""
	minutes, seconds = divmod(max(0, min(int(duration or 0), 359999)), 60)
	hours, minutes = divmod(minutes, 60)
	day = max(0, min(start_day + 40587, 0xffff))  # modified julian date
	return day.to_bytes(2, "big") + bytes(_bcd(v) for v in (*start_time, hours, minutes, seconds))


def build_eit(title, short, extended, timing, event_id=0):
	"""One DVB event (EN 300 468) with a short and up to 16 extended event descriptors, texts in UTF-8."""
	name = _utf8_cut(title, EIT_TEXT)
	text = _utf8_cut(short, EIT_TEXT - len(name))
	body = b"und" + bytes((len(name) + 1, 0x15)) + name + bytes((len(text) + 1, 0x15)) + text
	loop = bytes((0x4d, len(body))) + body
	rest = (extended or "").encode("utf-8")
	parts = []
	room = 4095 - len(loop)  # the length of the descriptor loop has 12 bits
	while rest and len(parts) < 16 and room > 13:
		part = _utf8_cut(rest.decode("utf-8"), min(EIT_TEXT, room - 9))
		parts.append(part)
		rest = rest[len(part):]
		room -= len(part) + 9
	for number, part in enumerate(parts):
		body = bytes((number << 4 | len(parts) - 1,)) + b"und" + bytes((0, len(part) + 1, 0x15)) + part
		loop += bytes((0x4e, len(body))) + body
	return event_id.to_bytes(2, "big") + timing + len(loop).to_bytes(2, "big") + loop


def eit_texts(info, labels):
	"""-> (short, extended) text of the EIT file from parse_details()."""
	made = " ".join(x for x in (info["country"], info["year"][:4]) if x)
	short = join([info["genre"], made])
	facts = [info["tagline"], info["overview"], join([info["runtime"], f"{labels['rating']}: {info['rating']} ({info['votes']})" if info["rating"] != "-" else ""], " | ")]
	facts += [f"{labels[key]}: {info[key]}" for key in ("director", "author") if info[key]]
	facts.append("\n".join(f"{c['name']} ({c['role']})" if c["role"] else c["name"] for c in info["cast"]))
	return short, "\n\n".join(x for x in facts if x)


# --------------------------------------------------------------------------
# formatting
# --------------------------------------------------------------------------

def image_url(path, size="w500"):
	if not path or str(path) == "None":
		return ""
	path = str(path)
	return f"{IMAGE_BASE}{size}{path if path.startswith('/') else '/' + path}"


# YouTube player API as the Android app (like the YouTube plugin and E2iPlayer): its
# streams play without the JavaScript challenge that yt-dlp needs for its clients.
# Not yt-dlp's fingerprint (21.x, SDK 30, Android 11): YouTube answers that one with
# "sign in to confirm you're not a bot" after a few requests. Same values as E2iPlayer.
YOUTUBE_PLAYER_API = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
YOUTUBE_ANDROID_VERSION = "20.32.35"
YOUTUBE_ANDROID_SDK = 35
YOUTUBE_ANDROID_OS = "15"
YOUTUBE_ANDROID_AGENT = f"com.google.android.youtube/{YOUTUBE_ANDROID_VERSION}(Linux; U; Android {YOUTUBE_ANDROID_OS}) gzip"


def youtube_player_request(key, language="en"):
	"""-> (json body, headers) of the player API request for one video."""
	body = {
		"videoId": key,
		"params": "2AMB",
		"context": {"client": {
			"hl": language or "en", "clientName": "ANDROID", "clientVersion": YOUTUBE_ANDROID_VERSION,
			"androidSdkVersion": YOUTUBE_ANDROID_SDK, "osName": "Android", "osVersion": YOUTUBE_ANDROID_OS,
		}},
	}
	headers = {
		"content-type": "application/json", "Origin": "https://www.youtube.com", "User-Agent": YOUTUBE_ANDROID_AGENT,
		"X-YouTube-Client-Name": "3", "X-YouTube-Client-Version": YOUTUBE_ANDROID_VERSION,
	}
	return body, headers


def youtube_stream(answer):
	"""Player API answer -> (url of the best mp4 stream with audio and video, "") or ("", reason)."""
	formats = [f for f in (answer.get("streamingData") or {}).get("formats", [])
		if f.get("url") and "video/mp4" in str(f.get("mimeType", ""))]
	if formats:
		return max(formats, key=lambda f: f.get("height") or 0)["url"], ""
	status = answer.get("playabilityStatus") or {}
	return "", status.get("reason") or status.get("status") or "no playable format"


def avatar_url(path, size=185):
	if not path or str(path) == "None":
		return ""
	path = str(path)
	if path.startswith("/http"):  # gravatar style avatar
		return path[1:]
	return f"{IMAGE_BASE}w{size}_and_h{size}_face{path}"


def youtube_thumbs(key):
	"""Best thumbnail first, the always existing one last."""
	return [f"{YOUTUBE_THUMB}{key}/maxresdefault.jpg", f"{YOUTUBE_THUMB}{key}/hqdefault.jpg"]


def join(items, sep=", "):
	return sep.join(str(x) for x in items if x)


def unique(items):
	return list(dict.fromkeys(x for x in items if x))


def format_runtime(minutes):
	try:
		minutes = int(minutes)
	except (TypeError, ValueError):
		return ""
	if minutes <= 0:
		return ""
	hours, mins = divmod(minutes, 60)
	return f"{minutes} min ({hours}h {mins:02d}m)" if hours else f"{minutes} min"


def format_money(value):
	try:
		value = int(value)
	except (TypeError, ValueError):
		return ""
	if value <= 0:
		return ""
	if value >= 999950000:  # from here on rounded to 1000 M
		return f"$ {value / 1000000000:.2f} B"
	if value >= 1000000:
		return f"$ {value / 1000000:.1f} M"
	return f"$ {value:,}".replace(",", ".")


def format_date(date):
	"""YYYY-MM-DD -> DD.MM.YYYY (keeps partial dates)."""
	if not date:
		return ""
	parts = str(date)[:10].split("-")
	if len(parts) == 3:
		return f"{parts[2]}.{parts[1]}.{parts[0]}"
	return str(date)


def format_vote(item):
	votes = item.get(K_VOTES) or 0
	return f"{item.get(K_AVERAGE, 0):.1f}" if votes else ""


def age_from(birthday, deathday=None, today=None):
	"""Age in years from YYYY-MM-DD strings; today=(y, m, d)."""
	try:
		born = [int(x) for x in birthday[:10].split("-")]
		end = [int(x) for x in deathday[:10].split("-")] if deathday else list(today)
	except (TypeError, ValueError, AttributeError):
		return None
	if len(born) != 3 or len(end) != 3:  # only the year is known
		return None
	return end[0] - born[0] - (end[1:] < born[1:])


def strip_html(text):
	return sub(r'<[^<>]{0,200}>', '', text or "")


# --------------------------------------------------------------------------
# search results
# --------------------------------------------------------------------------

def item_date(item):
	return item.get(K_RELEASE) or item.get(K_FIRST_AIR) or ""


def _result_score(item, query, year):
	score = 0
	titles = [str(item.get(k, "")).lower() for k in (K_TITLE, "name", K_ORIGINAL_TITLE, K_ORIGINAL_NAME)]
	if query and query in titles:
		score -= 10
	date = item_date(item)[:4]
	if year and date.isdigit():
		diff = abs(int(date) - year)
		score -= {0: 20, 1: 5}.get(diff, 0)
	if item.get(K_MEDIA) == K_PERSON:
		score += 3
	return score


def sort_results(results, query="", year=None):
	"""Stable re-ranking: exact title match and matching year first."""
	query = (query or "").strip().lower()
	return sorted(results, key=lambda item: _result_score(item, query, year))


def parse_search_result(item, default_media=K_MOVIE):
	"""One row of a search/list result -> dict used by the result screen."""
	media = item.get(K_MEDIA) or default_media
	date = item_date(item)
	title = item.get(K_TITLE) or item.get("name") or ""
	if media == K_PERSON:
		cover = item.get(K_PROFILE)
		known = [k.get(K_TITLE) or k.get("name") for k in item.get("known_for", []) if isinstance(k, dict)]
		overview = join(known[:5])
		dept = item.get("known_for_department", "")
	else:
		cover = item.get(K_POSTER)
		overview = (item.get(K_OVERVIEW) or "").strip()
		dept = ""
	votes = item.get(K_VOTES) or 0
	return {
		"id": str(item.get("id", "")),
		"media": media,
		"title": title,
		"year": date[:4],
		"date": date,
		"otitle": item.get(K_ORIGINAL_TITLE) or item.get(K_ORIGINAL_NAME) or title,
		"lang": str(item.get("original_language", "-")).upper(),
		"rating": f"{item.get(K_AVERAGE, 0):.1f} ({votes})" if votes else "-",
		"vote": format_vote(item),
		"overview": overview,
		"cover": cover,
		"backdrop": item.get(K_BACKDROP),
		"dept": dept,
		"votes": votes,
		"average": item.get(K_AVERAGE) or 0,
		"genres": item.get("genre_ids") or [],
		"event": item.get("event"),  # (begin, channel) of the next broadcast
		"raw": item,
	}


# genres of a series that are no fiction: news, reality, talk
SHOW_GENRES = {10763, 10764, 10767}
SORT_RATING, SORT_NEW, SORT_OLD, SORT_TITLE, SORT_EVENT = "rating", "new", "old", "title", "event"
SHOW_MOVIES, SHOW_SERIES, SHOW_SHOWS, SHOW_COMING = "movies", "series", "shows", "coming"


def sort_rows(rows, order):
	"""Rows in another order; the ones without the value (no votes, no date, no broadcast) come last."""
	if order == SORT_RATING:  # a 10.0 of two votes is no top title
		return sorted(rows, key=lambda r: (r["votes"] < 10, -r["average"]))
	if order == SORT_NEW:
		return sorted(rows, key=lambda r: r["date"], reverse=True)
	if order == SORT_OLD:
		return sorted(rows, key=lambda r: (not r["date"], r["date"]))
	if order == SORT_TITLE:
		return sorted(rows, key=lambda r: _fold(r["title"]))
	if order == SORT_EVENT:
		return sorted(rows, key=lambda r: (not r["event"], r["event"][0] if r["event"] else 0))
	return list(rows)


def filter_rows(rows, kind, day):
	"""day: today as YYYY-MM-DD"""
	def wanted(row):
		show = row["media"] == "tv" and bool(SHOW_GENRES & set(row["genres"]))
		return {SHOW_MOVIES: row["media"] == K_MOVIE, SHOW_SERIES: row["media"] == "tv" and not show,
			SHOW_SHOWS: show, SHOW_COMING: row["date"] > day}.get(kind, True)
	return [r for r in rows if wanted(r)]


FAVOURITE_KEYS = ("id", K_TITLE, "name", K_ORIGINAL_TITLE, K_ORIGINAL_NAME, "original_language", K_RELEASE, K_FIRST_AIR,
	K_AVERAGE, K_VOTES, K_POSTER, K_BACKDROP, K_PROFILE, "known_for_department", K_OVERVIEW)


def favourite_item(item, media):
	"""The part of a search result or of the details that the list needs."""
	out = {k: item[k] for k in FAVOURITE_KEYS if item.get(k)}
	out[K_OVERVIEW] = (out.get(K_OVERVIEW) or "")[:1000]
	out["genre_ids"] = item.get("genre_ids") or [g.get("id") for g in item.get("genres") or []]
	out[K_MEDIA] = media
	if media == K_PERSON:
		out["known_for"] = [{"name": k.get(K_TITLE) or k.get("name")} for k in item.get("known_for") or []]
	return out


def result_label(row, labels):
	"""labels: dict media -> translated word (Movie/Series/Person)."""
	kind = labels.get(row["media"], row["media"])
	if row["media"] == K_PERSON and row.get("dept"):
		return f"{row['title']} ({kind}, {row['dept']})"
	return f"{row['title']} ({kind}, {row['year']})" if row["year"] else f"{row['title']} ({kind})"


# --------------------------------------------------------------------------
# certification
# --------------------------------------------------------------------------

def _movie_certifications(details):
	out = {}
	for country in (details.get("release_dates") or {}).get(K_RESULTS, []):
		dates = sorted(country.get("release_dates", []), key=lambda r: r.get("type", 9))
		certs = [r["certification"].strip() for r in dates if r.get("certification")]
		if certs:
			out[country.get(K_COUNTRY, "")] = certs[0]
	if not out:
		for country in (details.get("releases") or {}).get("countries", []):
			if country.get("certification"):
				out.setdefault(country.get(K_COUNTRY, ""), country["certification"].strip())
	return out


def certifications(details, movie=True):
	"""Return {COUNTRY: certification} from release_dates/releases/content_ratings."""
	if movie:
		return _movie_certifications(details)
	ratings = (details.get("content_ratings") or {}).get(K_RESULTS, [])
	return {c.get(K_COUNTRY, ""): c["rating"].strip() for c in ratings if c.get("rating")}


def _logo_for(country, value, exists):
	"""-> (logo, text) for one country certification, (None, None) if unknown."""
	if country == "DE":
		name = f"fsk_{value}"
	elif country == "AU":
		name = "aus_" + value.lower().replace(" ", "").replace("+", "")
	else:
		match = search(r'\d+', value)
		if match:
			age = int(match.group(0))
			name = f"age_{age}" if age else "fsk_0"
		elif value.upper() in ALL_AGES:
			name = "fsk_0"
		else:
			return None, f"{value}\n({country})"
	return (name, None) if exists(name) else (None, f"{value}\n({country})")


def certification_logo(certs, region, exists, origin=None):
	"""Decide which age logo to show. exists(name) -> bool tells if pic/<name>.png exists.
	Returns (logo_name or None, text or None)."""
	if not certs:
		return "fsk_100", None
	order = unique([region, "DE", "AU"])
	for country in order:
		if certs.get(country):
			return _logo_for(country, certs[country], exists)
	ages = sorted(int(m.group(0)) for m in (search(r'\d+', v) for v in certs.values()) if m)
	if ages and exists(f"age_{ages[len(ages) // 2]}"):
		return f"age_{ages[len(ages) // 2]}", None
	for country in (origin, "US", "GB"):
		if country and certs.get(country):
			return None, f"{certs[country]}\n({country})"
	country, value = next(iter(certs.items()))
	return None, f"{value}\n({country})"


# --------------------------------------------------------------------------
# details (movie / tv)
# --------------------------------------------------------------------------

def local_release_date(details, region):
	for country in (details.get("release_dates") or {}).get(K_RESULTS, []):
		if country.get(K_COUNTRY) == region:
			dates = sorted(country.get("release_dates", []), key=lambda r: (r.get("type", 9) != 3, r.get(K_RELEASE, "")))
			if dates:
				return dates[0].get(K_RELEASE, "")[:10]
	return ""


def watch_providers(details, region):
	"""-> (flatrate, rent_buy) provider name lists for the region."""
	data = (details.get("watch/providers") or {}).get(K_RESULTS, {}).get(region) or {}

	def names(*kinds):
		items = []
		for kind in kinds:
			items += data.get(kind, [])
		return unique(p.get(K_PROVIDER) for p in sorted(items, key=lambda p: p.get(K_PRIORITY, 99)))
	flat = names("flatrate", "free", "ads")
	other = [n for n in names("rent", "buy") if n not in flat]
	return flat, other


def keywords(details, limit=12):
	data = details.get("keywords") or {}
	items = data.get("keywords") or data.get(K_RESULTS) or []
	return [k.get("name") for k in items[:limit] if k.get("name")]


def parse_videos(videos):
	"""YouTube videos -> list of dicts sorted: trailers first, official first."""
	items = [v for v in videos if v.get("site") == "YouTube" and v.get("key")]
	items.sort(key=lambda v: (VIDEO_RANK.get(v.get("type"), 9), not v.get(K_OFFICIAL, False), v.get("published_at", "")))
	return [{
		"name": v.get("name", ""),
		"kind": v.get("type", ""),
		"lang": str(v.get(K_LANG) or "").upper(),
		"size": f"{v['size']}p" if v.get("size") else "",
		"official": bool(v.get(K_OFFICIAL)),
		"date": format_date((v.get("published_at") or "")[:10]),
		"url": f"{YOUTUBE_WATCH}{v['key']}",
		"key": v["key"],
		"thumb": "",
		"source": "youtube",
	} for v in items]


def trailers(details):
	return parse_videos((details.get("videos") or {}).get(K_RESULTS, []))


def top_cast(details, limit=7):
	credit_data = details.get("aggregate_credits") or details.get("credits") or {}
	return [parse_cast(c) for c in credit_data.get("cast", [])[:limit]]


def parse_cast(person):
	"""Cast member from credits or aggregate_credits."""
	role = person.get(K_CHARACTER) or ""
	episodes = person.get("total_episode_count") or 0
	if not role and person.get("roles"):
		role = join([r.get(K_CHARACTER) for r in person["roles"][:2]], " / ")
	return {"id": str(person.get("id", "")), "name": person.get("name", ""), "role": role,
		"profile": person.get(K_PROFILE), "episodes": episodes, "dept": person.get("known_for_department", "")}


def parse_crew(person):
	jobs = person.get("job") or join([j.get("job") for j in person.get("jobs", [])[:2]], " / ")
	return {"id": str(person.get("id", "")), "name": person.get("name", ""), "role": jobs,
		"profile": person.get(K_PROFILE), "episodes": person.get("total_episode_count") or 0,
		"dept": person.get(K_DEPARTMENT, "")}


def _common_details(data, region, labels):
	flat, other = watch_providers(data, region)
	rent = f"{labels.get(K_RENT_BUY, 'Rent/Buy')}: {join(other[:5])}" if other else ""
	return {
		"genre": join([g.get("name") for g in data.get("genres", [])]),
		"tagline": (data.get("tagline") or "").strip(),
		"overview": (data.get(K_OVERVIEW) or "").strip(),
		"imdb": (data.get("external_ids") or {}).get("imdb_id") or data.get("imdb_id") or "",
		"rating": f"{data.get(K_AVERAGE) or 0:.1f}" if data.get(K_VOTES) else "-",
		"votes": str(data.get(K_VOTES) or 0),
		"status": data.get(K_STATUS) or "",
		"original_title": data.get(K_ORIGINAL_TITLE) or data.get(K_ORIGINAL_NAME) or "",
		"languages": join([sl.get("english_name") or sl.get("name") for sl in data.get("spoken_languages", [])][:4]),
		"keywords": join(keywords(data)),
		"providers": join(flat[:6]) or rent,
		"trailers": trailers(data),
		"cast": top_cast(data),
		"certs": None,
		"origin": (data.get(K_ORIGIN) or [""])[0],
	}


def _movie_details(data, region, labels):
	crew = (data.get("credits") or {}).get("crew", [])
	money = []
	if format_money(data.get("budget")):
		money.append(f"{labels.get('budget', 'Budget')}: {format_money(data.get('budget'))}")
	if format_money(data.get("revenue")):
		money.append(f"{labels.get('revenue', 'Revenue')}: {format_money(data.get('revenue'))}")
	collection = data.get("belongs_to_collection") or {}
	return {
		"year": (data.get(K_RELEASE) or "")[:4],
		"date": format_date(local_release_date(data, region) or data.get(K_RELEASE)),
		"runtime": format_runtime(data.get("runtime")),
		"country": join([c.get(K_COUNTRY) for c in data.get("production_countries", [])], "/"),
		"director": join(unique(c.get("name") for c in crew if c.get("job") == K_DIRECTOR)),
		"author": join(unique(c.get("name") for c in crew if c.get("job") in ("Screenplay", "Writer", "Novel", "Story"))[:4]),
		"studio": join([s.get("name") for s in data.get("production_companies", [])][:4]),
		"collection": collection.get("name", "") if isinstance(collection, dict) else "",
		"extra": join(money, "  |  "),
		"seasons_text": "",
	}


def _episode_ref(episode):
	return f"S{episode.get(K_SEASON_NO, 0):02d}E{episode.get(K_EPISODE_NO, 0):02d} {format_date(episode.get(K_AIR_DATE))}"


def _tv_years(data):
	year = (data.get(K_FIRST_AIR) or "")[:4]
	last = (data.get("last_air_date") or "")[:4]
	if year and last and last != year:
		return f"{year}-{last}" if data.get(K_STATUS) in ("Ended", "Canceled") else f"{year}-"
	return year


def _tv_episode_info(data, labels):
	nxt, lst = data.get("next_episode_to_air"), data.get("last_episode_to_air")
	if nxt:
		return f"{labels.get('next_episode', 'Next episode')}: {_episode_ref(nxt)}"
	if lst:
		return f"{labels.get('last_episode', 'Last episode')}: {_episode_ref(lst)}"
	return ""


def _tv_seasons_text(data, labels):
	seasons = []
	for season in data.get("seasons", []):
		if season.get(K_SEASON_NO, 0) >= 1:
			month = str(season.get(K_AIR_DATE) or "")[:7]
			month = f" ({month})" if month else ""
			seasons.append(f"{labels.get('season', 'Season')} {season[K_SEASON_NO]} / {season.get('episode_count', 0)}{month}")
	return "\n".join(seasons)


def _tv_details(data, labels):
	crew = (data.get("credits") or {}).get("crew", [])
	run = data.get("episode_run_time") or []
	run_text = f" | {run[0]} min" if run else ""
	return {
		"year": _tv_years(data),
		"date": format_date(data.get(K_FIRST_AIR)),
		"runtime": f"{data.get('number_of_seasons') or 0} {labels.get('seasons', 'Seasons')} / "
			f"{data.get('number_of_episodes') or 0} {labels.get(K_EPISODES, 'Episodes')}{run_text}",
		"country": join(data.get(K_ORIGIN, []), "/"),
		"director": join([c.get("name") for c in data.get("created_by", [])]),
		"author": join(unique(c.get("name") for c in crew if c.get(K_DEPARTMENT) == K_WRITING)[:4]),
		"studio": join([n.get("name") for n in data.get("networks", [])][:4]),
		"collection": "",
		"extra": _tv_episode_info(data, labels),
		"seasons_text": _tv_seasons_text(data, labels),
	}


def parse_details(data, movie, region, labels):
	"""Build every value shown on the detail screen. labels: translated strings."""
	info = _common_details(data, region, labels)
	info.update(_movie_details(data, region, labels) if movie else _tv_details(data, labels))
	credit_data = data.get("credits") or {}
	info["cast_text"] = "\n".join(f"{c['name']} ({c[K_CHARACTER]})" if c.get(K_CHARACTER) else c.get("name", "") for c in credit_data.get("cast", []))
	info["crew_text"] = "\n".join(f"{c.get('name')} ({c.get('job')})" for c in credit_data.get("crew", []))
	info["certs"] = certifications(data, movie)
	return info


def episode_info(episode, labels):
	"""Text block for one episode in the season screen."""
	head = []
	if episode.get(K_AIR_DATE):
		head.append(f"{labels.get('aired', 'Aired')}: {format_date(episode[K_AIR_DATE])}")
	if episode.get("runtime"):
		head.append(format_runtime(episode["runtime"]))
	if episode.get(K_VOTES):
		head.append(f"{labels.get('rating', 'Rating')}: {format_vote(episode)} ({episode[K_VOTES]})")
	crew = episode.get("crew", [])
	lines = [join(head, "  |  ")]
	directors = unique(c.get("name") for c in crew if c.get("job") == K_DIRECTOR)
	writers = unique(c.get("name") for c in crew if c.get(K_DEPARTMENT) == K_WRITING)
	guests = [g.get("name") for g in episode.get("guest_stars", [])[:6]]
	for key, default, values in (("director", K_DIRECTOR, directors), ("author", "Author", writers), ("guests", "Guest stars", guests)):
		if values:
			lines.append(f"{labels.get(key, default)}: {join(values)}")
	return "\n".join(x for x in lines if x)


def parse_images(data, limit=80):
	"""images endpoint -> {'backdrops': [...], 'posters': [...], 'logos': [...]}"""
	out = {}
	for kind in ("backdrops", "posters", "logos"):
		items = sorted(data.get(kind, []), key=lambda i: (-(i.get(K_AVERAGE) or 0), -(i.get("width") or 0)))
		out[kind] = [{"path": i.get("file_path"), "width": i.get("width") or 0, "height": i.get("height") or 0,
			"lang": str(i.get(K_LANG) or "").upper(), "vote": i.get(K_AVERAGE) or 0} for i in items[:limit] if i.get("file_path")]
	return out


def subtitle_titles(title, year, movie, file_name=""):
	"""Search titles for SubsSupport: "Alien (1979)", "Series S01E02" (from the file name), then the file name."""
	episode = search(r"S(\d{1,2})[ ._-]?E(\d{1,3})", file_name, flags=I)
	if movie:
		first = f"{title} ({year})" if year else title
	else:
		first = f"{title} S{int(episode.group(1)):02d}E{int(episode.group(2)):02d}" if episode else title
	return unique([first, title, clean_end(file_name)])


def title_logo(details, language):
	"""Path of the best title logo: in the language of the plugin, else the English one. PNG only."""
	logos = [i for i in (details.get("images") or {}).get("logos") or [] if str(i.get("file_path") or "").endswith(".png")]
	for wanted in (language, "en"):
		found = [i for i in logos if i.get(K_LANG) == wanted]
		if found:
			return max(found, key=lambda i: (i.get(K_AVERAGE) or 0, i.get("width") or 0))["file_path"]
	return ""


def parse_review(review):
	details = review.get("author_details") or {}
	rating = details.get("rating")
	return {
		"author": review.get("author") or details.get("username") or "",
		"rating": f"{int(rating)}/10" if rating else "",
		"date": format_date((review.get("created_at") or "")[:10]),
		"avatar": avatar_url(details.get("avatar_path")),
		"content": strip_html(review.get("content", "")).strip(),
	}


def person_facts(person, labels, today):
	"""Short fact lines for a person (cast card / person screen)."""
	facts = []
	birthday, deathday = person.get("birthday") or "", person.get("deathday") or ""
	age = age_from(birthday, deathday, today) if birthday else None
	if birthday:
		facts.append(f"{labels.get('born', 'Born')}: {format_date(birthday)}{f' ({age})' if age is not None and not deathday else ''}")
	if person.get("place_of_birth"):
		facts.append(f"{labels.get('birthplace', 'Birthplace')}: {person['place_of_birth']}")
	if deathday:
		facts.append(f"{labels.get('died', 'Died')}: {format_date(deathday)}{f' ({age})' if age is not None else ''}")
	if person.get("known_for_department"):
		facts.append(f"{labels.get('known_for', 'Known for')}: {person['known_for_department']}")
	imdb = (person.get("external_ids") or {}).get("imdb_id") or person.get("imdb_id")
	if imdb:
		facts.append(f"IMDb: {imdb}")
	return facts


def person_stats(person, today):
	"""today: YYYY-MM-DD -> (first year, last year, movies, series) of the released work in front of and behind the camera.
	Talk shows and archive pictures do not count, else every star has a hundred series."""
	jobs = person.get("combined_credits") or {}
	works = {}
	for item in (jobs.get("cast") or []) + (jobs.get("crew") or []):
		date = item.get(K_RELEASE) or item.get("first_credit_air_date") or item.get(K_FIRST_AIR) or ""
		guest = search(r"^(?:self|himself|herself|themselves)\b|archive footage", item.get(K_CHARACTER) or "", flags=I)
		if item.get("id") and date and date <= today and not guest and not {10763, 10767} & set(item.get("genre_ids") or []):
			key = (item.get(K_MEDIA), item["id"])
			works[key] = min(date, works.get(key, date))
	born, died = (person.get("birthday") or "")[:4], (person.get("deathday") or "")[:4]
	years = [x[:4] for x in works.values() if x[:4] > born and (not died or x[:4] <= died)]
	movies = [x[0] for x in works].count(K_MOVIE)
	return min(years, default=""), max(years, default=""), movies, len(works) - movies


def person_credits(person, episodes_label):
	"""Combined credits sorted newest first -> list of (label, raw_item)."""
	out = []
	for item in (person.get("combined_credits") or {}).get("cast", []):
		if item.get(K_MEDIA) == K_MOVIE:
			date = item.get(K_RELEASE) or UNKNOWN_DATE
			extra = [item.get(K_CHARACTER)]
		else:
			date = item.get("first_credit_air_date") or item.get(K_FIRST_AIR) or UNKNOWN_DATE
			count = item.get("episode_count") or 0
			extra = [item.get(K_CHARACTER), episodes_label(count) if count else ""]
		extra = join(extra, "; ")
		title = item.get(K_TITLE) or item.get("name") or ""
		out.append((date, f"{date[:4]}  {title}{f' ({extra})' if extra else ''}", item))
	out.sort(key=lambda x: x[0], reverse=True)
	return [(label, item) for _date, label, item in out]


# --------------------------------------------------------------------------
# IMDb videos (direct HLS/MP4 from IMDb's CDN: play without yt-dlp)
# --------------------------------------------------------------------------

IMDB_GRAPHQL = "https://caching.graphql.imdb.com/"
IMDB_VIDEO_NODE = """id
            name { value }
            description { value }
            contentType { displayName { value } }
            runtime { value }
            playbackURLs { url }%s"""


def imdb_video_queries(imdb_id):
	"""Queries tried in turn (IMDb's public GraphQL rejects some arguments now and then)."""
	quoted = '"%s"' % imdb_id.replace('"', '')
	variants = (("(first: 30)", "\n            thumbnail { url }"), ("", "\n            thumbnail { url }"), ("", ""))
	return ["query { title(id: %s) { primaryVideos%s { edges { node { %s } } } } }" % (quoted, args, IMDB_VIDEO_NODE % extra)
		for args, extra in variants]


def single_stream(info):
	"""yt-dlp info (-j) -> {"url", "user_agent"} of a single (audio+video) stream, or None.
	The stream is signed for the player client that resolved it: the player must send its User-Agent."""
	if not info:
		return None
	for fmt in [info] + list(reversed(info.get("requested_formats") or [])):
		if fmt.get("url") and fmt.get("acodec") != "none" and fmt.get("vcodec") != "none":
			headers = fmt.get("http_headers") or info.get("http_headers") or {}
			return {"url": fmt["url"], "user_agent": headers.get("User-Agent", "")}
	return None


def best_hls_variant(master, master_url, max_height=720):
	"""HLS master playlist -> url of the variant with the highest bandwidth up to max_height, or None.
	The player starts a master playlist with its lowest variant (320x180 at IMDb) and switching
	up later can freeze the picture: a fixed variant plays in full quality from the start.
	720p: IMDb's 1080p variants are H.264 level 5.2, receivers play only their sound."""
	best = None
	lines = [line.strip() for line in master.splitlines()]
	for index, line in enumerate(lines[:-1]):
		if not line.startswith("#EXT-X-STREAM-INF:"):
			continue
		uri = lines[index + 1]
		bandwidth = search(r"[:,]BANDWIDTH=(\d+)", line)
		height = search(r"RESOLUTION=\d+x(\d+)", line)
		if not uri or uri.startswith("#") or not bandwidth or (height and int(height.group(1)) > max_height):
			continue
		if best is None or int(bandwidth.group(1)) > best[0]:
			best = (int(bandwidth.group(1)), uri)
	if not best:
		return None
	url = urljoin(master_url, best[1])
	if "?" not in best[1] and "?" in master_url:  # signed master url: keep the signature
		url = f"{url}?{master_url.split('?', 1)[1]}"
	return url


def stream_rank(url):
	"""HLS first, then MP4, then anything else."""
	if ".m3u8" in url:
		return 1
	return 2 if ".mp4" in url else 3


def _value(node, *keys):
	for key in keys:
		node = (node or {}).get(key) if isinstance(node, dict) else None
	return node


def parse_imdb_videos(data):
	"""GraphQL answer -> video dicts (same shape as parse_videos, source 'imdb')."""
	videos = []
	for edge in _value(data, "title", "primaryVideos", "edges") or []:
		node = edge.get("node") or {}
		urls = [v["url"] for v in node.get("playbackURLs") or [] if v.get("url")]
		if not urls:
			continue
		kind = _value(node, "contentType", "displayName", "value") or K_TRAILER
		runtime = _value(node, "runtime", "value") or 0
		videos.append({
			"name": _value(node, "name", "value") or kind,
			"kind": kind,
			"lang": "",
			"size": f"{runtime // 60}:{runtime % 60:02d}" if runtime else "",
			"official": True,
			"date": "",
			"url": min(urls, key=stream_rank),
			"key": node.get("id") or "",
			"thumb": _value(node, "thumbnail", "url") or "",
			"source": "imdb",
		})
	videos.sort(key=lambda v: VIDEO_RANK.get(v["kind"], 9))
	return videos
