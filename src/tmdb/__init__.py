# -*- coding: utf-8 -*-
from gettext import bindtextdomain, dgettext, dngettext, gettext, ngettext as coreNgettext, translation

from Components.Language import language
from Tools.Directories import SCOPE_PLUGINS, resolveFilename

PluginLanguageDomain = "tmdb"
PluginLanguagePath = "Extensions/tmdb/locale"


def localeInit():
	bindtextdomain(PluginLanguageDomain, resolveFilename(SCOPE_PLUGINS, PluginLanguagePath))


def pluginCatalog():
	# The plugin's own catalogue for the current language ({} without one); gettext caches the file.
	catalog = translation(PluginLanguageDomain, resolveFilename(SCOPE_PLUGINS, PluginLanguagePath), fallback=True)
	return getattr(catalog, "_catalog", {})


def _(text):
	translated = dgettext(PluginLanguageDomain, text)
	if translated == text and text not in pluginCatalog():
		# Only strings the plugin does not translate fall back to enigma2's catalogue: a translation
		# equal to the English text (German "Action") must not become enigma2's own one ("Aktion").
		translated = gettext(text)
	return translated


def ngettext(singular, plural, count):
	translated = dngettext(PluginLanguageDomain, singular, plural, count)
	if translated in (singular, plural) and (singular, 0) not in pluginCatalog():
		translated = coreNgettext(singular, plural, count)
	return translated


localeInit()
language.addCallback(localeInit)

__version__ = "1.3.2"
