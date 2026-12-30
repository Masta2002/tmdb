#!/usr/bin/env python
# -*- coding: utf-8 -*-
#######################################################################
# maintainer: schomi@vuplus-support.org
# This plugin is free software, you are allowed to
# modify it (if you keep the license),
# but you are not allowed to distribute/publish
# it without source code (this version and your modifications).
# This means you also have to distribute
# source code of your modifications.
#######################################################################

from base64 import b64decode
from glob import glob
from importlib.util import find_spec
from inspect import signature
from json import dump, dumps, load, loads
from os import fdopen, makedirs, remove, replace, scandir, utime
from os.path import basename, dirname, exists, getmtime, isdir, isfile, join
from re import sub
from requests import Session
from shutil import copyfile, disk_usage, rmtree, which
from subprocess import TimeoutExpired, run
from tempfile import mkstemp
from threading import Lock
from time import gmtime, localtime, strftime, time
import tmdbsimple as tmdb  # as a module: its settings (key, session) are values of the module
from twisted.internet import reactor

from enigma import RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER, eEPGCache, eListboxPythonMultiContent, ePicLoad, eServiceReference, eSize, eTimer, gFont

from Components.ActionMap import HelpableActionMap
from Components.config import config
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ScrollLabel import ScrollLabel
from Components.Sources.StaticText import StaticText
from Screens.ChoiceBox import ChoiceBox
from Screens.HelpMenu import HelpableScreen
from Screens.InfoBar import MoviePlayer
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Screens.Setup import Setup
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Tools.Directories import SCOPE_CONFIG, SCOPE_PLUGINS, resolveFilename

from . import _, __version__, ngettext
from .skins import skinBuilder
from .tmdbdata import Key, Media, detailsHelper, eitHelper, eventHelper, formatHelper, ignoredWords, resultHelper, titleHelper, videoHelper

try:
	from PIL import Image, ImageStat
except ImportError:
	Image = ImageStat = None


class TmdbApi:
	"""Requests to TMDB and downloads"""
	# v4 read access tokens need tmdbsimple >= 2.9.8
	BEARER_SUPPORT = hasattr(tmdb, "USE_BEARER_AUTH")
	INTERNAL_KEY = b64decode('ZDQyZTZiODIwYTE1NDFjYzY5Y2U3ODk2NzFmZWJhMzk=').decode()

	def __init__(self):
		self.session = Session()
		tmdb.REQUESTS_SESSION = self.session
		tmdb.REQUESTS_TIMEOUT = (5, 30)

	def applySettings(self, *args):
		key = config.plugins.tmdb.apiKey.value.strip()
		if not key or key == "intern":
			key = self.INTERNAL_KEY
		tmdb.API_KEY = key
		tmdb.USE_BEARER_AUTH = len(key) > 40  # v4 read access token
		if tmdb.USE_BEARER_AUTH and not self.BEARER_SUPPORT:
			print("[TMDB] a v4 read access token needs tmdbsimple 2.9.8 or newer, use the v3 API key")
		self.session.verify = config.plugins.tmdb.cert.value
		ignoredWords.update(config.plugins.tmdb.ignoredwords.value)

	def lang(self):
		return config.plugins.tmdb.lang.value

	def region(self):
		return config.plugins.tmdb.region.value

	def videoLanguages(self):
		return f"{self.lang()},en,null"

	def mediaApi(self, media, itemId):
		"""tmdbsimple object of a movie or a series."""
		return tmdb.TV(itemId) if media == Media.TV else tmdb.Movies(itemId)

	def logText(self, error):
		"""The text of an error without the API key: requests puts the whole URL into it"""
		return sub(r"(api_key=)[^&\s]+", r"\1***", str(error))

	def tmdbGet(self, path, **params):
		"""Request without a method in tmdbsimple 2.9.1 (streaming providers)."""
		return tmdb.Discover()._GET(path, params)

	def fetchDetails(self, media, itemId, language, logos=False):
		"""Everything the details screen and the files next to a recording show."""
		append = ["credits", "videos", "external_ids", "keywords", "watch/providers"]
		append.append("release_dates" if media == Media.MOVIE else "content_ratings")
		params = {}
		if logos:
			append.append("images")
			params["include_image_language"] = language if language == "en" else f"{language},en"
		if media != Media.MOVIE:
			append.append("aggregate_credits")
		data = self.mediaApi(media, itemId).info(language=language, append_to_response=",".join(append), include_video_language=self.videoLanguages(), **params)
		if language != "en" and not data.get(Key.OVERVIEW):
			data[Key.OVERVIEW] = self.englishInfo(media, itemId).get(Key.OVERVIEW, "")
		return data

	def tvCredits(self, itemId, language):
		"""Credits of all seasons, else the last season's."""
		api = tmdb.TV(itemId)
		try:
			if hasattr(api, "aggregate_credits"):
				return api.aggregate_credits(language=language)
			# tmdbsimple < 2.9.8: as part of the details
			data = api.info(language=language, append_to_response="aggregate_credits").get("aggregate_credits")
			if data:
				return data
		except Exception as err:  # older API proxies: plain credits
			print(f"[TMDB] aggregate_credits failed, using credits: {self.logText(err)}")
		return tmdb.TV(itemId).credits(language=language)

	def englishInfo(self, media, itemId, season=None):
		"""English details of a movie, series or season with its episodes (overview fallback)."""
		if season is not None:
			api = tmdb.TV_Seasons(itemId, season)
		else:
			api = self.mediaApi(media, itemId)
		return api.info(language="en")

	def runAsync(self, func, callback, *args, **kwargs):
		"""Run func in a worker thread, deliver (result, error) on the main thread."""
		def worker():
			try:
				result, error = func(*args, **kwargs), None
			except Exception as err:  # any network / API error is reported to the screen
				result, error = None, err
				print(f"[TMDB] async error in {getattr(func, '__name__', func)}: {self.logText(err)}")
			reactor.callFromThread(callback, result, error)
		reactor.callInThread(worker)

	def downloadFile(self, urls, fileName):
		"""Download the first working url of urls (str or list) to fileName."""
		lastError = None
		for url in [urls] if isinstance(urls, str) else urls:
			try:
				response = self.session.get(url.replace(' ', '%20'), timeout=(3.05, 10), verify=config.plugins.tmdb.cert.value)
				response.raise_for_status()
			except Exception as err:  # try the next url
				lastError = err
				continue
			# own temp file per download: two screens may load the same picture at the same time
			handle, part = mkstemp(dir=dirname(fileName) or ".", suffix=".part")
			try:
				with fdopen(handle, "wb") as out:
					out.write(response.content)
				replace(part, fileName)
			except OSError:  # /tmp is full: do not leave the half file there
				remove(part)
				raise
			pictureCache.trim()
			return fileName
		raise lastError or OSError("no url")


tmdbApi = TmdbApi()


class Paths:
	"""Files of the plugin and of its cache"""
	PIC_DIR = resolveFilename(SCOPE_PLUGINS, "Extensions/tmdb/pic")
	NO_COVER = join(PIC_DIR, "no_cover.png")
	NO_COVER_P = join(PIC_DIR, "no_cover_p.png")
	BACKDROP_SUFFIX = ".bdp.jpg"  # name of a recording + this
	TEMP_DIR = "/tmp/tmdb/"


class PictureCache:
	"""Limits the loaded pictures in TEMP_DIR: /tmp is in the RAM"""
	MAX_BYTES = 32 * 1024 * 1024

	def __init__(self):
		self.kept = []  # names of the pictures that open screens can still save
		self.lock = Lock()

	def keep(self, names):
		self.kept += names

	def release(self, names):
		for name in names:
			self.kept.remove(name)

	@staticmethod
	def used(fileName):
		"""The picture is shown again: it is one of the last to go."""
		try:
			utime(fileName)
		except OSError as err:
			print(f"[TMDB] {fileName}: {err}")

	def trim(self):
		"""Delete the pictures that were not used for the longest time. Runs in the download threads."""
		try:
			with self.lock:
				with scandir(Paths.TEMP_DIR) as entries:
					pictures = [(x.stat().st_mtime, x.stat().st_size, x.path) for x in entries if x.name.endswith((".jpg", ".png"))]
				total = sum(x[1] for x in pictures)
				for age, size, path in sorted(pictures):
					if total <= self.MAX_BYTES:
						break
					if basename(path) not in self.kept:
						remove(path)
						total -= size
		except OSError as err:  # the plugin was closed meanwhile
			print(f"[TMDB] picture cache: {err}")


pictureCache = PictureCache()


class TrailerHelper:
	"""Finds, checks and downloads trailers"""
	# yt-dlp command line (fallback after the player API): one single (audio+video) http
	# stream up to 1080p, yt-dlp's default clients. They need the JavaScript challenge:
	# the first JS runtime found is used (slow on receivers).
	YT_DLP_ARGS = ("-m", "yt_dlp", "--ignore-config", "--no-cache-dir", "--no-playlist",
		"--socket-timeout", "15", "-f", "b[height<=1080][protocol^=http]/b[height<=1080]/b/best", "-j")
	YT_DLP_TIMEOUT = 150
	TRAILER_MAX_MB = 150  # per stream of a downloaded trailer
	JS_RUNTIMES = (("deno", "deno"), ("node", "node"), ("bun", "bun"), ("quickjs", "qjs"))
	IMDB_HEADERS = {
		"content-type": "application/json",
		"referer": "https://www.imdb.com/",
		"x-imdb-client-name": "imdb-web-next",
		"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
	}

	def __init__(self):
		self.support = self.trailerSupport()

	def pythonBinary(self):
		for name in ("python3", "python"):
			path = which(name)
			if path:
				return path
		return None

	def trailerSupport(self):
		"""yt-dlp installed? Checked without importing it."""
		return bool(self.pythonBinary()) and find_spec("yt_dlp") is not None

	def jsRuntimeArgs(self):
		for runtime, binary in self.JS_RUNTIMES:
			path = which(binary)
			if path:
				return ["--js-runtimes", f"{runtime}:{path}"]
		return []

	def youtubeAndroid(self, url):
		"""-> {"url", "user_agent"} from the YouTube player API as the Android app: no yt-dlp, no JavaScript."""
		body, headers = videoHelper.youtubePlayerRequest(url.rsplit("v=", 1)[-1], tmdbApi.lang())
		response = tmdbApi.session.post(videoHelper.YOUTUBE_PLAYER_API, data=dumps(body), headers=headers, timeout=(5, 15))
		response.raise_for_status()
		stream, reason = videoHelper.youtubeStream(response.json())
		if not stream:
			raise RuntimeError(reason)
		return {"url": stream, "user_agent": ""}

	def runYtDlp(self, url):
		"""-> {"url", "user_agent"} of yt-dlp's stream. yt-dlp runs in its own process: it can
		use a lot of CPU and memory and must not block or bloat enigma2."""
		command = [self.pythonBinary(), *self.YT_DLP_ARGS, *self.jsRuntimeArgs()]
		if which("nice"):  # below enigma2's priority
			command = ["nice", "-n", "10", *command]
		try:
			result = run([*command, "--", url], capture_output=True, text=True, timeout=self.YT_DLP_TIMEOUT, check=False)
		except TimeoutExpired:
			raise RuntimeError("yt-dlp timeout") from None
		lines = [x for x in result.stdout.splitlines() if x.startswith("{")]
		found = videoHelper.singleStream(loads(lines[-1])) if result.returncode == 0 and lines else None
		if not found:
			error = (result.stderr.strip().splitlines() or ["no playable format"])[-1]
			raise RuntimeError(error.replace("ERROR: ", ""))
		return found

	def trailerFolder(self):
		"""Folder with room for a trailer: the RAM disk, else the hard disk. None without one."""
		for folder in (Paths.TEMP_DIR, "/media/hdd/"):
			if isdir(folder) and disk_usage(folder).free > self.TRAILER_MAX_MB * 3 * 1024 * 1024:  # picture + sound + merged file
				return folder
		return None

	def downloadTrailer(self, url, height):
		"""-> file of a YouTube video above 360p: YouTube has picture and sound in separate streams there.
		yt-dlp loads both and joins them with ffmpeg. H.264 + AAC: every receiver plays it."""
		folder = self.trailerFolder()
		if not (self.support and which("ffmpeg") and folder):
			raise RuntimeError("yt-dlp, ffmpeg or free space is missing")
		for old in glob(join(folder, "tmdb-trailer-*")):  # left over after a crash
			if exists(old) and time() - getmtime(old) > 3600:
				self.removeTrailer(old)
		name = join(folder, f"tmdb-trailer-{int(time() * 1000)}.mp4")  # own name: the download of a closed screen can still run
		wanted = f"bv[vcodec^=avc1][height<={height}][fps<=60]+ba[ext=m4a]/b[vcodec^=avc1][height<={height}]"
		command = [self.pythonBinary(), "-m", "yt_dlp", "--ignore-config", "--no-cache-dir", "--no-playlist", "--no-progress", "--no-part", "--no-mtime",
			"--socket-timeout", "15", "--max-filesize", f"{self.TRAILER_MAX_MB}M", "-f", wanted, "--merge-output-format", "mp4", "-o", name]
		if which("nice"):
			command = ["nice", "-n", "10", *command]
		error = ""
		# the visionOS client needs no JavaScript challenge, which takes a minute on receivers; then the clients yt-dlp prefers
		for client in (["--extractor-args", "youtube:player_client=visionos"], self.jsRuntimeArgs()):
			try:
				result = run([*command, *client, "--", url], capture_output=True, text=True, timeout=self.YT_DLP_TIMEOUT, check=False)
			except TimeoutExpired:
				self.removeTrailer(name)
				raise RuntimeError("yt-dlp timeout") from None
			if not result.returncode and exists(name):
				return name
			self.removeTrailer(name)
			error = (result.stderr.strip().splitlines() or ["no file"])[-1]
			print(f"[TMDB] trailer download: {error}")
		raise RuntimeError(error)

	def removeTrailer(self, name):
		"""Delete a loaded trailer and the parts of a broken download."""
		for path in glob(f"{name.rsplit('.', 1)[0]}*"):
			try:
				remove(path)
			except OSError as err:
				print(f"[TMDB] trailer file: {err}")

	def streamOk(self, stream):
		"""Does the server deliver the stream? googlevideo refuses some urls (403) that look valid."""
		headers = {"Range": "bytes=0-1023"}
		if stream["user_agent"]:
			headers["User-Agent"] = stream["user_agent"]
		try:
			with tmdbApi.session.get(stream["url"], headers=headers, timeout=(5, 10), stream=True) as response:
				return response.status_code in (200, 206)
		except OSError as err:  # also the requests errors
			print(f"[TMDB] stream check: {err}")
			return False

	def resolveTrailer(self, url):
		"""Stream url of a YouTube video, each stream checked before the player gets it: the player
		API as the Android app first (fast), then yt-dlp (JavaScript challenge, slow on receivers)."""
		quality = int(config.plugins.tmdb.trailerquality.value)
		if quality > 360:
			try:
				return self.downloadTrailer(url, quality)
			except (RuntimeError, OSError) as err:  # the 360p stream is better than nothing
				print(f"[TMDB] trailer {quality}p: {err}")
		attempts = [("android app", self.youtubeAndroid)]
		if self.support:
			attempts.append(("yt-dlp", self.runYtDlp))
		error = "no playable stream"
		for name, attempt in attempts:
			try:
				stream = attempt(url)
			except (RuntimeError, ValueError, OSError) as err:  # try the next way
				error = str(err)
				print(f"[TMDB] trailer {name}: {error}")
				continue
			if self.streamOk(stream):
				print(f"[TMDB] trailer {name}: ok")
				return self.playerUrl(stream)
			error = _("YouTube refused the stream.")
			print(f"[TMDB] trailer {name}: stream refused")
		raise RuntimeError(error)

	def imdbStream(self, url):
		"""IMDb video url to play: the best variant of an HLS master playlist, else the url itself."""
		if ".m3u8" not in url:
			return url
		try:
			response = tmdbApi.session.get(url, timeout=(4, 10))
			response.raise_for_status()
			return videoHelper.bestHlsVariant(response.text, url) or url
		except (ValueError, OSError) as err:  # play the master playlist
			print(f"[TMDB] IMDb playlist failed: {err}")
			return url

	def imdbVideos(self, imdbId):
		"""Trailers hosted by IMDb: direct HLS/MP4 urls that servicemp3 plays without yt-dlp."""
		if not imdbId or not str(imdbId).startswith("tt"):
			return []
		for query in videoHelper.imdbVideoQueries(imdbId):
			try:
				response = tmdbApi.session.post(videoHelper.IMDB_GRAPHQL, data=dumps({"query": query}), headers=self.IMDB_HEADERS, timeout=(4, 10))
				answer = response.json()
			except (ValueError, OSError) as err:  # network / json error: the other queries would fail the same way
				print(f"[TMDB] IMDb videos query failed: {err}")
				return []
			videos = videoHelper.parseImdbVideos(answer.get("data") or {})
			if videos or not answer.get("errors"):  # the next query only when IMDb rejected this one
				return videos
			print(f"[TMDB] IMDb rejected the videos query: {str(answer['errors'])[:200]}")
		return []

	def allVideos(self, media, itemId, imdbId, language):
		"""IMDb videos first (they play directly), then TMDB's YouTube videos."""
		api = tmdbApi.mediaApi(media, itemId)
		data = api.videos(language=language, include_video_language=tmdbApi.videoLanguages())
		if not imdbId:
			imdbId = api.external_ids().get("imdb_id")
		return self.imdbVideos(imdbId) + videoHelper.parseVideos(data.get(Key.RESULTS, []))

	def videoThumbs(self, video):
		return [video["thumb"]] if video.get("thumb") else videoHelper.youtubeThumbs(video["key"])

	def videoThumbFile(self, video):
		return join(Paths.TEMP_DIR, f"video-{video.get('source', 'yt')}-{basename(str(video['key'])) or 'x'}.jpg")

	def playerUrl(self, stream):
		"""servicemp3 reads extra http headers after '#': the stream is signed for the
		yt-dlp player client and is refused (403) with the default HbbTV User-Agent."""
		agent = (stream.get("user_agent") or "").replace("&", " ").replace("#", " ")
		return f"{stream['url']}#User-Agent={agent}" if agent else stream["url"]


trailerHelper = TrailerHelper()


class ListMode:
	"""Lists of the search screen"""
	DEFAULT = 0
	CURRENT_MOVIES = 1
	UPCOMING_MOVIES = 2
	POPULAR_MOVIES = 3
	SIMILAR_MOVIES = 4
	RECOMENDED_MOVIES = 5
	BEST_RATED_MOVIES = 6
	TRENDING = 7
	TV_POPULAR = 8
	TV_TOP_RATED = 9
	TV_ON_THE_AIR = 10
	TV_AIRING_TODAY = 11
	POPULAR_PEOPLE = 12
	DISCOVER = 13
	FAVOURITES = 14
	TV_LISTS = (TV_POPULAR, TV_TOP_RATED, TV_ON_THE_AIR, TV_AIRING_TODAY)
	RELATED_LISTS = (SIMILAR_MOVIES, RECOMENDED_MOVIES)


class TextHelper:
	"""Texts of the screens"""
	COLOR_NORMAL = "\\c00f2f2f2"
	COLOR_HIGHLIGHT = "\\c00ffc107"
	# fixed values of the TMDB API (status of a movie / series): shown translated, unknown ones as they come
	STATUS_TEXT = {
		"Rumored": _("Rumored"), "Planned": _("Planned"), "In Production": _("In production"),
		"Post Production": _("Post production"), "Returning Series": _("Returning series"),
		"Ended": _("Ended"), "Canceled": _("Canceled"), "Pilot": _("Pilot"),
	}
	VIDEO_KIND_TEXT = {
		"Trailer": _("Trailer"), "Teaser": _("Teaser"), "Clip": _("Clip"), "Featurette": _("Featurette"),
		"Behind the Scenes": _("Behind the scenes"), "Bloopers": _("Bloopers"), "Opening Credits": _("Opening credits"),
		"Promo": _("Promo"), "Interview": _("Interview"), "Vignette": _("Vignette"),
	}

	def videoKind(self, video):
		return self.VIDEO_KIND_TEXT.get(video["kind"], video["kind"])

	def status(self, text):
		return f"{Text.PREFIX}{text}"

	def labels(self):
		"""Translated strings for tmdbdata."""
		return {
			"seasons": Text.SEASONS, "episodes": _("Episodes"), "season": _("Season"),
			"next_episode": _("Next episode"), "last_episode": _("Last episode"),
			"budget": _("Budget"), "revenue": _("Revenue"), "rent_buy": _("Rent/Buy"),
			"aired": _("Aired"), "rating": _("Rating"), "director": _("Director"),
			"author": _("Author"), "guests": _("Guest stars"), "born": _("Born"),
			"birthplace": _("Birthplace"), "died": _("Died"), "known_for": _("Known for"),
		}

	def mediaLabels(self):
		return {Media.MOVIE: _("Movie"), Media.TV: _("Series"), Media.PERSON: _("Person")}

	def episodesText(self, count):
		return ngettext("{n} episode", "{n} episodes", count).format(n=count)

	def yearsText(self, count):
		return ngettext("{n} year", "{n} years", count).format(n=count)

	def highlight(self, text):
		return f"{self.COLOR_HIGHLIGHT}{text}{self.COLOR_NORMAL}"

	def section(self, title, body):
		return f"{self.highlight(title)}\n{body}" if body else ""

	def today(self):
		now = localtime()
		return now.tm_year, now.tm_mon, now.tm_mday

	def detailsText(self, info, title):
		"""Text of the details screen from parseDetails(), with colour codes."""
		head = ", ".join(x for x in (info["genre"], info["country"], info["year"], info["runtime"]) if x)
		ids = " | ".join(x for x in (info["original_title"] if info["original_title"] not in title else "", f"IMDb {info['imdb']}" if info["imdb"] else "") if x)
		parts = [
			self.highlight(info["tagline"]) if info["tagline"] else "",
			head, ids,
			info["overview"] or Text.NO_DESCRIPTION,
			self.section(Text.COLLECTION, info["collection"]),
			self.section(_("Keywords"), info["keywords"]),
			self.section(_("Spoken languages"), info["languages"]),
			self.section(Text.SEASONS, info["seasons_text"]),
			self.section(Text.CAST, info["cast_text"]),
			self.section(Text.CREW, info["crew_text"]),
		]
		return "\n\n".join(x for x in parts if x)

	def plainText(self, text):
		return sub(r'\\c[0-9a-fA-F]{8}', '', text)


textHelper = TextHelper()


class Text:
	"""Translated texts used in more than one place"""
	PREFIX = "TMDB: "
	EXIT = _("Exit")
	SETUP = _("Setup")
	UP = _("Selection up")
	DOWN = _("Selection down")
	PAGE_UP = _("Page up")
	PAGE_DOWN = _("Page down")
	DETAILS = _("Show details")
	LOADING = _("Loading...")
	NO_RESULTS = _("No results found")
	FAIL = _("No results found, or does not respond!")
	NO_DESCRIPTION = _("No description available.")
	EDIT = _("Edit search")
	TRAILERS = _("Trailers")
	IMAGES = _("Images")
	REVIEWS = _("Reviews")
	CAST = _("Cast")
	CREW = _("Crew")
	SEASONS = _("Seasons")
	RECOMMENDATIONS = _("Recommendations")
	COLLECTION = _("Collection")
	SCROLL = _("CH+/-: scroll text")
	EXPAND = _("Expand")
	COLLAPSE = _("Collapse")
	PLAY = _("Show Trailer")
	RATING = _("Rating:")
	NEXT_IMAGE = _("Next image")
	PREV_IMAGE = _("Previous image")
	KINDS = _("Backdrops / posters / logos")
	FILMOGRAPHY = _("List shows as search results")
	EXPAND_SEASON = _("Expand/collapse season")
	BROADCASTS = _("Broadcast dates")
	FAVOURITE = _("Add to / remove from favourites")
	SORT = _("Sort and filter")
	BACKDROP_SAVED = _("Backdrop saved!")
	COVER_SAVED = _("Cover saved!")


class JsonFile:
	"""Small file in /etc/enigma2, written in one step: a power cut leaves the old one."""

	def __init__(self, name, default):
		self.path = resolveFilename(SCOPE_CONFIG, name)
		self.default = default

	def load(self):
		try:
			with open(self.path, encoding="utf-8") as handle:
				data = load(handle)
			return data if isinstance(data, type(self.default)) else self.default.copy()
		except FileNotFoundError:
			return self.default.copy()
		except (OSError, ValueError) as err:
			print(f"[TMDB] {self.path}: {err}")
			return self.default.copy()

	def save(self, data):
		part = f"{self.path}.part"
		try:
			with open(part, "w", encoding="utf-8") as handle:
				dump(data, handle, ensure_ascii=False)
			replace(part, self.path)
			return True
		except OSError as err:
			print(f"[TMDB] {self.path}: {err}")
			return False


class Favourites(JsonFile):
	def __init__(self):
		JsonFile.__init__(self, "tmdb_favourites.json", [])

	@staticmethod
	def same(item, media, itemId):
		return item.get(Key.MEDIA) == media and str(item.get("id")) == str(itemId)

	def contains(self, media, itemId):
		return any(self.same(x, media, itemId) for x in self.load())

	def toggle(self, item, media):
		"""-> message for the user"""
		items = self.load()
		rest = [x for x in items if not self.same(x, media, item.get("id"))]
		added = len(rest) == len(items)
		if added:
			rest.insert(0, resultHelper.favouriteItem(item, media))
		if not self.save(rest):
			return _("The favourites could not be saved.")
		return _("Added to the favourites.") if added else _("Removed from the favourites.")


favourites = Favourites()


class PictureHelper:
	"""Prepares pictures for the screens"""

	def __init__(self):
		self.background = self.picBackground()

	def picBackground(self):
		"""Transparent borders beside a picture: ePicLoad of openATV inverts the alpha value, the one of these images does not."""
		try:
			from Components.SystemInfo import BoxInfo  # not in every image
			distro = str(BoxInfo.getItem("distro")).lower()
		except (ImportError, AttributeError):
			distro = ""
		return "#00000000" if distro in ("openvix", "openbh", "openpli", "openhdf") else "#FF000000"

	def prepareLogo(self, source, target, width, height):
		"""Title logo cut to its content and fitted into width x height, left aligned. -> target, "" if not usable."""
		with Image.open(source) as img:
			img = img.convert("RGBA")
		box = img.getchannel("A").getbbox()
		if not box:
			return ""
		img = img.crop(box)
		img.thumbnail((width * 2, height * 2))  # cheap first step, some logos are huge
		grey, alpha = img.convert("L"), img.getchannel("A")
		if ImageStat.Stat(grey, alpha.point(lambda a: 255 if a > 128 else 0)).mean[0] < 70:
			return ""  # black logo: not readable on the dark bar
		factor = min(width / img.width, height / img.height)
		img = img.resize((max(1, int(img.width * factor)), max(1, int(img.height * factor))), getattr(Image, "Resampling", Image).LANCZOS)
		canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
		canvas.paste(img, (0, (height - img.height) // 2))
		canvas.save(target, "PNG")
		return target


pictureHelper = PictureHelper()


class EpgHelper:
	"""Production year of a title"""

	def epgText(self, title):
		"""-> [(description, duration)] of the events with this title. The EPG screens of enigma2 hand over the title only."""
		try:
			found = eEPGCache.getInstance().search(("SED", 20, eEPGCache.EXAKT_TITLE_SEARCH, title, eEPGCache.CASE_CHECK))
		except Exception as err:  # not worth a crash: the search works without the year
			print(f"[TMDB] EPG search: {err}")
			return []
		return [(f"{short or ''}\n{extended or ''}", duration or 0) for short, extended, duration in found or []]

	def titleYear(self, title, event=None):
		"""Production year: from the description of the event, else from the title or file name."""
		events = [event] if event else self.epgText(title)
		years = set() if any(eventHelper.isEpisode(*x) for x in events) else {eventHelper.epgYear(x[0]) for x in events} - {None}
		# the channels can differ by one year; films or a film and a series of the same name: no guess
		return min(years) if years and max(years) - min(years) <= 1 else titleHelper.extractYear(title)


epgHelper = EpgHelper()


class TmdbPlayer(MoviePlayer):
	"""MoviePlayer that returns to the plugin at the end of the video, without questions."""

	def __init__(self, session, service):
		if "fromMovieSelection" in signature(MoviePlayer.__init__).parameters:
			# not from the movie list: keep its playlist and "last movie played"
			MoviePlayer.__init__(self, session, service, fromMovieSelection=False)
		else:
			MoviePlayer.__init__(self, session, service)
		self.skinName = ["MoviePlayer"]  # enigma2 attribute

	def closePlayer(self, *args):
		self.close()

	def leaveOnExit(self):
		"""EXIT hides the infobar first, then returns to the plugin."""
		if self.shown:
			self.hide()
		else:
			self.close()

	def eof(self, playing):
		# like MoviePlayer: only when the player is the active screen (no dialog on top)
		if self.execing and playing:
			self.close()

	def ignore(self):
		"""No movie list from inside the plugin."""

	leavePlayer = closePlayer  # enigma2 hook names
	leavePlayerOnExit = leaveOnExit
	doEofInternal = eof
	showMovies = ignore


class TmdbList(MenuList):
	"""One or two line list: entry = (text, key[, right text[, second line[, recorded]]])."""
	COLOR_DIM = 0xa8b0b8
	COLOR_DIM_SELECTED = 0x303030
	COLOR_RECORDED = 0x7ed67e  # title that is already there as a recording
	COLOR_RECORDED_SELECTED = 0x0a5c0a

	def __init__(self, twoLines=False):
		MenuList.__init__(self, [], content=eListboxPythonMultiContent)
		self.itemHeight = skinBuilder.itemHeight(twoLines)
		font, fontSmall = skinBuilder.listFonts()
		self.l.setFont(0, gFont("Regular", font))
		self.l.setFont(1, gFont("Regular", fontSmall))
		self.l.setItemHeight(self.itemHeight)
		self.l.setBuildFunc(self.buildEntry)

	def applySkin(self, desktop, parent):  # enigma2 GUIComponent API
		ret = MenuList.applySkin(self, desktop, parent)
		# show whole rows only: cut the list height down to a multiple of the item height
		size = self.instance.size()
		rows = max(1, size.height() // self.itemHeight)
		if rows * self.itemHeight != size.height():
			self.instance.resize(eSize(size.width(), rows * self.itemHeight))
		return ret

	def buildEntry(self, *entry):
		entry = entry[0] if len(entry) == 1 and isinstance(entry[0], tuple) else entry
		width = self.instance.size().width() if self.instance else 1920
		right = entry[2] if len(entry) > 2 else ""
		second = entry[3] if len(entry) > 3 else ""
		# the scrollbar takes its width from the item area: keep the right column clear of it
		width -= skinBuilder.px(30)
		rightW = skinBuilder.px(120) if right else 0
		textW = width - skinBuilder.px(20) - rightW
		height = self.itemHeight
		flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER
		res = [None]
		if second:
			half = height // 2
			res.append((eListboxPythonMultiContent.TYPE_TEXT, skinBuilder.px(10), skinBuilder.px(4), textW, half - skinBuilder.px(2), 0, flags, entry[0]))
			res.append((eListboxPythonMultiContent.TYPE_TEXT, skinBuilder.px(10), half, textW, half - skinBuilder.px(4), 1, flags, second, self.COLOR_DIM, self.COLOR_DIM_SELECTED))
		else:
			colors = (self.COLOR_RECORDED, self.COLOR_RECORDED_SELECTED) if len(entry) > 4 and entry[4] else ()
			res.append((eListboxPythonMultiContent.TYPE_TEXT, skinBuilder.px(10), 0, textW, height, 0, flags, entry[0], *colors))
		if right:
			res.append((eListboxPythonMultiContent.TYPE_TEXT, width - rightW - skinBuilder.px(10), 0, rightW, height, 1, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, right))
		return res

	def getEntry(self):
		cur = self.l.getCurrentSelection()
		return cur and cur[0]

	def setEntries(self, entries, index=0):
		self.setList([(x,) for x in entries])
		if entries:
			self.moveToIndex(max(0, min(index, len(entries) - 1)))


class KeyLabel(Label):
	"""Text of a colour key. Its bar or picture is only there while the key has a text."""

	def __init__(self, mark, changed):
		self.mark = mark
		self.changed = changed  # called when the key appears or disappears
		Label.__init__(self)

	def setText(self, text):  # enigma2 API
		changed = bool(text) != bool(self.getText())
		Label.setText(self, text)
		if text:
			self.mark.show()
		else:
			self.mark.hide()
		if changed:
			self.changed()


class TmdbBase(Screen, HelpableScreen):
	"""Common widgets, keys, thread-safe callbacks and picture loading."""
	PIC_BATCH_MS = 60  # decoded pictures are shown together after this time (one redraw)
	media = Media.MOVIE
	itemId = "0"
	scrollWidget = None

	def __init__(self, session, pics=()):
		skinBuilder.setTextScale(int(config.plugins.tmdb.fontsize.value))
		skinBuilder.setBackdropDim(int(config.plugins.tmdb.backdropdim.value))
		self.skin = skinBuilder.getSkin(self.layout)  # per instance: the OSD size can change while enigma2 runs
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.alive = True
		self.picloads = {}
		self.hiddenPics = set()  # hidden while the decoder can still be at work
		for name in ("cover", "backdrop") + tuple(pics):
			self[name] = Pixmap()
		for name in ("searchinfo", "hint"):
			self[name] = Label("")
		self.keyPlaces = {}
		for color in ("red", "green", "yellow", "blue"):
			self[f"mark_{color}"] = Pixmap()
			self[f"key_{color}"] = KeyLabel(self[f"mark_{color}"], self.placeKeys)
		self["key_red"].setText(Text.EXIT)
		self["key_menu"] = StaticText(_("MENU"))
		self.delayTimer = eTimer()
		self.delayTimer.callback.append(self.runDelayed)
		self.delayed = None
		# decoded pictures are put on the screen together: one redraw instead of one per picture
		self.picQueue = {}
		self.picTimer = eTimer()
		self.picTimer.callback.append(self.flushPics)
		self.resolving = False
		self.onLayoutFinish.append(self.readKeyPlaces)
		self.onClose.append(self.markClosed)
		try:
			makedirs(Paths.TEMP_DIR, exist_ok=True)
		except OSError as err:  # /tmp is full: no pictures, the texts are still shown
			print(f"[TMDB] {Paths.TEMP_DIR}: {err}")
		tmdbApi.applySettings()

	# ---------------------------------------------------------------- keys
	def readKeyPlaces(self):
		if hasattr(self, "parsedSkin"):  # built-in screen; in a screen of the active skin the keys stay where the skinner put them
			for color in ("red", "green", "yellow", "blue"):
				mark, text = self[f"mark_{color}"], self[f"key_{color}"]
				if mark.instance and text.instance:
					left, textLeft = mark.getPosition()[0], text.getPosition()[0]
					self.keyPlaces[color] = {"left": left, "right": textLeft + text.instance.size().width(), "indent": textLeft - left}
		self.placeKeys()

	def placeKeys(self):
		"""The keys in use stand side by side from the left, a key without a text leaves no gap."""
		used = [x for x in self.keyPlaces if self[f"key_{x}"].getText()]
		for color, place in zip(used, self.keyPlaces.values()):
			mark, text = self[f"mark_{color}"], self[f"key_{color}"]
			textLeft = place["left"] + self.keyPlaces[color]["indent"]  # the picture of a skin can be wider than the bar
			mark.move(place["left"], mark.getPosition()[1])
			text.move(textLeft, text.getPosition()[1])
			text.resize(place["right"] - textLeft, text.instance.size().height())

	def setActions(self, extra):
		actions = {
			"cancel": (self.exit, Text.EXIT),
			"red": (self.exit, Text.EXIT),
			"up": (self.keyUp, Text.UP),
			"down": (self.keyDown, Text.DOWN),
			"left": (self.keyLeft, Text.PAGE_UP),
			"right": (self.keyRight, Text.PAGE_DOWN),
			"nextBouquet": (self.scrollUp, Text.PAGE_UP),
			"prevBouquet": (self.scrollDown, Text.PAGE_DOWN),
			"menu": (self.openSetup, Text.SETUP),
		}
		actions.update(extra)
		self["actions"] = HelpableActionMap(self, "TMDbActions", actions, -1)

	def hasList(self):
		return "list" in self

	def move(self, how):
		if self.hasList():
			getattr(self["list"], how)()
			self.selectionChanged()
		elif how in ("up", "pageUp"):
			self.scrollUp()
		else:
			self.scrollDown()

	def keyUp(self):
		self.move("up")

	def keyDown(self):
		self.move("down")

	def keyLeft(self):
		self.move("pageUp")

	def keyRight(self):
		self.move("pageDown")

	def scrollUp(self):
		if self.scrollWidget:
			self[self.scrollWidget].pageUp()

	def scrollDown(self):
		if self.scrollWidget:
			self[self.scrollWidget].pageDown()

	def selectionChanged(self):
		"""Called after the list selection moved."""

	def openSetup(self):
		self.session.open(TmdbConfigScreen)

	def openAbout(self):
		from .about import TmdbScreenAbout  # loaded only when it is opened
		self.session.open(TmdbScreenAbout)

	def infoBox(self, text, timeout=3):
		self.session.open(MessageBox, text, MessageBox.TYPE_INFO, timeout=timeout)

	def openBroadcasts(self, names, media, year=""):
		from .broadcasts import TmdbScreenBroadcasts  # loaded only when it is opened
		self.session.open(TmdbScreenBroadcasts, names, media, year, self.itemId)

	def exit(self):
		self.close()

	def markClosed(self):
		self.alive = False
		self.delayTimer.stop()
		self.picTimer.stop()
		self.picQueue = {}
		self.picloads = {}

	# ---------------------------------------------------------------- async
	def runBg(self, func, callback, *args, **kwargs):
		def guarded(result, error):
			if getattr(self, "alive", False):
				callback(result, error)
		tmdbApi.runAsync(func, guarded, *args, **kwargs)

	def later(self, func, delay=300):
		self.delayed = func
		self.delayTimer.start(delay, True)

	def runDelayed(self):
		func, self.delayed = self.delayed, None
		if func and getattr(self, "alive", False):
			func()

	def setStatus(self, text):
		self["searchinfo"].setText(text)

	def fail(self, error=None):
		print(f"[TMDB] request failed: {tmdbApi.logText(error)}")
		self.setStatus(Text.FAIL)

	# ---------------------------------------------------------------- pictures
	def imageUrl(self, path, size=None):
		return formatHelper.imageUrl(path, size or config.plugins.tmdb.themoviedb_coversize.value)

	def hasWidget(self, widget):
		return widget in self and self[widget].instance is not None

	def showPic(self, widget, path, fallback=None):
		if not self.hasWidget(widget):
			return
		if not path or not exists(path):
			path = fallback
		if not path or not exists(path):
			self.hiddenPics.add(widget)
			self.queuePic(widget, None)
			return
		self.hiddenPics.discard(widget)
		loader = self.picloads.get(widget)
		if loader is None:
			loader = ePicLoad()
			loader.PictureData.get().append(lambda info=None, name=widget: self.picReady(name))
			self.picloads[widget] = loader
		size = self[widget].instance.size()
		loader.setPara((size.width(), size.height(), 1, 1, False, 1, pictureHelper.background))
		loader.startDecode(path)

	def picReady(self, widget):
		loader = self.picloads.get(widget)
		if not loader or not getattr(self, "alive", False) or not self.hasWidget(widget):
			return
		ptr = loader.getData()
		if ptr is not None and widget not in self.hiddenPics:
			self.queuePic(widget, ptr)

	def queuePic(self, widget, ptr):
		"""Collect the decoded pictures (None: hide the widget) for PIC_BATCH_MS and show them
		in one go: every single change of a picture is a redraw of the screen, and with large
		transparent layers several redraws per key look like a shutter."""
		self.picQueue[widget] = ptr
		if not self.picTimer.isActive():
			self.picTimer.start(self.PIC_BATCH_MS, True)

	def flushPics(self):
		queue, self.picQueue = self.picQueue, {}
		if not getattr(self, "alive", False):
			return
		for widget, ptr in queue.items():
			if not self.hasWidget(widget):
				continue
			if ptr is None:
				self[widget].hide()
				continue
			try:
				self[widget].instance.setPixmap(ptr.__deref__())
			except AttributeError:
				self[widget].instance.setPixmap(ptr)
			self[widget].show()

	def fetchPic(self, widget, urls, fileName, fallback=None, check=None):
		"""Show a cached file or download it; check() -> False drops stale results."""
		if not urls:
			self.showPic(widget, None, fallback)
			return
		if exists(fileName):
			pictureCache.used(fileName)
			self.showPic(widget, fileName, fallback)
			return

		def done(result, error):
			if check is None or check():
				self.showPic(widget, None if error else result, fallback)
		self.runBg(tmdbApi.downloadFile, done, urls, fileName)

	def backdropName(self):
		return join(Paths.TEMP_DIR, f"{self.media}-{self.itemId}-backdrop.jpg")

	def showBackdrop(self, path=None):
		if not config.plugins.tmdb.backdrop.value:
			return
		name = self.backdropName()
		if exists(name) or not path:
			self.showPic("backdrop", name)
		else:
			self.fetchPic("backdrop", formatHelper.imageUrl(path, "w1280"), name)

	# ---------------------------------------------------------------- video
	def openPlayer(self, url, title):
		# a second MoviePlayer is not allowed (singleton), and a screen on top of this one
		# (other screen, message) means the user went on: then the video is not started
		local = url.startswith("/")
		if MoviePlayer.instance is not None or not self.execing:
			if local:
				trailerHelper.removeTrailer(url)
			return
		ref = eServiceReference(4097, 0, url)
		ref.setName(title)
		if local:
			self.session.openWithCallback(lambda *args: trailerHelper.removeTrailer(url), TmdbPlayer, ref)
		else:
			self.session.open(TmdbPlayer, ref)

	def playVideo(self, video, title):
		if self.resolving:
			return
		if MoviePlayer.instance is not None:  # TMDB opened from a running movie
			self.session.open(MessageBox, _("Stop the running movie first."), MessageBox.TYPE_INFO, timeout=5)
			return
		if video.get("source") == "imdb":
			self.resolving = True
			self.runBg(trailerHelper.imdbStream, lambda url, error: self.imdbReady(url or video["url"], title), video["url"])
			return
		self.resolving = True
		self.setStatus(_("Loading trailer...") if config.plugins.tmdb.trailerquality.value == "360" else _("Downloading trailer, please wait..."))

		def start(stream, error):
			if not getattr(self, "alive", False):  # closed meanwhile
				if stream and stream.startswith("/"):
					trailerHelper.removeTrailer(stream)
				return
			self.resolving = False
			self.setStatus(title)
			if error or not stream:
				detail = f"\n\n{str(error)[:200]}" if error else ""
				self.session.open(MessageBox, _("Trailer could not be played.") + detail, MessageBox.TYPE_ERROR, timeout=8)
				return
			self.openPlayer(stream, title)
		tmdbApi.runAsync(trailerHelper.resolveTrailer, start, video["url"])

	def imdbReady(self, url, title):
		self.resolving = False
		self.openPlayer(url, title)


class TmdbConfigScreen(Setup):
	def __init__(self, session):
		Setup.__init__(self, session, "TMDB", plugin="Extensions/tmdb", PluginLanguageDomain="tmdb")
		self.setTitle(f"TMDB - The Movie Database v{__version__}")
		self["key_yellow"] = StaticText(_("About"))
		self["aboutActions"] = HelpableActionMap(self, ["ColorActions"], {"yellow": (self.openAbout, _("About TMDB"))}, prio=-1)
		self.onClose.append(tmdbApi.applySettings)

	def openAbout(self):
		from .about import TmdbScreenAbout  # loaded only when it is opened
		self.session.open(TmdbScreenAbout)


# ============================================================================
# Search / list screen
# ============================================================================
class TmdbScreen(TmdbBase):
	MAX_PAGE = 500  # TMDB announces more pages than it delivers
	layout = "TmdbScreen"  # built-in skin, see skins.py
	scrollWidget = "overview"

	LISTS = (
		(ListMode.TRENDING, _("Trending today")),
		(ListMode.CURRENT_MOVIES, _("Current movies in cinemas")),
		(ListMode.UPCOMING_MOVIES, _("Upcoming movies")),
		(ListMode.POPULAR_MOVIES, _("Popular movies")),
		(ListMode.BEST_RATED_MOVIES, _("Best rated movies")),
		(ListMode.TV_POPULAR, _("Popular series")),
		(ListMode.TV_TOP_RATED, _("Best rated series")),
		(ListMode.TV_ON_THE_AIR, _("Series on the air")),
		(ListMode.TV_AIRING_TODAY, _("Series airing today")),
		(ListMode.SIMILAR_MOVIES, _("Similar movies")),
		(ListMode.RECOMENDED_MOVIES, _("Recommendations")),
	)

	def __init__(self, session, text="", path="", results=None, keepTemp=False, browse=False, media=Media.MOVIE, title="", related=None, eventText=None):
		TmdbBase.__init__(self, session)
		path = path if isinstance(path, str) else ""  # the EPG lists of openViX hand over a number here
		self.fixedTitle = title  # header for a handed-over list (recommendations, collection, ...)
		self.rawText = str(text or "")
		self.text = titleHelper.cleanText(self.rawText)
		self.saveFilename = path
		if self.text and not results and not related:
			# eventText: (description, duration) of the event, None = the caller does not know it
			self.year = epgHelper.titleYear(self.rawText, eventText or (("", 0) if path else None))
		else:
			self.year = None
		self.results = results
		self.defaultMedia = media
		self.keepTemp = keepTemp
		self.mode = ListMode.TRENDING if (browse and not self.text) else ListMode.DEFAULT
		self.listTitle = _("Trending today")
		self.page = 1
		self.shownPage = 1  # page of the list on the screen: back to it when another one cannot be loaded
		self.totalPages = 1
		self.loading = False
		self.rows = []
		self.request = 0
		self.discover = {}  # {"media", "params"} of the list DISCOVER
		self.order = ""  # resultHelper.SORT_..., "" = as delivered
		self.kindFilter = ""  # resultHelper.SHOW_..., "" = everything
		self.allRows = []
		self.ref = {"id": None, "media": Media.MOVIE, "title": ""}
		if related:  # (mode, list title, ref): recommendations or similar titles of one movie / series, with paging
			self.mode, self.listTitle, self.ref = related
		self.autoOpened = False
		self.autoTimer = eTimer()
		self.autoTimer.callback.append(self.ok)
		self.setActions({
			"ok": (self.ok, Text.DETAILS),
			"green": (self.ok, Text.DETAILS),
			"yellow": (self.searchString, Text.EDIT),
			"blue": (self.menu, _("Choose a movie list")),
			"eventview": (self.searchString, Text.EDIT),
			"nextMarker": (self.nextPage, _("Next result page")),
			"prevMarker": (self.prevPage, _("Previous result page")),
			"nextBouquet": (self.chUp, _("Previous list page / overview up")),
			"prevBouquet": (self.chDown, _("Next list page / overview down")),
			"6": (self.showBroadcasts, Text.BROADCASTS),
			"7": (self.toggleFavourite, Text.FAVOURITE),
			"0": (self.sortMenu, Text.SORT),
		})
		self["key_green"].setText(_("Details"))
		self["key_yellow"].setText(Text.EDIT)
		self["key_blue"].setText(_("Lists"))
		self["list"] = TmdbList()
		self["overview"] = ScrollLabel("")
		for name, caption in (("title", _("Original title:")), ("lang", _("Language:")), ("rating", Text.RATING), ("date", _("Release:"))):
			self[name] = Label("-")
			self[f"{name}_txt"] = Label(caption)
		self.onLayoutFinish.append(self.start)
		self.onClose.append(self.autoTimer.stop)

	def start(self):
		self["hint"].setText(_("List end, FF/REW: page   MENU: setup"))
		if self.text or self.results or self.mode != ListMode.DEFAULT:
			self.search()
		else:
			# no title (e.g. a channel without EPG event): the keyboard opens once this screen
			# is shown; opening it from here, while the screen is created, is not allowed
			self.later(self.searchString, 50)

	# ---------------------------------------------------------------- data
	def menu(self):
		options = [(title, mode) for mode, title in self.LISTS]
		options.append((_("More lists"), "moreLists"))
		if self.current():
			options.append((_("Selected title and order"), "titleMenu"))
		self.session.openWithCallback(self.menuCallback, ChoiceBox, title=_("Choose a movie list"), list=options)

	def moreLists(self):
		options = [(_("Favourites"), ListMode.FAVOURITES), (_("Popular people"), ListMode.POPULAR_PEOPLE), (_("Discover movies"), "discoverMovies"),
			(_("Discover series"), "discoverSeries"), (_("Series from my bouquet"), "bouquetSeries"), (_("About TMDB"), "openAbout")]
		self.session.openWithCallback(self.menuCallback, ChoiceBox, title=_("More lists"), list=options)

	def titleMenu(self):
		row = self.current()
		if row:
			options = [(f"{Text.SORT} (0)", "sortMenu")]
			if row["media"] != Media.PERSON:
				options.append((f"{Text.BROADCASTS} (6)", "showBroadcasts"))
			known = favourites.contains(row["media"], row["id"])
			options.append((f"{_('Remove from favourites') if known else _('Add to favourites')} (7)", "toggleFavourite"))
			self.session.openWithCallback(self.menuCallback, ChoiceBox, title=row["title"], list=options)

	def menuCallback(self, choice):
		if choice is None:
			return
		if isinstance(choice[1], str):  # name of a method
			getattr(self, choice[1])()
			return
		if choice[1] in ListMode.RELATED_LISTS:
			row = self.current()
			if not row or row["media"] == Media.PERSON:
				self.setStatus(_("Select a movie or series first"))
				return
			self.ref = {"id": row["id"], "media": row["media"], "title": row["title"]}
		self.startList(choice[1], choice[0])

	def startList(self, mode, title, results=None):
		"""Show another list; results: a handed-over one, it has no pages."""
		self.results = results
		self.fixedTitle = title if results else ""
		self.listTitle = title
		self.mode = mode
		self.page = self.shownPage = self.totalPages = 1
		self.order = self.kindFilter = ""
		self.search()

	# ---------------------------------------------------------------- discover
	def choose(self, title, options, callback):
		"""ChoiceBox that calls callback(value, text) of the chosen entry."""
		def chosen(choice):
			if choice:
				callback(choice[1], choice[0])
		self.session.openWithCallback(chosen, ChoiceBox, title=title, list=options)

	def discoverMovies(self):
		self.discoverMenu(Media.MOVIE, _("Discover movies"))

	def discoverSeries(self):
		self.discoverMenu(Media.TV, _("Discover series"))

	def discoverMenu(self, media, title):
		new = {"sort_by": "first_air_date.desc" if media == Media.TV else "primary_release_date.desc", "vote_count.gte": 3,
			"first_air_date.lte" if media == Media.TV else "primary_release_date.lte": strftime("%Y-%m-%d")}
		free = {"with_watch_monetization_types": "free|ads", "watch_region": tmdbApi.region()}
		options = [(_("By genre"), "genre"), (_("By streaming provider"), "provider"), (_("New at a streaming provider"), "new"),
			(_("Free of charge"), free), (_("Produced in the language of the plugin"), {"with_original_language": tmdbApi.lang()})]

		def chosen(value, text):
			if value == "genre":
				self.loadChoices(media, title, self.fetchGenres, lambda number: {"with_genres": number})
			elif value in ("provider", "new"):
				extra = new if value == "new" else {}
				self.loadChoices(media, title, self.fetchProviders, lambda number: {"with_watch_providers": number, "watch_region": tmdbApi.region(), **extra})
			else:
				self.startDiscover(media, f"{title}: {text}", value)
		self.choose(title, options, chosen)

	@staticmethod
	def fetchGenres(media, language):
		api = tmdb.Genres()
		data = api.tv_list(language=language) if media == Media.TV else api.movie_list(language=language)
		return [(x.get("name") or "", x["id"]) for x in data.get("genres") or []]

	@staticmethod
	def fetchProviders(media, language):
		country = tmdbApi.region()
		data = tmdbApi.tmdbGet(f"watch/providers/{media}", watch_region=country, language=language)
		items = sorted(data.get(Key.RESULTS) or [], key=lambda x: (x.get("display_priorities") or {}).get(country, 999))
		return [(x.get(Key.PROVIDER) or "", x["provider_id"]) for x in items]

	def loadChoices(self, media, title, fetch, params):
		old = self["searchinfo"].getText()
		self.setStatus(Text.LOADING)

		def got(options, error):
			if error or not options:
				self.fail(error)
				return
			self.setStatus(old)
			self.choose(title, options, lambda number, text: self.startDiscover(media, f"{title}: {text}", params(number)))
		self.runBg(fetch, got, media, tmdbApi.lang())

	def startDiscover(self, media, title, params):
		self.discover = {"media": media, "params": {"sort_by": "popularity.desc", **params}}
		self.startList(ListMode.DISCOVER, title)

	def bouquetSeries(self):
		from .broadcasts import BouquetSeries  # loaded only when it is used
		BouquetSeries(self).start()

	# ---------------------------------------------------------------- one title
	def showBroadcasts(self):
		row = self.current()
		if row and row["media"] != Media.PERSON:
			self.itemId, self.media = row["id"], row["media"]
			self.openBroadcasts(formatHelper.unique([row["title"], row["otitle"]]), row["media"], row["year"])

	def toggleFavourite(self):
		row = self.current()
		if row:
			self.infoBox(favourites.toggle(row["raw"], row["media"]))
			if self.mode == ListMode.FAVOURITES:
				self.search()

	# ---------------------------------------------------------------- sort and filter
	def sortMenu(self):
		if not self.allRows:
			return
		options = [(_("Default order"), ("order", "")), (_("Best rating first"), ("order", resultHelper.SORT_RATING)), (_("Newest first"), ("order", resultHelper.SORT_NEW)),
			(_("Oldest first"), ("order", resultHelper.SORT_OLD)), (_("By title"), ("order", resultHelper.SORT_TITLE)), (_("Next broadcast first"), ("order", resultHelper.SORT_EVENT))]
		if self.results or self.mode == ListMode.FAVOURITES:  # complete lists; of the other ones only one page is known
			options += [(_("Show all"), ("kindFilter", "")), (_("Movies only"), ("kindFilter", resultHelper.SHOW_MOVIES)), (_("Series only"), ("kindFilter", resultHelper.SHOW_SERIES)),
				(_("Shows only (news, reality, talk)"), ("kindFilter", resultHelper.SHOW_SHOWS)), (_("Not released yet"), ("kindFilter", resultHelper.SHOW_COMING))]
		self.choose(Text.SORT, options, self.sortChosen)

	def sortChosen(self, value, text):
		setattr(self, *value)
		if self.order == resultHelper.SORT_EVENT and value[0] == "order":
			from .broadcasts import NextBroadcasts  # loaded only when it is used
			NextBroadcasts(self, [x for x in self.allRows if not x["event"] and x["media"] != Media.PERSON], self.fillRows).start()
		else:
			self.fillRows()

	def fillRows(self, selectLast=False):
		self.rows = resultHelper.filterRows(resultHelper.sortRows(self.allRows, self.order), self.kindFilter, strftime("%Y-%m-%d"))
		self.fillList(len(self.rows) - 1 if self.rows and selectLast else 0)
		if self.rows:
			self.setStatus(self.listHeader())
			self.selectionChanged()
			self.markRecorded()
		else:
			self["overview"].setText("")
			self.showPic("cover", Paths.NO_COVER)
			self.setStatus(textHelper.status(Text.NO_RESULTS))

	def fillList(self, index=0):
		names = textHelper.mediaLabels()
		self["list"].setEntries([(resultHelper.resultLabel(r, names), i, r["vote"], "", r.get("recorded")) for i, r in enumerate(self.rows)], index)

	def markRecorded(self):
		"""Titles that are already there as a recording. The folders are read in the background, once for all lists."""
		if not config.plugins.tmdb.recorded.value or all(x["media"] == Media.PERSON or "recorded" in x for x in self.rows):
			return
		from .recordings import recordings  # loaded only when it is used

		def ready(result, error):
			for row in self.rows:
				if row["media"] != Media.PERSON:
					row["recorded"] = recordings.find(row, self.saveFilename)
			if any(x.get("recorded") for x in self.rows):
				row = self.current()
				self.fillList(self.rows.index(row) if row else 0)
				if row and row.get("recorded"):
					self.showOverview(row)
		if recordings.fresh():
			ready(None, None)
		else:
			self.runBg(recordings.update, ready)

	def search(self, selectLast=False):
		"""selectLast: start at the last result (previous page loaded with UP / LEFT)"""
		self.loading = True
		self.setStatus(_("Search for %s ...") % self.text if self.mode == ListMode.DEFAULT else Text.LOADING)
		self.request += 1
		request = self.request

		def gotCurrent(data, error):  # FF pressed twice, other list or new search: drop the older answer
			if request == self.request:
				self.gotResults(data, error, selectLast)
		self.runBg(self.fetch, gotCurrent, self.mode, self.page, tmdbApi.lang())

	def fetch(self, mode, page, language):
		if self.results:
			return self.results
		if mode == ListMode.DEFAULT:
			return self.fetchSearch(page, language)
		if mode in ListMode.RELATED_LISTS:
			return self.fetchRelated(mode, page, language)
		if mode == ListMode.FAVOURITES:
			return {Key.RESULTS: favourites.load()}
		if mode == ListMode.DISCOVER:
			api = tmdb.Discover()
			return (api.tv if self.discover["media"] == Media.TV else api.movie)(page=page, language=language, include_adult=config.plugins.tmdb.adult.value, **self.discover["params"])
		return self.fetchList(mode, page, language)

	def fetchSearch(self, page, language):
		adult = config.plugins.tmdb.adult.value

		def search(query, queryLang):
			return tmdb.Search().multi(query=query, language=queryLang, page=page, include_adult=adult)
		data = search(self.text, language)
		if not data.get(Key.RESULTS) and language != "en":
			data = search(self.text, "en")
		if not data.get(Key.RESULTS):
			# EPG titles like "Title - Subtitle" / "Title: Episode" -> retry with the main title
			for sep in (" - ", ": "):
				short = titleHelper.cleanText(self.rawText.split(sep)[0]) if sep in self.rawText else ""
				if short and short != self.text:
					data = search(short, language)
					break
		if not data.get(Key.RESULTS):
			for variant in titleHelper.searchVariants(self.text):  # "Loewenzahn", "Berg-Doktor"
				data = search(variant, language)
				if data.get(Key.RESULTS):
					break
		return data

	def fetchRelated(self, mode, page, language):
		api = tmdbApi.mediaApi(self.ref["media"], self.ref["id"])
		if mode == ListMode.RECOMENDED_MOVIES:
			return api.recommendations(page=page, language=language)
		similar = api.similar if self.ref["media"] == Media.TV else api.similar_movies
		return similar(page=page, language=language)

	@staticmethod
	def fetchList(mode, page, language):
		lists = {
			ListMode.TRENDING: (lambda: tmdb.Trending("all", "day").info, False),
			ListMode.CURRENT_MOVIES: (lambda: tmdb.Movies().now_playing, True),
			ListMode.UPCOMING_MOVIES: (lambda: tmdb.Movies().upcoming, True),
			ListMode.POPULAR_MOVIES: (lambda: tmdb.Movies().popular, True),
			ListMode.BEST_RATED_MOVIES: (lambda: tmdb.Movies().top_rated, False),
			ListMode.TV_POPULAR: (lambda: tmdb.TV().popular, False),
			ListMode.TV_TOP_RATED: (lambda: tmdb.TV().top_rated, False),
			ListMode.TV_ON_THE_AIR: (lambda: tmdb.TV().on_the_air, False),
			ListMode.TV_AIRING_TODAY: (lambda: tmdb.TV().airing_today, False),
			ListMode.POPULAR_PEOPLE: (lambda: tmdb.People().popular, False),
		}
		if mode not in lists:
			return {}
		method, regional = lists[mode]
		params = {"page": page, "language": language}
		if regional:
			params["region"] = tmdbApi.region()
		return method()(**params)

	def listMedia(self):
		if self.mode in ListMode.TV_LISTS:
			return Media.TV
		if self.mode == ListMode.POPULAR_PEOPLE:
			return Media.PERSON
		if self.mode == ListMode.DISCOVER:
			return self.discover["media"]
		return self.ref["media"] if self.mode in ListMode.RELATED_LISTS else self.defaultMedia

	def gotResults(self, data, error, selectLast=False):
		self.loading = False
		if error is not None:
			self.page = self.shownPage
			self.fail(error)
			return
		self.shownPage = self.page
		data = data or {}
		results = data.get(Key.RESULTS) or []
		self.totalPages = max(1, min(data.get("total_pages") or 1, self.MAX_PAGE))
		if self.mode == ListMode.DEFAULT and not self.results:
			results = resultHelper.sortResults(results, self.text, self.year)
		media = self.listMedia()
		self.allRows = [resultHelper.parseSearchResult(x, media) for x in results if x.get("id")]
		if self.order == resultHelper.SORT_EVENT:  # would search the EPG again for every page
			self.order = ""
		self.fillRows(selectLast)
		if not self.allRows:
			self.setStatus(_("No results for %s") % (self.text if self.mode == ListMode.DEFAULT and not self.fixedTitle else self.listTitle))
			return
		self.maybeAutoOpen()

	def listHeader(self):
		page = f" ({_('page ')}{self.page}/{self.totalPages})" if self.totalPages > 1 else ""
		if self.mode == ListMode.DEFAULT:
			return f"{self.fixedTitle or _('Results for %s') % self.text}{page}"
		related = f" - {self.ref['title']}" if self.mode in ListMode.RELATED_LISTS else ""
		return f"{self.listTitle}{related}{page}"

	def maybeAutoOpen(self):
		real = [x for x in self.rows if x["media"] != Media.PERSON]
		if (config.plugins.tmdb.firsthit.value and self.mode == ListMode.DEFAULT and not self.results
				and not self.autoOpened and self.totalPages == 1 and len(self.rows) == 1 and real):
			self.autoOpened = True
			self.autoTimer.start(200, True)

	def current(self):
		cur = self["list"].getEntry()
		return self.rows[cur[1]] if cur and 0 <= cur[1] < len(self.rows) else None

	def selectionChanged(self):
		row = self.current()
		if not row:
			return
		self["title"].setText(row["otitle"] or "-")
		self["lang"].setText(row["lang"] or "-")
		self["rating"].setText(row["rating"])
		self["date"].setText(formatHelper.formatDate(row["date"]) or "-")
		self["title_txt"].setText(_("Known for:") if row["media"] == Media.PERSON else _("Original title:"))
		self.showOverview(row)
		self.later(lambda: self.loadSelection(row))

	def showOverview(self, row):
		lines = []
		if row["event"]:
			begin, channel = row["event"]
			lines.append(textHelper.highlight(f"{strftime('%a %d.%m. %H:%M', localtime(begin))}  {channel}"))
		if row.get("recorded"):
			lines.append(f"{textHelper.highlight(_('Already recorded:'))} {row['recorded']}")
		if lines:
			lines.append("")
		waiting = not row["overview"] and tmdbApi.lang() != "en" and row["media"] != Media.PERSON
		lines.append(row["overview"] or (Text.LOADING if waiting else Text.NO_DESCRIPTION))
		self["overview"].setText("\n".join(lines))

	def loadSelection(self, row):
		if self.current() is not row:
			return

		def stillSelected():
			return self.current() is row
		fallback = Paths.NO_COVER_P if row["media"] == Media.PERSON else Paths.NO_COVER
		self.fetchPic("cover", self.imageUrl(row["cover"]), join(Paths.TEMP_DIR, f"{row['media']}-{row['id']}.jpg"), fallback, stillSelected)
		if config.plugins.tmdb.backdrop.value:  # a title without a backdrop hides the one of the title before
			self.fetchPic("backdrop", formatHelper.imageUrl(row["backdrop"], "w780"), join(Paths.TEMP_DIR, f"{row['media']}-{row['id']}-backdrop780.jpg"), check=stillSelected)
		if not row["overview"] and row["media"] != Media.PERSON and tmdbApi.lang() != "en":
			self.runBg(tmdbApi.englishInfo, lambda data, err: self.gotEnglish(row, data), row["media"], row["id"])

	def gotEnglish(self, row, data):
		row["overview"] = ((data or {}).get(Key.OVERVIEW) or "").strip() or Text.NO_DESCRIPTION
		if self.current() is row:
			self.showOverview(row)

	def ok(self):
		row = self.current()
		if not row:
			return
		cover = join(Paths.TEMP_DIR, f"{row['media']}-{row['id']}.jpg")
		if row["media"] == Media.PERSON:
			self.session.open(TmdbScreenPerson, cover, row["id"], "0", Media.PERSON)
		else:
			self.session.open(TmdbScreenMovie, row["title"], row["media"], cover, row["id"], self.saveFilename, row["backdrop"])

	# the list shows one TMDB page (20 results): at its end UP / DOWN / LEFT / RIGHT
	# load the previous / next page, so all pages can be reached with the arrow keys
	def canPage(self, delta):
		target = self.page + delta
		return self.totalPages > 1 and not self.results and 1 <= target <= self.totalPages

	def atEnd(self, last):
		if not self.rows:
			return True
		index = self["list"].getSelectionIndex()
		return index >= len(self.rows) - 1 if last else index <= 0

	def pageAtEnd(self, delta):
		"""Load the next / previous TMDB page when the selection is at the end of the list. True: the key is used up."""
		if not self.atEnd(delta > 0):
			return False
		if not self.loading:  # a page is still loading: no second request
			if not self.canPage(delta):
				return False
			self.page += delta
			self.search(selectLast=delta < 0)
		return True

	def keyDown(self):
		if not self.pageAtEnd(1):
			TmdbBase.keyDown(self)

	def keyUp(self):
		if not self.pageAtEnd(-1):
			TmdbBase.keyUp(self)

	def keyRight(self):
		if not self.pageAtEnd(1):
			TmdbBase.keyRight(self)

	def keyLeft(self):
		if not self.pageAtEnd(-1):
			TmdbBase.keyLeft(self)

	def nextPage(self):
		if self.totalPages > 1 and not self.results:
			self.page = self.page + 1 if self.page < self.totalPages else 1
			self.search()

	def prevPage(self):
		if self.totalPages > 1 and not self.results:
			self.page = self.page - 1 if self.page > 1 else self.totalPages
			self.search()

	def chDown(self):
		if self.mode != ListMode.DEFAULT and self.totalPages > 1:
			self.nextPage()
		else:
			self.scrollDown()

	def chUp(self):
		if self.mode != ListMode.DEFAULT and self.totalPages > 1:
			self.prevPage()
		else:
			self.scrollUp()

	def searchString(self):
		self.session.openWithCallback(self.goSearch, VirtualKeyBoard, title=_("Search for Movie:"), text=self.text)

	def goSearch(self, newTitle):
		if newTitle:
			self.rawText = newTitle
			self.text = titleHelper.cleanText(newTitle) or newTitle
			self.year = titleHelper.extractYear(newTitle)
			self.mode = ListMode.DEFAULT
			self.results = None
			self.fixedTitle = ""
			self.order = self.kindFilter = ""
			self.page = self.shownPage = self.totalPages = 1
			self.autoOpened = True  # no auto-open after a manual search
			self.search()
		elif not self.rows:
			self.exit()

	def exit(self):
		if not self.keepTemp and isdir(Paths.TEMP_DIR):
			rmtree(Paths.TEMP_DIR, ignore_errors=True)
		self.close()


# ============================================================================
# Files next to the recording / movie file
# ============================================================================
class SaveFiles:
	"""For screens with session and saveFilename (path of the recording, movie or folder, "" without one)."""
	saveFilename = ""

	@staticmethod
	def fileBase(path):
		"""Files of a folder have its name and are inside of it: enigma2 and EMC look there."""
		if isdir(path):
			path = path.rstrip("/")
			return join(path, basename(path))
		return titleHelper.cleanEnd(path)

	def isFolder(self):
		return isdir(self.saveFilename)

	def target(self, suffix):
		return f"{self.fileBase(self.saveFilename)}{suffix}"

	@staticmethod
	def resizeCopy(src, dst, quality):
		part = f"{dst}.part"  # a full disk leaves the old file as it was
		try:
			if Image and quality != "original":
				width, height = quality.split("x", 1)
				img = Image.open(src).convert("RGB")
				img = img.resize((int(width), int(height)), getattr(Image, "Resampling", Image).LANCZOS)
				img.save(part, "JPEG", quality=90)
			else:
				copyfile(src, part)
			replace(part, dst)
		finally:
			if exists(part):
				remove(part)

	@staticmethod
	def copyFolderImage(cover):
		"""folder.jpg: shown by enigma2 for every file of the folder without an own cover."""
		copyfile(cover, join(dirname(cover), "folder.jpg"))

	def saveImage(self, src, suffix, quality, message):
		if not (exists(self.saveFilename) and exists(src)):
			return
		try:
			self.resizeCopy(src, self.target(suffix), quality)
			if suffix == ".jpg" and self.isFolder() and config.plugins.tmdb.folderimage.value:
				self.copyFolderImage(self.target(suffix))
			self.session.open(MessageBox, message, type=MessageBox.TYPE_INFO, timeout=3)
		except (OSError, ValueError) as err:
			print(f"[TMDB] Error saving {suffix}: {tmdbApi.logText(err)}")
			self.session.open(MessageBox, _("The picture could not be saved."), type=MessageBox.TYPE_ERROR, timeout=5)

	def downloadImage(self, path, suffix, quality, message):
		"""Load a picture of TMDB in the size that is needed and save it."""
		size = "original" if quality == "original" else formatHelper.imageSize(quality, suffix == Paths.BACKDROP_SUFFIX)

		def got(fileName, error):
			if error:
				self.session.open(MessageBox, _("The picture could not be loaded."), type=MessageBox.TYPE_ERROR, timeout=5)
			else:
				self.saveImage(fileName, suffix, quality, message)
		self.runBg(tmdbApi.downloadFile, got, formatHelper.imageUrl(path, size), join(Paths.TEMP_DIR, f"save-{size}-{basename(path)}"))

	def saveLogo(self, path):
		self.downloadImage(path, ".logo.png", "original", _("Title logo saved!"))

	def saveText(self, text):
		if exists(self.saveFilename) and text:
			try:
				with open(self.target(".txt"), "w", encoding="utf-8") as handle:
					handle.write(text)
				self.session.open(MessageBox, _("Movie description saved!"), type=MessageBox.TYPE_INFO, timeout=3)
			except OSError as err:
				print(f"[TMDB] Error saving TXT file! {err}")

	def askEit(self, title, short, extended, runtime):
		if not exists(self.saveFilename):
			return

		def write(confirmed):
			if confirmed:
				self.writeEit(title, short, extended, runtime)
		if exists(self.target(".eit")):
			self.session.openWithCallback(write, MessageBox, _("The EIT file already exists. Overwrite it?"), MessageBox.TYPE_YESNO, default=False)
		else:
			write(True)

	def writeEit(self, title, short, extended, runtime):
		path = self.target(".eit")
		part = f"{path}.part"  # a full disk leaves the old file as it was
		try:
			old = b""
			if exists(path):
				with open(path, "rb") as handle:
					old = handle.read(eitHelper.EIT_HEADER)
			if len(old) == eitHelper.EIT_HEADER:  # recording: keep its event id, start and duration
				eventId, timing = int.from_bytes(old[:2], "big"), old[2:10]
			else:
				created = int(getmtime(self.saveFilename))
				eventId, timing = 0, eitHelper.eitTiming(created // 86400, gmtime(created)[3:6], (runtime or 0) * 60)
			try:
				with open(part, "wb") as out:
					out.write(eitHelper.buildEit(title, short, extended, timing, eventId))
				replace(part, path)
			finally:
				if exists(part):
					remove(part)
		except OSError as err:
			print(f"[TMDB] Error saving EIT file! {err}")
			self.session.open(MessageBox, _("The EIT file could not be saved."), type=MessageBox.TYPE_ERROR, timeout=5)
			return
		self.session.open(MessageBox, _("EIT file saved!"), type=MessageBox.TYPE_INFO, timeout=3)

	def savedFiles(self):
		"""Pictures and texts that are there -> [(name for the user, path)]"""
		if not exists(self.saveFilename):
			return []
		names = [(_("Cover"), ".jpg"), (_("Backdrop"), Paths.BACKDROP_SUFFIX), (_("Title logo"), ".logo.png"), (_("Description (TXT file)"), ".txt")]
		if not self.isFolder():
			names.append((_("Description (EIT file)"), ".eit"))
		files = [(name, self.target(suffix)) for name, suffix in names]
		if self.isFolder():
			files.insert(1, (_("Cover"), join(dirname(self.target(".jpg")), "folder.jpg")))
		return [x for x in files if isfile(x[1])]

	def deleteMenu(self):
		files = self.savedFiles()
		if not files:
			self.infoBox(_("There are no saved files."))
			return
		options = [(f"{name}: {basename(path)}", [path]) for name, path in files]
		own = [path for name, path in files if not path.endswith(".eit")]
		if len(own) > 1:  # the EIT file of a recording comes from the EPG: only on its own
			options.append((_("All pictures and the TXT file"), own))

		def chosen(choice):
			if choice:
				names = "\n".join(basename(x) for x in choice[1])
				question = f"{_('Really delete these files?')}\n\n{names}"
				self.session.openWithCallback(lambda answer: self.deleteFiles(choice[1]) if answer else None, MessageBox, question, MessageBox.TYPE_YESNO, default=False)
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Delete saved files"), list=options)

	def deleteFiles(self, paths):
		failed = []
		for path in paths:
			try:
				remove(path)
			except OSError as err:
				print(f"[TMDB] Error deleting {path}: {err}")
				failed.append(basename(path))
		if failed:
			self.session.open(MessageBox, f"{_('Could not be deleted:')}\n\n" + "\n".join(failed), type=MessageBox.TYPE_ERROR, timeout=8)
		else:
			self.infoBox(_("Deleted!"))


# ============================================================================
# Movie / series details
# ============================================================================
class TmdbScreenMovie(TmdbBase, SaveFiles):
	CAST_SLOTS = 6  # the skin shows fewer with a larger font
	layout = "TmdbScreenMovie"  # built-in skin, see skins.py
	scrollWidget = "fulldescription"
	ROWS = ("year", "runtime", "country", "genre", "director", "author", "studio", "extra", "providers")

	def __init__(self, session, mname, media, coverName, fid, saveFilename, backdrop=None):
		TmdbBase.__init__(self, session, ["fsklogo", "titlelogo", "trailerpic", "trailerplay"] + [f"castpic{x}" for x in range(self.CAST_SLOTS)])
		self.mname = mname
		self.media = media
		self.movie = media == Media.MOVIE
		self.coverName = coverName
		self.backdrop = backdrop if backdrop and not str(backdrop).startswith("http") else None
		self.itemId = str(fid)
		pictures = [f"{self.media}-{self.itemId}.jpg", basename(self.backdropName())]  # they are saved from the cache
		pictureCache.keep(pictures)
		self.onClose.append(lambda: pictureCache.release(pictures))
		self.details = {}
		self.saveFilename = saveFilename
		self.text = ""
		self.info = {}  # parseDetails()
		self.logoReady = False
		self.videos = []
		self.videosComplete = False  # the answers of TMDB and IMDb are there
		self.setActions({
			"ok": (self.openCast, Text.CAST),
			"green": (self.openCast, Text.CAST),
			"yellow": (self.openTrailers, Text.TRAILERS),
			"blue": (self.menu, _("More")),
			"eventview": (self.openReviews, Text.REVIEWS),
			"showMovies": (self.openTrailers, Text.TRAILERS),
			"play": (self.playFirst, Text.PLAY),
			"1": (self.openCast, Text.CAST),
			"2": (self.openTrailers, Text.TRAILERS),
			"3": (self.openGallery, Text.IMAGES),
			"4": (self.openReviews, Text.REVIEWS),
			"5": (self.keyFive, f"{Text.SEASONS} / {Text.RECOMMENDATIONS}"),
			"6": (self.showBroadcasts, Text.BROADCASTS),
			"7": (self.toggleFavourite, Text.FAVOURITE),
		})
		captions = {"year": _("Release:"), "runtime": _("Runtime:"), "country": _("Countries:"), "genre": _("Genre:"),
			"director": _("Director:"), "author": _("Author:"), "studio": _("Studio:"), "extra": _("Info:"), "providers": _("Streaming:")}
		if not self.movie:
			captions.update({"director": _("Created by:"), "studio": _("Network:"), "runtime": _("Seasons:")})
		for name in self.ROWS:
			self[name] = Label("-")
			self[f"{name}_txt"] = Label(captions[name])
		for name in ("rating", "votes_brackets", "fsk", "trailer"):
			self[name] = Label("")
		for i in range(self.CAST_SLOTS):
			self[f"castname{i}"] = Label("")
		self["fulldescription"] = ScrollLabel("")
		self["key_green"].setText(Text.CAST)
		self["key_yellow"].setText(Text.TRAILERS)
		self["key_blue"].setText(_("More"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(_("INFO: reviews   3: images   5: more"))
		self.setStatus(Text.LOADING)
		self.showPic("cover", self.coverName)
		self.showBackdrop(self.backdrop)
		self.runBg(self.fetch, self.gotDetails, tmdbApi.lang())

	def fetch(self, language):
		return tmdbApi.fetchDetails(self.media, self.itemId, language, self.wantsLogo() or bool(self.saveFilename))

	# ---------------------------------------------------------------- title logo
	def wantsLogo(self):
		return bool(Image) and config.plugins.tmdb.titlelogo.value and self.hasWidget("titlelogo")

	def setStatus(self, text):
		"""The title is shown as its logo, every other text (loading, errors) as text."""
		logo = self.logoReady and text == self.mname
		TmdbBase.setStatus(self, "" if logo else text)
		if logo:
			self["titlelogo"].show()
		elif self.hasWidget("titlelogo"):
			self["titlelogo"].hide()

	def loadLogo(self, path):
		size = self["titlelogo"].instance.size()
		target = join(Paths.TEMP_DIR, f"{self.media}-{self.itemId}-logo-{size.width()}x{size.height()}.png")

		def work():
			if exists(target):
				return target
			source = tmdbApi.downloadFile(formatHelper.imageUrl(path, "w500"), join(Paths.TEMP_DIR, f"logo-{basename(path)}"))
			return pictureHelper.prepareLogo(source, target, size.width(), size.height())
		self.runBg(work, self.gotLogo)

	def gotLogo(self, path, error):
		if path and not error:
			self["titlelogo"].instance.setPixmapFromFile(path)
			self.logoReady = True
			if self["searchinfo"].getText() == self.mname:
				self.setStatus(self.mname)

	def imdbId(self):
		return (self.details.get("external_ids") or {}).get("imdb_id") or self.details.get("imdb_id") if self.details else None

	def gotImdb(self, videos, error):
		"""IMDb trailers come after the details (IMDb can be slow): they play directly, so they go first."""
		self.videosComplete = error is None
		if videos:
			self.videos = videos + [x for x in self.videos if x.get("source") != "imdb"]
			self.showTrailerZone()

	def gotDetails(self, data, error):
		if error is not None or not data:
			self.fail(error)
			return
		self.details = data
		self.setStatus(self.mname)
		info = detailsHelper.parseDetails(data, self.movie, tmdbApi.region(), textHelper.labels())
		self.info = info
		self.videos = info["trailers"]
		logo = detailsHelper.titleLogo(data, tmdbApi.lang()) if self.wantsLogo() else ""
		if logo:
			self.loadLogo(logo)
		self.showRows(info)
		self.showText(info)
		self.showCertification(info)
		self.showImages(data)
		self.showCast(info["cast"])
		self.showTrailerZone()
		if self.imdbId():
			self.runBg(trailerHelper.imdbVideos, self.gotImdb, self.imdbId())
		else:
			self.videosComplete = True

	def showRows(self, info):
		for name in self.ROWS:
			self[name].setText(info.get(name) or "-")
		first = info["date"] if self.movie else info["year"]
		state = textHelper.STATUS_TEXT.get(info["status"], info["status"]) if info["status"] != "Released" else ""
		self["year"].setText(" | ".join(x for x in (first, state) if x) or "-")
		self["rating"].setText(info["rating"])
		self["votes_brackets"].setText(f"({info['votes']})")

	def showText(self, info):
		text = textHelper.detailsText(info, self.mname)
		self.text = textHelper.plainText(text)
		self["fulldescription"].setText(text)

	def showCertification(self, info):
		logo, text = detailsHelper.certificationLogo(info["certs"], tmdbApi.region(), lambda name: exists(join(Paths.PIC_DIR, f"{name}.png")), info.get("origin"))
		if logo:
			self.showPic("fsklogo", join(Paths.PIC_DIR, f"{logo}.png"))
		elif text:
			self["fsk"].setText(text)

	def showImages(self, data):
		# not shown yet: the file alone says nothing, the list can have loaded it after start()
		if not exists(self.coverName) and data.get(Key.POSTER):
			self.coverName = join(Paths.TEMP_DIR, f"{self.media}-{self.itemId}.jpg")
			self.fetchPic("cover", self.imageUrl(data[Key.POSTER]), self.coverName, Paths.NO_COVER)
		elif "cover" not in self.picloads:
			self.showPic("cover", self.coverName, Paths.NO_COVER)
		if data.get(Key.BACKDROP) and "backdrop" not in self.picloads:
			self.showBackdrop(data[Key.BACKDROP])

	def showCast(self, cast):
		enabled = config.plugins.tmdb.castpics.value
		for i in range(self.CAST_SLOTS):
			person = cast[i] if enabled and i < len(cast) and self.hasWidget(f"castname{i}") else None
			if person:
				self[f"castname{i}"].setText(f"{person['name']}\n{person['role']}".strip())
				self.fetchPic(f"castpic{i}", formatHelper.imageUrl(person["profile"], "w185"), join(Paths.TEMP_DIR, f"person-{person['id']}-w185.jpg"), Paths.NO_COVER_P)
			else:
				self[f"castname{i}"].setText("")
				self.showPic(f"castpic{i}", None)

	def showTrailerZone(self):
		if not self.videos:
			self["trailer"].setText(_("No trailer available."))
			self.showPic("trailerplay", None)
			self.showPic("trailerpic", None)
			return
		count = len(self.videos)
		self["trailer"].setText(f"{Text.TRAILERS} ({count})\nPLAY  /  2")
		first = self.videos[0]
		self.fetchPic("trailerpic", trailerHelper.videoThumbs(first), trailerHelper.videoThumbFile(first))

	# ---------------------------------------------------------------- sub screens
	def playFirst(self):
		if self.videos:
			self.playVideo(self.videos[0], self.mname)
		else:
			self.openTrailers()

	def openTrailers(self):
		self.session.open(TmdbScreenTrailers, self.mname, self.itemId, self.media, self.videos if self.videosComplete else self.videos or None, self.imdbId())

	def openCast(self):
		people = self.details.get("credits" if self.movie else "aggregate_credits")
		self.session.open(TmdbScreenCast, self.mname, self.itemId, self.media, people=people, seasons=self.details.get("seasons"))

	def openGallery(self):
		self.session.open(TmdbScreenGallery, self.mname, self.itemId, self.media, self.saveFilename)

	def showBroadcasts(self):
		names = formatHelper.unique([self.mname, *titleHelper.itemTitles(self.details)])
		self.openBroadcasts(names, self.media, (self.details.get(Key.RELEASE) or "")[:4])

	def toggleFavourite(self):
		if self.details:
			self.infoBox(favourites.toggle(self.details, self.media))

	def openReviews(self):
		self.session.open(TmdbScreenReviews, self.mname, self.itemId, self.media)

	def openSeasons(self):
		self.session.open(TmdbScreenSeason, self.mname, self.itemId, self.media, self.details, self.saveFilename)

	def keyFive(self):
		if self.movie:
			self.openRelated("recommendations", Text.RECOMMENDATIONS)
		else:
			self.openSeasons()

	def menu(self):
		options = [(Text.TRAILERS, "trailers"), (Text.IMAGES, "gallery"), (Text.REVIEWS, "reviews"), (Text.CAST, "cast")]
		if not self.movie:
			options.append((Text.SEASONS, "seasons"))
		options += [(Text.RECOMMENDATIONS, "recommendations"), (_("Similar"), "similar")]
		collection = (self.details or {}).get("belongs_to_collection")
		if collection:
			options.append((f"{Text.COLLECTION}: {collection.get('name', '')}", "collection"))
		options.append((Text.BROADCASTS, "broadcasts"))
		if self.details:
			known = favourites.contains(self.media, self.itemId)
			options.append((_("Remove from favourites") if known else _("Add to favourites"), "favourite"))
		if self.info and isdir(resolveFilename(SCOPE_PLUGINS, "Extensions/SubsSupport")):
			options.append((_("Search subtitles"), "subtitles"))
		if self.saveFilename:
			options.append((_("Save or delete files"), "files"))
		self.session.openWithCallback(self.menuCallback, ChoiceBox, title=self.mname, list=options)

	def fileMenu(self):
		options = [(_("Save description + cover + backdrop"), "all"), (_("Save movie description"), "txt")]
		if not self.isFolder():
			options.append((_("Save movie description as EIT file"), "saveEit"))
		options += [(_("Save movie cover"), "cover"), (_("Save movie backdrop"), "backdrop"), (_("Save backdrop as cover"), "backdrop_cover")]
		if detailsHelper.titleLogo(self.details, tmdbApi.lang()):
			options.append((_("Save title logo"), "logo"))
		options.append((_("Choose the picture to save"), "gallery"))
		if self.savedFiles():
			options.append((_("Delete saved files"), "delete"))
		self.session.openWithCallback(self.menuCallback, ChoiceBox, title=self.mname, list=options)

	def menuCallback(self, choice):
		if choice is None:
			return
		actions = {
			"trailers": self.openTrailers, "gallery": self.openGallery, "reviews": self.openReviews,
			"cast": self.openCast, "seasons": self.openSeasons, "txt": self.createTxt, "delete": self.deleteMenu, "files": self.fileMenu,
			"saveEit": self.saveEit, "subtitles": self.searchSubtitles, "broadcasts": self.showBroadcasts, "favourite": self.toggleFavourite,
			"logo": lambda: self.saveLogo(detailsHelper.titleLogo(self.details, tmdbApi.lang())),
			"cover": self.saveCover, "backdrop": self.saveBackdrop, "backdrop_cover": self.saveBackdropCover, "all": self.saveAll,
		}
		if choice[1] in actions:
			actions[choice[1]]()
		else:
			self.openRelated(choice[1], choice[0])

	def openRelated(self, kind, label):
		if kind != "collection":  # recommendations / similar: the list screen pages through them itself
			mode = ListMode.RECOMENDED_MOVIES if kind == "recommendations" else ListMode.SIMILAR_MOVIES
			ref = {"id": self.itemId, "media": self.media, "title": self.mname}
			self.session.open(TmdbScreen, self.mname, keepTemp=True, media=self.media, related=(mode, label, ref))
			return
		self.relatedTitle = label
		self.runBg(self.fetchCollection, self.gotCollection, tmdbApi.lang())

	def fetchCollection(self, language):
		collection = self.details.get("belongs_to_collection") or {}
		parts = tmdb.Collections(collection.get("id")).info(language=language).get("parts", [])
		parts.sort(key=lambda part: part.get(Key.RELEASE) or "9999")
		return {Key.RESULTS: parts, "total_pages": 1}

	def gotCollection(self, data, error):
		if error or not data or not data.get(Key.RESULTS):
			self.session.open(MessageBox, textHelper.status(Text.NO_RESULTS), MessageBox.TYPE_INFO, timeout=3)
			return
		self.session.open(TmdbScreen, self.mname, results=data, keepTemp=True, media=self.media, title=self.relatedTitle)

	def exit(self):
		self.close(True)

	# ---------------------------------------------------------------- files
	def saveCover(self):
		if self.coverName.startswith(Paths.TEMP_DIR):
			self.saveImage(self.coverName, ".jpg", config.plugins.tmdb.coverQuality.value, Text.COVER_SAVED)

	def saveBackdrop(self):
		self.saveImage(self.backdropName(), Paths.BACKDROP_SUFFIX, config.plugins.tmdb.backdropQuality.value, Text.BACKDROP_SAVED)

	def saveBackdropCover(self):
		self.saveImage(self.backdropName(), ".jpg", config.plugins.tmdb.backdropQuality.value, Text.COVER_SAVED)

	def saveAll(self):
		self.createTxt()
		self.saveCover()
		self.saveBackdrop()

	def createTxt(self):
		self.saveText(self.text)

	def saveEit(self):
		"""Description for the movie list of enigma2, which reads it for recordings and for mkv, mp4 ..."""
		if self.info:
			self.askEit(self.plainTitle(), *eitHelper.eitTexts(self.info, textHelper.labels()), self.details.get("runtime"))

	def plainTitle(self):
		return self.details.get(Key.TITLE) or self.details.get("name") or self.mname

	def searchSubtitles(self):
		try:
			from Plugins.Extensions.SubsSupport.subtitles import E2SubsSeeker, SubsSearch, initSubsSettings
			settings = initSubsSettings().search
			titles = detailsHelper.subtitleTitles(self.plainTitle(), self.info["year"], self.movie, basename(self.saveFilename))
			self.session.open(SubsSearch, E2SubsSeeker(self.session, settings), settings, filepath=None if self.isFolder() else self.saveFilename or None, searchTitles=titles, standAlone=True)
		except Exception as err:  # other plugin, other version: must not take enigma2 down
			print(f"[TMDB] SubsSupport: {err}")
			self.session.open(MessageBox, _("SubsSupport could not be opened."), type=MessageBox.TYPE_ERROR, timeout=5)


# ============================================================================
# Cast & crew with a detail card
# ============================================================================
class TmdbScreenCast(TmdbBase):
	layout = "TmdbScreenCast"  # built-in skin, see skins.py
	scrollWidget = "data"

	def __init__(self, session, mname, fid, media, *oldArgs, people=None, seasons=None):  # tmdbScreenPeople callers pass credits, info
		TmdbBase.__init__(self, session)
		self.loaded = people  # cast and crew from the details
		self.mname = mname
		self.itemId = str(fid)
		self.media = media
		self.seasons = [self.seasonEntry(x) for x in seasons or []]
		self.people = {"cast": [], "crew": [], "seasons": self.seasons}  # seasons: with the cast of the expanded ones
		self.kind = "cast"
		self.persons = {}
		actions = {
			"ok": (self.ok, Text.DETAILS),
			"green": (self.ok, Text.DETAILS),
			"yellow": (self.toggle, f"{Text.CAST} / {Text.CREW}"),
		}
		if self.seasons:
			actions["blue"] = (self.showSeasons, f"{Text.CAST} / {Text.SEASONS}")
		self.setActions(actions)
		self["list"] = TmdbList(twoLines=True)
		for name in ("name", "role", "facts", "data"):
			self[name] = Label("") if name != "data" else ScrollLabel("")
		self["key_green"].setText(_("Details"))
		self["key_yellow"].setText(Text.CREW)
		self["key_blue"].setText(Text.SEASONS if self.seasons else "")
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(Text.SCROLL)
		self.showBackdrop()
		if self.loaded:
			self.gotData(self.loaded, None)
		else:
			self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		if self.media == Media.MOVIE:
			return tmdb.Movies(self.itemId).credits(language=language)
		return tmdbApi.tvCredits(self.itemId, language)

	def gotData(self, data, error):
		if error or not data:
			self.fail(error)
			return
		self.people["cast"] = [detailsHelper.parseCast(x) for x in data.get("cast", [])]
		crew = sorted(data.get("crew", []), key=lambda c: (c.get(Key.DEPARTMENT) != "Directing", c.get(Key.DEPARTMENT) != Key.WRITING))
		self.people["crew"] = [detailsHelper.parseCrew(x) for x in crew]
		self.fill()

	def fill(self, index=0):
		items = self.people[self.kind]
		entries = []
		for i, person in enumerate(items):
			if "children" in person:
				entries.append((person["name"], i, "", person["role"] or " "))
				continue
			role = person["role"]
			if person["episodes"]:
				role = f"{role}  ·  {textHelper.episodesText(person['episodes'])}" if role else textHelper.episodesText(person["episodes"])
			indent, indentSmall = ("     ", "      ") if self.kind == "seasons" else ("", "")  # two font sizes
			entries.append((indent + person["name"], i, "", indentSmall + (role or person["dept"] or " ")))
		self["list"].setEntries(entries, index)
		self.showStatus()
		self["key_yellow"].setText(Text.CREW if self.kind == "cast" else Text.CAST)
		self["key_blue"].setText(Text.SEASONS if self.seasons and self.kind != "seasons" else "")
		if items:
			self.selectionChanged()
		else:
			self.showPerson(None)

	def showStatus(self):
		if self.kind == "seasons":
			text = Text.LOADING if any(x["loading"] for x in self.seasons) else f"{self.mname} - {Text.CAST} / {Text.SEASONS}"
		else:
			text = f"{self.mname} - {Text.CAST if self.kind == 'cast' else Text.CREW} ({len(self.people[self.kind])})"
		self.setStatus(text)

	# ---------------------------------------------------------------- cast per season
	@staticmethod
	def seasonEntry(season):
		aired = season.get(Key.AIR_DATE)
		return {"id": str(season.get("id")), "season": season.get(Key.SEASON_NO), "title": season.get("name", ""), "name": season.get("name", ""),
			"role": f"{_('Aired')}: {formatHelper.formatDate(aired)}" if aired else "", "cover": formatHelper.imageUrl(season.get(Key.POSTER)),
			"overview": season.get(Key.OVERVIEW) or "", "expanded": False, "loading": False, "children": None}

	def showSeasons(self):
		if self.kind != "seasons":
			self.kind = "seasons"
			self.fill()

	def refreshSeasons(self):
		current = self.current() if self.kind == "seasons" else None  # stays selected
		flat = []
		for season in self.seasons:
			flat.append(season)
			if season["expanded"]:
				flat += season["children"]
		self.people["seasons"] = flat
		if self.kind == "seasons":
			self.fill(next((n for n, e in enumerate(flat) if e is current), 0))

	def expand(self, season):
		"""The cast of a season is loaded when it is expanded for the first time."""
		if season["loading"]:
			return
		if season["children"] is not None:
			season["expanded"] = not season["expanded"]
			self.refreshSeasons()
			return
		season["loading"] = True
		self.showStatus()
		self.runBg(self.fetchSeason, lambda data, err: self.gotSeason(season, data, err), season["season"], tmdbApi.lang())

	def fetchSeason(self, number, language):
		return tmdb.TV_Seasons(self.itemId, number).credits(language=language)

	def gotSeason(self, season, data, error):
		season["loading"] = False
		self.showStatus()
		if error or data is None:  # stays collapsed, the next OK tries again
			if self.kind == "seasons":
				self.fail(error)
			return
		season["children"] = [detailsHelper.parseCast(x) for x in data.get("cast") or []]
		season["name"] = f"{season['title']} / {len(season['children'])}"
		season["expanded"] = True
		self.refreshSeasons()

	def toggle(self):
		self.kind = "crew" if self.kind == "cast" else "cast"
		self.fill()

	def current(self):
		cur = self["list"].getEntry()
		items = self.people[self.kind]
		return items[cur[1]] if cur and 0 <= cur[1] < len(items) else None

	def selectionChanged(self):
		person = self.current()
		if person and "children" in person:
			self.showSeason(person)
			return
		self["key_green"].setText(_("Details"))
		self.showPerson(person)
		if person:
			self.later(lambda: self.loadPerson(person))

	def showSeason(self, season):
		self["key_green"].setText(Text.COLLAPSE if season["expanded"] else Text.EXPAND)
		self["name"].setText(season["name"])
		self["role"].setText(season["role"])
		self["facts"].setText("")
		self["data"].setText(season["overview"])
		fileName = join(Paths.TEMP_DIR, f"{self.media}-{self.itemId}-{season['id']}.jpg")  # as in the season screen
		self.later(lambda: self.fetchPic("cover", season["cover"], fileName, Paths.NO_COVER, lambda: self.current() is season))

	def showPerson(self, person):
		if not person:
			for name in ("name", "role", "facts", "data"):
				self[name].setText("")
			self.showPic("cover", Paths.NO_COVER_P)
			return
		self["name"].setText(person["name"])
		role = person["role"]
		if person["episodes"]:
			role = f"{role}\n{textHelper.episodesText(person['episodes'])}"
		self["role"].setText(role)
		cached = self.persons.get(person["id"])
		self["facts"].setText("\n".join(detailsHelper.personFacts(cached, textHelper.labels(), textHelper.today())) if cached else Text.LOADING)
		self["data"].setText((cached or {}).get("biography") or ("" if cached else Text.LOADING) or Text.NO_DESCRIPTION)

	def loadPerson(self, person):
		if self.current() is not person:
			return

		def stillSelected():
			return self.current() is person
		self.fetchPic("cover", self.imageUrl(person["profile"], "w342"), join(Paths.TEMP_DIR, f"person-{person['id']}.jpg"), Paths.NO_COVER_P, stillSelected)
		if person["id"] not in self.persons:
			self.runBg(self.fetchPerson, lambda data, err: self.gotPerson(person, data), person["id"], tmdbApi.lang())

	@staticmethod
	def fetchPerson(pid, language):
		data = tmdb.People(pid).info(language=language, append_to_response="external_ids")
		if not data.get("biography") and language != "en":
			data["biography"] = tmdb.People(pid).info(language="en").get("biography", "")
		return data

	def gotPerson(self, person, data):
		self.persons[person["id"]] = data or {}
		if self.current() is person:
			self.showPerson(person)

	def ok(self):
		person = self.current()
		if person and "children" in person:
			self.expand(person)
		elif person:
			self.session.open(TmdbScreenPerson, join(Paths.TEMP_DIR, f"person-{person['id']}.jpg"), person["id"], self.itemId, self.media)


# ============================================================================
# Person
# ============================================================================
class TmdbScreenPerson(TmdbBase):
	layout = "TmdbScreenPerson"  # built-in skin, see skins.py
	scrollWidget = "fulldescription"

	def __init__(self, session, coverName, fid, tid, media):
		TmdbBase.__init__(self, session)
		self.coverName = coverName
		self.pid = str(fid)
		self.itemId = str(tid)
		self.media = media
		self.mname = ""
		self.credits = None
		self.setActions({
			"ok": (self.showCredits, Text.FILMOGRAPHY),
			"yellow": (self.showCredits, Text.FILMOGRAPHY),
		})
		self["fulldescription"] = ScrollLabel("")
		self["data"] = Label("")
		self["key_yellow"].setText(_("Filmography"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(Text.SCROLL)
		self.showBackdrop()
		self.showPic("cover", self.coverName, Paths.NO_COVER_P)
		self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		data = tmdb.People(self.pid).info(language=language, append_to_response="combined_credits,external_ids")
		if not (data.get("combined_credits") or {}).get("cast") and language != "en":
			data["combined_credits"] = tmdb.People(self.pid).combined_credits(language="en")
		if not data.get("biography") and language != "en":
			data["biography"] = tmdb.People(self.pid).info(language="en").get("biography", "")
		return data

	def gotData(self, person, error):
		if error or not person:
			self.fail(error)
			self["key_yellow"].setText("")
			return
		self.mname = person.get("name", "")
		facts = detailsHelper.personFacts(person, textHelper.labels(), textHelper.today())
		gender = person.get("gender") or 0
		if 0 < gender < 4:
			facts.insert(2, f"{_('Gender')}: {(_('Female'), _('Male'), _('Non-binary'))[gender - 1]}")
		self["data"].setText("\n".join(facts))
		career = []
		first, last, movies, series = detailsHelper.personStats(person, strftime("%Y-%m-%d"))
		if first:
			years = int(last) - int(first)
			career.append(f"{_('Career')}: {first if first == last else f'{first} - {last}'}{f' ({textHelper.yearsText(years)})' if years else ''}")
		if movies or series:
			counts = [ngettext("{n} movie", "{n} movies", movies).format(n=movies) if movies else "", ngettext("{n} series", "{n} series", series).format(n=series) if series else ""]
			career.append(f"{_('Works')}: {', '.join(x for x in counts if x)}")
		aka = person.get("also_known_as") or []
		filmography = detailsHelper.personCredits(person, textHelper.episodesText)
		parts = [
			f"{_('Known as: ')}{', '.join(aka[:3])}" if aka else "",
			"\n".join(career),
			person.get("biography") or Text.NO_DESCRIPTION,
			textHelper.section(_("Known acting credits"), "\n".join(x[0] for x in filmography)),
		]
		self["fulldescription"].setText("\n\n".join(x for x in parts if x))
		self.setStatus(self.mname)
		if not exists(self.coverName) and person.get(Key.PROFILE):
			self.coverName = join(Paths.TEMP_DIR, f"person-{self.pid}.jpg")
			self.fetchPic("cover", self.imageUrl(person[Key.PROFILE]), self.coverName, Paths.NO_COVER_P)
		if len(filmography) > 1:
			self.credits = {Key.RESULTS: [x[1] for x in filmography], "total_pages": 1}
		else:
			self["key_yellow"].setText("")

	def showCredits(self):
		if self.credits:
			self.session.open(TmdbScreen, self.mname, results=self.credits, keepTemp=True, title=f"{_('Filmography')} - {self.mname}")
		else:
			self.setStatus(_("No acting credits found"))

	def exit(self):
		self.close(True)


# ============================================================================
# Seasons / episodes
# ============================================================================
class TmdbScreenSeason(TmdbBase, SaveFiles):
	layout = "TmdbScreenSeason"  # built-in skin, see skins.py
	scrollWidget = "data"

	def __init__(self, session, mname, fid, media, info=None, saveFilename=""):
		TmdbBase.__init__(self, session)
		self.saveFilename = saveFilename
		self.mname = mname
		self.itemId = str(fid)
		self.media = media
		self.info = info or {}
		self.seasons = []
		self.flat = []
		self.english = {}  # season number (None: the seasons themselves) -> {number: overview}
		self.setActions({
			"ok": (self.ok, Text.EXPAND_SEASON),
			"green": (self.toggleSeason, Text.EXPAND_SEASON),
			"blue": (self.saveMenu, _("Save")) if saveFilename else (self.openSetup, Text.SETUP),
		})
		self["data"] = ScrollLabel("")
		self["info"] = Label("")
		self["key_green"].setText(Text.EXPAND)
		self["key_blue"].setText(_("Save") if saveFilename else Text.SETUP)
		self["list"] = TmdbList()
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(Text.SCROLL)
		self.showBackdrop(self.info.get(Key.BACKDROP))
		if self.info:
			self.gotData(self.info, None)
		else:
			self.setStatus(Text.LOADING)
			self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		return tmdb.TV(self.itemId).info(language=language)

	def fetchEpisodes(self, number, language):
		return tmdb.TV_Seasons(self.itemId, number).info(language=language)

	@staticmethod
	def seasonTitle(season, count):
		month = str(season.get(Key.AIR_DATE) or "")[:7]
		return f"{season.get('name', '')} / {count}{f' ({month})' if month else ''}"

	def seasonEntry(self, season, index):
		"""Entry from the series details; the episodes (children) are loaded when the season is expanded."""
		head = []
		if season.get(Key.AIR_DATE):
			head.append(f"{_('Aired')}: {formatHelper.formatDate(season[Key.AIR_DATE])}")
		if season.get(Key.AVERAGE):
			head.append(f"{_('Rating')}: {season[Key.AVERAGE]:.1f}")
		return {"title": self.seasonTitle(season, season.get("episode_count") or 0),
			"cover": formatHelper.imageUrl(season.get(Key.POSTER)), "overview": season.get(Key.OVERVIEW) or "",
			"id": str(season.get("id")), "index": index, "season": season.get(Key.SEASON_NO), "episode": None,
			"head": "  |  ".join(head), "details": "", "expanded": False, "loading": False, "children": None}

	@staticmethod
	def episodeEntry(number, episode):
		return {"title": f"{episode.get(Key.EPISODE_NO, 0):>4}  {episode.get('name', '')}",
			"cover": formatHelper.imageUrl(episode.get("still_path"), "w780"), "overview": episode.get(Key.OVERVIEW) or "",
			"id": str(episode.get("id")), "index": None, "runtime": episode.get("runtime"), "season": number, "episode": episode.get(Key.EPISODE_NO),
			"head": f"S{number:02d}E{episode.get(Key.EPISODE_NO, 0):02d}  {episode.get('name', '')}",
			"details": detailsHelper.episodeInfo(episode, textHelper.labels())}

	def gotData(self, info, error):
		if error or info is None:
			self.fail(error)
			return
		self.seasons = [self.seasonEntry(season, index) for index, season in enumerate(info.get("seasons") or [])]
		self.refresh()
		self.showStatus()

	def showStatus(self):
		self.setStatus(Text.LOADING if any(x["loading"] for x in self.seasons) else f"{self.mname} - {Text.SEASONS}")

	def loadEpisodes(self, entry):
		if entry["loading"]:
			return
		entry["loading"] = True
		self.showStatus()
		self.runBg(self.fetchEpisodes, lambda data, err: self.gotEpisodes(entry, data, err), entry["season"], tmdbApi.lang())

	def gotEpisodes(self, entry, data, error):
		entry["loading"] = False
		self.showStatus()
		if error or data is None:  # the season stays collapsed, the next OK tries again
			self.fail(error)
			return
		episodes = data.get(Key.EPISODES) or []
		entry["title"] = self.seasonTitle(data, len(episodes))
		entry["children"] = [self.episodeEntry(entry["season"], x) for x in episodes]
		entry["expanded"] = True
		self.refresh()

	def refresh(self, selected=None):
		current = selected or self.current()  # stays selected: a season above it can have been expanded meanwhile
		self.flat = []
		for season in self.seasons:
			self.flat.append(season)
			if season["expanded"]:
				self.flat += season["children"]
		index = next((n for n, e in enumerate(self.flat) if e is current), 0)
		self["list"].setEntries([(e["title"], n) for n, e in enumerate(self.flat)], index)
		self.selectionChanged()

	def current(self):
		cur = self["list"].getEntry()
		return self.flat[cur[1]] if cur and 0 <= cur[1] < len(self.flat) else None

	def selectionChanged(self):
		entry = self.current()
		if not entry:
			return
		self["info"].setText(entry["head"])
		self.addEnglish(entry)
		self.showEntryText(entry)
		self["key_green"].setText(Text.COLLAPSE if entry["index"] is None or entry["expanded"] else Text.EXPAND)
		self.later(lambda: self.fetchPic("cover", entry["cover"], self.pictureFile(entry), Paths.NO_COVER, lambda: self.current() is entry))

	def pictureFile(self, entry):
		return join(Paths.TEMP_DIR, f"{self.media}-{self.itemId}-{entry['id']}.jpg")

	# ---------------------------------------------------------------- files
	def saveMenu(self):
		entry = self.current()
		if not entry:
			return
		options = [(_("Save description"), "txt"), (_("Save picture as cover"), "cover")]
		if entry["index"] is None:
			options.append((_("Save picture as backdrop"), "backdrop"))
		if not self.isFolder():
			options.insert(1, (_("Save description as EIT file"), "eit"))

		def chosen(choice):
			if choice:
				self.saveEntry(entry, choice[1])
		self.session.openWithCallback(chosen, ChoiceBox, title=f"{self.mname}: {self.entryName(entry)}", list=options)

	@staticmethod
	def entryName(entry):
		return entry["head"] if entry["index"] is None else entry["title"]

	def saveEntry(self, entry, what):
		name = self.entryName(entry)
		text = "\n\n".join(x for x in (entry["overview"], entry["details"]) if x)
		if what == "txt":
			self.saveText(f"{self.mname}\n{name}\n\n{text}".strip())
		elif what == "eit":
			self.askEit(self.mname, name, text, entry.get("runtime"))
		elif what == "backdrop":
			self.saveImage(self.pictureFile(entry), Paths.BACKDROP_SUFFIX, config.plugins.tmdb.backdropQuality.value, Text.BACKDROP_SAVED)
		else:  # episodes have a landscape picture, seasons a poster
			quality = config.plugins.tmdb.backdropQuality if entry["index"] is None else config.plugins.tmdb.coverQuality
			self.saveImage(self.pictureFile(entry), ".jpg", quality.value, Text.COVER_SAVED)

	def addEnglish(self, entry):
		"""English text for a missing one: one request for all seasons, one per season for its episodes."""
		if entry["overview"] or tmdbApi.lang() == "en":
			return
		isSeason = entry["index"] is not None
		season = None if isSeason else entry["season"]
		if season in self.english:
			entry["overview"] = self.english[season].get(entry["season"] if isSeason else entry["episode"], "")
			return
		self.english[season] = {}
		self.runBg(tmdbApi.englishInfo, lambda data, err: self.gotEnglish(season, data), Media.TV, self.itemId, season)

	def gotEnglish(self, season, data):
		if not data:
			self.english.pop(season, None)  # failed: the next selection tries again
			return
		items, number = ("seasons", Key.SEASON_NO) if season is None else (Key.EPISODES, Key.EPISODE_NO)
		self.english[season] = {x.get(number): (x.get(Key.OVERVIEW) or "").strip() for x in data.get(items) or []}
		entry = self.current()
		if entry and not entry["overview"]:
			self.addEnglish(entry)
			self.showEntryText(entry)

	def showEntryText(self, entry):
		text = entry["overview"] or Text.NO_DESCRIPTION
		self["data"].setText(f"{entry['details']}\n\n{text}" if entry["details"] else text)

	def ok(self):
		entry = self.current()
		if entry and entry["index"] is not None:  # OK on an episode does nothing
			self.toggleSeason()

	def toggleSeason(self):
		entry = self.current()
		if not entry:
			return
		if entry["index"] is None:  # episode: its season
			entry = next(x for x in self.seasons if x["expanded"] and any(y is entry for y in x["children"]))
		if entry["children"] is None:
			self.loadEpisodes(entry)
		else:
			entry["expanded"] = not entry["expanded"]
			self.refresh(entry)


# ============================================================================
# Reviews
# ============================================================================
class TmdbScreenReviews(TmdbBase):
	REVIEW_PAGES = 5
	layout = "TmdbScreenReviews"  # built-in skin, see skins.py
	scrollWidget = "data"

	def __init__(self, session, mname, fid, media):
		TmdbBase.__init__(self, session, ["listpanel"])
		self.mname = mname
		self.itemId = str(fid)
		self.media = media
		self.reviews = []
		self.setActions({})
		self["list"] = TmdbList(twoLines=True)
		for name in ("author", "rating", "date", "empty"):
			self[name] = Label("")
		self["data"] = ScrollLabel("")
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(Text.SCROLL)
		self.showBackdrop()
		self.setStatus(f"{self.mname} - {Text.REVIEWS}")
		self["empty"].setText(Text.LOADING)
		self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		api = tmdbApi.mediaApi(self.media, self.itemId)
		data = api.reviews(language=language)
		if not data.get(Key.RESULTS) and language != "en":
			language = "en"
			data = api.reviews(language=language)
		reviews = list(data.get(Key.RESULTS) or [])
		for page in range(2, min(data.get("total_pages") or 1, self.REVIEW_PAGES) + 1):
			reviews += api.reviews(language=language, page=page).get(Key.RESULTS) or []
		return {**data, Key.RESULTS: reviews}

	def gotData(self, data, error):
		if error or data is None:
			self["empty"].setText("")
			self.fail(error)
			return
		self.reviews = [detailsHelper.parseReview(x) for x in data.get(Key.RESULTS, [])]
		self.reviews.sort(key=lambda r: r["date"][-4:] + r["date"][3:5] + r["date"][:2], reverse=True)
		count = len(self.reviews)
		total = data.get("total_results") or 0
		self.setStatus(f"{self.mname} - {Text.REVIEWS} ({count}/{total})" if total > count else f"{self.mname} - {Text.REVIEWS} ({count})")
		if not self.reviews:
			self.showEmpty()
			return
		self["empty"].setText("")
		self["list"].setEntries([(r["author"], i, r["rating"], r["date"]) for i, r in enumerate(self.reviews)])
		self.selectionChanged()

	def showEmpty(self):
		for name in ("list", "cover", "listpanel"):
			if self.hasWidget(name):
				self[name].hide()
		self["empty"].setText(_("No reviews for %s yet.\n\nTMDB reviews are written by its users, mostly in English.") % self.mname)

	def current(self):
		cur = self["list"].getEntry()
		return self.reviews[cur[1]] if cur and 0 <= cur[1] < len(self.reviews) else None

	def selectionChanged(self):
		review = self.current()
		if not review:
			return
		self["author"].setText(review["author"])
		self["rating"].setText(f"{Text.RATING} {review['rating']}" if review["rating"] else _("No rating"))
		self["date"].setText(review["date"])
		self["data"].setText(review["content"])
		avatar = review["avatar"]
		fileName = join(Paths.TEMP_DIR, f"avatar-{basename(avatar) or 'none'}")
		self.later(lambda: self.fetchPic("cover", avatar, fileName, Paths.NO_COVER_P, lambda: self.current() is review))


# ============================================================================
# Trailers / videos
# ============================================================================
class TmdbScreenTrailers(TmdbBase):
	layout = "TmdbScreenTrailers"  # built-in skin, see skins.py
	scrollWidget = None  # "data" is a plain Label: CH+/- has nothing to scroll

	def __init__(self, session, mname, fid, media, videos=None, imdbId=None):
		TmdbBase.__init__(self, session, ["play"])
		self.imdbId = imdbId
		self.mname = mname
		self.itemId = str(fid)
		self.media = media
		self.videos = videos
		self.setActions({
			"ok": (self.play, Text.PLAY),
			"green": (self.play, Text.PLAY),
			"play": (self.play, Text.PLAY),
		})
		self["list"] = TmdbList(twoLines=True)
		for name in ("name", "meta", "data"):
			self[name] = Label("")
		self["key_green"].setText(_("Play"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self.showBackdrop()
		self.setStatus(f"{self.mname} - {Text.TRAILERS}")
		if self.videos is not None:
			self.fill()
		else:
			self.videos = []
			self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		return trailerHelper.allVideos(self.media, self.itemId, self.imdbId, language)

	def gotData(self, videos, error):
		if error or videos is None:
			self.fail(error)
			return
		self.videos = videos
		self.fill()

	def fill(self):
		self.setStatus(f"{self.mname} - {Text.TRAILERS} ({len(self.videos)})")
		self["hint"].setText("")
		if not self.videos:
			self["name"].setText(_("No trailer available."))
			self.showPic("play", None)
			self.showPic("cover", Paths.NO_COVER)
			return
		entries = [(v["name"], i, "IMDb" if v.get("source") == "imdb" else v["lang"], " · ".join(x for x in (textHelper.videoKind(v), v["date"] or v["size"]) if x))
			for i, v in enumerate(self.videos)]
		self["list"].setEntries(entries)
		self.selectionChanged()

	def current(self):
		cur = self["list"].getEntry()
		return self.videos[cur[1]] if cur and 0 <= cur[1] < len(self.videos) else None

	def selectionChanged(self):
		video = self.current()
		if not video:
			return
		self["name"].setText(video["name"])
		official = _("Official") if video["official"] else ""
		self["meta"].setText("  ·  ".join(x for x in (textHelper.videoKind(video), video["lang"], video["size"], official) if x))
		source = "IMDb" if video.get("source") == "imdb" else "YouTube"
		self["data"].setText(f"{_('Published')}: {video['date']}\n{source}" if video["date"] else source)
		self.later(lambda: self.fetchPic("cover", trailerHelper.videoThumbs(video), trailerHelper.videoThumbFile(video), Paths.NO_COVER, lambda: self.current() is video))

	def play(self):
		video = self.current()
		if video:
			self.playVideo(video, f"{self.mname} - {video['name']}")


# ============================================================================
# Image gallery
# ============================================================================
class TmdbScreenGallery(TmdbBase, SaveFiles):
	THUMB_SLOTS = 9
	layout = "TmdbScreenGallery"  # built-in skin, see skins.py
	KINDS = ("backdrops", "posters", "logos")

	def __init__(self, session, mname, fid, media, saveFilename=""):
		TmdbBase.__init__(self, session, [f"thumb{x}" for x in range(self.THUMB_SLOTS)])
		self.saveFilename = saveFilename
		self.mname = mname
		self.itemId = str(fid)
		self.media = media
		self.images = {}
		self.kind = "backdrops"
		self.index = 0
		self.setActions({
			"left": (self.prevImage, Text.PREV_IMAGE),
			"right": (self.nextImage, Text.NEXT_IMAGE),
			"up": (self.prevImage, Text.PREV_IMAGE),
			"down": (self.nextImage, Text.NEXT_IMAGE),
			"ok": (self.nextImage, Text.NEXT_IMAGE),
			"nextBouquet": (self.jumpBack, _("Back 9 images")),
			"prevBouquet": (self.jumpForward, _("Forward 9 images")),
			"green": (self.nextKind, Text.KINDS),
			"yellow": (self.prevKind, Text.KINDS),
			"blue": (self.saveMenu, _("Save")) if saveFilename else (self.openSetup, Text.SETUP),
		})
		self["key_blue"].setText(_("Save") if saveFilename else Text.SETUP)
		self["info"] = Label("")
		self.names = {"backdrops": _("Backdrops"), "posters": _("Posters"), "logos": _("Logos")}
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(_("< >: image   CH+/-: 9 images"))
		self.setStatus(f"{self.mname} - {Text.IMAGES}")
		self.showBackdrop()
		self.runBg(self.fetch, self.gotData, tmdbApi.lang())

	def fetch(self, language):
		return tmdbApi.mediaApi(self.media, self.itemId).images(include_image_language=f"{language},en,null")

	def gotData(self, data, error):
		if error or data is None:
			self.fail(error)
			return
		self.images = detailsHelper.parseImages(data)
		self.kind = next((x for x in self.KINDS if self.images.get(x)), "backdrops")
		self.showCurrent()

	def kindItems(self):
		return self.images.get(self.kind, [])

	def showCurrent(self):
		items = self.kindItems()
		position = self.KINDS.index(self.kind)
		self["key_green"].setText(self.names[self.KINDS[(position + 1) % len(self.KINDS)]])  # green: nextKind
		self["key_yellow"].setText(self.names[self.KINDS[(position - 1) % len(self.KINDS)]])  # yellow: prevKind
		if not items:
			self["info"].setText(_("No images."))
			self.showPic("cover", None)
			self.showThumbs()
			return
		self.index %= len(items)
		image = items[self.index]
		langText = image["lang"] or "-"
		self["info"].setText(f"{self.names[self.kind]}  {self.index + 1}/{len(items)}   |   {image['width']} x {image['height']}   |   {_('Language:')} {langText}   |   {Text.RATING} {image['vote']:.1f}")
		# downloads only when the key is released: a held LEFT/RIGHT must not queue hundreds of jobs
		self.later(self.loadCurrent, 250)

	def imageAt(self, pos):
		items = self.kindItems()
		return items[pos] if 0 <= pos < len(items) else None

	def loadCurrent(self):
		image = self.imageAt(self.index)
		if image:
			size = {"backdrops": "w1280", "logos": "w500"}.get(self.kind, "w780")  # logos: w500 is the largest fixed size
			name = join(Paths.TEMP_DIR, f"img-{size}-{basename(image['path'])}")
			self.fetchPic("cover", formatHelper.imageUrl(image["path"], size), name, None, lambda: self.imageAt(self.index) is image)
		self.showThumbs()

	def showThumbs(self):
		half = self.THUMB_SLOTS // 2
		size = "w300" if self.kind == "backdrops" else "w185"
		for slot in range(self.THUMB_SLOTS):
			widget = f"thumb{slot}"
			image = self.imageAt(self.index + slot - half)
			if image:
				path = image["path"]
				# check: the strip may have moved on while the thumbnail was loading
				self.fetchPic(widget, formatHelper.imageUrl(path, size), join(Paths.TEMP_DIR, f"img-{size}-{basename(path)}"), None,
					lambda slot=slot, image=image: self.imageAt(self.index + slot - half) is image)
			else:
				self.showPic(widget, None)

	def saveMenu(self):
		image = self.imageAt(self.index)
		if not image:
			return
		if self.kind == "logos":
			options = [(_("Save title logo"), "logo")] if image["path"].endswith(".png") else []
		else:
			options = [(_("Save picture as cover"), "cover"), (_("Save picture as backdrop"), "backdrop")]
			if self.kind == "backdrops":
				options.reverse()

		def chosen(choice):
			if not choice:
				return
			settings = config.plugins.tmdb
			if choice[1] == "logo":
				self.saveLogo(image["path"])
			elif choice[1] == "backdrop":
				self.downloadImage(image["path"], Paths.BACKDROP_SUFFIX, settings.backdropQuality.value, Text.BACKDROP_SAVED)
			else:  # the picture keeps its shape
				quality = settings.backdropQuality if self.kind == "backdrops" else settings.coverQuality
				self.downloadImage(image["path"], ".jpg", quality.value, Text.COVER_SAVED)
		if options:
			self.session.openWithCallback(chosen, ChoiceBox, title=basename(self.saveFilename.rstrip("/")), list=options)

	def step(self, delta):
		if self.kindItems():
			self.index = max(0, min(len(self.kindItems()) - 1, self.index + delta))
			self.showCurrent()

	def nextImage(self):
		self.step(1)

	def prevImage(self):
		self.step(-1)

	def jumpForward(self):
		self.step(self.THUMB_SLOTS)

	def jumpBack(self):
		self.step(-self.THUMB_SLOTS)

	def switchKind(self, delta):
		position = self.KINDS.index(self.kind)
		self.kind = self.KINDS[(position + delta) % len(self.KINDS)]
		self.index = 0
		self.showCurrent()

	def nextKind(self):
		self.switchKind(1)

	def prevKind(self):
		self.switchKind(-1)


# backwards compatible names (other plugins import these)
tmdbScreen = TmdbScreen
tmdbScreenMovie = TmdbScreenMovie
tmdbScreenPeople = TmdbScreenCast
tmdbScreenPerson = TmdbScreenPerson
tmdbScreenSeason = TmdbScreenSeason
tmdbScreenReviews = TmdbScreenReviews
tmdbConfigScreen = TmdbConfigScreen
