# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - information about the plugin
# This plugin is free software, you are allowed to modify it
# (if you keep the license), but you are not allowed to distribute/
# publish it without source code (this version and your modifications).
#######################################################################
from Components.Label import Label

from . import _, __version__
from .tmdb import TmdbBase


class TmdbScreenAbout(TmdbBase):
	"""Version, authors, source and the notice TMDB asks for."""
	layout = "TmdbScreenAbout"  # built-in skin, see skins.py

	def __init__(self, session):
		TmdbBase.__init__(self, session)
		self.set_actions({"ok": (self.exit, _("Exit"))})
		self["searchinfo"].setText(_("About TMDB"))
		lines = (
			(_("Version"), __version__),
			(_("License"), "GNU General Public License v3 (GPLv3)"),
			(_("Author"), "schomi"),
			(_("Contributors"), "jbleyel, Mr.Servo, Lululla, Masta2002, TwolDE2, persianpros"),
			(_("Translations"), "Orlandox, Lululla, pololoko111, endriu4321, Rob van der Does"),
			(_("Source code"), "github.com/oe-alliance-plugins/tmdb"),
			("", ""),
			(_("Data and pictures"), "The Movie Database (themoviedb.org)"),
			(_("Streaming providers"), "JustWatch (justwatch.com)"),
			(_("Trailer"), "YouTube, IMDb"),
		)
		self["description"] = Label(_("Shows information about movies and series from The Movie Database (TMDB)."))
		self["names"] = Label("\n".join(x[0] for x in lines))
		self["values"] = Label("\n".join(x[1] for x in lines))
		self["notice"] = Label(_("This product uses the TMDB API but is not endorsed or certified by TMDB."))
