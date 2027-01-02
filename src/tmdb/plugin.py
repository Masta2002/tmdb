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

from Components.config import ConfigSelection, ConfigSubsection, ConfigText, ConfigYesNo, config
from Components.Language import language
from Plugins.Plugin import PluginDescriptor

from . import _


class PluginHelper:
	"""Default settings and the way to the screens. Their modules are loaded when a screen is opened: enigma2 starts faster."""
	NAME = "TMDB"
	SEARCH_TITLE = _("TMDB search")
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

	def __init__(self):
		code = language.getLanguage()  # "de_DE"
		lang, region = code[:2], code[3:5].upper()
		self.defaultLang = lang if lang in {x[0] for x in self.LANGUAGES} else "en"
		self.defaultRegion = region if region in self.REGIONS else self.LANG_REGION.get(self.defaultLang, "US")

	def loadModule(self, session):
		try:
			from . import tmdb  # loaded only when it is opened, it can miss a dependency
		except ImportError as err:
			from Screens.MessageBox import MessageBox  # only needed here
			print(f"[TMDB] import error: {err}")
			session.open(MessageBox, _("TMDB: missing dependency (%s).\nInstall it with:\nopkg update && opkg install python3-requests python3-pillow python3-tmdbsimple") % err, MessageBox.TYPE_ERROR)
			tmdb = None
		return tmdb

	def openSearch(self, session, *args, **kwargs):
		module = self.loadModule(session)
		if module:
			session.open(module.TmdbScreen, *args, **kwargs)

	def eventText(self, event):
		"""-> (description, duration) of an event: the search takes the production year from it."""
		return (f"{event.getShortDescription() or ''}\n{event.getExtendedDescription() or ''}", event.getDuration() or 0) if event else ("", 0)

	def currentEvent(self, session):
		service = session.nav.getCurrentService()
		info = service and service.info()
		return info and info.getEvent(0)  # 0 = now, 1 = next


pluginHelper = PluginHelper()

config.plugins.tmdb = ConfigSubsection()
config.plugins.tmdb.themoviedb_coversize = ConfigSelection(default="w500", choices=["w185", "w342", "w500", "w780", "original"])
config.plugins.tmdb.lang = ConfigSelection(default=pluginHelper.defaultLang, choices=pluginHelper.LANGUAGES)
config.plugins.tmdb.region = ConfigSelection(default=pluginHelper.defaultRegion, choices=pluginHelper.REGIONS)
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


def open_search(session, *args, **kwargs):
	"""Other plugins open the search with this name (OeMediathek), do not rename it."""
	pluginHelper.openSearch(session, *args, **kwargs)


def movielist(session, service, **kwargs):
	info = eServiceCenter.getInstance().info(service)
	path = service.getPath()
	if path.endswith("/"):
		name = path[:-1].split('/')[-1]
	else:
		name = info and info.getName(service) or path.split("/")[-1]
	print(f"[TMDB] movielist '{name}' path {path}")
	pluginHelper.openSearch(session, name, path, eventText=pluginHelper.eventText(info and info.getEvent(service)))


def eventinfo(session, **kwargs):
	name, event = kwargs.get("eventName"), kwargs.get("event")
	if not name:
		event = pluginHelper.currentEvent(session)
		name = event and event.getEventName() or ""
	print(f"[TMDB] eventinfo '{name}'")
	# a name without its event: the search looks for the event itself
	pluginHelper.openSearch(session, name, eventText=pluginHelper.eventText(event) if event else None)


def channelContextMenu(session, service=None, *args, **kwargs):
	name, text = "", ("", 0)
	try:
		event = eServiceCenter.getInstance().info(service).getEvent(service)
		name = event and event.getEventName() or ""
		text = pluginHelper.eventText(event)
	except Exception as err:  # no service / no event info (SWIG raises TypeError too)
		print(f"[TMDB] channelContextMenu {err}")
	pluginHelper.openSearch(session, name, eventText=text)


def main(session, **kwargs):
	pluginHelper.openSearch(session, "", browse=True)


def setup(session, **kwargs):
	module = pluginHelper.loadModule(session)
	if module:
		session.open(module.TmdbConfigScreen)


def Plugins(**kwargs):
	return [
		PluginDescriptor(name=pluginHelper.NAME, description=pluginHelper.SEARCH_TITLE, where=PluginDescriptor.WHERE_MOVIELIST, fnc=movielist, needsRestart=False),
		PluginDescriptor(name=pluginHelper.SEARCH_TITLE, description=pluginHelper.SEARCH_TITLE, where=PluginDescriptor.WHERE_CHANNEL_CONTEXT_MENU, fnc=channelContextMenu, needsRestart=False),
		PluginDescriptor(name=pluginHelper.SEARCH_TITLE, description=_("The Movie Database gives detailed information about the selected program or movie."), where=PluginDescriptor.WHERE_EVENTINFO, fnc=eventinfo, needsRestart=False),
		PluginDescriptor(name=pluginHelper.NAME, description=_("The Movie Database: search, trending, cinema, series"), icon="tmdb.png", where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU], fnc=main, needsRestart=False),
		PluginDescriptor(name=_("TMDB settings"), description=_("Settings for The Movie Database."), icon="tmdb.png", where=PluginDescriptor.WHERE_PLUGINMENU, fnc=setup, needsRestart=False),
	]
