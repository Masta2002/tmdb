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

from .__init__ import _
from . import tmdb


pname = "TMDB"
pdesc = _("Show movie details from TMDB")
pversion = "1.0.6"
pdate = "20261220"

LANGUAGES = ["de", "el", "en", "es", "fi", "fr", "it", "nl", "pl", "pt", "ru", "tr"]
try:
	from Components.Language import language
	defaultLang = language.getLanguage()[:2]
except (ImportError, AttributeError):
	defaultLang = "en"
if defaultLang not in LANGUAGES:
	defaultLang = "en"

config.plugins.tmdb = ConfigSubsection()
config.plugins.tmdb.themoviedb_coversize = ConfigSelection(default="w185", choices=["w92", "w185", "w500", "original"])
config.plugins.tmdb.lang = ConfigSelection(default=defaultLang, choices=LANGUAGES)
config.plugins.tmdb.firsthit = ConfigYesNo(default=True)
config.plugins.tmdb.keyyellow = ConfigYesNo(default=True)
config.plugins.tmdb.backdropQuality = ConfigSelection(default="1280x720", choices=["300x169", "780x439", "1280x720", "1920x1080", "original"])
config.plugins.tmdb.coverQuality = ConfigSelection(default="500x750", choices=["185x280", "342x513", "500x750", "780x1170", "original"])
config.plugins.tmdb.cert = ConfigYesNo(default=True)
config.plugins.tmdb.apiKey = ConfigText(default='intern')


def movielist(session, service, **kwargs):
	serviceHandler = eServiceCenter.getInstance()
	info = serviceHandler.info(service)
	path = service.getPath()
	if path.endswith("/"):
		eventName = path[:-1].split('/')[-1]
		path = ""
	else:
		eventName = info.getName(service)
	print("[TMDB] eventName", eventName)
	print("[TMDB] path", path)
	session.open(tmdb.tmdbScreen, eventName, path)


def eventinfo(session, eventName="", **kwargs):
	if not eventName:
		s = session.nav.getCurrentService()
		if s:
			info = s.info()
			event = info.getEvent(0)  # 0 = now, 1 = next
			eventName = event and event.getEventName() or ''
	print("[TMDB] eventName", eventName)
	session.open(tmdb.tmdbScreen, eventName)


def channelSelectionContextMenu(session, service=None, *args, **kwargs):
	try:
		info = eServiceCenter.getInstance().info(service)
		event = info.getEvent(service)
		eventName = event and event.getEventName() or ''
		session.open(tmdb.tmdbScreen, eventName)
	except Exception as e:
		print(f"[TMDB] Error: channelSelectionContextMenu {e}")


def setup(session, **kwargs):
	session.open(tmdb.tmdbConfigScreen)


def Plugins(**kwargs):
	pList = [
			PluginDescriptor(name="TMDB", description=_("TMDB search"), where=PluginDescriptor.WHERE_MOVIELIST, fnc=movielist, needsRestart=False),
			PluginDescriptor(name=_("TMDB search"), description=_("TMDB search"), where=PluginDescriptor.WHERE_CHANNEL_CONTEXT_MENU, needsRestart=False, fnc=channelSelectionContextMenu),
			PluginDescriptor(name=_("TMDB search"), description=_("The Movie Database gives detailed information about the selected program or movie."), where=PluginDescriptor.WHERE_EVENTINFO, fnc=eventinfo, needsRestart=False),
			PluginDescriptor(name=_("TMDB settings"), description=_("Settings for The Movie Database."), icon="tmdb.png", where=PluginDescriptor.WHERE_PLUGINMENU, fnc=setup, needsRestart=False)
			]
	return pList
