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
import json
from os import fdopen, makedirs, remove, replace, scandir, utime
from os.path import basename, dirname, exists, getmtime, isdir, isfile, join
from re import sub
from tempfile import mkstemp
from threading import Lock
from time import gmtime, localtime, strftime, time
import shutil
import subprocess

from Components.ActionMap import HelpableActionMap
from Components.Label import Label
from Components.config import config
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
from Tools.Directories import resolveFilename, SCOPE_CONFIG, SCOPE_PLUGINS

from enigma import eEPGCache, eServiceReference, eListboxPythonMultiContent, ePicLoad, eSize, eTimer, gFont, RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER

from requests import Session
import tmdbsimple as tmdb
from twisted.internet import reactor

from . import _, ngettext, __version__
from .skins import get_skin, item_height, list_fonts, px, set_backdrop_dim, set_text_scale
from . import tmdbdata as td
from .tmdbdata import clean_text, clean_end, extract_year

try:
	from PIL import Image, ImageStat
except ImportError:
	Image = ImageStat = None

SESSION = Session()
tmdb.REQUESTS_SESSION = SESSION
tmdb.REQUESTS_TIMEOUT = (5, 30)
# v4 read access tokens need tmdbsimple >= 2.9.8
BEARER_SUPPORT = hasattr(tmdb, "USE_BEARER_AUTH")
INTERNAL_KEY = b64decode('ZDQyZTZiODIwYTE1NDFjYzY5Y2U3ODk2NzFmZWJhMzk=').decode()

PLUGIN_DIR = "/usr/lib/enigma2/python/Plugins/Extensions/tmdb/"
PIC_DIR = f"{PLUGIN_DIR}pic/"
NO_COVER = f"{PIC_DIR}no_cover.png"
NO_COVER_P = f"{PIC_DIR}no_cover_p.png"
BACKDROP_SUFFIX = ".bdp.jpg"  # name of a recording + this
TEMP_DIR = "/tmp/tmdb/"
# yt-dlp command line (fallback after the player API): one single (audio+video) http
# stream up to 1080p, yt-dlp's default clients. They need the JavaScript challenge:
# the first JS runtime found is used (slow on receivers).
YT_DLP_ARGS = ("-m", "yt_dlp", "--ignore-config", "--no-cache-dir", "--no-playlist",
	"--socket-timeout", "15", "-f", "b[height<=1080][protocol^=http]/b[height<=1080]/b/best", "-j")
YT_DLP_TIMEOUT = 150
TRAILER_MAX_MB = 150  # per stream of a downloaded trailer
JS_RUNTIMES = (("deno", "deno"), ("node", "node"), ("bun", "bun"), ("quickjs", "qjs"))
MOVIE = "movie"
TV = "tv"
PERSON = "person"
PIC_BATCH_MS = 60  # decoded pictures are shown together after this time (one redraw)
CAST_SLOTS = 6  # the skin shows fewer with a larger font
THUMB_SLOTS = 9
MAX_PAGE = 500  # TMDB announces more pages than it delivers
REVIEW_PAGES = 5

# list modes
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

COLOR_NORMAL = "\\c00f2f2f2"
COLOR_HIGHLIGHT = "\\c00ffc107"
COLOR_DIM = 0xa8b0b8
COLOR_DIM_SELECTED = 0x303030
COLOR_RECORDED = 0x7ed67e  # title that is already there as a recording
COLOR_RECORDED_SELECTED = 0x0a5c0a

# translated texts used in more than one place
T_PREFIX = "TMDB: "
T_EXIT = _("Exit")
T_SETUP = _("Setup")
T_UP = _("Selection up")
T_DOWN = _("Selection down")
T_PAGE_UP = _("Page up")
T_PAGE_DOWN = _("Page down")
T_DETAILS = _("Show details")
T_LOADING = _("Loading...")
T_NO_RESULTS = _("No results found")
T_FAIL = _("No results found, or does not respond!")
T_NO_DESCRIPTION = _("No description available.")
T_EDIT = _("Edit search")
T_TRAILERS = _("Trailers")
T_IMAGES = _("Images")
T_REVIEWS = _("Reviews")
T_CAST = _("Cast")
T_CREW = _("Crew")
T_SEASONS = _("Seasons")
T_RECOMMENDATIONS = _("Recommendations")
T_COLLECTION = _("Collection")
T_SCROLL = _("CH+/-: scroll text")
T_EXPAND = _("Expand")
T_COLLAPSE = _("Collapse")
T_PLAY = _("Show Trailer")
T_RATING = _("Rating:")
T_NEXT_IMAGE = _("Next image")
T_PREV_IMAGE = _("Previous image")
T_KINDS = _("Backdrops / posters / logos")
T_FILMOGRAPHY = _("List shows as search results")
T_EXPAND_SEASON = _("Expand/collapse season")
T_BROADCASTS = _("Broadcast dates")
T_FAVOURITE = _("Add to / remove from favourites")
T_SORT = _("Sort and filter")
T_BACKDROP_SAVED = _("Backdrop saved!")
T_COVER_SAVED = _("Cover saved!")

# fixed values of the TMDB API (status of a movie / series): shown translated, unknown ones as they come
STATUS_TEXT = {
	"Rumored": _("Rumored"), "Planned": _("Planned"), "In Production": _("In production"),
	"Post Production": _("Post production"), "Returning Series": _("Returning series"),
	"Ended": _("Ended"), "Canceled": _("Canceled"), "Pilot": _("Pilot"),
}
# video types of TMDB and IMDb
VIDEO_KIND_TEXT = {
	"Trailer": _("Trailer"), "Teaser": _("Teaser"), "Clip": _("Clip"), "Featurette": _("Featurette"),
	"Behind the Scenes": _("Behind the scenes"), "Bloopers": _("Bloopers"), "Opening Credits": _("Opening credits"),
	"Promo": _("Promo"), "Interview": _("Interview"), "Vignette": _("Vignette"),
}


def video_kind(video):
	return VIDEO_KIND_TEXT.get(video["kind"], video["kind"])


def status(text):
	return f"{T_PREFIX}{text}"


def labels():
	"""Translated strings for tmdbdata."""
	return {
		"seasons": T_SEASONS, "episodes": _("Episodes"), "season": _("Season"),
		"next_episode": _("Next episode"), "last_episode": _("Last episode"),
		"budget": _("Budget"), "revenue": _("Revenue"), "rent_buy": _("Rent/Buy"),
		"aired": _("Aired"), "rating": _("Rating"), "director": _("Director"),
		"author": _("Author"), "guests": _("Guest stars"), "born": _("Born"),
		"birthplace": _("Birthplace"), "died": _("Died"), "known_for": _("Known for"),
	}


def media_labels():
	return {MOVIE: _("Movie"), TV: _("Series"), PERSON: _("Person")}


def episodes_text(count):
	return ngettext("{n} episode", "{n} episodes", count).format(n=count)


def years_text(count):
	return ngettext("{n} year", "{n} years", count).format(n=count)


def highlight(text):
	return f"{COLOR_HIGHLIGHT}{text}{COLOR_NORMAL}"


def section(title, body):
	return f"{highlight(title)}\n{body}" if body else ""


def today():
	now = localtime()
	return now.tm_year, now.tm_mon, now.tm_mday


def apply_settings(*_args):
	key = config.plugins.tmdb.apiKey.value.strip()
	if not key or key == "intern":
		key = INTERNAL_KEY
	tmdb.API_KEY = key
	tmdb.USE_BEARER_AUTH = len(key) > 40  # v4 read access token
	if tmdb.USE_BEARER_AUTH and not BEARER_SUPPORT:
		print("[TMDB] a v4 read access token needs tmdbsimple 2.9.8 or newer, use the v3 API key")
	SESSION.verify = config.plugins.tmdb.cert.value
	td.ignored_words.update(config.plugins.tmdb.ignoredwords.value)


def lang():
	return config.plugins.tmdb.lang.value


def region():
	return config.plugins.tmdb.region.value


def video_languages():
	return f"{lang()},en,null"


def media_api(media, item_id):
	"""tmdbsimple object of a movie or a series."""
	return tmdb.TV(item_id) if media == TV else tmdb.Movies(item_id)


def log_text(error):
	"""The text of an error without the API key: requests puts the whole URL into it"""
	return sub(r"(api_key=)[^&\s]+", r"\1***", str(error))


def tmdb_get(path, **params):
	"""Request without a method in tmdbsimple 2.9.1 (streaming providers)."""
	return tmdb.Discover()._GET(path, params)


def fetch_details(media, item_id, language, logos=False):
	"""Everything the details screen and the files next to a recording show."""
	append = ["credits", "videos", "external_ids", "keywords", "watch/providers"]
	append.append("release_dates" if media == MOVIE else "content_ratings")
	params = {}
	if logos:
		append.append("images")
		params["include_image_language"] = language if language == "en" else f"{language},en"
	if media != MOVIE:
		append.append("aggregate_credits")
	data = media_api(media, item_id).info(language=language, append_to_response=",".join(append), include_video_language=video_languages(), **params)
	if language != "en" and not data.get(td.K_OVERVIEW):
		data[td.K_OVERVIEW] = english_info(media, item_id).get(td.K_OVERVIEW, "")
	return data


def details_text(info, title):
	"""Text of the details screen from parse_details(), with colour codes."""
	head = ", ".join(x for x in (info["genre"], info["country"], info["year"], info["runtime"]) if x)
	ids = " | ".join(x for x in (info["original_title"] if info["original_title"] not in title else "", f"IMDb {info['imdb']}" if info["imdb"] else "") if x)
	parts = [
		highlight(info["tagline"]) if info["tagline"] else "",
		head, ids,
		info["overview"] or T_NO_DESCRIPTION,
		section(T_COLLECTION, info["collection"]),
		section(_("Keywords"), info["keywords"]),
		section(_("Spoken languages"), info["languages"]),
		section(T_SEASONS, info["seasons_text"]),
		section(T_CAST, info["cast_text"]),
		section(T_CREW, info["crew_text"]),
	]
	return "\n\n".join(p for p in parts if p)


def plain_text(text):
	return sub(r'\\c[0-9a-fA-F]{8}', '', text)


class JsonFile:
	"""Small file in /etc/enigma2, written in one step: a power cut leaves the old one."""

	def __init__(self, name, default):
		self.path = resolveFilename(SCOPE_CONFIG, name)
		self.default = default

	def load(self):
		try:
			with open(self.path, encoding="utf-8") as handle:
				data = json.load(handle)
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
				json.dump(data, handle, ensure_ascii=False)
			replace(part, self.path)
			return True
		except OSError as err:
			print(f"[TMDB] {self.path}: {err}")
			return False


class Favourites(JsonFile):
	def __init__(self):
		JsonFile.__init__(self, "tmdb_favourites.json", [])

	@staticmethod
	def same(item, media, item_id):
		return item.get(td.K_MEDIA) == media and str(item.get("id")) == str(item_id)

	def contains(self, media, item_id):
		return any(self.same(x, media, item_id) for x in self.load())

	def toggle(self, item, media):
		"""-> message for the user"""
		items = self.load()
		rest = [x for x in items if not self.same(x, media, item.get("id"))]
		added = len(rest) == len(items)
		if added:
			rest.insert(0, td.favourite_item(item, media))
		if not self.save(rest):
			return _("The favourites could not be saved.")
		return _("Added to the favourites.") if added else _("Removed from the favourites.")


FAVOURITE_FILE = Favourites()


def tv_credits(item_id, language):
	"""Credits of all seasons, else the last season's."""
	api = tmdb.TV(item_id)
	try:
		if hasattr(api, "aggregate_credits"):
			return api.aggregate_credits(language=language)
		# tmdbsimple < 2.9.8: as part of the details
		data = api.info(language=language, append_to_response="aggregate_credits").get("aggregate_credits")
		if data:
			return data
	except Exception as err:  # older API proxies: plain credits
		print(f"[TMDB] aggregate_credits failed, using credits: {log_text(err)}")
	return tmdb.TV(item_id).credits(language=language)


def english_info(media, item_id, season=None):
	"""English details of a movie, series or season with its episodes (overview fallback)."""
	if season is not None:
		api = tmdb.TV_Seasons(item_id, season)
	else:
		api = media_api(media, item_id)
	return api.info(language="en")


def pic_background():
	"""Transparent borders beside a picture: ePicLoad of openATV inverts the alpha value, the one of these images does not."""
	try:
		from Components.SystemInfo import BoxInfo
		distro = str(BoxInfo.getItem("distro")).lower()
	except (ImportError, AttributeError):
		distro = ""
	return "#00000000" if distro in ("openvix", "openbh", "openpli", "openhdf") else "#FF000000"


PIC_BACKGROUND = pic_background()


def run_async(func, callback, *args, **kwargs):
	"""Run func in a worker thread, deliver (result, error) on the main thread."""
	def worker():
		try:
			result, error = func(*args, **kwargs), None
		except Exception as err:  # any network / API error is reported to the screen
			result, error = None, err
			print(f"[TMDB] async error in {getattr(func, '__name__', func)}: {log_text(err)}")
		reactor.callFromThread(callback, result, error)
	reactor.callInThread(worker)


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
	def used(file_name):
		"""The picture is shown again: it is one of the last to go."""
		try:
			utime(file_name)
		except OSError as err:
			print(f"[TMDB] {file_name}: {err}")

	def trim(self):
		"""Delete the pictures that were not used for the longest time. Runs in the download threads."""
		try:
			with self.lock:
				with scandir(TEMP_DIR) as entries:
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


PICTURE_CACHE = PictureCache()


def download_file(urls, file_name):
	"""Download the first working url of urls (str or list) to file_name."""
	last_error = None
	for url in [urls] if isinstance(urls, str) else urls:
		try:
			response = SESSION.get(url.replace(' ', '%20'), timeout=(3.05, 10), verify=config.plugins.tmdb.cert.value)
			response.raise_for_status()
		except Exception as err:  # try the next url
			last_error = err
			continue
		# own temp file per download: two screens may load the same picture at the same time
		handle, part = mkstemp(dir=dirname(file_name) or ".", suffix=".part")
		try:
			with fdopen(handle, "wb") as out:
				out.write(response.content)
			replace(part, file_name)
		except OSError:  # /tmp is full: do not leave the half file there
			remove(part)
			raise
		PICTURE_CACHE.trim()
		return file_name
	raise last_error or OSError("no url")


def epg_text(title):
	"""-> [(description, duration)] of the events with this title. The EPG screens of enigma2 hand over the title only."""
	try:
		found = eEPGCache.getInstance().search(("SED", 20, eEPGCache.EXAKT_TITLE_SEARCH, title, eEPGCache.CASE_CHECK))
	except Exception as err:  # not worth a crash: the search works without the year
		print(f"[TMDB] EPG search: {err}")
		return []
	return [(f"{short or ''}\n{extended or ''}", duration or 0) for short, extended, duration in found or []]


def title_year(title, event=None):
	"""Production year: from the description of the event, else from the title or file name."""
	events = [event] if event else epg_text(title)
	years = set() if any(td.is_episode(*x) for x in events) else {td.epg_year(x[0]) for x in events} - {None}
	# the channels can differ by one year; films or a film and a series of the same name: no guess
	return min(years) if years and max(years) - min(years) <= 1 else extract_year(title)


def prepare_logo(source, target, width, height):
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


def subs_support():
	return isdir(resolveFilename(SCOPE_PLUGINS, "Extensions/SubsSupport"))


def python_binary():
	for name in ("python3", "python"):
		path = shutil.which(name)
		if path:
			return path
	return None


def trailer_support():
	"""yt-dlp installed? Checked without importing it."""
	return bool(python_binary()) and find_spec("yt_dlp") is not None


TRAILER_SUPPORT = trailer_support()


def js_runtime_args():
	for runtime, binary in JS_RUNTIMES:
		path = shutil.which(binary)
		if path:
			return ["--js-runtimes", f"{runtime}:{path}"]
	return []


def youtube_android(url):
	"""-> {"url", "user_agent"} from the YouTube player API as the Android app: no yt-dlp, no JavaScript."""
	body, headers = td.youtube_player_request(url.rsplit("v=", 1)[-1], lang())
	response = SESSION.post(td.YOUTUBE_PLAYER_API, data=json.dumps(body), headers=headers, timeout=(5, 15))
	response.raise_for_status()
	stream, reason = td.youtube_stream(response.json())
	if not stream:
		raise RuntimeError(reason)
	return {"url": stream, "user_agent": ""}


def run_yt_dlp(url):
	"""-> {"url", "user_agent"} of yt-dlp's stream. yt-dlp runs in its own process: it can
	use a lot of CPU and memory and must not block or bloat enigma2."""
	command = [python_binary(), *YT_DLP_ARGS, *js_runtime_args()]
	if shutil.which("nice"):  # below enigma2's priority
		command = ["nice", "-n", "10", *command]
	try:
		result = subprocess.run([*command, "--", url], capture_output=True, text=True, timeout=YT_DLP_TIMEOUT, check=False)
	except subprocess.TimeoutExpired:
		raise RuntimeError("yt-dlp timeout") from None
	lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
	found = td.single_stream(json.loads(lines[-1])) if result.returncode == 0 and lines else None
	if not found:
		error = (result.stderr.strip().splitlines() or ["no playable format"])[-1]
		raise RuntimeError(error.replace("ERROR: ", ""))
	return found


def trailer_folder():
	"""Folder with room for a trailer: the RAM disk, else the hard disk. None without one."""
	for folder in (TEMP_DIR, "/media/hdd/"):
		if isdir(folder) and shutil.disk_usage(folder).free > TRAILER_MAX_MB * 3 * 1024 * 1024:  # picture + sound + merged file
			return folder
	return None


def download_trailer(url, height):
	"""-> file of a YouTube video above 360p: YouTube has picture and sound in separate streams there.
	yt-dlp loads both and joins them with ffmpeg. H.264 + AAC: every receiver plays it."""
	folder = trailer_folder()
	if not (TRAILER_SUPPORT and shutil.which("ffmpeg") and folder):
		raise RuntimeError("yt-dlp, ffmpeg or free space is missing")
	for old in glob(f"{folder}tmdb-trailer-*"):  # left over after a crash
		if exists(old) and time() - getmtime(old) > 3600:
			remove_trailer(old)
	name = f"{folder}tmdb-trailer-{int(time() * 1000)}.mp4"  # own name: the download of a closed screen can still run
	wanted = f"bv[vcodec^=avc1][height<={height}][fps<=60]+ba[ext=m4a]/b[vcodec^=avc1][height<={height}]"
	command = [python_binary(), "-m", "yt_dlp", "--ignore-config", "--no-cache-dir", "--no-playlist", "--no-progress", "--no-part", "--no-mtime",
		"--socket-timeout", "15", "--max-filesize", f"{TRAILER_MAX_MB}M", "-f", wanted, "--merge-output-format", "mp4", "-o", name]
	if shutil.which("nice"):
		command = ["nice", "-n", "10", *command]
	error = ""
	# the visionOS client needs no JavaScript challenge, which takes a minute on receivers; then the clients yt-dlp prefers
	for client in (["--extractor-args", "youtube:player_client=visionos"], js_runtime_args()):
		try:
			result = subprocess.run([*command, *client, "--", url], capture_output=True, text=True, timeout=YT_DLP_TIMEOUT, check=False)
		except subprocess.TimeoutExpired:
			remove_trailer(name)
			raise RuntimeError("yt-dlp timeout") from None
		if not result.returncode and exists(name):
			return name
		remove_trailer(name)
		error = (result.stderr.strip().splitlines() or ["no file"])[-1]
		print(f"[TMDB] trailer download: {error}")
	raise RuntimeError(error)


def remove_trailer(name):
	"""Delete a loaded trailer and the parts of a broken download."""
	for path in glob(f"{name.rsplit('.', 1)[0]}*"):
		try:
			remove(path)
		except OSError as err:
			print(f"[TMDB] trailer file: {err}")


def stream_ok(stream):
	"""Does the server deliver the stream? googlevideo refuses some urls (403) that look valid."""
	headers = {"Range": "bytes=0-1023"}
	if stream["user_agent"]:
		headers["User-Agent"] = stream["user_agent"]
	try:
		with SESSION.get(stream["url"], headers=headers, timeout=(5, 10), stream=True) as response:
			return response.status_code in (200, 206)
	except OSError as err:  # also the requests errors
		print(f"[TMDB] stream check: {err}")
		return False


def resolve_trailer(url):
	"""Stream url of a YouTube video, each stream checked before the player gets it: the player
	API as the Android app first (fast), then yt-dlp (JavaScript challenge, slow on receivers)."""
	quality = int(config.plugins.tmdb.trailerquality.value)
	if quality > 360:
		try:
			return download_trailer(url, quality)
		except (RuntimeError, OSError) as err:  # the 360p stream is better than nothing
			print(f"[TMDB] trailer {quality}p: {err}")
	attempts = [("android app", youtube_android)]
	if TRAILER_SUPPORT:
		attempts.append(("yt-dlp", run_yt_dlp))
	error = "no playable stream"
	for name, attempt in attempts:
		try:
			stream = attempt(url)
		except (RuntimeError, ValueError, OSError) as err:  # try the next way
			error = str(err)
			print(f"[TMDB] trailer {name}: {error}")
			continue
		if stream_ok(stream):
			print(f"[TMDB] trailer {name}: ok")
			return player_url(stream)
		error = _("YouTube refused the stream.")
		print(f"[TMDB] trailer {name}: stream refused")
	raise RuntimeError(error)


def imdb_stream(url):
	"""IMDb video url to play: the best variant of an HLS master playlist, else the url itself."""
	if ".m3u8" not in url:
		return url
	try:
		response = SESSION.get(url, timeout=(4, 10))
		response.raise_for_status()
		return td.best_hls_variant(response.text, url) or url
	except (ValueError, OSError) as err:  # play the master playlist
		print(f"[TMDB] IMDb playlist failed: {err}")
		return url


IMDB_HEADERS = {
	"content-type": "application/json",
	"referer": "https://www.imdb.com/",
	"x-imdb-client-name": "imdb-web-next",
	"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
}


def imdb_videos(imdb_id):
	"""Trailers hosted by IMDb: direct HLS/MP4 urls that servicemp3 plays without yt-dlp."""
	if not imdb_id or not str(imdb_id).startswith("tt"):
		return []
	for query in td.imdb_video_queries(imdb_id):
		try:
			response = SESSION.post(td.IMDB_GRAPHQL, data=json.dumps({"query": query}), headers=IMDB_HEADERS, timeout=(4, 10))
			answer = response.json()
		except (ValueError, OSError) as err:  # network / json error: the other queries would fail the same way
			print(f"[TMDB] IMDb videos query failed: {err}")
			return []
		videos = td.parse_imdb_videos(answer.get("data") or {})
		if videos or not answer.get("errors"):  # the next query only when IMDb rejected this one
			return videos
		print(f"[TMDB] IMDb rejected the videos query: {str(answer['errors'])[:200]}")
	return []


def all_videos(media, item_id, imdb_id, language):
	"""IMDb videos first (they play directly), then TMDB's YouTube videos."""
	api = media_api(media, item_id)
	data = api.videos(language=language, include_video_language=video_languages())
	if not imdb_id:
		imdb_id = api.external_ids().get("imdb_id")
	return imdb_videos(imdb_id) + td.parse_videos(data.get(td.K_RESULTS, []))


def video_thumbs(video):
	return [video["thumb"]] if video.get("thumb") else td.youtube_thumbs(video["key"])


def video_thumb_file(video):
	return f"{TEMP_DIR}video-{video.get('source', 'yt')}-{basename(str(video['key'])) or 'x'}.jpg"


class TmdbPlayer(MoviePlayer):
	"""MoviePlayer that returns to the plugin at the end of the video, without questions."""

	def __init__(self, session, service):
		if "fromMovieSelection" in signature(MoviePlayer.__init__).parameters:
			# not from the movie list: keep its playlist and "last movie played"
			MoviePlayer.__init__(self, session, service, fromMovieSelection=False)
		else:
			MoviePlayer.__init__(self, session, service)
		self.skinName = ["MoviePlayer"]  # noqa: N815 - enigma2 attribute

	def close_player(self, *_args):
		self.close()

	def leave_on_exit(self):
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

	leavePlayer = close_player  # noqa: N815 - enigma2 hook names
	leavePlayerOnExit = leave_on_exit  # noqa: N815
	doEofInternal = eof  # noqa: N815
	showMovies = ignore  # noqa: N815


def player_url(stream):
	"""servicemp3 reads extra http headers after '#': the stream is signed for the
	yt-dlp player client and is refused (403) with the default HbbTV User-Agent."""
	agent = (stream.get("user_agent") or "").replace("&", " ").replace("#", " ")
	return f"{stream['url']}#User-Agent={agent}" if agent else stream["url"]


class TmdbList(MenuList):
	"""One or two line list: entry = (text, key[, right_text[, second_line[, recorded]]])."""

	def __init__(self, two_lines=False):
		MenuList.__init__(self, [], content=eListboxPythonMultiContent)
		self.item_height = item_height(two_lines)
		font, font_small = list_fonts()
		self.l.setFont(0, gFont("Regular", font))
		self.l.setFont(1, gFont("Regular", font_small))
		self.l.setItemHeight(self.item_height)
		self.l.setBuildFunc(self.build_entry)

	def applySkin(self, desktop, parent):  # noqa: N802 - enigma2 GUIComponent API
		ret = MenuList.applySkin(self, desktop, parent)
		# show whole rows only: cut the list height down to a multiple of the item height
		size = self.instance.size()
		rows = max(1, size.height() // self.item_height)
		if rows * self.item_height != size.height():
			self.instance.resize(eSize(size.width(), rows * self.item_height))
		return ret

	def build_entry(self, *entry):
		entry = entry[0] if len(entry) == 1 and isinstance(entry[0], tuple) else entry
		width = self.instance.size().width() if self.instance else 1920
		right = entry[2] if len(entry) > 2 else ""
		second = entry[3] if len(entry) > 3 else ""
		# the scrollbar takes its width from the item area: keep the right column clear of it
		width -= px(30)
		right_w = px(120) if right else 0
		text_w = width - px(20) - right_w
		height = self.item_height
		flags = RT_HALIGN_LEFT | RT_VALIGN_CENTER
		res = [None]
		if second:
			half = height // 2
			res.append((eListboxPythonMultiContent.TYPE_TEXT, px(10), px(4), text_w, half - px(2), 0, flags, entry[0]))
			res.append((eListboxPythonMultiContent.TYPE_TEXT, px(10), half, text_w, half - px(4), 1, flags, second, COLOR_DIM, COLOR_DIM_SELECTED))
		else:
			colors = (COLOR_RECORDED, COLOR_RECORDED_SELECTED) if len(entry) > 4 and entry[4] else ()
			res.append((eListboxPythonMultiContent.TYPE_TEXT, px(10), 0, text_w, height, 0, flags, entry[0], *colors))
		if right:
			res.append((eListboxPythonMultiContent.TYPE_TEXT, width - right_w - px(10), 0, right_w, height, 1, RT_HALIGN_RIGHT | RT_VALIGN_CENTER, right))
		return res

	def get_entry(self):
		cur = self.l.getCurrentSelection()
		return cur and cur[0]

	def set_entries(self, entries, index=0):
		self.setList([(entry,) for entry in entries])
		if entries:
			self.moveToIndex(max(0, min(index, len(entries) - 1)))


class KeyLabel(Label):
	"""Text of a colour key. Its bar or picture is only there while the key has a text."""
	def __init__(self, mark, changed):
		self.mark = mark
		self.changed = changed  # called when the key appears or disappears
		Label.__init__(self)

	def setText(self, text):  # noqa: N802 - enigma2 API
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
	media = MOVIE
	item_id = "0"
	scroll_widget = None

	def __init__(self, session, pics=()):
		set_text_scale(int(config.plugins.tmdb.fontsize.value))
		set_backdrop_dim(int(config.plugins.tmdb.backdropdim.value))
		self.skin = get_skin(self.layout)  # per instance: the OSD size can change while enigma2 runs
		Screen.__init__(self, session)
		HelpableScreen.__init__(self)
		self.alive = True
		self.picloads = {}
		self.hidden_pics = set()  # hidden while the decoder can still be at work
		for name in ("cover", "backdrop") + tuple(pics):
			self[name] = Pixmap()
		for name in ("searchinfo", "hint"):
			self[name] = Label("")
		self.key_places = {}
		for color in ("red", "green", "yellow", "blue"):
			self[f"mark_{color}"] = Pixmap()
			self[f"key_{color}"] = KeyLabel(self[f"mark_{color}"], self.place_keys)
		self["key_red"].setText(T_EXIT)
		self["key_menu"] = StaticText(_("MENU"))
		self.delay_timer = eTimer()
		self.delay_timer.callback.append(self.run_delayed)
		self.delayed = None
		# decoded pictures are put on the screen together: one redraw instead of one per picture
		self.pic_queue = {}
		self.pic_timer = eTimer()
		self.pic_timer.callback.append(self.flush_pics)
		self.resolving = False
		self.onLayoutFinish.append(self.read_key_places)
		self.onClose.append(self.mark_closed)
		try:
			makedirs(TEMP_DIR, exist_ok=True)
		except OSError as err:  # /tmp is full: no pictures, the texts are still shown
			print(f"[TMDB] {TEMP_DIR}: {err}")
		apply_settings()

	# ---------------------------------------------------------------- keys
	def read_key_places(self):
		if hasattr(self, "parsedSkin"):  # built-in screen; in a screen of the active skin the keys stay where the skinner put them
			for color in ("red", "green", "yellow", "blue"):
				mark, text = self[f"mark_{color}"], self[f"key_{color}"]
				if mark.instance and text.instance:
					left, text_left = mark.getPosition()[0], text.getPosition()[0]
					self.key_places[color] = {"left": left, "right": text_left + text.instance.size().width(), "indent": text_left - left}
		self.place_keys()

	def place_keys(self):
		"""The keys in use stand side by side from the left, a key without a text leaves no gap."""
		used = [x for x in self.key_places if self[f"key_{x}"].getText()]
		for color, place in zip(used, self.key_places.values()):
			mark, text = self[f"mark_{color}"], self[f"key_{color}"]
			text_left = place["left"] + self.key_places[color]["indent"]  # the picture of a skin can be wider than the bar
			mark.move(place["left"], mark.getPosition()[1])
			text.move(text_left, text.getPosition()[1])
			text.resize(place["right"] - text_left, text.instance.size().height())

	def set_actions(self, extra):
		actions = {
			"cancel": (self.exit, T_EXIT),
			"red": (self.exit, T_EXIT),
			"up": (self.key_up, T_UP),
			"down": (self.key_down, T_DOWN),
			"left": (self.key_left, T_PAGE_UP),
			"right": (self.key_right, T_PAGE_DOWN),
			"nextBouquet": (self.scroll_up, T_PAGE_UP),
			"prevBouquet": (self.scroll_down, T_PAGE_DOWN),
			"menu": (self.open_setup, T_SETUP),
		}
		actions.update(extra)
		self["actions"] = HelpableActionMap(self, "TMDbActions", actions, -1)

	def has_list(self):
		return "list" in self

	def move(self, how):
		if self.has_list():
			getattr(self["list"], how)()
			self.selection_changed()
		elif how in ("up", "pageUp"):
			self.scroll_up()
		else:
			self.scroll_down()

	def key_up(self):
		self.move("up")

	def key_down(self):
		self.move("down")

	def key_left(self):
		self.move("pageUp")

	def key_right(self):
		self.move("pageDown")

	def scroll_up(self):
		if self.scroll_widget:
			self[self.scroll_widget].pageUp()

	def scroll_down(self):
		if self.scroll_widget:
			self[self.scroll_widget].pageDown()

	def selection_changed(self):
		"""Called after the list selection moved."""

	def open_setup(self):
		self.session.open(TmdbConfigScreen)

	def open_about(self):
		open_about(self.session)

	def info_box(self, text, timeout=3):
		self.session.open(MessageBox, text, MessageBox.TYPE_INFO, timeout=timeout)

	def open_broadcasts(self, names, media, year=""):
		from .broadcasts import TmdbScreenBroadcasts  # loaded only when it is opened
		self.session.open(TmdbScreenBroadcasts, names, media, year, self.item_id)

	def exit(self):
		self.close()

	def mark_closed(self):
		self.alive = False
		self.delay_timer.stop()
		self.pic_timer.stop()
		self.pic_queue = {}
		self.picloads = {}

	# ---------------------------------------------------------------- async
	def run_bg(self, func, callback, *args, **kwargs):
		def guarded(result, error):
			if getattr(self, "alive", False):
				callback(result, error)
		run_async(func, guarded, *args, **kwargs)

	def later(self, func, delay=300):
		self.delayed = func
		self.delay_timer.start(delay, True)

	def run_delayed(self):
		func, self.delayed = self.delayed, None
		if func and getattr(self, "alive", False):
			func()

	def set_status(self, text):
		self["searchinfo"].setText(text)

	def fail(self, error=None):
		print(f"[TMDB] request failed: {log_text(error)}")
		self.set_status(T_FAIL)

	# ---------------------------------------------------------------- pictures
	def image_url(self, path, size=None):
		return td.image_url(path, size or config.plugins.tmdb.themoviedb_coversize.value)

	def has_widget(self, widget):
		return widget in self and self[widget].instance is not None

	def show_pic(self, widget, path, fallback=None):
		if not self.has_widget(widget):
			return
		if not path or not exists(path):
			path = fallback
		if not path or not exists(path):
			self.hidden_pics.add(widget)
			self.queue_pic(widget, None)
			return
		self.hidden_pics.discard(widget)
		loader = self.picloads.get(widget)
		if loader is None:
			loader = ePicLoad()
			loader.PictureData.get().append(lambda _info=None, name=widget: self.pic_ready(name))
			self.picloads[widget] = loader
		size = self[widget].instance.size()
		loader.setPara((size.width(), size.height(), 1, 1, False, 1, PIC_BACKGROUND))
		loader.startDecode(path)

	def pic_ready(self, widget):
		loader = self.picloads.get(widget)
		if not loader or not getattr(self, "alive", False) or not self.has_widget(widget):
			return
		ptr = loader.getData()
		if ptr is not None and widget not in self.hidden_pics:
			self.queue_pic(widget, ptr)

	def queue_pic(self, widget, ptr):
		"""Collect the decoded pictures (None: hide the widget) for PIC_BATCH_MS and show them
		in one go: every single change of a picture is a redraw of the screen, and with large
		transparent layers several redraws per key look like a shutter."""
		self.pic_queue[widget] = ptr
		if not self.pic_timer.isActive():
			self.pic_timer.start(PIC_BATCH_MS, True)

	def flush_pics(self):
		queue, self.pic_queue = self.pic_queue, {}
		if not getattr(self, "alive", False):
			return
		for widget, ptr in queue.items():
			if not self.has_widget(widget):
				continue
			if ptr is None:
				self[widget].hide()
				continue
			try:
				self[widget].instance.setPixmap(ptr.__deref__())
			except AttributeError:
				self[widget].instance.setPixmap(ptr)
			self[widget].show()

	def fetch_pic(self, widget, urls, file_name, fallback=None, check=None):
		"""Show a cached file or download it; check() -> False drops stale results."""
		if not urls:
			self.show_pic(widget, None, fallback)
			return
		if exists(file_name):
			PICTURE_CACHE.used(file_name)
			self.show_pic(widget, file_name, fallback)
			return

		def done(result, error):
			if check is None or check():
				self.show_pic(widget, None if error else result, fallback)
		self.run_bg(download_file, done, urls, file_name)

	def backdrop_name(self):
		return f"{TEMP_DIR}{self.media}-{self.item_id}-backdrop.jpg"

	def show_backdrop(self, path=None):
		if not config.plugins.tmdb.backdrop.value:
			return
		name = self.backdrop_name()
		if exists(name) or not path:
			self.show_pic("backdrop", name)
		else:
			self.fetch_pic("backdrop", td.image_url(path, "w1280"), name)

	# ---------------------------------------------------------------- video
	def open_player(self, url, title):
		# a second MoviePlayer is not allowed (singleton), and a screen on top of this one
		# (other screen, message) means the user went on: then the video is not started
		local = url.startswith("/")
		if MoviePlayer.instance is not None or not self.execing:
			if local:
				remove_trailer(url)
			return
		ref = eServiceReference(4097, 0, url)
		ref.setName(title)
		if local:
			self.session.openWithCallback(lambda *_args: remove_trailer(url), TmdbPlayer, ref)
		else:
			self.session.open(TmdbPlayer, ref)

	def play_video(self, video, title):
		if self.resolving:
			return
		if MoviePlayer.instance is not None:  # TMDB opened from a running movie
			self.session.open(MessageBox, _("Stop the running movie first."), MessageBox.TYPE_INFO, timeout=5)
			return
		if video.get("source") == "imdb":
			self.resolving = True
			self.run_bg(imdb_stream, lambda url, error: self.imdb_ready(url or video["url"], title), video["url"])
			return
		self.resolving = True
		self.set_status(_("Loading trailer...") if config.plugins.tmdb.trailerquality.value == "360" else _("Downloading trailer, please wait..."))

		def start(stream, error):
			if not getattr(self, "alive", False):  # closed meanwhile
				if stream and stream.startswith("/"):
					remove_trailer(stream)
				return
			self.resolving = False
			self.set_status(title)
			if error or not stream:
				detail = f"\n\n{str(error)[:200]}" if error else ""
				self.session.open(MessageBox, _("Trailer could not be played.") + detail, MessageBox.TYPE_ERROR, timeout=8)
				return
			self.open_player(stream, title)
		run_async(resolve_trailer, start, video["url"])

	def imdb_ready(self, url, title):
		self.resolving = False
		self.open_player(url, title)


def open_about(session):
	from .about import TmdbScreenAbout  # loaded only when it is opened
	session.open(TmdbScreenAbout)


class TmdbConfigScreen(Setup):
	def __init__(self, session):
		Setup.__init__(self, session, "TMDB", plugin="Extensions/tmdb", PluginLanguageDomain="tmdb")
		self.setTitle(f"TMDB - The Movie Database v{__version__}")
		self["key_yellow"] = StaticText(_("About"))
		self["aboutActions"] = HelpableActionMap(self, ["ColorActions"], {"yellow": (lambda: open_about(self.session), _("About TMDB"))}, prio=-1)
		self.onClose.append(apply_settings)


# ============================================================================
# Search / list screen
# ============================================================================
class TmdbScreen(TmdbBase):
	layout = "TmdbScreen"  # built-in skin, see skins.py
	scroll_widget = "overview"

	LISTS = (
		(TRENDING, _("Trending today")),
		(CURRENT_MOVIES, _("Current movies in cinemas")),
		(UPCOMING_MOVIES, _("Upcoming movies")),
		(POPULAR_MOVIES, _("Popular movies")),
		(BEST_RATED_MOVIES, _("Best rated movies")),
		(TV_POPULAR, _("Popular series")),
		(TV_TOP_RATED, _("Best rated series")),
		(TV_ON_THE_AIR, _("Series on the air")),
		(TV_AIRING_TODAY, _("Series airing today")),
		(SIMILAR_MOVIES, _("Similar movies")),
		(RECOMENDED_MOVIES, _("Recommendations")),
	)

	def __init__(self, session, text="", path="", results=None, keep_temp=False, browse=False, media=MOVIE, keepTemp=False, title="", related=None, event_text=None):  # noqa: N803 - keepTemp: old keyword
		TmdbBase.__init__(self, session)
		keep_temp = keep_temp or keepTemp
		path = path if isinstance(path, str) else ""  # the EPG lists of openViX hand over a number here
		self.fixed_title = title  # header for a handed-over list (recommendations, collection, ...)
		self.raw_text = str(text or "")
		self.text = clean_text(self.raw_text)
		self.save_filename = path
		if self.text and not results and not related:
			# event_text: (description, duration) of the event, None = the caller does not know it
			self.year = title_year(self.raw_text, event_text or (("", 0) if path else None))
		else:
			self.year = None
		self.results = results
		self.default_media = media
		self.keep_temp = keep_temp
		self.mode = TRENDING if (browse and not self.text) else DEFAULT
		self.list_title = _("Trending today")
		self.page = 1
		self.shown_page = 1  # page of the list on the screen: back to it when another one cannot be loaded
		self.total_pages = 1
		self.loading = False
		self.rows = []
		self.request = 0
		self.discover = {}  # {"media", "params"} of the list DISCOVER
		self.order = ""  # td.SORT_..., "" = as delivered
		self.kind_filter = ""  # td.SHOW_..., "" = everything
		self.all_rows = []
		self.ref = {"id": None, "media": MOVIE, "title": ""}
		if related:  # (mode, list title, ref): recommendations or similar titles of one movie / series, with paging
			self.mode, self.list_title, self.ref = related
		self.auto_opened = False
		self.auto_timer = eTimer()
		self.auto_timer.callback.append(self.ok)
		self.set_actions({
			"ok": (self.ok, T_DETAILS),
			"green": (self.ok, T_DETAILS),
			"yellow": (self.search_string, T_EDIT),
			"blue": (self.menu, _("Choose a movie list")),
			"eventview": (self.search_string, T_EDIT),
			"nextMarker": (self.next_page, _("Next result page")),
			"prevMarker": (self.prev_page, _("Previous result page")),
			"nextBouquet": (self.ch_up, _("Previous list page / overview up")),
			"prevBouquet": (self.ch_down, _("Next list page / overview down")),
			"6": (self.show_broadcasts, T_BROADCASTS),
			"7": (self.toggle_favourite, T_FAVOURITE),
			"0": (self.sort_menu, T_SORT),
		})
		self["key_green"].setText(_("Details"))
		self["key_yellow"].setText(T_EDIT)
		self["key_blue"].setText(_("Lists"))
		self["list"] = TmdbList()
		self["overview"] = ScrollLabel("")
		for name, caption in (("title", _("Original title:")), ("lang", _("Language:")), ("rating", T_RATING), ("date", _("Release:"))):
			self[name] = Label("-")
			self[f"{name}_txt"] = Label(caption)
		self.onLayoutFinish.append(self.start)
		self.onClose.append(self.auto_timer.stop)

	def start(self):
		self["hint"].setText(_("List end, FF/REW: page   MENU: setup"))
		if self.text or self.results or self.mode != DEFAULT:
			self.search()
		else:
			# no title (e.g. a channel without EPG event): the keyboard opens once this screen
			# is shown; opening it from here, while the screen is created, is not allowed
			self.later(self.search_string, 50)

	# ---------------------------------------------------------------- data
	def menu(self):
		options = [(title, mode) for mode, title in self.LISTS]
		options.append((_("More lists"), "more_lists"))
		if self.current():
			options.append((_("Selected title and order"), "title_menu"))
		self.session.openWithCallback(self.menu_callback, ChoiceBox, title=_("Choose a movie list"), list=options)

	def more_lists(self):
		options = [(_("Favourites"), FAVOURITES), (_("Popular people"), POPULAR_PEOPLE), (_("Discover movies"), "discover_movies"),
			(_("Discover series"), "discover_series"), (_("Series from my bouquet"), "bouquet_series"), (_("About TMDB"), "open_about")]
		self.session.openWithCallback(self.menu_callback, ChoiceBox, title=_("More lists"), list=options)

	def title_menu(self):
		row = self.current()
		if row:
			options = [(f"{T_SORT} (0)", "sort_menu")]
			if row["media"] != PERSON:
				options.append((f"{T_BROADCASTS} (6)", "show_broadcasts"))
			known = FAVOURITE_FILE.contains(row["media"], row["id"])
			options.append((f"{_('Remove from favourites') if known else _('Add to favourites')} (7)", "toggle_favourite"))
			self.session.openWithCallback(self.menu_callback, ChoiceBox, title=row["title"], list=options)

	def menu_callback(self, choice):
		if choice is None:
			return
		if isinstance(choice[1], str):  # name of a method
			getattr(self, choice[1])()
			return
		if choice[1] in RELATED_LISTS:
			row = self.current()
			if not row or row["media"] == PERSON:
				self.set_status(_("Select a movie or series first"))
				return
			self.ref = {"id": row["id"], "media": row["media"], "title": row["title"]}
		self.start_list(choice[1], choice[0])

	def start_list(self, mode, title, results=None):
		"""Show another list; results: a handed-over one, it has no pages."""
		self.results = results
		self.fixed_title = title if results else ""
		self.list_title = title
		self.mode = mode
		self.page = self.shown_page = self.total_pages = 1
		self.order = self.kind_filter = ""
		self.search()

	# ---------------------------------------------------------------- discover
	def choose(self, title, options, callback):
		"""ChoiceBox that calls callback(value, text) of the chosen entry."""
		def chosen(choice):
			if choice:
				callback(choice[1], choice[0])
		self.session.openWithCallback(chosen, ChoiceBox, title=title, list=options)

	def discover_movies(self):
		self.discover_menu(MOVIE, _("Discover movies"))

	def discover_series(self):
		self.discover_menu(TV, _("Discover series"))

	def discover_menu(self, media, title):
		new = {"sort_by": "first_air_date.desc" if media == TV else "primary_release_date.desc", "vote_count.gte": 3,
			"first_air_date.lte" if media == TV else "primary_release_date.lte": strftime("%Y-%m-%d")}
		free = {"with_watch_monetization_types": "free|ads", "watch_region": region()}
		options = [(_("By genre"), "genre"), (_("By streaming provider"), "provider"), (_("New at a streaming provider"), "new"),
			(_("Free of charge"), free), (_("Produced in the language of the plugin"), {"with_original_language": lang()})]

		def chosen(value, text):
			if value == "genre":
				self.load_choices(media, title, self.fetch_genres, lambda number: {"with_genres": number})
			elif value in ("provider", "new"):
				extra = new if value == "new" else {}
				self.load_choices(media, title, self.fetch_providers, lambda number: {"with_watch_providers": number, "watch_region": region(), **extra})
			else:
				self.start_discover(media, f"{title}: {text}", value)
		self.choose(title, options, chosen)

	@staticmethod
	def fetch_genres(media, language):
		api = tmdb.Genres()
		data = api.tv_list(language=language) if media == TV else api.movie_list(language=language)
		return [(x.get("name") or "", x["id"]) for x in data.get("genres") or []]

	@staticmethod
	def fetch_providers(media, language):
		country = region()
		data = tmdb_get(f"watch/providers/{media}", watch_region=country, language=language)
		items = sorted(data.get(td.K_RESULTS) or [], key=lambda x: (x.get("display_priorities") or {}).get(country, 999))
		return [(x.get(td.K_PROVIDER) or "", x["provider_id"]) for x in items]

	def load_choices(self, media, title, fetch, params):
		old = self["searchinfo"].getText()
		self.set_status(T_LOADING)

		def got(options, error):
			if error or not options:
				self.fail(error)
				return
			self.set_status(old)
			self.choose(title, options, lambda number, text: self.start_discover(media, f"{title}: {text}", params(number)))
		self.run_bg(fetch, got, media, lang())

	def start_discover(self, media, title, params):
		self.discover = {"media": media, "params": {"sort_by": "popularity.desc", **params}}
		self.start_list(DISCOVER, title)

	def bouquet_series(self):
		from .broadcasts import BouquetSeries  # loaded only when it is used
		BouquetSeries(self).start()

	# ---------------------------------------------------------------- one title
	def show_broadcasts(self):
		row = self.current()
		if row and row["media"] != PERSON:
			self.item_id, self.media = row["id"], row["media"]
			self.open_broadcasts(td.unique([row["title"], row["otitle"]]), row["media"], row["year"])

	def toggle_favourite(self):
		row = self.current()
		if row:
			self.info_box(FAVOURITE_FILE.toggle(row["raw"], row["media"]))
			if self.mode == FAVOURITES:
				self.search()

	# ---------------------------------------------------------------- sort and filter
	def sort_menu(self):
		if not self.all_rows:
			return
		options = [(_("Default order"), ("order", "")), (_("Best rating first"), ("order", td.SORT_RATING)), (_("Newest first"), ("order", td.SORT_NEW)),
			(_("Oldest first"), ("order", td.SORT_OLD)), (_("By title"), ("order", td.SORT_TITLE)), (_("Next broadcast first"), ("order", td.SORT_EVENT))]
		if self.results or self.mode == FAVOURITES:  # complete lists; of the other ones only one page is known
			options += [(_("Show all"), ("kind_filter", "")), (_("Movies only"), ("kind_filter", td.SHOW_MOVIES)), (_("Series only"), ("kind_filter", td.SHOW_SERIES)),
				(_("Shows only (news, reality, talk)"), ("kind_filter", td.SHOW_SHOWS)), (_("Not released yet"), ("kind_filter", td.SHOW_COMING))]
		self.choose(T_SORT, options, self.sort_chosen)

	def sort_chosen(self, value, _text):
		setattr(self, *value)
		if self.order == td.SORT_EVENT and value[0] == "order":
			from .broadcasts import NextBroadcasts  # loaded only when it is used
			NextBroadcasts(self, [r for r in self.all_rows if not r["event"] and r["media"] != PERSON], self.fill_rows).start()
		else:
			self.fill_rows()

	def fill_rows(self, select_last=False):
		self.rows = td.filter_rows(td.sort_rows(self.all_rows, self.order), self.kind_filter, strftime("%Y-%m-%d"))
		self.fill_list(len(self.rows) - 1 if self.rows and select_last else 0)
		if self.rows:
			self.set_status(self.list_header())
			self.selection_changed()
			self.mark_recorded()
		else:
			self["overview"].setText("")
			self.show_pic("cover", NO_COVER)
			self.set_status(status(T_NO_RESULTS))

	def fill_list(self, index=0):
		names = media_labels()
		self["list"].set_entries([(td.result_label(r, names), i, r["vote"], "", r.get("recorded")) for i, r in enumerate(self.rows)], index)

	def mark_recorded(self):
		"""Titles that are already there as a recording. The folders are read in the background, once for all lists."""
		if not config.plugins.tmdb.recorded.value or all(r["media"] == PERSON or "recorded" in r for r in self.rows):
			return
		from .recordings import RECORDINGS  # loaded only when it is used

		def ready(_result, _error):
			for row in self.rows:
				if row["media"] != PERSON:
					row["recorded"] = RECORDINGS.find(row, self.save_filename)
			if any(r.get("recorded") for r in self.rows):
				row = self.current()
				self.fill_list(self.rows.index(row) if row else 0)
				if row and row.get("recorded"):
					self.show_overview(row)
		if RECORDINGS.fresh():
			ready(None, None)
		else:
			self.run_bg(RECORDINGS.update, ready)

	def search(self, select_last=False):
		"""select_last: start at the last result (previous page loaded with UP / LEFT)"""
		self.loading = True
		self.set_status(_("Search for %s ...") % self.text if self.mode == DEFAULT else T_LOADING)
		self.request += 1
		request = self.request

		def got_current(data, error):  # FF pressed twice, other list or new search: drop the older answer
			if request == self.request:
				self.got_results(data, error, select_last)
		self.run_bg(self.fetch, got_current, self.mode, self.page, lang())

	def fetch(self, mode, page, language):
		if self.results:
			return self.results
		if mode == DEFAULT:
			return self.fetch_search(page, language)
		if mode in RELATED_LISTS:
			return self.fetch_related(mode, page, language)
		if mode == FAVOURITES:
			return {td.K_RESULTS: FAVOURITE_FILE.load()}
		if mode == DISCOVER:
			api = tmdb.Discover()
			return (api.tv if self.discover["media"] == TV else api.movie)(page=page, language=language, include_adult=config.plugins.tmdb.adult.value, **self.discover["params"])
		return self.fetch_list(mode, page, language)

	def fetch_search(self, page, language):
		adult = config.plugins.tmdb.adult.value

		def search(query, query_lang):
			return tmdb.Search().multi(query=query, language=query_lang, page=page, include_adult=adult)
		data = search(self.text, language)
		if not data.get(td.K_RESULTS) and language != "en":
			data = search(self.text, "en")
		if not data.get(td.K_RESULTS):
			# EPG titles like "Title - Subtitle" / "Title: Episode" -> retry with the main title
			for sep in (" - ", ": "):
				short = clean_text(self.raw_text.split(sep)[0]) if sep in self.raw_text else ""
				if short and short != self.text:
					data = search(short, language)
					break
		if not data.get(td.K_RESULTS):
			for variant in td.search_variants(self.text):  # "Loewenzahn", "Berg-Doktor"
				data = search(variant, language)
				if data.get(td.K_RESULTS):
					break
		return data

	def fetch_related(self, mode, page, language):
		api = media_api(self.ref["media"], self.ref["id"])
		if mode == RECOMENDED_MOVIES:
			return api.recommendations(page=page, language=language)
		similar = api.similar if self.ref["media"] == TV else api.similar_movies
		return similar(page=page, language=language)

	@staticmethod
	def fetch_list(mode, page, language):
		lists = {
			TRENDING: (lambda: tmdb.Trending("all", "day").info, False),
			CURRENT_MOVIES: (lambda: tmdb.Movies().now_playing, True),
			UPCOMING_MOVIES: (lambda: tmdb.Movies().upcoming, True),
			POPULAR_MOVIES: (lambda: tmdb.Movies().popular, True),
			BEST_RATED_MOVIES: (lambda: tmdb.Movies().top_rated, False),
			TV_POPULAR: (lambda: tmdb.TV().popular, False),
			TV_TOP_RATED: (lambda: tmdb.TV().top_rated, False),
			TV_ON_THE_AIR: (lambda: tmdb.TV().on_the_air, False),
			TV_AIRING_TODAY: (lambda: tmdb.TV().airing_today, False),
			POPULAR_PEOPLE: (lambda: tmdb.People().popular, False),
		}
		if mode not in lists:
			return {}
		method, regional = lists[mode]
		params = {"page": page, "language": language}
		if regional:
			params["region"] = region()
		return method()(**params)

	def list_media(self):
		if self.mode in TV_LISTS:
			return TV
		if self.mode == POPULAR_PEOPLE:
			return PERSON
		if self.mode == DISCOVER:
			return self.discover["media"]
		return self.ref["media"] if self.mode in RELATED_LISTS else self.default_media

	def got_results(self, data, error, select_last=False):
		self.loading = False
		if error is not None:
			self.page = self.shown_page
			self.fail(error)
			return
		self.shown_page = self.page
		data = data or {}
		results = data.get(td.K_RESULTS) or []
		self.total_pages = max(1, min(data.get("total_pages") or 1, MAX_PAGE))
		if self.mode == DEFAULT and not self.results:
			results = td.sort_results(results, self.text, self.year)
		media = self.list_media()
		self.all_rows = [td.parse_search_result(r, media) for r in results if r.get("id")]
		if self.order == td.SORT_EVENT:  # would search the EPG again for every page
			self.order = ""
		self.fill_rows(select_last)
		if not self.all_rows:
			self.set_status(_("No results for %s") % (self.text if self.mode == DEFAULT and not self.fixed_title else self.list_title))
			return
		self.maybe_auto_open()

	def list_header(self):
		page = f" ({_('page ')}{self.page}/{self.total_pages})" if self.total_pages > 1 else ""
		if self.mode == DEFAULT:
			return f"{self.fixed_title or _('Results for %s') % self.text}{page}"
		related = f" - {self.ref['title']}" if self.mode in RELATED_LISTS else ""
		return f"{self.list_title}{related}{page}"

	def maybe_auto_open(self):
		real = [r for r in self.rows if r["media"] != PERSON]
		if (config.plugins.tmdb.firsthit.value and self.mode == DEFAULT and not self.results
				and not self.auto_opened and self.total_pages == 1 and len(self.rows) == 1 and real):
			self.auto_opened = True
			self.auto_timer.start(200, True)

	def current(self):
		cur = self["list"].get_entry()
		return self.rows[cur[1]] if cur and 0 <= cur[1] < len(self.rows) else None

	def selection_changed(self):
		row = self.current()
		if not row:
			return
		self["title"].setText(row["otitle"] or "-")
		self["lang"].setText(row["lang"] or "-")
		self["rating"].setText(row["rating"])
		self["date"].setText(td.format_date(row["date"]) or "-")
		self["title_txt"].setText(_("Known for:") if row["media"] == PERSON else _("Original title:"))
		self.show_overview(row)
		self.later(lambda: self.load_selection(row))

	def show_overview(self, row):
		lines = []
		if row["event"]:
			begin, channel = row["event"]
			lines.append(highlight(f"{strftime('%a %d.%m. %H:%M', localtime(begin))}  {channel}"))
		if row.get("recorded"):
			lines.append(f"{highlight(_('Already recorded:'))} {row['recorded']}")
		if lines:
			lines.append("")
		waiting = not row["overview"] and lang() != "en" and row["media"] != PERSON
		lines.append(row["overview"] or (T_LOADING if waiting else T_NO_DESCRIPTION))
		self["overview"].setText("\n".join(lines))

	def load_selection(self, row):
		if self.current() is not row:
			return

		def still_selected():
			return self.current() is row
		fallback = NO_COVER_P if row["media"] == PERSON else NO_COVER
		self.fetch_pic("cover", self.image_url(row["cover"]), f"{TEMP_DIR}{row['media']}-{row['id']}.jpg", fallback, still_selected)
		if config.plugins.tmdb.backdrop.value:  # a title without a backdrop hides the one of the title before
			self.fetch_pic("backdrop", td.image_url(row["backdrop"], "w780"), f"{TEMP_DIR}{row['media']}-{row['id']}-backdrop780.jpg", check=still_selected)
		if not row["overview"] and row["media"] != PERSON and lang() != "en":
			self.run_bg(english_info, lambda data, err: self.got_english(row, data), row["media"], row["id"])

	def got_english(self, row, data):
		row["overview"] = ((data or {}).get(td.K_OVERVIEW) or "").strip() or T_NO_DESCRIPTION
		if self.current() is row:
			self.show_overview(row)

	def ok(self):
		row = self.current()
		if not row:
			return
		cover = f"{TEMP_DIR}{row['media']}-{row['id']}.jpg"
		if row["media"] == PERSON:
			self.session.open(TmdbScreenPerson, cover, row["id"], "0", PERSON)
		else:
			self.session.open(TmdbScreenMovie, row["title"], row["media"], cover, row["id"], self.save_filename, row["backdrop"])

	# the list shows one TMDB page (20 results): at its end UP / DOWN / LEFT / RIGHT
	# load the previous / next page, so all pages can be reached with the arrow keys
	def can_page(self, delta):
		target = self.page + delta
		return self.total_pages > 1 and not self.results and 1 <= target <= self.total_pages

	def at_end(self, last):
		if not self.rows:
			return True
		index = self["list"].getSelectionIndex()
		return index >= len(self.rows) - 1 if last else index <= 0

	def page_at_end(self, delta):
		"""Load the next / previous TMDB page when the selection is at the end of the list. True: the key is used up."""
		if not self.at_end(delta > 0):
			return False
		if not self.loading:  # a page is still loading: no second request
			if not self.can_page(delta):
				return False
			self.page += delta
			self.search(select_last=delta < 0)
		return True

	def key_down(self):
		if not self.page_at_end(1):
			TmdbBase.key_down(self)

	def key_up(self):
		if not self.page_at_end(-1):
			TmdbBase.key_up(self)

	def key_right(self):
		if not self.page_at_end(1):
			TmdbBase.key_right(self)

	def key_left(self):
		if not self.page_at_end(-1):
			TmdbBase.key_left(self)

	def next_page(self):
		if self.total_pages > 1 and not self.results:
			self.page = self.page + 1 if self.page < self.total_pages else 1
			self.search()

	def prev_page(self):
		if self.total_pages > 1 and not self.results:
			self.page = self.page - 1 if self.page > 1 else self.total_pages
			self.search()

	def ch_down(self):
		if self.mode != DEFAULT and self.total_pages > 1:
			self.next_page()
		else:
			self.scroll_down()

	def ch_up(self):
		if self.mode != DEFAULT and self.total_pages > 1:
			self.prev_page()
		else:
			self.scroll_up()

	def search_string(self):
		self.session.openWithCallback(self.go_search, VirtualKeyBoard, title=_("Search for Movie:"), text=self.text)

	def go_search(self, new_title):
		if new_title:
			self.raw_text = new_title
			self.text = clean_text(new_title) or new_title
			self.year = extract_year(new_title)
			self.mode = DEFAULT
			self.results = None
			self.fixed_title = ""
			self.order = self.kind_filter = ""
			self.page = self.shown_page = self.total_pages = 1
			self.auto_opened = True  # no auto-open after a manual search
			self.search()
		elif not self.rows:
			self.exit()

	def exit(self):
		if not self.keep_temp and isdir(TEMP_DIR):
			shutil.rmtree(TEMP_DIR, ignore_errors=True)
		self.close()


# ============================================================================
# Files next to the recording / movie file
# ============================================================================
class SaveFiles:
	"""For screens with session and save_filename (path of the recording, movie or folder, "" without one)."""
	save_filename = ""

	@staticmethod
	def file_base(path):
		"""Files of a folder have its name and are inside of it: enigma2 and EMC look there."""
		if isdir(path):
			path = path.rstrip("/")
			return join(path, basename(path))
		return clean_end(path)

	def is_folder(self):
		return isdir(self.save_filename)

	def target(self, suffix):
		return f"{self.file_base(self.save_filename)}{suffix}"

	@staticmethod
	def resize_copy(src, dst, quality):
		part = f"{dst}.part"  # a full disk leaves the old file as it was
		try:
			if Image and quality != "original":
				width, height = quality.split("x", 1)
				img = Image.open(src).convert("RGB")
				img = img.resize((int(width), int(height)), getattr(Image, "Resampling", Image).LANCZOS)
				img.save(part, "JPEG", quality=90)
			else:
				shutil.copyfile(src, part)
			replace(part, dst)
		finally:
			if exists(part):
				remove(part)

	@staticmethod
	def copy_folder_image(cover):
		"""folder.jpg: shown by enigma2 for every file of the folder without an own cover."""
		shutil.copyfile(cover, join(dirname(cover), "folder.jpg"))

	def save_image(self, src, suffix, quality, message):
		if not (exists(self.save_filename) and exists(src)):
			return
		try:
			self.resize_copy(src, self.target(suffix), quality)
			if suffix == ".jpg" and self.is_folder() and config.plugins.tmdb.folderimage.value:
				self.copy_folder_image(self.target(suffix))
			self.session.open(MessageBox, message, type=MessageBox.TYPE_INFO, timeout=3)
		except (OSError, ValueError) as err:
			print(f"[TMDB] Error saving {suffix}: {log_text(err)}")
			self.session.open(MessageBox, _("The picture could not be saved."), type=MessageBox.TYPE_ERROR, timeout=5)

	def download_image(self, path, suffix, quality, message):
		"""Load a picture of TMDB in the size that is needed and save it."""
		size = "original" if quality == "original" else td.image_size(quality, suffix == BACKDROP_SUFFIX)

		def got(file_name, error):
			if error:
				self.session.open(MessageBox, _("The picture could not be loaded."), type=MessageBox.TYPE_ERROR, timeout=5)
			else:
				self.save_image(file_name, suffix, quality, message)
		self.run_bg(download_file, got, td.image_url(path, size), f"{TEMP_DIR}save-{size}-{basename(path)}")

	def save_logo(self, path):
		self.download_image(path, ".logo.png", "original", _("Title logo saved!"))

	def save_text(self, text):
		if exists(self.save_filename) and text:
			try:
				with open(self.target(".txt"), "w", encoding="utf-8") as handle:
					handle.write(text)
				self.session.open(MessageBox, _("Movie description saved!"), type=MessageBox.TYPE_INFO, timeout=3)
			except OSError as err:
				print(f"[TMDB] Error saving TXT file! {err}")

	def ask_eit(self, title, short, extended, runtime):
		if not exists(self.save_filename):
			return

		def write(confirmed):
			if confirmed:
				self.write_eit(title, short, extended, runtime)
		if exists(self.target(".eit")):
			self.session.openWithCallback(write, MessageBox, _("The EIT file already exists. Overwrite it?"), MessageBox.TYPE_YESNO, default=False)
		else:
			write(True)

	def write_eit(self, title, short, extended, runtime):
		path = self.target(".eit")
		part = f"{path}.part"  # a full disk leaves the old file as it was
		try:
			old = b""
			if exists(path):
				with open(path, "rb") as handle:
					old = handle.read(td.EIT_HEADER)
			if len(old) == td.EIT_HEADER:  # recording: keep its event id, start and duration
				event_id, timing = int.from_bytes(old[:2], "big"), old[2:10]
			else:
				created = int(getmtime(self.save_filename))
				event_id, timing = 0, td.eit_timing(created // 86400, gmtime(created)[3:6], (runtime or 0) * 60)
			try:
				with open(part, "wb") as out:
					out.write(td.build_eit(title, short, extended, timing, event_id))
				replace(part, path)
			finally:
				if exists(part):
					remove(part)
		except OSError as err:
			print(f"[TMDB] Error saving EIT file! {err}")
			self.session.open(MessageBox, _("The EIT file could not be saved."), type=MessageBox.TYPE_ERROR, timeout=5)
			return
		self.session.open(MessageBox, _("EIT file saved!"), type=MessageBox.TYPE_INFO, timeout=3)

	def saved_files(self):
		"""Pictures and texts that are there -> [(name for the user, path)]"""
		if not exists(self.save_filename):
			return []
		names = [(_("Cover"), ".jpg"), (_("Backdrop"), BACKDROP_SUFFIX), (_("Title logo"), ".logo.png"), (_("Description (TXT file)"), ".txt")]
		if not self.is_folder():
			names.append((_("Description (EIT file)"), ".eit"))
		files = [(name, self.target(suffix)) for name, suffix in names]
		if self.is_folder():
			files.insert(1, (_("Cover"), join(dirname(self.target(".jpg")), "folder.jpg")))
		return [x for x in files if isfile(x[1])]

	def delete_menu(self):
		files = self.saved_files()
		if not files:
			self.info_box(_("There are no saved files."))
			return
		options = [(f"{name}: {basename(path)}", [path]) for name, path in files]
		own = [path for _name, path in files if not path.endswith(".eit")]
		if len(own) > 1:  # the EIT file of a recording comes from the EPG: only on its own
			options.append((_("All pictures and the TXT file"), own))

		def chosen(choice):
			if choice:
				names = "\n".join(basename(x) for x in choice[1])
				question = f"{_('Really delete these files?')}\n\n{names}"
				self.session.openWithCallback(lambda answer: self.delete_files(choice[1]) if answer else None, MessageBox, question, MessageBox.TYPE_YESNO, default=False)
		self.session.openWithCallback(chosen, ChoiceBox, title=_("Delete saved files"), list=options)

	def delete_files(self, paths):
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
			self.info_box(_("Deleted!"))


# ============================================================================
# Movie / series details
# ============================================================================
class TmdbScreenMovie(TmdbBase, SaveFiles):
	layout = "TmdbScreenMovie"  # built-in skin, see skins.py
	scroll_widget = "fulldescription"
	ROWS = ("year", "runtime", "country", "genre", "director", "author", "studio", "extra", "providers")

	def __init__(self, session, mname, media, cover_name, fid, save_filename, backdrop=None):
		TmdbBase.__init__(self, session, ["fsklogo", "titlelogo", "trailerpic", "trailerplay"] + [f"castpic{i}" for i in range(CAST_SLOTS)])
		self.mname = mname
		self.media = media
		self.movie = media == MOVIE
		self.cover_name = cover_name
		self.backdrop = backdrop if backdrop and not str(backdrop).startswith("http") else None
		self.item_id = str(fid)
		pictures = [f"{self.media}-{self.item_id}.jpg", basename(self.backdrop_name())]  # they are saved from the cache
		PICTURE_CACHE.keep(pictures)
		self.onClose.append(lambda: PICTURE_CACHE.release(pictures))
		self.details = {}
		self.save_filename = save_filename
		self.text = ""
		self.info = {}  # parse_details()
		self.logo_ready = False
		self.videos = []
		self.videos_complete = False  # the answers of TMDB and IMDb are there
		self.set_actions({
			"ok": (self.open_cast, T_CAST),
			"green": (self.open_cast, T_CAST),
			"yellow": (self.open_trailers, T_TRAILERS),
			"blue": (self.menu, _("More")),
			"eventview": (self.open_reviews, T_REVIEWS),
			"showMovies": (self.open_trailers, T_TRAILERS),
			"play": (self.play_first, T_PLAY),
			"1": (self.open_cast, T_CAST),
			"2": (self.open_trailers, T_TRAILERS),
			"3": (self.open_gallery, T_IMAGES),
			"4": (self.open_reviews, T_REVIEWS),
			"5": (self.key_five, f"{T_SEASONS} / {T_RECOMMENDATIONS}"),
			"6": (self.show_broadcasts, T_BROADCASTS),
			"7": (self.toggle_favourite, T_FAVOURITE),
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
		for i in range(CAST_SLOTS):
			self[f"castname{i}"] = Label("")
		self["fulldescription"] = ScrollLabel("")
		self["key_green"].setText(T_CAST)
		self["key_yellow"].setText(T_TRAILERS)
		self["key_blue"].setText(_("More"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(_("INFO: reviews   3: images   5: more"))
		self.set_status(T_LOADING)
		self.show_pic("cover", self.cover_name)
		self.show_backdrop(self.backdrop)
		self.run_bg(self.fetch, self.got_details, lang())

	def fetch(self, language):
		return fetch_details(self.media, self.item_id, language, self.wants_logo() or bool(self.save_filename))

	# ---------------------------------------------------------------- title logo
	def wants_logo(self):
		return bool(Image) and config.plugins.tmdb.titlelogo.value and self.has_widget("titlelogo")

	def set_status(self, text):
		"""The title is shown as its logo, every other text (loading, errors) as text."""
		logo = self.logo_ready and text == self.mname
		TmdbBase.set_status(self, "" if logo else text)
		if logo:
			self["titlelogo"].show()
		elif self.has_widget("titlelogo"):
			self["titlelogo"].hide()

	def load_logo(self, path):
		size = self["titlelogo"].instance.size()
		target = f"{TEMP_DIR}{self.media}-{self.item_id}-logo-{size.width()}x{size.height()}.png"

		def work():
			if exists(target):
				return target
			source = download_file(td.image_url(path, "w500"), f"{TEMP_DIR}logo-{basename(path)}")
			return prepare_logo(source, target, size.width(), size.height())
		self.run_bg(work, self.got_logo)

	def got_logo(self, path, error):
		if path and not error:
			self["titlelogo"].instance.setPixmapFromFile(path)
			self.logo_ready = True
			if self["searchinfo"].getText() == self.mname:
				self.set_status(self.mname)

	def imdb_id(self):
		return (self.details.get("external_ids") or {}).get("imdb_id") or self.details.get("imdb_id") if self.details else None

	def got_imdb(self, videos, error):
		"""IMDb trailers come after the details (IMDb can be slow): they play directly, so they go first."""
		self.videos_complete = error is None
		if videos:
			self.videos = videos + [v for v in self.videos if v.get("source") != "imdb"]
			self.show_trailer_zone()

	def got_details(self, data, error):
		if error is not None or not data:
			self.fail(error)
			return
		self.details = data
		self.set_status(self.mname)
		info = td.parse_details(data, self.movie, region(), labels())
		self.info = info
		self.videos = info["trailers"]
		logo = td.title_logo(data, lang()) if self.wants_logo() else ""
		if logo:
			self.load_logo(logo)
		self.show_rows(info)
		self.show_text(info)
		self.show_certification(info)
		self.show_images(data)
		self.show_cast(info["cast"])
		self.show_trailer_zone()
		if self.imdb_id():
			self.run_bg(imdb_videos, self.got_imdb, self.imdb_id())
		else:
			self.videos_complete = True

	def show_rows(self, info):
		for name in self.ROWS:
			self[name].setText(info.get(name) or "-")
		first = info["date"] if self.movie else info["year"]
		state = STATUS_TEXT.get(info["status"], info["status"]) if info["status"] != "Released" else ""
		self["year"].setText(" | ".join(x for x in (first, state) if x) or "-")
		self["rating"].setText(info["rating"])
		self["votes_brackets"].setText(f"({info['votes']})")

	def show_text(self, info):
		text = details_text(info, self.mname)
		self.text = plain_text(text)
		self["fulldescription"].setText(text)

	def show_certification(self, info):
		logo, text = td.certification_logo(info["certs"], region(), lambda name: exists(f"{PIC_DIR}{name}.png"), info.get("origin"))
		if logo:
			self.show_pic("fsklogo", f"{PIC_DIR}{logo}.png")
		elif text:
			self["fsk"].setText(text)

	def show_images(self, data):
		# not shown yet: the file alone says nothing, the list can have loaded it after start()
		if not exists(self.cover_name) and data.get(td.K_POSTER):
			self.cover_name = f"{TEMP_DIR}{self.media}-{self.item_id}.jpg"
			self.fetch_pic("cover", self.image_url(data[td.K_POSTER]), self.cover_name, NO_COVER)
		elif "cover" not in self.picloads:
			self.show_pic("cover", self.cover_name, NO_COVER)
		if data.get(td.K_BACKDROP) and "backdrop" not in self.picloads:
			self.show_backdrop(data[td.K_BACKDROP])

	def show_cast(self, cast):
		enabled = config.plugins.tmdb.castpics.value
		for i in range(CAST_SLOTS):
			person = cast[i] if enabled and i < len(cast) and self.has_widget(f"castname{i}") else None
			if person:
				self[f"castname{i}"].setText(f"{person['name']}\n{person['role']}".strip())
				self.fetch_pic(f"castpic{i}", td.image_url(person["profile"], "w185"), f"{TEMP_DIR}person-{person['id']}-w185.jpg", NO_COVER_P)
			else:
				self[f"castname{i}"].setText("")
				self.show_pic(f"castpic{i}", None)

	def show_trailer_zone(self):
		if not self.videos:
			self["trailer"].setText(_("No trailer available."))
			self.show_pic("trailerplay", None)
			self.show_pic("trailerpic", None)
			return
		count = len(self.videos)
		self["trailer"].setText(f"{T_TRAILERS} ({count})\nPLAY  /  2")
		first = self.videos[0]
		self.fetch_pic("trailerpic", video_thumbs(first), video_thumb_file(first))

	# ---------------------------------------------------------------- sub screens
	def play_first(self):
		if self.videos:
			self.play_video(self.videos[0], self.mname)
		else:
			self.open_trailers()

	def open_trailers(self):
		self.session.open(TmdbScreenTrailers, self.mname, self.item_id, self.media, self.videos if self.videos_complete else self.videos or None, self.imdb_id())

	def open_cast(self):
		people = self.details.get("credits" if self.movie else "aggregate_credits")
		self.session.open(TmdbScreenCast, self.mname, self.item_id, self.media, people=people, seasons=self.details.get("seasons"))

	def open_gallery(self):
		self.session.open(TmdbScreenGallery, self.mname, self.item_id, self.media, self.save_filename)

	def show_broadcasts(self):
		names = td.unique([self.mname, *td.item_titles(self.details)])
		self.open_broadcasts(names, self.media, (self.details.get(td.K_RELEASE) or "")[:4])

	def toggle_favourite(self):
		if self.details:
			self.info_box(FAVOURITE_FILE.toggle(self.details, self.media))

	def open_reviews(self):
		self.session.open(TmdbScreenReviews, self.mname, self.item_id, self.media)

	def open_seasons(self):
		self.session.open(TmdbScreenSeason, self.mname, self.item_id, self.media, self.details, self.save_filename)

	def key_five(self):
		if self.movie:
			self.open_related("recommendations", T_RECOMMENDATIONS)
		else:
			self.open_seasons()

	def menu(self):
		options = [(T_TRAILERS, "trailers"), (T_IMAGES, "gallery"), (T_REVIEWS, "reviews"), (T_CAST, "cast")]
		if not self.movie:
			options.append((T_SEASONS, "seasons"))
		options += [(T_RECOMMENDATIONS, "recommendations"), (_("Similar"), "similar")]
		collection = (self.details or {}).get("belongs_to_collection")
		if collection:
			options.append((f"{T_COLLECTION}: {collection.get('name', '')}", "collection"))
		options.append((T_BROADCASTS, "broadcasts"))
		if self.details:
			known = FAVOURITE_FILE.contains(self.media, self.item_id)
			options.append((_("Remove from favourites") if known else _("Add to favourites"), "favourite"))
		if self.info and subs_support():
			options.append((_("Search subtitles"), "subtitles"))
		if self.save_filename:
			options.append((_("Save or delete files"), "files"))
		self.session.openWithCallback(self.menu_callback, ChoiceBox, title=self.mname, list=options)

	def file_menu(self):
		options = [(_("Save description + cover + backdrop"), "all"), (_("Save movie description"), "txt")]
		if not self.is_folder():
			options.append((_("Save movie description as EIT file"), "save_eit"))
		options += [(_("Save movie cover"), "cover"), (_("Save movie backdrop"), "backdrop"), (_("Save backdrop as cover"), "backdrop_cover")]
		if td.title_logo(self.details, lang()):
			options.append((_("Save title logo"), "logo"))
		options.append((_("Choose the picture to save"), "gallery"))
		if self.saved_files():
			options.append((_("Delete saved files"), "delete"))
		self.session.openWithCallback(self.menu_callback, ChoiceBox, title=self.mname, list=options)

	def menu_callback(self, choice):
		if choice is None:
			return
		actions = {
			"trailers": self.open_trailers, "gallery": self.open_gallery, "reviews": self.open_reviews,
			"cast": self.open_cast, "seasons": self.open_seasons, "txt": self.create_txt, "delete": self.delete_menu, "files": self.file_menu,
			"save_eit": self.save_eit, "subtitles": self.search_subtitles, "broadcasts": self.show_broadcasts, "favourite": self.toggle_favourite,
			"logo": lambda: self.save_logo(td.title_logo(self.details, lang())),
			"cover": self.save_cover, "backdrop": self.save_backdrop, "backdrop_cover": self.save_backdrop_cover, "all": self.save_all,
		}
		if choice[1] in actions:
			actions[choice[1]]()
		else:
			self.open_related(choice[1], choice[0])

	def open_related(self, kind, label):
		if kind != "collection":  # recommendations / similar: the list screen pages through them itself
			mode = RECOMENDED_MOVIES if kind == "recommendations" else SIMILAR_MOVIES
			ref = {"id": self.item_id, "media": self.media, "title": self.mname}
			self.session.open(TmdbScreen, self.mname, keep_temp=True, media=self.media, related=(mode, label, ref))
			return
		self.related_title = label
		self.run_bg(self.fetch_collection, self.got_collection, lang())

	def fetch_collection(self, language):
		collection = self.details.get("belongs_to_collection") or {}
		parts = tmdb.Collections(collection.get("id")).info(language=language).get("parts", [])
		parts.sort(key=lambda part: part.get(td.K_RELEASE) or "9999")
		return {td.K_RESULTS: parts, "total_pages": 1}

	def got_collection(self, data, error):
		if error or not data or not data.get(td.K_RESULTS):
			self.session.open(MessageBox, status(T_NO_RESULTS), MessageBox.TYPE_INFO, timeout=3)
			return
		self.session.open(TmdbScreen, self.mname, results=data, keep_temp=True, media=self.media, title=self.related_title)

	def exit(self):
		self.close(True)

	# ---------------------------------------------------------------- files
	def save_cover(self):
		if self.cover_name.startswith(TEMP_DIR):
			self.save_image(self.cover_name, ".jpg", config.plugins.tmdb.coverQuality.value, T_COVER_SAVED)

	def save_backdrop(self):
		self.save_image(self.backdrop_name(), BACKDROP_SUFFIX, config.plugins.tmdb.backdropQuality.value, T_BACKDROP_SAVED)

	def save_backdrop_cover(self):
		self.save_image(self.backdrop_name(), ".jpg", config.plugins.tmdb.backdropQuality.value, T_COVER_SAVED)

	def save_all(self):
		self.create_txt()
		self.save_cover()
		self.save_backdrop()

	def create_txt(self):
		self.save_text(self.text)

	def save_eit(self):
		"""Description for the movie list of enigma2, which reads it for recordings and for mkv, mp4 ..."""
		if self.info:
			self.ask_eit(self.plain_title(), *td.eit_texts(self.info, labels()), self.details.get("runtime"))

	def plain_title(self):
		return self.details.get(td.K_TITLE) or self.details.get("name") or self.mname

	def search_subtitles(self):
		try:
			from Plugins.Extensions.SubsSupport.subtitles import E2SubsSeeker, SubsSearch, initSubsSettings
			settings = initSubsSettings().search
			titles = td.subtitle_titles(self.plain_title(), self.info["year"], self.movie, basename(self.save_filename))
			self.session.open(SubsSearch, E2SubsSeeker(self.session, settings), settings, filepath=None if self.is_folder() else self.save_filename or None, searchTitles=titles, standAlone=True)
		except Exception as err:  # other plugin, other version: must not take enigma2 down
			print(f"[TMDB] SubsSupport: {err}")
			self.session.open(MessageBox, _("SubsSupport could not be opened."), type=MessageBox.TYPE_ERROR, timeout=5)


# ============================================================================
# Cast & crew with a detail card
# ============================================================================
class TmdbScreenCast(TmdbBase):
	layout = "TmdbScreenCast"  # built-in skin, see skins.py
	scroll_widget = "data"

	def __init__(self, session, mname, fid, media, *_old_args, people=None, seasons=None):  # tmdbScreenPeople callers pass credits, info
		TmdbBase.__init__(self, session)
		self.loaded = people  # cast and crew from the details
		self.mname = mname
		self.item_id = str(fid)
		self.media = media
		self.seasons = [self.season_entry(s) for s in seasons or []]
		self.people = {"cast": [], "crew": [], "seasons": self.seasons}  # seasons: with the cast of the expanded ones
		self.kind = "cast"
		self.persons = {}
		actions = {
			"ok": (self.ok, T_DETAILS),
			"green": (self.ok, T_DETAILS),
			"yellow": (self.toggle, f"{T_CAST} / {T_CREW}"),
		}
		if self.seasons:
			actions["blue"] = (self.show_seasons, f"{T_CAST} / {T_SEASONS}")
		self.set_actions(actions)
		self["list"] = TmdbList(two_lines=True)
		for name in ("name", "role", "facts", "data"):
			self[name] = Label("") if name != "data" else ScrollLabel("")
		self["key_green"].setText(_("Details"))
		self["key_yellow"].setText(T_CREW)
		self["key_blue"].setText(T_SEASONS if self.seasons else "")
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(T_SCROLL)
		self.show_backdrop()
		if self.loaded:
			self.got_data(self.loaded, None)
		else:
			self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		if self.media == MOVIE:
			return tmdb.Movies(self.item_id).credits(language=language)
		return tv_credits(self.item_id, language)

	def got_data(self, data, error):
		if error or not data:
			self.fail(error)
			return
		self.people["cast"] = [td.parse_cast(c) for c in data.get("cast", [])]
		crew = sorted(data.get("crew", []), key=lambda c: (c.get(td.K_DEPARTMENT) != "Directing", c.get(td.K_DEPARTMENT) != td.K_WRITING))
		self.people["crew"] = [td.parse_crew(c) for c in crew]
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
				role = f"{role}  ·  {episodes_text(person['episodes'])}" if role else episodes_text(person["episodes"])
			indent, indent_small = ("     ", "      ") if self.kind == "seasons" else ("", "")  # two font sizes
			entries.append((indent + person["name"], i, "", indent_small + (role or person["dept"] or " ")))
		self["list"].set_entries(entries, index)
		self.show_status()
		self["key_yellow"].setText(T_CREW if self.kind == "cast" else T_CAST)
		self["key_blue"].setText(T_SEASONS if self.seasons and self.kind != "seasons" else "")
		if items:
			self.selection_changed()
		else:
			self.show_person(None)

	def show_status(self):
		if self.kind == "seasons":
			text = T_LOADING if any(s["loading"] for s in self.seasons) else f"{self.mname} - {T_CAST} / {T_SEASONS}"
		else:
			text = f"{self.mname} - {T_CAST if self.kind == 'cast' else T_CREW} ({len(self.people[self.kind])})"
		self.set_status(text)

	# ---------------------------------------------------------------- cast per season
	@staticmethod
	def season_entry(season):
		aired = season.get(td.K_AIR_DATE)
		return {"id": str(season.get("id")), "season": season.get(td.K_SEASON_NO), "title": season.get("name", ""), "name": season.get("name", ""),
			"role": f"{_('Aired')}: {td.format_date(aired)}" if aired else "", "cover": td.image_url(season.get(td.K_POSTER)),
			"overview": season.get(td.K_OVERVIEW) or "", "expanded": False, "loading": False, "children": None}

	def show_seasons(self):
		if self.kind != "seasons":
			self.kind = "seasons"
			self.fill()

	def refresh_seasons(self):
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
			self.refresh_seasons()
			return
		season["loading"] = True
		self.show_status()
		self.run_bg(self.fetch_season, lambda data, err: self.got_season(season, data, err), season["season"], lang())

	def fetch_season(self, number, language):
		return tmdb.TV_Seasons(self.item_id, number).credits(language=language)

	def got_season(self, season, data, error):
		season["loading"] = False
		self.show_status()
		if error or data is None:  # stays collapsed, the next OK tries again
			if self.kind == "seasons":
				self.fail(error)
			return
		season["children"] = [td.parse_cast(c) for c in data.get("cast") or []]
		season["name"] = f"{season['title']} / {len(season['children'])}"
		season["expanded"] = True
		self.refresh_seasons()

	def toggle(self):
		self.kind = "crew" if self.kind == "cast" else "cast"
		self.fill()

	def current(self):
		cur = self["list"].get_entry()
		items = self.people[self.kind]
		return items[cur[1]] if cur and 0 <= cur[1] < len(items) else None

	def selection_changed(self):
		person = self.current()
		if person and "children" in person:
			self.show_season(person)
			return
		self["key_green"].setText(_("Details"))
		self.show_person(person)
		if person:
			self.later(lambda: self.load_person(person))

	def show_season(self, season):
		self["key_green"].setText(T_COLLAPSE if season["expanded"] else T_EXPAND)
		self["name"].setText(season["name"])
		self["role"].setText(season["role"])
		self["facts"].setText("")
		self["data"].setText(season["overview"])
		file_name = f"{TEMP_DIR}{self.media}-{self.item_id}-{season['id']}.jpg"  # as in the season screen
		self.later(lambda: self.fetch_pic("cover", season["cover"], file_name, NO_COVER, lambda: self.current() is season))

	def show_person(self, person):
		if not person:
			for name in ("name", "role", "facts", "data"):
				self[name].setText("")
			self.show_pic("cover", NO_COVER_P)
			return
		self["name"].setText(person["name"])
		role = person["role"]
		if person["episodes"]:
			role = f"{role}\n{episodes_text(person['episodes'])}"
		self["role"].setText(role)
		cached = self.persons.get(person["id"])
		self["facts"].setText("\n".join(td.person_facts(cached, labels(), today())) if cached else T_LOADING)
		self["data"].setText((cached or {}).get("biography") or ("" if cached else T_LOADING) or T_NO_DESCRIPTION)

	def load_person(self, person):
		if self.current() is not person:
			return

		def still_selected():
			return self.current() is person
		self.fetch_pic("cover", self.image_url(person["profile"], "w342"), f"{TEMP_DIR}person-{person['id']}.jpg", NO_COVER_P, still_selected)
		if person["id"] not in self.persons:
			self.run_bg(self.fetch_person, lambda data, err: self.got_person(person, data), person["id"], lang())

	@staticmethod
	def fetch_person(pid, language):
		data = tmdb.People(pid).info(language=language, append_to_response="external_ids")
		if not data.get("biography") and language != "en":
			data["biography"] = tmdb.People(pid).info(language="en").get("biography", "")
		return data

	def got_person(self, person, data):
		self.persons[person["id"]] = data or {}
		if self.current() is person:
			self.show_person(person)

	def ok(self):
		person = self.current()
		if person and "children" in person:
			self.expand(person)
		elif person:
			self.session.open(TmdbScreenPerson, f"{TEMP_DIR}person-{person['id']}.jpg", person["id"], self.item_id, self.media)


# ============================================================================
# Person
# ============================================================================
class TmdbScreenPerson(TmdbBase):
	layout = "TmdbScreenPerson"  # built-in skin, see skins.py
	scroll_widget = "fulldescription"

	def __init__(self, session, cover_name, fid, tid, media):
		TmdbBase.__init__(self, session)
		self.cover_name = cover_name
		self.pid = str(fid)
		self.item_id = str(tid)
		self.media = media
		self.mname = ""
		self.credits = None
		self.set_actions({
			"ok": (self.show_credits, T_FILMOGRAPHY),
			"yellow": (self.show_credits, T_FILMOGRAPHY),
		})
		self["fulldescription"] = ScrollLabel("")
		self["data"] = Label("")
		self["key_yellow"].setText(_("Filmography"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(T_SCROLL)
		self.show_backdrop()
		self.show_pic("cover", self.cover_name, NO_COVER_P)
		self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		data = tmdb.People(self.pid).info(language=language, append_to_response="combined_credits,external_ids")
		if not (data.get("combined_credits") or {}).get("cast") and language != "en":
			data["combined_credits"] = tmdb.People(self.pid).combined_credits(language="en")
		if not data.get("biography") and language != "en":
			data["biography"] = tmdb.People(self.pid).info(language="en").get("biography", "")
		return data

	def got_data(self, person, error):
		if error or not person:
			self.fail(error)
			self["key_yellow"].setText("")
			return
		self.mname = person.get("name", "")
		facts = td.person_facts(person, labels(), today())
		gender = person.get("gender") or 0
		if 0 < gender < 4:
			facts.insert(2, f"{_('Gender')}: {(_('Female'), _('Male'), _('Non-binary'))[gender - 1]}")
		self["data"].setText("\n".join(facts))
		career = []
		first, last, movies, series = td.person_stats(person, strftime("%Y-%m-%d"))
		if first:
			years = int(last) - int(first)
			career.append(f"{_('Career')}: {first if first == last else f'{first} - {last}'}{f' ({years_text(years)})' if years else ''}")
		if movies or series:
			counts = [ngettext("{n} movie", "{n} movies", movies).format(n=movies) if movies else "", ngettext("{n} series", "{n} series", series).format(n=series) if series else ""]
			career.append(f"{_('Works')}: {', '.join(x for x in counts if x)}")
		aka = person.get("also_known_as") or []
		filmography = td.person_credits(person, episodes_text)
		parts = [
			f"{_('Known as: ')}{', '.join(aka[:3])}" if aka else "",
			"\n".join(career),
			person.get("biography") or T_NO_DESCRIPTION,
			section(_("Known acting credits"), "\n".join(c[0] for c in filmography)),
		]
		self["fulldescription"].setText("\n\n".join(p for p in parts if p))
		self.set_status(self.mname)
		if not exists(self.cover_name) and person.get(td.K_PROFILE):
			self.cover_name = f"{TEMP_DIR}person-{self.pid}.jpg"
			self.fetch_pic("cover", self.image_url(person[td.K_PROFILE]), self.cover_name, NO_COVER_P)
		if len(filmography) > 1:
			self.credits = {td.K_RESULTS: [c[1] for c in filmography], "total_pages": 1}
		else:
			self["key_yellow"].setText("")

	def show_credits(self):
		if self.credits:
			self.session.open(TmdbScreen, self.mname, results=self.credits, keep_temp=True, title=f"{_('Filmography')} - {self.mname}")
		else:
			self.set_status(_("No acting credits found"))

	def exit(self):
		self.close(True)


# ============================================================================
# Seasons / episodes
# ============================================================================
class TmdbScreenSeason(TmdbBase, SaveFiles):
	layout = "TmdbScreenSeason"  # built-in skin, see skins.py
	scroll_widget = "data"

	def __init__(self, session, mname, fid, media, info=None, save_filename=""):
		TmdbBase.__init__(self, session)
		self.save_filename = save_filename
		self.mname = mname
		self.item_id = str(fid)
		self.media = media
		self.info = info or {}
		self.seasons = []
		self.flat = []
		self.english = {}  # season number (None: the seasons themselves) -> {number: overview}
		self.set_actions({
			"ok": (self.ok, T_EXPAND_SEASON),
			"green": (self.toggle_season, T_EXPAND_SEASON),
			"blue": (self.save_menu, _("Save")) if save_filename else (self.open_setup, T_SETUP),
		})
		self["data"] = ScrollLabel("")
		self["info"] = Label("")
		self["key_green"].setText(T_EXPAND)
		self["key_blue"].setText(_("Save") if save_filename else T_SETUP)
		self["list"] = TmdbList()
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(T_SCROLL)
		self.show_backdrop(self.info.get(td.K_BACKDROP))
		if self.info:
			self.got_data(self.info, None)
		else:
			self.set_status(T_LOADING)
			self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		return tmdb.TV(self.item_id).info(language=language)

	def fetch_episodes(self, number, language):
		return tmdb.TV_Seasons(self.item_id, number).info(language=language)

	@staticmethod
	def season_title(season, count):
		month = str(season.get(td.K_AIR_DATE) or "")[:7]
		return f"{season.get('name', '')} / {count}{f' ({month})' if month else ''}"

	def season_entry(self, season, index):
		"""Entry from the series details; the episodes (children) are loaded when the season is expanded."""
		head = []
		if season.get(td.K_AIR_DATE):
			head.append(f"{_('Aired')}: {td.format_date(season[td.K_AIR_DATE])}")
		if season.get(td.K_AVERAGE):
			head.append(f"{_('Rating')}: {season[td.K_AVERAGE]:.1f}")
		return {"title": self.season_title(season, season.get("episode_count") or 0),
			"cover": td.image_url(season.get(td.K_POSTER)), "overview": season.get(td.K_OVERVIEW) or "",
			"id": str(season.get("id")), "index": index, "season": season.get(td.K_SEASON_NO), "episode": None,
			"head": "  |  ".join(head), "details": "", "expanded": False, "loading": False, "children": None}

	@staticmethod
	def episode_entry(number, episode):
		return {"title": f"{episode.get(td.K_EPISODE_NO, 0):>4}  {episode.get('name', '')}",
			"cover": td.image_url(episode.get("still_path"), "w780"), "overview": episode.get(td.K_OVERVIEW) or "",
			"id": str(episode.get("id")), "index": None, "runtime": episode.get("runtime"), "season": number, "episode": episode.get(td.K_EPISODE_NO),
			"head": f"S{number:02d}E{episode.get(td.K_EPISODE_NO, 0):02d}  {episode.get('name', '')}",
			"details": td.episode_info(episode, labels())}

	def got_data(self, info, error):
		if error or info is None:
			self.fail(error)
			return
		self.seasons = [self.season_entry(season, index) for index, season in enumerate(info.get("seasons") or [])]
		self.refresh()
		self.show_status()

	def show_status(self):
		self.set_status(T_LOADING if any(s["loading"] for s in self.seasons) else f"{self.mname} - {T_SEASONS}")

	def load_episodes(self, entry):
		if entry["loading"]:
			return
		entry["loading"] = True
		self.show_status()
		self.run_bg(self.fetch_episodes, lambda data, err: self.got_episodes(entry, data, err), entry["season"], lang())

	def got_episodes(self, entry, data, error):
		entry["loading"] = False
		self.show_status()
		if error or data is None:  # the season stays collapsed, the next OK tries again
			self.fail(error)
			return
		episodes = data.get(td.K_EPISODES) or []
		entry["title"] = self.season_title(data, len(episodes))
		entry["children"] = [self.episode_entry(entry["season"], e) for e in episodes]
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
		self["list"].set_entries([(e["title"], n) for n, e in enumerate(self.flat)], index)
		self.selection_changed()

	def current(self):
		cur = self["list"].get_entry()
		return self.flat[cur[1]] if cur and 0 <= cur[1] < len(self.flat) else None

	def selection_changed(self):
		entry = self.current()
		if not entry:
			return
		self["info"].setText(entry["head"])
		self.add_english(entry)
		self.show_entry_text(entry)
		self["key_green"].setText(T_COLLAPSE if entry["index"] is None or entry["expanded"] else T_EXPAND)
		self.later(lambda: self.fetch_pic("cover", entry["cover"], self.picture_file(entry), NO_COVER, lambda: self.current() is entry))

	def picture_file(self, entry):
		return f"{TEMP_DIR}{self.media}-{self.item_id}-{entry['id']}.jpg"

	# ---------------------------------------------------------------- files
	def save_menu(self):
		entry = self.current()
		if not entry:
			return
		options = [(_("Save description"), "txt"), (_("Save picture as cover"), "cover")]
		if entry["index"] is None:
			options.append((_("Save picture as backdrop"), "backdrop"))
		if not self.is_folder():
			options.insert(1, (_("Save description as EIT file"), "eit"))

		def chosen(choice):
			if choice:
				self.save_entry(entry, choice[1])
		self.session.openWithCallback(chosen, ChoiceBox, title=f"{self.mname}: {self.entry_name(entry)}", list=options)

	@staticmethod
	def entry_name(entry):
		return entry["head"] if entry["index"] is None else entry["title"]

	def save_entry(self, entry, what):
		name = self.entry_name(entry)
		text = "\n\n".join(x for x in (entry["overview"], entry["details"]) if x)
		if what == "txt":
			self.save_text(f"{self.mname}\n{name}\n\n{text}".strip())
		elif what == "eit":
			self.ask_eit(self.mname, name, text, entry.get("runtime"))
		elif what == "backdrop":
			self.save_image(self.picture_file(entry), BACKDROP_SUFFIX, config.plugins.tmdb.backdropQuality.value, T_BACKDROP_SAVED)
		else:  # episodes have a landscape picture, seasons a poster
			quality = config.plugins.tmdb.backdropQuality if entry["index"] is None else config.plugins.tmdb.coverQuality
			self.save_image(self.picture_file(entry), ".jpg", quality.value, T_COVER_SAVED)

	def add_english(self, entry):
		"""English text for a missing one: one request for all seasons, one per season for its episodes."""
		if entry["overview"] or lang() == "en":
			return
		is_season = entry["index"] is not None
		season = None if is_season else entry["season"]
		if season in self.english:
			entry["overview"] = self.english[season].get(entry["season"] if is_season else entry["episode"], "")
			return
		self.english[season] = {}
		self.run_bg(english_info, lambda data, err: self.got_english(season, data), TV, self.item_id, season)

	def got_english(self, season, data):
		if not data:
			self.english.pop(season, None)  # failed: the next selection tries again
			return
		items, number = ("seasons", td.K_SEASON_NO) if season is None else (td.K_EPISODES, td.K_EPISODE_NO)
		self.english[season] = {item.get(number): (item.get(td.K_OVERVIEW) or "").strip() for item in data.get(items) or []}
		entry = self.current()
		if entry and not entry["overview"]:
			self.add_english(entry)
			self.show_entry_text(entry)

	def show_entry_text(self, entry):
		text = entry["overview"] or T_NO_DESCRIPTION
		self["data"].setText(f"{entry['details']}\n\n{text}" if entry["details"] else text)

	def ok(self):
		entry = self.current()
		if entry and entry["index"] is not None:  # OK on an episode does nothing
			self.toggle_season()

	def toggle_season(self):
		entry = self.current()
		if not entry:
			return
		if entry["index"] is None:  # episode: its season
			entry = next(x for x in self.seasons if x["expanded"] and any(y is entry for y in x["children"]))
		if entry["children"] is None:
			self.load_episodes(entry)
		else:
			entry["expanded"] = not entry["expanded"]
			self.refresh(entry)


# ============================================================================
# Reviews
# ============================================================================
class TmdbScreenReviews(TmdbBase):
	layout = "TmdbScreenReviews"  # built-in skin, see skins.py
	scroll_widget = "data"

	def __init__(self, session, mname, fid, media):
		TmdbBase.__init__(self, session, ["listpanel"])
		self.mname = mname
		self.item_id = str(fid)
		self.media = media
		self.reviews = []
		self.set_actions({})
		self["list"] = TmdbList(two_lines=True)
		for name in ("author", "rating", "date", "empty"):
			self[name] = Label("")
		self["data"] = ScrollLabel("")
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(T_SCROLL)
		self.show_backdrop()
		self.set_status(f"{self.mname} - {T_REVIEWS}")
		self["empty"].setText(T_LOADING)
		self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		api = media_api(self.media, self.item_id)
		data = api.reviews(language=language)
		if not data.get(td.K_RESULTS) and language != "en":
			language = "en"
			data = api.reviews(language=language)
		reviews = list(data.get(td.K_RESULTS) or [])
		for page in range(2, min(data.get("total_pages") or 1, REVIEW_PAGES) + 1):
			reviews += api.reviews(language=language, page=page).get(td.K_RESULTS) or []
		return {**data, td.K_RESULTS: reviews}

	def got_data(self, data, error):
		if error or data is None:
			self["empty"].setText("")
			self.fail(error)
			return
		self.reviews = [td.parse_review(r) for r in data.get(td.K_RESULTS, [])]
		self.reviews.sort(key=lambda r: r["date"][-4:] + r["date"][3:5] + r["date"][:2], reverse=True)
		count = len(self.reviews)
		total = data.get("total_results") or 0
		self.set_status(f"{self.mname} - {T_REVIEWS} ({count}/{total})" if total > count else f"{self.mname} - {T_REVIEWS} ({count})")
		if not self.reviews:
			self.show_empty()
			return
		self["empty"].setText("")
		self["list"].set_entries([(r["author"], i, r["rating"], r["date"]) for i, r in enumerate(self.reviews)])
		self.selection_changed()

	def show_empty(self):
		for name in ("list", "cover", "listpanel"):
			if self.has_widget(name):
				self[name].hide()
		self["empty"].setText(_("No reviews for %s yet.\n\nTMDB reviews are written by its users, mostly in English.") % self.mname)

	def current(self):
		cur = self["list"].get_entry()
		return self.reviews[cur[1]] if cur and 0 <= cur[1] < len(self.reviews) else None

	def selection_changed(self):
		review = self.current()
		if not review:
			return
		self["author"].setText(review["author"])
		self["rating"].setText(f"{T_RATING} {review['rating']}" if review["rating"] else _("No rating"))
		self["date"].setText(review["date"])
		self["data"].setText(review["content"])
		avatar = review["avatar"]
		file_name = f"{TEMP_DIR}avatar-{basename(avatar) or 'none'}"
		self.later(lambda: self.fetch_pic("cover", avatar, file_name, NO_COVER_P, lambda: self.current() is review))


# ============================================================================
# Trailers / videos
# ============================================================================
class TmdbScreenTrailers(TmdbBase):
	layout = "TmdbScreenTrailers"  # built-in skin, see skins.py
	scroll_widget = None  # "data" is a plain Label: CH+/- has nothing to scroll

	def __init__(self, session, mname, fid, media, videos=None, imdb_id=None):
		TmdbBase.__init__(self, session, ["play"])
		self.imdb_id = imdb_id
		self.mname = mname
		self.item_id = str(fid)
		self.media = media
		self.videos = videos
		self.set_actions({
			"ok": (self.play, T_PLAY),
			"green": (self.play, T_PLAY),
			"play": (self.play, T_PLAY),
		})
		self["list"] = TmdbList(two_lines=True)
		for name in ("name", "meta", "data"):
			self[name] = Label("")
		self["key_green"].setText(_("Play"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self.show_backdrop()
		self.set_status(f"{self.mname} - {T_TRAILERS}")
		if self.videos is not None:
			self.fill()
		else:
			self.videos = []
			self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		return all_videos(self.media, self.item_id, self.imdb_id, language)

	def got_data(self, videos, error):
		if error or videos is None:
			self.fail(error)
			return
		self.videos = videos
		self.fill()

	def fill(self):
		self.set_status(f"{self.mname} - {T_TRAILERS} ({len(self.videos)})")
		self["hint"].setText("")
		if not self.videos:
			self["name"].setText(_("No trailer available."))
			self.show_pic("play", None)
			self.show_pic("cover", NO_COVER)
			return
		entries = [(v["name"], i, "IMDb" if v.get("source") == "imdb" else v["lang"], " · ".join(x for x in (video_kind(v), v["date"] or v["size"]) if x))
			for i, v in enumerate(self.videos)]
		self["list"].set_entries(entries)
		self.selection_changed()

	def current(self):
		cur = self["list"].get_entry()
		return self.videos[cur[1]] if cur and 0 <= cur[1] < len(self.videos) else None

	def selection_changed(self):
		video = self.current()
		if not video:
			return
		self["name"].setText(video["name"])
		official = _("Official") if video["official"] else ""
		self["meta"].setText("  ·  ".join(x for x in (video_kind(video), video["lang"], video["size"], official) if x))
		source = "IMDb" if video.get("source") == "imdb" else "YouTube"
		self["data"].setText(f"{_('Published')}: {video['date']}\n{source}" if video["date"] else source)
		self.later(lambda: self.fetch_pic("cover", video_thumbs(video), video_thumb_file(video), NO_COVER, lambda: self.current() is video))

	def play(self):
		video = self.current()
		if video:
			self.play_video(video, f"{self.mname} - {video['name']}")


# ============================================================================
# Image gallery
# ============================================================================
class TmdbScreenGallery(TmdbBase, SaveFiles):
	layout = "TmdbScreenGallery"  # built-in skin, see skins.py
	KINDS = ("backdrops", "posters", "logos")

	def __init__(self, session, mname, fid, media, save_filename=""):
		TmdbBase.__init__(self, session, [f"thumb{i}" for i in range(THUMB_SLOTS)])
		self.save_filename = save_filename
		self.mname = mname
		self.item_id = str(fid)
		self.media = media
		self.images = {}
		self.kind = "backdrops"
		self.index = 0
		self.set_actions({
			"left": (self.prev_image, T_PREV_IMAGE),
			"right": (self.next_image, T_NEXT_IMAGE),
			"up": (self.prev_image, T_PREV_IMAGE),
			"down": (self.next_image, T_NEXT_IMAGE),
			"ok": (self.next_image, T_NEXT_IMAGE),
			"nextBouquet": (self.jump_back, _("Back 9 images")),
			"prevBouquet": (self.jump_forward, _("Forward 9 images")),
			"green": (self.next_kind, T_KINDS),
			"yellow": (self.prev_kind, T_KINDS),
			"blue": (self.save_menu, _("Save")) if save_filename else (self.open_setup, T_SETUP),
		})
		self["key_blue"].setText(_("Save") if save_filename else T_SETUP)
		self["info"] = Label("")
		self.names = {"backdrops": _("Backdrops"), "posters": _("Posters"), "logos": _("Logos")}
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(_("< >: image   CH+/-: 9 images"))
		self.set_status(f"{self.mname} - {T_IMAGES}")
		self.show_backdrop()
		self.run_bg(self.fetch, self.got_data, lang())

	def fetch(self, language):
		return media_api(self.media, self.item_id).images(include_image_language=f"{language},en,null")

	def got_data(self, data, error):
		if error or data is None:
			self.fail(error)
			return
		self.images = td.parse_images(data)
		self.kind = next((k for k in self.KINDS if self.images.get(k)), "backdrops")
		self.show_current()

	def kind_items(self):
		return self.images.get(self.kind, [])

	def show_current(self):
		items = self.kind_items()
		position = self.KINDS.index(self.kind)
		self["key_green"].setText(self.names[self.KINDS[(position + 1) % len(self.KINDS)]])  # green: next_kind
		self["key_yellow"].setText(self.names[self.KINDS[(position - 1) % len(self.KINDS)]])  # yellow: prev_kind
		if not items:
			self["info"].setText(_("No images."))
			self.show_pic("cover", None)
			self.show_thumbs()
			return
		self.index %= len(items)
		image = items[self.index]
		lang_text = image["lang"] or "-"
		self["info"].setText(f"{self.names[self.kind]}  {self.index + 1}/{len(items)}   |   {image['width']} x {image['height']}   |   {_('Language:')} {lang_text}   |   {T_RATING} {image['vote']:.1f}")
		# downloads only when the key is released: a held LEFT/RIGHT must not queue hundreds of jobs
		self.later(self.load_current, 250)

	def image_at(self, pos):
		items = self.kind_items()
		return items[pos] if 0 <= pos < len(items) else None

	def load_current(self):
		image = self.image_at(self.index)
		if image:
			size = {"backdrops": "w1280", "logos": "w500"}.get(self.kind, "w780")  # logos: w500 is the largest fixed size
			name = f"{TEMP_DIR}img-{size}-{basename(image['path'])}"
			self.fetch_pic("cover", td.image_url(image["path"], size), name, None, lambda: self.image_at(self.index) is image)
		self.show_thumbs()

	def show_thumbs(self):
		half = THUMB_SLOTS // 2
		size = "w300" if self.kind == "backdrops" else "w185"
		for slot in range(THUMB_SLOTS):
			widget = f"thumb{slot}"
			image = self.image_at(self.index + slot - half)
			if image:
				path = image["path"]
				# check: the strip may have moved on while the thumbnail was loading
				self.fetch_pic(widget, td.image_url(path, size), f"{TEMP_DIR}img-{size}-{basename(path)}", None,
					lambda slot=slot, image=image: self.image_at(self.index + slot - half) is image)
			else:
				self.show_pic(widget, None)

	def save_menu(self):
		image = self.image_at(self.index)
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
				self.save_logo(image["path"])
			elif choice[1] == "backdrop":
				self.download_image(image["path"], BACKDROP_SUFFIX, settings.backdropQuality.value, T_BACKDROP_SAVED)
			else:  # the picture keeps its shape
				quality = settings.backdropQuality if self.kind == "backdrops" else settings.coverQuality
				self.download_image(image["path"], ".jpg", quality.value, T_COVER_SAVED)
		if options:
			self.session.openWithCallback(chosen, ChoiceBox, title=basename(self.save_filename.rstrip("/")), list=options)

	def step(self, delta):
		if self.kind_items():
			self.index = max(0, min(len(self.kind_items()) - 1, self.index + delta))
			self.show_current()

	def next_image(self):
		self.step(1)

	def prev_image(self):
		self.step(-1)

	def jump_forward(self):
		self.step(THUMB_SLOTS)

	def jump_back(self):
		self.step(-THUMB_SLOTS)

	def switch_kind(self, delta):
		position = self.KINDS.index(self.kind)
		self.kind = self.KINDS[(position + delta) % len(self.KINDS)]
		self.index = 0
		self.show_current()

	def next_kind(self):
		self.switch_kind(1)

	def prev_kind(self):
		self.switch_kind(-1)


# backwards compatible names (other plugins import these)
tmdbScreen = TmdbScreen
tmdbScreenMovie = TmdbScreenMovie
tmdbScreenPeople = TmdbScreenCast
tmdbScreenPerson = TmdbScreenPerson
tmdbScreenSeason = TmdbScreenSeason
tmdbScreenReviews = TmdbScreenReviews
tmdbConfigScreen = TmdbConfigScreen
