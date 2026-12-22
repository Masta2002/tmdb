# -*- coding: utf-8 -*-
from Components.Language import language
from Tools.Directories import resolveFilename, SCOPE_PLUGINS
import gettext

PluginLanguageDomain = "tmdb"
PluginLanguagePath = "Extensions/tmdb/locale"


def locale_init():
	gettext.bindtextdomain(PluginLanguageDomain, resolveFilename(SCOPE_PLUGINS, PluginLanguagePath))


def plugin_catalog():
	# The plugin's own catalogue for the current language ({} without one); gettext caches the file.
	translation = gettext.translation(PluginLanguageDomain, resolveFilename(SCOPE_PLUGINS, PluginLanguagePath), fallback=True)
	return getattr(translation, "_catalog", {})


def _(txt):
	t = gettext.dgettext(PluginLanguageDomain, txt)
	if t == txt and txt not in plugin_catalog():
		# Only strings the plugin does not translate fall back to enigma2's catalogue: a translation
		# equal to the English text (German "Action") must not become enigma2's own one ("Aktion").
		t = gettext.gettext(txt)
	return t


def ngettext(singular, plural, n):
	t = gettext.dngettext(PluginLanguageDomain, singular, plural, n)
	if t in (singular, plural) and (singular, 0) not in plugin_catalog():
		t = gettext.ngettext(singular, plural, n)
	return t


locale_init()
language.addCallback(locale_init)

__version__ = "1.1.1"
