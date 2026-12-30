# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - pure data helpers (no enigma2 imports, unit-testable)
# This plugin is free software, you are allowed to modify it
# (if you keep the license), but you are not allowed to distribute/
# publish it without source code (this version and your modifications).
#######################################################################

from re import I, compile as reCompile, escape, findall, search, sub
from unicodedata import combining, normalize
from urllib.parse import urljoin


class Key:
	"""Names of the values in the answers of TMDB"""
	RESULTS = "results"
	RELEASE = "release_date"
	FIRST_AIR = "first_air_date"
	AIR_DATE = "air_date"
	COUNTRY = "iso_3166_1"
	LANG = "iso_639_1"
	CHARACTER = "character"
	DEPARTMENT = "department"
	PRIORITY = "display_priority"
	PROVIDER = "provider_name"
	PROFILE = "profile_path"
	POSTER = "poster_path"
	BACKDROP = "backdrop_path"
	ORIGIN = "origin_country"
	OVERVIEW = "overview"
	VOTES = "vote_count"
	AVERAGE = "vote_average"
	SEASON_NO = "season_number"
	EPISODE_NO = "episode_number"
	DIRECTOR = "Director"
	WRITING = "Writing"
	OFFICIAL = "official"
	TRAILER = "Trailer"
	MEDIA = "media_type"
	TITLE = "title"
	ORIGINAL_TITLE = "original_title"
	ORIGINAL_NAME = "original_name"
	STATUS = "status"
	RENT_BUY = "rent_buy"
	EPISODES = "episodes"


class Media:
	"""Kinds of the entries, as TMDB names them"""
	MOVIE = "movie"
	TV = "tv"
	PERSON = "person"


class FormatHelper:
	"""Texts, numbers, dates and picture addresses"""
	IMAGE_BASE = "https://image.tmdb.org/t/p/"
	UNKNOWN_DATE = "????-??-??"

	def imageSize(self, quality, landscape=False):
		"""Smallest picture size of TMDB that is large enough for a quality like "500x750"."""
		if quality == "original":
			return quality
		width = int(quality.split("x", 1)[0])
		return next((f"w{x}" for x in ((300, 780, 1280) if landscape else (185, 342, 500, 780)) if x >= width), "original")

	def imageUrl(self, path, size="w500"):
		if not path or str(path) == "None":
			return ""
		path = str(path)
		return f"{self.IMAGE_BASE}{size}{path if path.startswith('/') else '/' + path}"

	def avatarUrl(self, path, size=185):
		if not path or str(path) == "None":
			return ""
		path = str(path)
		if path.startswith("/http"):  # gravatar style avatar
			return path[1:]
		return f"{self.IMAGE_BASE}w{size}_and_h{size}_face{path}"

	def joinText(self, items, sep=", "):
		return sep.join(str(x) for x in items if x)

	def unique(self, items):
		return list(dict.fromkeys(x for x in items if x))

	def formatRuntime(self, minutes):
		try:
			minutes = int(minutes)
		except (TypeError, ValueError):
			return ""
		if minutes <= 0:
			return ""
		hours, mins = divmod(minutes, 60)
		return f"{minutes} min ({hours}h {mins:02d}m)" if hours else f"{minutes} min"

	def formatMoney(self, value):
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

	def formatDate(self, date):
		"""YYYY-MM-DD -> DD.MM.YYYY (keeps partial dates)."""
		if not date:
			return ""
		parts = str(date)[:10].split("-")
		if len(parts) == 3:
			return f"{parts[2]}.{parts[1]}.{parts[0]}"
		return str(date)

	def formatVote(self, item):
		votes = item.get(Key.VOTES) or 0
		return f"{item.get(Key.AVERAGE, 0):.1f}" if votes else ""

	def ageFrom(self, birthday, deathday=None, today=None):
		"""Age in years from YYYY-MM-DD strings; today=(y, m, d)."""
		try:
			born = [int(x) for x in birthday[:10].split("-")]
			end = [int(x) for x in deathday[:10].split("-")] if deathday else list(today)
		except (TypeError, ValueError, AttributeError):
			return None
		if len(born) != 3 or len(end) != 3:  # only the year is known
			return None
		return end[0] - born[0] - (end[1:] < born[1:])

	def stripHtml(self, text):
		return sub(r'<[^<>]{0,200}>', '', text or "")


formatHelper = FormatHelper()


class IgnoredWords:
	"""Words and phrases of the setting "Ignored words", they are removed from a title before the search."""

	def __init__(self):
		self.setting = ""
		self.pattern = None

	def update(self, setting):
		"""setting: separated by commas"""
		if setting != self.setting:
			words = sorted({x.strip() for x in setting.split(",")} - {""}, key=len, reverse=True)  # "TV series" before "TV"
			self.pattern = reCompile(rf"(?<!\w)(?:{'|'.join(escape(x) for x in words)})(?!\w)", I) if words else None
			self.setting = setting

	def remove(self, text):
		return self.pattern.sub(" ", text) if self.pattern else text


ignoredWords = IgnoredWords()


class TitleHelper:
	"""Clean and compare titles"""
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
	EPISODE_NAME = r"(?:^|[^a-z0-9])(?:s\d{1,2}[ ._-]*e\d{1,4}|\d{1,2}x\d{2,3})(?!\d)"  # "S01E02", "1x02"
	SEASON_FOLDER = r"^(?:staffel|season|stagione|saison|temporada|kausi|seizoen|sezon|s)[ ._-]*\d{1,2}$"

	def unlessEmpty(self, new, old):
		"""A title that consists of ignored words only is kept."""
		return new if any(x.isalnum() for x in new) else old

	def cleanEnd(self, text):
		low = text.lower()
		for ext in self.VIDEO_EXT:
			if low.endswith(ext):
				return text[:-len(ext)]
		return text

	def stripPrefixes(self, words):
		while words and " ".join(words[:2]).lower() in self.EPG_PREFIXES:
			words = words[2:]
		while words and words[0].lower() in self.EPG_PREFIXES:
			words = words[1:]
		return words

	def cleanText(self, text):
		"""Turn an EPG title / recording file name into a search string."""
		text = self.cleanEnd(str(text or ""))
		text = sub(r'^\d{8} \d{4} - [^-]+ - ', '', text)  # enigma2 recording "YYYYMMDD HHMM - Channel - Title"
		text = self.unlessEmpty(ignoredWords.remove(text), text).strip()
		text = self.unlessEmpty(sub(self.CYRILLIC_PREFIX, '', text, flags=I), text)
		for word in self.CUTLIST:  # release tags only between separators: "The Complete Guide" keeps "Complete"
			text = sub(r'[-_.+]' + word + r'(?=[-_.+]|$)', '+', text, flags=I)
		# a year only in file name style ("Alien.1979.1080p", "Alien (1979)"): "Blade Runner 2049" keeps its number
		text = sub(r'(?:[._](?:19|20)\d\d|\((?:19|20)\d\d\))$', '', text.rstrip('-_.+ '))
		text = text.replace('.', ' ').replace('_', ' ').replace('+', ' ')
		text = text.replace(' - ', ' ')
		for junk in self.EPG_JUNK:
			text = text.replace(junk, "")
		text = sub(r'\[[^\]]*\]', ' ', text)  # [HD], [Sub-ITA] ...
		text = " ".join(self.stripPrefixes(text.split()))
		match = search(r'S\d+E\d+', text, flags=I)
		if match:
			text = text[:match.start()]
		text = sub(r'\(\d{1,4}(?:/\d{1,3})?\)$', '', text.rstrip()).rstrip()  # "series name (234)", "film (1/3)"
		return text.strip(" -")

	def extractYear(self, text):
		"""Year hint from an event/file name, e.g. 'Alien (1979)' or 'Alien.1979.1080p'."""
		text = sub(r'^\d{8} \d{4} - ', '', str(text or ""))  # recording "YYYYMMDD HHMM - ": 2015 is 20:15, not a year
		years = findall(r'(?:^|[\s.(\[_-])((?:19|20)\d\d)(?=[\s.)\]_-]|$)', text)
		return int(years[-1]) if years else None  # the last one: "Blade.Runner.2049.2017" is 2017

	def fold(self, text):
		"""Lower case without accents: "Straße" -> "strasse", "Köln" -> "koln"."""
		return "".join(x for x in normalize("NFKD", str(text or "")) if not combining(x)).lower().replace("ß", "ss")

	def titleKeys(self, text):
		"""Forms of a title to compare: without accents, signs and spaces, and with "ae" for "ä" read as such."""
		key = "".join(x for x in self.fold(text) if x.isalnum())
		return {key, sub(r"([aou])e", r"\1", key)} - {""}

	def sameTitle(self, first, second):
		return bool(self.titleKeys(first) & self.titleKeys(second))

	def searchVariants(self, text):
		"""Other spellings for a search without results. TMDB ignores accents ("Lowenzahn" finds "Löwenzahn"),
		but it does not know "Loewenzahn", and "Berg-Doktor" does not find "Bergdoktor"."""
		joined = sub(r"(?<=\w)[-\u2010-\u2015](?=\w)", "", text)
		spaced = " ".join(sub(r"[^\w\s]", " ", text).split())
		variants = [joined, spaced]
		variants += [sub(r"([aouAOU])e", r"\1", x) for x in (text, joined)]
		return [x for x in formatHelper.unique(variants) if x != text]

	def itemTitles(self, item):
		return [item[x] for x in (Key.TITLE, "name", Key.ORIGINAL_TITLE, Key.ORIGINAL_NAME) if item.get(x)]

	def exactMatches(self, results, query, year=None, media=None):
		"""Movies and series with exactly this title; year: +-1, the channels and TMDB can differ."""
		found = []
		for item in results or []:
			if item.get(Key.MEDIA) not in (Media.MOVIE, Media.TV) or (media and item[Key.MEDIA] != media):
				continue
			if not any(self.sameTitle(x, query) for x in self.itemTitles(item)):
				continue
			date = resultHelper.itemDate(item)[:4]
			# a series runs for years: the year of an event is the one of the episode
			if year and item[Key.MEDIA] == Media.MOVIE and not (date.isdigit() and abs(int(date) - year) <= 1):
				continue
			found.append(item)
		return found

	def videoFacts(self, stem, folder, parent, title="", description=""):
		"""stem: file name without its extension, folder / parent: names of the folders above it, title / description: from the .meta file
		-> {"keys": forms of the titles it can have, "episode": bool, "film": bool, "year": int or None}"""
		name = title or stem
		found = search(self.EPISODE_NAME, stem, flags=I)
		season = search(self.SEASON_FOLDER, folder.strip(), flags=I)
		names = [name, self.cleanText(name)]
		if found:
			names.append(self.cleanText(stem[:found.start()]))
		if season or (found and not self.cleanText(stem[:found.start()])):  # "Dark/Staffel 1/01 - Title", "Dark/S01E01"
			names.append(self.cleanText(parent if season else folder))
		head = search(r"^(.+?)(?::\s| - | \u2013 )", name)
		if title and head:  # "Tatort: Borowski und ..." is an episode of "Tatort"
			names.append(head.group(1))
		exact = set().union(*(self.titleKeys(x) for x in names[:2]))
		return {
			"keys": set().union(*(self.titleKeys(x) for x in names)),
			"exact": exact,
			"episode": bool(found or season or eventHelper.isEpisode(description) or search(eventHelper.SERIES_WORDS, description, flags=I)),
			"film": bool(search(eventHelper.FILM_WORDS, description, flags=I)),
			"year": self.extractYear(stem) or eventHelper.epgYear(description),
		}

	def videoIs(self, facts, media, year, names=()):
		"""Can this file be the movie or an episode of the series? year: of the title as text. The title itself was compared before."""
		year = int(year) if str(year).isdigit() else None
		made = facts["year"]
		if media == Media.MOVIE:
			wanted = set().union(*(self.titleKeys(x) for x in names))
			return not facts["episode"] and bool(wanted & facts["exact"]) and not (made and year and abs(made - year) > 1)
		return media == Media.TV and not facts["film"] and (facts["episode"] or not (made and year and made < year - 1))


titleHelper = TitleHelper()


class EventHelper:
	"""Events of the EPG"""
	# production year in an EPG text: "USA 1999", "D/F 2003", "Deutschland, 2019", "USA | 1999" (also with the box
	# character U+2551 of EPG imports) or "Produktionsjahr: 1999". A bare number is no year of the film
	# ("in Paris 1944"), so a country has to stand in front of it.
	EPG_COUNTRIES = ("USA|US|UK|GB|DDR|BRD|D|DE|A|AT|CH|F|FR|I|IT|E|ES|CDN|CA|AUS|AU|NZ|J|JP|S|SE|N|NO|DK|FIN|FI|NL|B|BE|PL|CZ|H|HU|IRL|IE|"
		"Deutschland|(?:West|Ost)deutschland|Österreich|Schweiz|Frankreich|Italien|Spanien|Portugal|Großbritannien|England|Irland|Schottland|"
		"Kanada|Australien|Neuseeland|Japan|China|Hongkong|Südkorea|Korea|Indien|Schweden|Norwegen|Dänemark|Finnland|Island|Niederlande|"
		"Belgien|Luxemburg|Polen|Tschechien|Tschechoslowakei|Slowakei|Ungarn|Rumänien|Bulgarien|Kroatien|Serbien|Jugoslawien|Griechenland|"
		"Türkei|Russland|Sowjetunion|UdSSR|Ukraine|Israel|Südafrika|Brasilien|Argentinien|Mexiko|Thailand|"
		"Germany|Austria|Switzerland|France|Italy|Italia|Spain|España|Canada|Australia|Ireland|Sweden|Norway|Denmark|Finland|Netherlands|"
		"Belgium|Poland|Polska|Hungary|Russia|Greece|Turkey|India|Mexico|Brazil|Francia|Germania|Suomi|Ruotsi|Yhdysvallat|Nederland")
	EPG_YEAR = r"((?:19|20)\d\d)(?!\d)"
	EPG_YEAR_PATTERNS = (
		r"\b(?:Produktionsjahr|Production year|Jahr|Year|Anno|Rok|Vuosi)\s*:\s*" + EPG_YEAR,
		r"\u2551\s*" + EPG_YEAR,
		r"(?<![\w-])(?:" + EPG_COUNTRIES + r")\.?[\s,|(\u2551]{1,4}" + EPG_YEAR,
	)
	FILM_SECONDS = 70 * 60  # shorter events are hardly ever films
	FILM_WORDS = r"^\W*(?:spielfilm|fernsehfilm|kinofilm|tv-film|feature film|movie|film)\b"
	SERIES_WORDS = r"^\W*(?:fernsehserie|tv-serie|krimiserie|comedyserie|serie|series|sitcom|telenovela)\b"

	def isEpisode(self, text, duration=0):
		"""Event of a series: its year is the one of the episode, not the start of the series. duration: seconds, 0 = unknown."""
		return 0 < duration < self.FILM_SECONDS or bool(search(r"\bS\d{1,2}\s?/?\s?E\d{1,3}\b|\b\d{1,2}\.\s?Staffel|\bStaffel \d|\bFolge \d|\bSeason \d|\bEpisode \d", text or "", flags=I))

	def epgYear(self, text):
		"""Production year from the description of an event, None without one."""
		if self.isEpisode(text):
			return None
		for pattern in self.EPG_YEAR_PATTERNS:
			match = search(pattern, text or "")
			if match:
				return int(match.group(1))
		return None

	def eventIs(self, names, movie, year, title, short, extended, duration):
		"""Is this event a broadcast of the movie or series? names: its titles, year: of the movie, duration: seconds."""
		short = short or ""
		keys = set().union(*(titleHelper.titleKeys(x) for x in names))
		wanted = bool(titleHelper.titleKeys(titleHelper.cleanText(title)) & keys or titleHelper.titleKeys(title) & keys)
		if not wanted and not movie:  # "Tatort: Borowski und ..." is a broadcast of "Tatort"
			head = search(r"^(.+?)(?::\s| - | \u2013 )", title or "")
			wanted = bool(head and titleHelper.titleKeys(head.group(1)) & keys)
		if not wanted:
			return False
		if not movie:
			return not search(self.FILM_WORDS, short, flags=I)
		text = f"{short}\n{extended or ''}"
		if search(self.SERIES_WORDS, short, flags=I) or self.isEpisode(text) or 0 < duration < 40 * 60:
			return False
		made = self.epgYear(text)
		return not (made and year and abs(made - year) > 1)

	def serviceKey(self, ref):
		"""The same channel as DVB service and as IPTV entry: compared by service, transponder, network and namespace."""
		parts = ref.split(":")
		ids = parts[3:7]
		return ":".join(x.upper() for x in ids) if len(ids) == 4 and ids[0] not in ("", "0") else ref


eventHelper = EventHelper()


class EitHelper:
	"""EIT file: description of a recording or movie file, read by the movie list of enigma2"""
	EIT_HEADER = 12
	EIT_TEXT = 248  # bytes per descriptor text, its length is one byte

	def utf8Cut(self, text, limit):
		"""UTF-8 bytes of text, cut to limit without breaking a character."""
		return (text or "").encode("utf-8")[:limit].decode("utf-8", "ignore").encode("utf-8")

	def bcd(self, value):
		return value // 10 << 4 | value % 10

	def eitTiming(self, startDay, startTime, duration):
		"""Bytes 2-9 of an event: days since 1970-01-01 and (h, m, s), both UTC, duration in seconds."""
		minutes, seconds = divmod(max(0, min(int(duration or 0), 359999)), 60)
		hours, minutes = divmod(minutes, 60)
		day = max(0, min(startDay + 40587, 0xffff))  # modified julian date
		return day.to_bytes(2, "big") + bytes(self.bcd(x) for x in (*startTime, hours, minutes, seconds))

	def buildEit(self, title, short, extended, timing, eventId=0):
		"""One DVB event (EN 300 468) with a short and up to 16 extended event descriptors, texts in UTF-8."""
		name = self.utf8Cut(title, self.EIT_TEXT)
		text = self.utf8Cut(short, self.EIT_TEXT - len(name))
		body = b"und" + bytes((len(name) + 1, 0x15)) + name + bytes((len(text) + 1, 0x15)) + text
		loop = bytes((0x4d, len(body))) + body
		rest = (extended or "").encode("utf-8")
		parts = []
		room = 4095 - len(loop)  # the length of the descriptor loop has 12 bits
		while rest and len(parts) < 16 and room > 13:
			part = self.utf8Cut(rest.decode("utf-8"), min(self.EIT_TEXT, room - 9))
			parts.append(part)
			rest = rest[len(part):]
			room -= len(part) + 9
		for number, part in enumerate(parts):
			body = bytes((number << 4 | len(parts) - 1,)) + b"und" + bytes((0, len(part) + 1, 0x15)) + part
			loop += bytes((0x4e, len(body))) + body
		return eventId.to_bytes(2, "big") + timing + len(loop).to_bytes(2, "big") + loop

	def eitTexts(self, info, labels):
		"""-> (short, extended) text of the EIT file from parseDetails()."""
		made = " ".join(x for x in (info["country"], info["year"][:4]) if x)
		short = formatHelper.joinText([info["genre"], made])
		facts = [info["tagline"], info["overview"], formatHelper.joinText([info["runtime"], f"{labels['rating']}: {info['rating']} ({info['votes']})" if info["rating"] != "-" else ""], " | ")]
		facts += [f"{labels[x]}: {info[x]}" for x in ("director", "author") if info[x]]
		facts.append("\n".join(f"{x['name']} ({x['role']})" if x["role"] else x["name"] for x in info["cast"]))
		return short, "\n\n".join(x for x in facts if x)


eitHelper = EitHelper()


class ResultHelper:
	"""Rows of the lists"""
	# genres of a series that are no fiction: news, reality, talk
	SHOW_GENRES = {10763, 10764, 10767}
	SORT_RATING, SORT_NEW, SORT_OLD, SORT_TITLE, SORT_EVENT = "rating", "new", "old", "title", "event"
	SHOW_MOVIES, SHOW_SERIES, SHOW_SHOWS, SHOW_COMING = "movies", "series", "shows", "coming"
	FAVOURITE_KEYS = ("id", Key.TITLE, "name", Key.ORIGINAL_TITLE, Key.ORIGINAL_NAME, "original_language", Key.RELEASE, Key.FIRST_AIR,
		Key.AVERAGE, Key.VOTES, Key.POSTER, Key.BACKDROP, Key.PROFILE, "known_for_department", Key.OVERVIEW)

	def itemDate(self, item):
		return item.get(Key.RELEASE) or item.get(Key.FIRST_AIR) or ""

	def resultScore(self, item, query, year):
		score = 0
		titles = [str(item.get(x, "")).lower() for x in (Key.TITLE, "name", Key.ORIGINAL_TITLE, Key.ORIGINAL_NAME)]
		if query and query in titles:
			score -= 10
		date = self.itemDate(item)[:4]
		if year and date.isdigit():
			diff = abs(int(date) - year)
			score -= {0: 20, 1: 5}.get(diff, 0)
		if item.get(Key.MEDIA) == Media.PERSON:
			score += 3
		return score

	def sortResults(self, results, query="", year=None):
		"""Stable re-ranking: exact title match and matching year first."""
		query = (query or "").strip().lower()
		return sorted(results, key=lambda item: self.resultScore(item, query, year))

	def parseSearchResult(self, item, defaultMedia=Media.MOVIE):
		"""One row of a search/list result -> dict used by the result screen."""
		media = item.get(Key.MEDIA) or defaultMedia
		date = self.itemDate(item)
		title = item.get(Key.TITLE) or item.get("name") or ""
		if media == Media.PERSON:
			cover = item.get(Key.PROFILE)
			known = [x.get(Key.TITLE) or x.get("name") for x in item.get("known_for", []) if isinstance(x, dict)]
			overview = formatHelper.joinText(known[:5])
			dept = item.get("known_for_department", "")
		else:
			cover = item.get(Key.POSTER)
			overview = (item.get(Key.OVERVIEW) or "").strip()
			dept = ""
		votes = item.get(Key.VOTES) or 0
		return {
			"id": str(item.get("id", "")),
			"media": media,
			"title": title,
			"year": date[:4],
			"date": date,
			"otitle": item.get(Key.ORIGINAL_TITLE) or item.get(Key.ORIGINAL_NAME) or title,
			"lang": str(item.get("original_language", "-")).upper(),
			"rating": f"{item.get(Key.AVERAGE, 0):.1f} ({votes})" if votes else "-",
			"vote": formatHelper.formatVote(item),
			"overview": overview,
			"cover": cover,
			"backdrop": item.get(Key.BACKDROP),
			"dept": dept,
			"votes": votes,
			"average": item.get(Key.AVERAGE) or 0,
			"genres": item.get("genre_ids") or [],
			"event": item.get("event"),  # (begin, channel) of the next broadcast
			"raw": item,
		}

	def sortRows(self, rows, order):
		"""Rows in another order; the ones without the value (no votes, no date, no broadcast) come last."""
		if order == self.SORT_RATING:  # a 10.0 of two votes is no top title
			return sorted(rows, key=lambda r: (r["votes"] < 10, -r["average"]))
		if order == self.SORT_NEW:
			return sorted(rows, key=lambda r: r["date"], reverse=True)
		if order == self.SORT_OLD:
			return sorted(rows, key=lambda r: (not r["date"], r["date"]))
		if order == self.SORT_TITLE:
			return sorted(rows, key=lambda r: titleHelper.fold(r["title"]))
		if order == self.SORT_EVENT:
			return sorted(rows, key=lambda r: (not r["event"], r["event"][0] if r["event"] else 0))
		return list(rows)

	def filterRows(self, rows, kind, day):
		"""day: today as YYYY-MM-DD"""
		def wanted(row):
			show = row["media"] == Media.TV and bool(self.SHOW_GENRES & set(row["genres"]))
			return {self.SHOW_MOVIES: row["media"] == Media.MOVIE, self.SHOW_SERIES: row["media"] == Media.TV and not show,
				self.SHOW_SHOWS: show, self.SHOW_COMING: row["date"] > day}.get(kind, True)
		return [x for x in rows if wanted(x)]

	def favouriteItem(self, item, media):
		"""The part of a search result or of the details that the list needs."""
		out = {x: item[x] for x in self.FAVOURITE_KEYS if item.get(x)}
		out[Key.OVERVIEW] = (out.get(Key.OVERVIEW) or "")[:1000]
		out["genre_ids"] = item.get("genre_ids") or [x.get("id") for x in item.get("genres") or []]
		out[Key.MEDIA] = media
		if media == Media.PERSON:
			out["known_for"] = [{"name": x.get(Key.TITLE) or x.get("name")} for x in item.get("known_for") or []]
		return out

	def resultLabel(self, row, labels):
		"""labels: dict media -> translated word (Movie/Series/Person)."""
		kind = labels.get(row["media"], row["media"])
		if row["media"] == Media.PERSON and row.get("dept"):
			return f"{row['title']} ({kind}, {row['dept']})"
		return f"{row['title']} ({kind}, {row['year']})" if row["year"] else f"{row['title']} ({kind})"


resultHelper = ResultHelper()


class DetailsHelper:
	"""Values of the details, season, review, picture and person screens"""
	ALL_AGES = ("T", "G", "U", "TP", "ALL", "A", "AL")

	def movieCertifications(self, details):
		out = {}
		for country in (details.get("release_dates") or {}).get(Key.RESULTS, []):
			dates = sorted(country.get("release_dates", []), key=lambda r: r.get("type", 9))
			certs = [x["certification"].strip() for x in dates if x.get("certification")]
			if certs:
				out[country.get(Key.COUNTRY, "")] = certs[0]
		if not out:
			for country in (details.get("releases") or {}).get("countries", []):
				if country.get("certification"):
					out.setdefault(country.get(Key.COUNTRY, ""), country["certification"].strip())
		return out

	def certifications(self, details, movie=True):
		"""Return {COUNTRY: certification} from release_dates/releases/content_ratings."""
		if movie:
			return self.movieCertifications(details)
		ratings = (details.get("content_ratings") or {}).get(Key.RESULTS, [])
		return {x.get(Key.COUNTRY, ""): x["rating"].strip() for x in ratings if x.get("rating")}

	def logoFor(self, country, value, exists):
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
			elif value.upper() in self.ALL_AGES:
				name = "fsk_0"
			else:
				return None, f"{value}\n({country})"
		return (name, None) if exists(name) else (None, f"{value}\n({country})")

	def certificationLogo(self, certs, region, exists, origin=None):
		"""Decide which age logo to show. exists(name) -> bool tells if pic/<name>.png exists.
		Returns (logo_name or None, text or None)."""
		if not certs:
			return "fsk_100", None
		order = formatHelper.unique([region, "DE", "AU"])
		for country in order:
			if certs.get(country):
				return self.logoFor(country, certs[country], exists)
		ages = sorted(int(m.group(0)) for m in (search(r'\d+', x) for x in certs.values()) if m)
		if ages and exists(f"age_{ages[len(ages) // 2]}"):
			return f"age_{ages[len(ages) // 2]}", None
		for country in (origin, "US", "GB"):
			if country and certs.get(country):
				return None, f"{certs[country]}\n({country})"
		country, value = next(iter(certs.items()))
		return None, f"{value}\n({country})"

	def localReleaseDate(self, details, region):
		for country in (details.get("release_dates") or {}).get(Key.RESULTS, []):
			if country.get(Key.COUNTRY) == region:
				dates = sorted(country.get("release_dates", []), key=lambda r: (r.get("type", 9) != 3, r.get(Key.RELEASE, "")))
				if dates:
					return dates[0].get(Key.RELEASE, "")[:10]
		return ""

	def watchProviders(self, details, region):
		"""-> (flatrate, rent_buy) provider name lists for the region."""
		data = (details.get("watch/providers") or {}).get(Key.RESULTS, {}).get(region) or {}

		def names(*kinds):
			items = []
			for kind in kinds:
				items += data.get(kind, [])
			return formatHelper.unique(p.get(Key.PROVIDER) for p in sorted(items, key=lambda p: p.get(Key.PRIORITY, 99)))
		flat = names("flatrate", "free", "ads")
		other = [x for x in names("rent", "buy") if x not in flat]
		return flat, other

	def keywords(self, details, limit=12):
		data = details.get("keywords") or {}
		items = data.get("keywords") or data.get(Key.RESULTS) or []
		return [x.get("name") for x in items[:limit] if x.get("name")]

	def topCast(self, details, limit=7):
		creditData = details.get("aggregate_credits") or details.get("credits") or {}
		return [self.parseCast(x) for x in creditData.get("cast", [])[:limit]]

	def parseCast(self, person):
		"""Cast member from credits or aggregate_credits."""
		role = person.get(Key.CHARACTER) or ""
		episodes = person.get("total_episode_count") or 0
		if not role and person.get("roles"):
			role = formatHelper.joinText([x.get(Key.CHARACTER) for x in person["roles"][:2]], " / ")
		return {"id": str(person.get("id", "")), "name": person.get("name", ""), "role": role,
			"profile": person.get(Key.PROFILE), "episodes": episodes, "dept": person.get("known_for_department", "")}

	def parseCrew(self, person):
		jobs = person.get("job") or formatHelper.joinText([x.get("job") for x in person.get("jobs", [])[:2]], " / ")
		return {"id": str(person.get("id", "")), "name": person.get("name", ""), "role": jobs,
			"profile": person.get(Key.PROFILE), "episodes": person.get("total_episode_count") or 0,
			"dept": person.get(Key.DEPARTMENT, "")}

	def commonDetails(self, data, region, labels):
		flat, other = self.watchProviders(data, region)
		rent = f"{labels.get(Key.RENT_BUY, 'Rent/Buy')}: {formatHelper.joinText(other[:5])}" if other else ""
		return {
			"genre": formatHelper.joinText([x.get("name") for x in data.get("genres", [])]),
			"tagline": (data.get("tagline") or "").strip(),
			"overview": (data.get(Key.OVERVIEW) or "").strip(),
			"imdb": (data.get("external_ids") or {}).get("imdb_id") or data.get("imdb_id") or "",
			"rating": f"{data.get(Key.AVERAGE) or 0:.1f}" if data.get(Key.VOTES) else "-",
			"votes": str(data.get(Key.VOTES) or 0),
			"status": data.get(Key.STATUS) or "",
			"original_title": data.get(Key.ORIGINAL_TITLE) or data.get(Key.ORIGINAL_NAME) or "",
			"languages": formatHelper.joinText([x.get("english_name") or x.get("name") for x in data.get("spoken_languages", [])][:4]),
			"keywords": formatHelper.joinText(self.keywords(data)),
			"providers": formatHelper.joinText(flat[:6]) or rent,
			"trailers": videoHelper.trailers(data),
			"cast": self.topCast(data),
			"certs": None,
			"origin": (data.get(Key.ORIGIN) or [""])[0],
		}

	def movieDetails(self, data, region, labels):
		crew = (data.get("credits") or {}).get("crew", [])
		money = []
		if formatHelper.formatMoney(data.get("budget")):
			money.append(f"{labels.get('budget', 'Budget')}: {formatHelper.formatMoney(data.get('budget'))}")
		if formatHelper.formatMoney(data.get("revenue")):
			money.append(f"{labels.get('revenue', 'Revenue')}: {formatHelper.formatMoney(data.get('revenue'))}")
		collection = data.get("belongs_to_collection") or {}
		return {
			"year": (data.get(Key.RELEASE) or "")[:4],
			"date": formatHelper.formatDate(self.localReleaseDate(data, region) or data.get(Key.RELEASE)),
			"runtime": formatHelper.formatRuntime(data.get("runtime")),
			"country": formatHelper.joinText([x.get(Key.COUNTRY) for x in data.get("production_countries", [])], "/"),
			"director": formatHelper.joinText(formatHelper.unique(x.get("name") for x in crew if x.get("job") == Key.DIRECTOR)),
			"author": formatHelper.joinText(formatHelper.unique(x.get("name") for x in crew if x.get("job") in ("Screenplay", "Writer", "Novel", "Story"))[:4]),
			"studio": formatHelper.joinText([x.get("name") for x in data.get("production_companies", [])][:4]),
			"collection": collection.get("name", "") if isinstance(collection, dict) else "",
			"extra": formatHelper.joinText(money, "  |  "),
			"seasons_text": "",
		}

	def episodeRef(self, episode):
		return f"S{episode.get(Key.SEASON_NO, 0):02d}E{episode.get(Key.EPISODE_NO, 0):02d} {formatHelper.formatDate(episode.get(Key.AIR_DATE))}"

	def tvYears(self, data):
		year = (data.get(Key.FIRST_AIR) or "")[:4]
		last = (data.get("last_air_date") or "")[:4]
		if year and last and last != year:
			return f"{year}-{last}" if data.get(Key.STATUS) in ("Ended", "Canceled") else f"{year}-"
		return year

	def tvEpisodeInfo(self, data, labels):
		nxt, lst = data.get("next_episode_to_air"), data.get("last_episode_to_air")
		if nxt:
			return f"{labels.get('next_episode', 'Next episode')}: {self.episodeRef(nxt)}"
		if lst:
			return f"{labels.get('last_episode', 'Last episode')}: {self.episodeRef(lst)}"
		return ""

	def tvSeasonsText(self, data, labels):
		seasons = []
		for season in data.get("seasons", []):
			if season.get(Key.SEASON_NO, 0) >= 1:
				month = str(season.get(Key.AIR_DATE) or "")[:7]
				month = f" ({month})" if month else ""
				seasons.append(f"{labels.get('season', 'Season')} {season[Key.SEASON_NO]} / {season.get('episode_count', 0)}{month}")
		return "\n".join(seasons)

	def tvDetails(self, data, labels):
		crew = (data.get("credits") or {}).get("crew", [])
		run = data.get("episode_run_time") or []
		runText = f" | {run[0]} min" if run else ""
		return {
			"year": self.tvYears(data),
			"date": formatHelper.formatDate(data.get(Key.FIRST_AIR)),
			"runtime": f"{data.get('number_of_seasons') or 0} {labels.get('seasons', 'Seasons')} / "
				f"{data.get('number_of_episodes') or 0} {labels.get(Key.EPISODES, 'Episodes')}{runText}",
			"country": formatHelper.joinText(data.get(Key.ORIGIN, []), "/"),
			"director": formatHelper.joinText([x.get("name") for x in data.get("created_by", [])]),
			"author": formatHelper.joinText(formatHelper.unique(x.get("name") for x in crew if x.get(Key.DEPARTMENT) == Key.WRITING)[:4]),
			"studio": formatHelper.joinText([x.get("name") for x in data.get("networks", [])][:4]),
			"collection": "",
			"extra": self.tvEpisodeInfo(data, labels),
			"seasons_text": self.tvSeasonsText(data, labels),
		}

	def parseDetails(self, data, movie, region, labels):
		"""Build every value shown on the detail screen. labels: translated strings."""
		info = self.commonDetails(data, region, labels)
		info.update(self.movieDetails(data, region, labels) if movie else self.tvDetails(data, labels))
		creditData = data.get("credits") or {}
		info["cast_text"] = "\n".join(f"{x['name']} ({x[Key.CHARACTER]})" if x.get(Key.CHARACTER) else x.get("name", "") for x in creditData.get("cast", []))
		info["crew_text"] = "\n".join(f"{x.get('name')} ({x.get('job')})" for x in creditData.get("crew", []))
		info["certs"] = self.certifications(data, movie)
		return info

	def episodeInfo(self, episode, labels):
		"""Text block for one episode in the season screen."""
		head = []
		if episode.get(Key.AIR_DATE):
			head.append(f"{labels.get('aired', 'Aired')}: {formatHelper.formatDate(episode[Key.AIR_DATE])}")
		if episode.get("runtime"):
			head.append(formatHelper.formatRuntime(episode["runtime"]))
		if episode.get(Key.VOTES):
			head.append(f"{labels.get('rating', 'Rating')}: {formatHelper.formatVote(episode)} ({episode[Key.VOTES]})")
		crew = episode.get("crew", [])
		lines = [formatHelper.joinText(head, "  |  ")]
		directors = formatHelper.unique(x.get("name") for x in crew if x.get("job") == Key.DIRECTOR)
		writers = formatHelper.unique(x.get("name") for x in crew if x.get(Key.DEPARTMENT) == Key.WRITING)
		guests = [x.get("name") for x in episode.get("guest_stars", [])[:6]]
		for key, default, values in (("director", Key.DIRECTOR, directors), ("author", "Author", writers), ("guests", "Guest stars", guests)):
			if values:
				lines.append(f"{labels.get(key, default)}: {formatHelper.joinText(values)}")
		return "\n".join(x for x in lines if x)

	def parseImages(self, data, limit=80):
		"""images endpoint -> {'backdrops': [...], 'posters': [...], 'logos': [...]}"""
		out = {}
		for kind in ("backdrops", "posters", "logos"):
			items = sorted(data.get(kind, []), key=lambda i: (-(i.get(Key.AVERAGE) or 0), -(i.get("width") or 0)))
			out[kind] = [{"path": x.get("file_path"), "width": x.get("width") or 0, "height": x.get("height") or 0,
				"lang": str(x.get(Key.LANG) or "").upper(), "vote": x.get(Key.AVERAGE) or 0} for x in items[:limit] if x.get("file_path")]
		return out

	def subtitleTitles(self, title, year, movie, fileName=""):
		"""Search titles for SubsSupport: "Alien (1979)", "Series S01E02" (from the file name), then the file name."""
		episode = search(r"S(\d{1,2})[ ._-]?E(\d{1,3})", fileName, flags=I)
		if movie:
			first = f"{title} ({year})" if year else title
		else:
			first = f"{title} S{int(episode.group(1)):02d}E{int(episode.group(2)):02d}" if episode else title
		return formatHelper.unique([first, title, titleHelper.cleanEnd(fileName)])

	def titleLogo(self, details, language):
		"""Path of the best title logo: in the language of the plugin, else the English one. PNG only."""
		logos = [x for x in (details.get("images") or {}).get("logos") or [] if str(x.get("file_path") or "").endswith(".png")]
		for wanted in (language, "en"):
			found = [x for x in logos if x.get(Key.LANG) == wanted]
			if found:
				return max(found, key=lambda i: (i.get(Key.AVERAGE) or 0, i.get("width") or 0))["file_path"]
		return ""

	def parseReview(self, review):
		details = review.get("author_details") or {}
		rating = details.get("rating")
		return {
			"author": review.get("author") or details.get("username") or "",
			"rating": f"{int(rating)}/10" if rating else "",
			"date": formatHelper.formatDate((review.get("created_at") or "")[:10]),
			"avatar": formatHelper.avatarUrl(details.get("avatar_path")),
			"content": formatHelper.stripHtml(review.get("content", "")).strip(),
		}

	def personFacts(self, person, labels, today):
		"""Short fact lines for a person (cast card / person screen)."""
		facts = []
		birthday, deathday = person.get("birthday") or "", person.get("deathday") or ""
		age = formatHelper.ageFrom(birthday, deathday, today) if birthday else None
		if birthday:
			facts.append(f"{labels.get('born', 'Born')}: {formatHelper.formatDate(birthday)}{f' ({age})' if age is not None and not deathday else ''}")
		if person.get("place_of_birth"):
			facts.append(f"{labels.get('birthplace', 'Birthplace')}: {person['place_of_birth']}")
		if deathday:
			facts.append(f"{labels.get('died', 'Died')}: {formatHelper.formatDate(deathday)}{f' ({age})' if age is not None else ''}")
		if person.get("known_for_department"):
			facts.append(f"{labels.get('known_for', 'Known for')}: {person['known_for_department']}")
		imdb = (person.get("external_ids") or {}).get("imdb_id") or person.get("imdb_id")
		if imdb:
			facts.append(f"IMDb: {imdb}")
		return facts

	def personStats(self, person, today):
		"""today: YYYY-MM-DD -> (first year, last year, movies, series) of the released work in front of and behind the camera.
		Talk shows and archive pictures do not count, else every star has a hundred series."""
		jobs = person.get("combined_credits") or {}
		works = {}
		for item in (jobs.get("cast") or []) + (jobs.get("crew") or []):
			date = item.get(Key.RELEASE) or item.get("first_credit_air_date") or item.get(Key.FIRST_AIR) or ""
			guest = search(r"(?:^(?:self|himself|herself|themselves)\b)|archive footage", item.get(Key.CHARACTER) or "", flags=I)
			if item.get("id") and date and date <= today and not guest and not {10763, 10767} & set(item.get("genre_ids") or []):
				key = (item.get(Key.MEDIA), item["id"])
				works[key] = min(date, works.get(key, date))
		born, died = (person.get("birthday") or "")[:4], (person.get("deathday") or "")[:4]
		years = [x[:4] for x in works.values() if x[:4] > born and (not died or x[:4] <= died)]
		movies = [x[0] for x in works].count(Media.MOVIE)
		return min(years, default=""), max(years, default=""), movies, len(works) - movies

	def personCredits(self, person, episodesLabel):
		"""Combined credits sorted newest first -> list of (label, item)."""
		out = []
		for item in (person.get("combined_credits") or {}).get("cast", []):
			if item.get(Key.MEDIA) == Media.MOVIE:
				date = item.get(Key.RELEASE) or formatHelper.UNKNOWN_DATE
				extra = [item.get(Key.CHARACTER)]
			else:
				date = item.get("first_credit_air_date") or item.get(Key.FIRST_AIR) or formatHelper.UNKNOWN_DATE
				count = item.get("episode_count") or 0
				extra = [item.get(Key.CHARACTER), episodesLabel(count) if count else ""]
			extra = formatHelper.joinText(extra, "; ")
			title = item.get(Key.TITLE) or item.get("name") or ""
			out.append((date, f"{date[:4]}  {title}{f' ({extra})' if extra else ''}", item))
		out.sort(key=lambda x: x[0], reverse=True)
		return [(label, item) for date, label, item in out]


detailsHelper = DetailsHelper()


class VideoHelper:
	"""Trailers and other videos of YouTube and IMDb"""
	YOUTUBE_WATCH = "https://www.youtube.com/watch?v="
	YOUTUBE_THUMB = "https://i.ytimg.com/vi/"
	VIDEO_RANK = {Key.TRAILER: 0, "Teaser": 1, "Clip": 2, "Featurette": 3, "Behind the Scenes": 4}
	# YouTube player API as the Android app (like the YouTube plugin and E2iPlayer): its
	# streams play without the JavaScript challenge that yt-dlp needs for its clients.
	# Not yt-dlp's fingerprint (21.x, SDK 30, Android 11): YouTube answers that one with
	# "sign in to confirm you're not a bot" after a few requests. Same values as E2iPlayer.
	YOUTUBE_PLAYER_API = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
	YOUTUBE_ANDROID_VERSION = "20.32.35"
	YOUTUBE_ANDROID_SDK = 35
	YOUTUBE_ANDROID_OS = "15"
	YOUTUBE_ANDROID_AGENT = f"com.google.android.youtube/{YOUTUBE_ANDROID_VERSION}(Linux; U; Android {YOUTUBE_ANDROID_OS}) gzip"
	# IMDb videos (direct HLS/MP4 from IMDb's CDN: play without yt-dlp)
	IMDB_GRAPHQL = "https://caching.graphql.imdb.com/"
	IMDB_VIDEO_NODE = """id
            name { value }
            description { value }
            contentType { displayName { value } }
            runtime { value }
            playbackURLs { url }%s"""

	def youtubePlayerRequest(self, key, language="en"):
		"""-> (json body, headers) of the player API request for one video."""
		body = {
			"videoId": key,
			"params": "2AMB",
			"context": {"client": {
				"hl": language or "en", "clientName": "ANDROID", "clientVersion": self.YOUTUBE_ANDROID_VERSION,
				"androidSdkVersion": self.YOUTUBE_ANDROID_SDK, "osName": "Android", "osVersion": self.YOUTUBE_ANDROID_OS,
			}},
		}
		headers = {
			"content-type": "application/json", "Origin": "https://www.youtube.com", "User-Agent": self.YOUTUBE_ANDROID_AGENT,
			"X-YouTube-Client-Name": "3", "X-YouTube-Client-Version": self.YOUTUBE_ANDROID_VERSION,
		}
		return body, headers

	def youtubeStream(self, answer):
		"""Player API answer -> (url of the best mp4 stream with audio and video, "") or ("", reason)."""
		formats = [x for x in (answer.get("streamingData") or {}).get("formats", [])
			if x.get("url") and "video/mp4" in str(x.get("mimeType", ""))]
		if formats:
			return max(formats, key=lambda f: f.get("height") or 0)["url"], ""
		status = answer.get("playabilityStatus") or {}
		return "", status.get("reason") or status.get("status") or "no playable format"

	def youtubeThumbs(self, key):
		"""Best thumbnail first, the always existing one last."""
		return [f"{self.YOUTUBE_THUMB}{key}/maxresdefault.jpg", f"{self.YOUTUBE_THUMB}{key}/hqdefault.jpg"]

	def parseVideos(self, videos):
		"""YouTube videos -> list of dicts sorted: trailers first, official first."""
		items = [x for x in videos if x.get("site") == "YouTube" and x.get("key")]
		items.sort(key=lambda v: (self.VIDEO_RANK.get(v.get("type"), 9), not v.get(Key.OFFICIAL, False), v.get("published_at", "")))
		return [{
			"name": x.get("name", ""),
			"kind": x.get("type", ""),
			"lang": str(x.get(Key.LANG) or "").upper(),
			"size": f"{x['size']}p" if x.get("size") else "",
			"official": bool(x.get(Key.OFFICIAL)),
			"date": formatHelper.formatDate((x.get("published_at") or "")[:10]),
			"url": f"{self.YOUTUBE_WATCH}{x['key']}",
			"key": x["key"],
			"thumb": "",
			"source": "youtube",
		} for x in items]

	def trailers(self, details):
		return self.parseVideos((details.get("videos") or {}).get(Key.RESULTS, []))

	def imdbVideoQueries(self, imdbId):
		"""Queries tried in turn (IMDb's public GraphQL rejects some arguments now and then)."""
		quoted = '"%s"' % imdbId.replace('"', '')
		variants = (("(first: 30)", "\n            thumbnail { url }"), ("", "\n            thumbnail { url }"), ("", ""))
		return ["query { title(id: %s) { primaryVideos%s { edges { node { %s } } } } }" % (quoted, args, self.IMDB_VIDEO_NODE % extra)
			for args, extra in variants]

	def singleStream(self, info):
		"""yt-dlp info (-j) -> {"url", "user_agent"} of a single (audio+video) stream, or None.
		The stream is signed for the player client that resolved it: the player must send its User-Agent."""
		if not info:
			return None
		for fmt in [info] + list(reversed(info.get("requested_formats") or [])):
			if fmt.get("url") and fmt.get("acodec") != "none" and fmt.get("vcodec") != "none":
				headers = fmt.get("http_headers") or info.get("http_headers") or {}
				return {"url": fmt["url"], "user_agent": headers.get("User-Agent", "")}
		return None

	def bestHlsVariant(self, master, masterUrl, maxHeight=720):
		"""HLS master playlist -> url of the variant with the highest bandwidth up to maxHeight, or None.
		The player starts a master playlist with its lowest variant (320x180 at IMDb) and switching
		up later can freeze the picture: a fixed variant plays in full quality from the start.
		720p: IMDb's 1080p variants are H.264 level 5.2, receivers play only their sound."""
		best = None
		lines = [x.strip() for x in master.splitlines()]
		for index, line in enumerate(lines[:-1]):
			if not line.startswith("#EXT-X-STREAM-INF:"):
				continue
			uri = lines[index + 1]
			bandwidth = search(r"[:,]BANDWIDTH=(\d+)", line)
			height = search(r"RESOLUTION=\d+x(\d+)", line)
			if not uri or uri.startswith("#") or not bandwidth or (height and int(height.group(1)) > maxHeight):
				continue
			if best is None or int(bandwidth.group(1)) > best[0]:
				best = (int(bandwidth.group(1)), uri)
		if not best:
			return None
		url = urljoin(masterUrl, best[1])
		if "?" not in best[1] and "?" in masterUrl:  # signed master url: keep the signature
			url = f"{url}?{masterUrl.split('?', 1)[1]}"
		return url

	def streamRank(self, url):
		"""HLS first, then MP4, then anything else."""
		if ".m3u8" in url:
			return 1
		return 2 if ".mp4" in url else 3

	def value(self, node, *keys):
		for key in keys:
			node = (node or {}).get(key) if isinstance(node, dict) else None
		return node

	def parseImdbVideos(self, data):
		"""GraphQL answer -> video dicts (same shape as parseVideos, source 'imdb')."""
		videos = []
		for edge in self.value(data, "title", "primaryVideos", "edges") or []:
			node = edge.get("node") or {}
			urls = [x["url"] for x in node.get("playbackURLs") or [] if x.get("url")]
			if not urls:
				continue
			kind = self.value(node, "contentType", "displayName", "value") or Key.TRAILER
			runtime = self.value(node, "runtime", "value") or 0
			videos.append({
				"name": self.value(node, "name", "value") or kind,
				"kind": kind,
				"lang": "",
				"size": f"{runtime // 60}:{runtime % 60:02d}" if runtime else "",
				"official": True,
				"date": "",
				"url": min(urls, key=self.streamRank),
				"key": node.get("id") or "",
				"thumb": self.value(node, "thumbnail", "url") or "",
				"source": "imdb",
			})
		videos.sort(key=lambda v: self.VIDEO_RANK.get(v["kind"], 9))
		return videos


videoHelper = VideoHelper()
