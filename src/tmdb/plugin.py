#!/usr/bin/env python
# -*- coding: utf-8 -*-
#######################################################################
# maintainer: <schomi@vuplus-support.org>
# This plugin is free software, you are allowed to
# modify it (if you keep the license),
# but you are not allowed to distribute/publish
# it without source code (this version and your modifications).
# This means you also have to distribute
# source code of your modifications.
#######################################################################

from enigma import eServiceCenter
from Plugins.Plugin import PluginDescriptor

from Components.config import ConfigSubsection, ConfigSelection, ConfigYesNo, ConfigText, config

from . import _

PLUGIN_NAME = "TMDB"
SEARCH_TITLE = _("TMDB search")
LOG = "[TMDB]"

LANGUAGES = [
	("ar", "العربية"), ("bg", "Български"), ("cs", "Čeština"), ("da", "Dansk"),
	("de", "Deutsch"), ("el", "Ελληνικά"), ("en", "English"), ("es", "Español"),
	("fi", "Suomi"), ("fr", "Français"), ("hr", "Hrvatski"), ("hu", "Magyar"),
	("it", "Italiano"), ("nl", "Nederlands"), ("no", "Norsk"), ("pl", "Polski"),
	("pt", "Português"), ("ro", "Română"), ("ru", "Русский"), ("sk", "Slovenčina"),
	("sq", "Shqip"), ("sr", "Srpski"), ("sv", "Svenska"), ("tr", "Türkçe"),
	("uk", "Українська"), ("zh", "中文")
]
REGIONS = ["AL", "AT", "BE", "BG", "CH", "CN", "CZ", "DE", "DK", "ES", "FI", "FR", "GB", "GR", "HR", "HU",
	"IT", "NL", "NO", "PL", "PT", "RO", "RS", "RU", "SE", "SK", "TR", "UA", "US"]
LANG_REGION = {"bg": "BG", "cs": "CZ", "da": "DK", "de": "DE", "el": "GR", "en": "GB", "es": "ES", "fi": "FI",
	"fr": "FR", "hr": "HR", "hu": "HU", "it": "IT", "nl": "NL", "no": "NO", "pl": "PL", "pt": "PT", "ro": "RO",
	"ru": "RU", "sk": "SK", "sq": "AL", "sr": "RS", "sv": "SE", "tr": "TR", "uk": "UA", "zh": "CN"}


def box_locale():
	"""-> (language, region) of the receiver, e.g. ('it', 'IT')."""
	try:
		from Components.Language import language
		code = language.getLanguage()
	except (ImportError, AttributeError):
		code = "en_US"
	return code[:2], code[3:5].upper()


BOX_LANG, BOX_REGION = box_locale()
DEFAULT_LANG = BOX_LANG if BOX_LANG in [x[0] for x in LANGUAGES] else "en"
DEFAULT_REGION = BOX_REGION if BOX_REGION in REGIONS else LANG_REGION.get(DEFAULT_LANG, "US")

config.plugins.tmdb = ConfigSubsection()
config.plugins.tmdb.themoviedb_coversize = ConfigSelection(default="w500", choices=["w185", "w342", "w500", "w780", "original"])
config.plugins.tmdb.lang = ConfigSelection(default=DEFAULT_LANG, choices=LANGUAGES)
config.plugins.tmdb.region = ConfigSelection(default=DEFAULT_REGION, choices=REGIONS)
config.plugins.tmdb.fontsize = ConfigSelection(default="100", choices=[("100", _("Normal")), ("115", _("Larger")), ("130", _("Very large"))])
config.plugins.tmdb.ignoredwords = ConfigText(default="", fixed_size=False)  # separated by commas
config.plugins.tmdb.firsthit = ConfigYesNo(default=True)
config.plugins.tmdb.backdrop = ConfigYesNo(default=True)
config.plugins.tmdb.backdropdim = ConfigSelection(default="100", choices=[("70", _("Bright")), ("85", _("Medium")), ("100", _("Dark")), ("115", _("Very dark"))])
config.plugins.tmdb.castpics = ConfigYesNo(default=True)
config.plugins.tmdb.titlelogo = ConfigYesNo(default=True)
config.plugins.tmdb.trailerquality = ConfigSelection(default="360", choices=[("360", _("360p (starts at once)")), ("720", _("720p (is downloaded first)")), ("1080", _("1080p (is downloaded first)"))])
config.plugins.tmdb.adult = ConfigYesNo(default=False)
config.plugins.tmdb.backdropQuality = ConfigSelection(default="1280x720", choices=["300x169", "780x439", "1280x720", "1920x1080", "original"])
config.plugins.tmdb.coverQuality = ConfigSelection(default="500x750", choices=["185x280", "342x513", "500x750", "780x1170", "original"])
config.plugins.tmdb.folderimage = ConfigYesNo(default=True)
config.plugins.tmdb.recorded = ConfigYesNo(default=True)
config.plugins.tmdb.epgbouquet = ConfigText(default="", fixed_size=False)  # "" = all channels
config.plugins.tmdb.seriesbouquet = ConfigText(default="", fixed_size=False)
config.plugins.tmdb.cert = ConfigYesNo(default=True)
config.plugins.tmdb.apiKey = ConfigText(default="intern", fixed_size=False)


def load_module(session):
	try:
		from . import tmdb  # lazy import: keeps enigma2 start-up fast and survives a missing dependency
		return tmdb
	except (ImportError, OSError) as err:  # OSError: the skin panels could not be written to /tmp
		print(f"{LOG} import error: {err}")
		from Screens.MessageBox import MessageBox
		session.open(MessageBox, _("TMDB: missing dependency (%s).\nInstall it with:\nopkg update && opkg install python3-requests python3-pillow python3-tmdbsimple") % err, MessageBox.TYPE_ERROR)
		return None


def open_search(session, *args, **kwargs):
	module = load_module(session)
	if module:
		session.open(module.TmdbScreen, *args, **kwargs)


def event_text(event):
	"""-> (description, duration) of an event: the search takes the production year from it."""
	return (f"{event.getShortDescription() or ''}\n{event.getExtendedDescription() or ''}", event.getDuration() or 0) if event else ("", 0)


def movielist(session, service, **kwargs):
	info = eServiceCenter.getInstance().info(service)
	path = service.getPath()
	if path.endswith("/"):
		name = path[:-1].split('/')[-1]
	else:
		name = info and info.getName(service) or path.split("/")[-1]
	print(f"{LOG} movielist '{name}' path {path}")
	open_search(session, name, path, event_text=event_text(info and info.getEvent(service)))


def current_event(session):
	service = session.nav.getCurrentService()
	info = service and service.info()
	return info and info.getEvent(0)  # 0 = now, 1 = next


def eventinfo(session, **kwargs):
	name, event = kwargs.get("eventName"), kwargs.get("event")
	if not name:
		event = current_event(session)
		name = event and event.getEventName() or ""
	print(f"{LOG} eventinfo '{name}'")
	# a name without its event: the search looks for the event itself
	open_search(session, name, event_text=event_text(event) if event else None)


def channel_context_menu(session, service=None, *args, **kwargs):
	name, text = "", ("", 0)
	try:
		event = eServiceCenter.getInstance().info(service).getEvent(service)
		name = event and event.getEventName() or ""
		text = event_text(event)
	except Exception as err:  # no service / no event info (SWIG raises TypeError too)
		print(f"{LOG} channel_context_menu {err}")
	open_search(session, name, event_text=text)


def main(session, **kwargs):
	open_search(session, "", browse=True)


def setup(session, **kwargs):
	module = load_module(session)
	if module:
		session.open(module.TmdbConfigScreen)


def plugin_descriptors(**kwargs):
	return [
		PluginDescriptor(name=PLUGIN_NAME, description=SEARCH_TITLE, where=PluginDescriptor.WHERE_MOVIELIST, fnc=movielist, needsRestart=False),
		PluginDescriptor(name=SEARCH_TITLE, description=SEARCH_TITLE, where=PluginDescriptor.WHERE_CHANNEL_CONTEXT_MENU, fnc=channel_context_menu, needsRestart=False),
		PluginDescriptor(name=SEARCH_TITLE, description=_("The Movie Database gives detailed information about the selected program or movie."), where=PluginDescriptor.WHERE_EVENTINFO, fnc=eventinfo, needsRestart=False),
		PluginDescriptor(name=PLUGIN_NAME, description=_("The Movie Database: search, trending, cinema, series"), icon="tmdb.png", where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU], fnc=main, needsRestart=False),
		PluginDescriptor(name=_("TMDB settings"), description=_("Settings for The Movie Database."), icon="tmdb.png", where=PluginDescriptor.WHERE_PLUGINMENU, fnc=setup, needsRestart=False),
	]


Plugins = plugin_descriptors  # entry point name required by enigma2
