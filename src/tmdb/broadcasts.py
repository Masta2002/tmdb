# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - broadcast dates from the EPG of the receiver
# This plugin is free software, you are allowed to modify it
# (if you keep the license), but you are not allowed to distribute/
# publish it without source code (this version and your modifications).
#######################################################################
from concurrent.futures import ThreadPoolExecutor
from time import localtime, mktime, strftime, time
import tmdbsimple as tmdb  # as a module: its settings (key, session) are values of the module
from twisted.internet import reactor

from enigma import eEPGCache, eServiceCenter, eServiceReference, eTimer

from RecordTimer import RecordTimerEntry, parseEvent
from ServiceReference import ServiceReference
from Components.config import config
from Components.Label import Label
from Components.ScrollLabel import ScrollLabel
from Components.UsageConfig import preferredTimerPath
from Components.Renderer.Picon import getPiconName
from Screens.ChoiceBox import ChoiceBox
from Screens.TimerEdit import TimerSanityConflict
from Screens.TimerEntry import TimerEntry

from . import _, ngettext
from .tmdb import ListMode, Text, TmdbBase, TmdbList, tmdbApi
from .tmdbdata import Key, Media, eventHelper, formatHelper, titleHelper


class Epg:
	"""Bouquets, channels and events of the receiver."""
	ALL_CHANNELS = _("All channels")
	CHOOSE_BOUQUET = _("Choose a bouquet")
	ROOT = '1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "bouquets.tv" ORDER BY bouquet'

	@staticmethod
	def content(ref):
		"""-> [(reference as text, name)]"""
		listing = eServiceCenter.getInstance().list(eServiceReference(ref))
		return listing.getContent("SN", True) if listing else []

	@classmethod
	def bouquets(cls):
		return [(name, ref) for ref, name in cls.content(cls.ROOT) or [] if not eServiceReference(ref).flags & eServiceReference.isInvisible]

	@classmethod
	def channels(cls, bouquet, depth=3):
		"""-> {serviceKey: (reference, name)} of a bouquet with its sub-bouquets, "" = of all bouquets."""
		found = {}
		for ref, name in cls.content(bouquet or cls.ROOT) or []:
			flags = eServiceReference(ref).flags
			if flags & eServiceReference.isMarker:
				continue
			if flags & eServiceReference.isDirectory:
				if depth:
					found = {**cls.channels(ref, depth - 1), **found}
			else:
				found.setdefault(eventHelper.serviceKey(ref), (ref, name))
		return found

	@classmethod
	def bouquetName(cls, bouquet):
		return next((name for name, ref in cls.bouquets() if ref == bouquet), "") if bouquet else Epg.ALL_CHANNELS

	@staticmethod
	def find(names, movie, year, channels, everywhere):
		"""Coming broadcasts, the next one first. everywhere: also the channels that are in no bouquet."""
		now = time()
		found = {}
		for name in names:
			for ref, eventId, begin, duration, title, short, extended in eEPGCache.getInstance().search(("RIBDTSE", 1000, eEPGCache.PARTIAL_TITLE_SEARCH, name, eEPGCache.NO_CASE_CHECK)) or []:
				key = eventHelper.serviceKey(ref)
				if not begin or begin + (duration or 0) <= now or (key, begin) in found or not (everywhere or key in channels):
					continue
				if eventHelper.eventIs(names, movie, year, title, short, extended, duration or 0):
					# the channel as it is in the bouquet: it can be an IPTV entry with the EPG of the DVB service
					service, channel = channels.get(key) or (ref, ServiceReference(ref).getServiceName())
					found[key, begin] = {"key": key, "epg_ref": ref, "ref": service, "channel": channel, "id": eventId, "begin": begin,
						"duration": duration or 0, "title": title or "", "short": short or "", "extended": extended or ""}
		return sorted(found.values(), key=lambda x: x["begin"])


class Steps:
	"""Work on the main thread in small steps: the EPG must be read there, the GUI has to stay usable."""

	def __init__(self, screen, items, work, done):
		self.screen = screen
		self.items = items
		self.work = work
		self.done = done
		self.index = 0
		self.timer = eTimer()
		self.timer.callback.append(self.step)
		self.screen.onClose.append(self.timer.stop)

	def start(self):
		self.timer.start(10, True)

	def step(self):
		if not self.screen.alive:
			return
		if self.index >= len(self.items):
			self.screen.onClose.remove(self.timer.stop)
			self.done()
			return
		self.work(self.items[self.index])
		self.index += 1
		self.timer.start(10, True)


class NextBroadcasts:
	"""Adds the next broadcast to the rows of the list screen."""

	def __init__(self, screen, rows, done):
		self.screen = screen
		self.request = screen.request
		self.channels = {}
		self.bouquet = config.plugins.tmdb.epgbouquet.value
		self.done = done
		self.steps = Steps(screen, rows, self.search, self.finished)

	def start(self):
		self.screen.setStatus(_("Searching the EPG..."))
		self.channels = Epg.channels(self.bouquet)
		self.steps.start()

	def search(self, row):
		year = int(row["year"]) if row["year"].isdigit() else None
		found = Epg.find(formatHelper.unique([row["title"], row["otitle"]]), row["media"] == Media.MOVIE, year, self.channels, not self.bouquet)
		if found:
			row["event"] = (found[0]["begin"], found[0]["channel"])

	def finished(self):
		if self.request == self.screen.request:  # else the user went on to another list
			self.done()


class BouquetSeries:
	"""The series that the channels of a bouquet show on one day or in the next 7 days."""
	CACHE = {}  # (language, title) -> search result or None, until the next GUI restart
	NO_SERIES = {10763, 10767}  # news, talk

	def __init__(self, screen):
		self.screen = screen
		self.setting = config.plugins.tmdb.seriesbouquet
		self.events = {}
		self.period = (0, 0)
		self.request = 0
		self.title = ""

	def start(self):
		if Epg.bouquetName(self.setting.value) and self.setting.value:
			self.chooseDay()
		else:
			self.chooseBouquet()

	def chooseBouquet(self):
		def chosen(ref, name):
			self.setting.value = ref
			self.setting.save()
			self.chooseDay()
		self.screen.choose(Epg.CHOOSE_BOUQUET, Epg.bouquets(), chosen)

	def chooseDay(self):
		now = localtime()
		midnights = [mktime((now.tm_year, now.tm_mon, now.tm_mday + x, 0, 0, 0, 0, 0, -1)) for x in range(8)]
		names = [_("Today"), _("Tomorrow")] + [strftime("%A %d.%m.", localtime(x)) for x in midnights[2:7]]
		options = [(name, (max(time(), midnights[i]), midnights[i + 1])) for i, name in enumerate(names)]
		options += [(_("Next 7 days"), (time(), midnights[7])), (_("Choose another bouquet"), None)]
		self.screen.choose(f"{_('Series from my bouquet')}: {Epg.bouquetName(self.setting.value)}", options, self.scan)

	def scan(self, period, name):
		if period is None:
			self.chooseBouquet()
			return
		self.period = (int(period[0]), int(period[1]))
		self.title = f"{Epg.bouquetName(self.setting.value)} - {name}"
		self.screen.request += 1  # the answer of a list that is still loading is not wanted any more
		self.request = self.screen.request
		self.screen.setStatus(_("Searching the EPG..."))
		Steps(self.screen, list(Epg.channels(self.setting.value).values()), self.readChannel, self.resolve).start()

	def readChannel(self, channel):
		ref, name = channel
		begin, end = self.period
		minutes = (end - begin) // 60 + 1
		for start, duration, title, short, extended in eEPGCache.getInstance().lookupEvent(["BDTSE", (ref, 0, begin, minutes)]) or []:
			if not title or not start or start >= end or start + (duration or 0) <= begin:
				continue
			if eventHelper.eventIs([title], False, None, title, short, extended, duration or 0):  # no movie
				title = titleHelper.cleanText(title)
				if title and (title not in self.events or start < self.events[title][0]):
					self.events[title] = (start, name)

	def resolve(self):
		if self.request != self.screen.request:
			return
		if not self.events:
			self.screen.setStatus(_("No events in the EPG."))
			return
		self.screen.runBg(self.fetch, self.gotSeries, tmdbApi.lang())

	def fetch(self, language):
		titles = sorted(self.events, key=lambda x: self.events[x][0])
		found = {}
		failed = 0
		with ThreadPoolExecutor(6) as pool:
			for number, item in enumerate(pool.map(lambda x: self.fetchSeries(x, language), titles)):
				if not self.screen.alive or self.request != self.screen.request:
					pool.shutdown(wait=False, cancel_futures=True)
					return []
				if number % 10 == 0:
					reactor.callFromThread(self.progress, number + 1, len(titles))
				if isinstance(item, Exception):
					failed += 1
				elif item and not self.NO_SERIES & set(item.get("genre_ids") or []):
					found.setdefault(item["id"], {**item, Key.MEDIA: Media.TV, "event": self.events[titles[number]]})
		if failed == len(titles):
			raise RuntimeError("TMDB does not answer")
		return list(found.values())

	def progress(self, number, count):
		if self.screen.alive and self.request == self.screen.request:
			self.screen.setStatus(f"{self.title}: {number}/{count}")

	def fetchSeries(self, title, language):
		"""-> search result, None if TMDB does not know a series with this title, or the error"""
		key = (language, title.lower())
		if key not in self.CACHE:
			try:
				for text in [title] + titleHelper.searchVariants(title):  # "Loewenzahn" -> "Lowenzahn"
					results = tmdb.Search().tv(query=text, language=language).get(Key.RESULTS)
					if results:
						break
			except Exception as err:  # network: not kept, the next call tries again
				print(f"[TMDB] series search: {tmdbApi.logText(err)}")
				return err
			matches = titleHelper.exactMatches([{**x, Key.MEDIA: Media.TV} for x in results or []], title)
			self.CACHE[key] = max(matches, key=lambda x: x.get(Key.VOTES) or 0) if matches else None
		return self.CACHE[key]

	def gotSeries(self, series, error):
		if self.request != self.screen.request:
			return
		if error:
			self.screen.fail(error)
		elif series:
			self.screen.startList(ListMode.DEFAULT, self.title, {Key.RESULTS: series, "total_pages": 1})
		else:
			self.screen.setStatus(_("No results for %s") % self.title)


class TmdbScreenBroadcasts(TmdbBase):
	layout = "TmdbScreenBroadcasts"  # built-in skin, see skins.py
	scrollWidget = "data"

	def __init__(self, session, names, media, year, itemId):
		TmdbBase.__init__(self, session, ["picon"])
		self.names = names
		self.media = media
		self.itemId = str(itemId)
		self.year = int(year) if str(year).isdigit() else None
		self.setting = config.plugins.tmdb.epgbouquet
		self.events = []
		self.setActions({
			"ok": (self.editTimer, _("Add or change timer")),
			"green": (self.editTimer, _("Add or change timer")),
			"yellow": (self.chooseBouquet, Epg.CHOOSE_BOUQUET),
		})
		self["list"] = TmdbList(twoLines=True)
		for name in ("channel", "time", "name"):
			self[name] = Label("")
		self["data"] = ScrollLabel("")
		self["key_green"].setText(_("Add timer"))
		self["key_yellow"].setText(_("Bouquet"))
		self.onLayoutFinish.append(self.start)

	def start(self):
		self["hint"].setText(Text.SCROLL)
		self.showBackdrop()
		self.setStatus(Text.LOADING)
		self.later(self.search, 50)  # the screen first, the search blocks for a moment

	def search(self):
		bouquet = self.setting.value
		if not Epg.bouquetName(bouquet):  # the bouquet was deleted
			bouquet = ""
		self.events = Epg.find(self.names, self.media == Media.MOVIE, self.year, Epg.channels(bouquet), not bouquet)
		count = len(self.events)
		found = ngettext("{n} broadcast", "{n} broadcasts", count).format(n=count)
		self.setStatus(f"{self.names[0]} - {found} ({Epg.bouquetName(bouquet)})")
		self.fill()

	def fill(self, index=0):
		self["list"].setEntries([(f"{self.when(x)}  {x['channel']}", i, _("Timer") if self.findTimer(x) else "", " · ".join(y for y in (x["title"], x["short"].split("\n")[0]) if y))
			for i, x in enumerate(self.events)], index)
		self.selectionChanged()

	@staticmethod
	def when(event):
		return f"{strftime('%a %d.%m. %H:%M', localtime(event['begin']))} - {strftime('%H:%M', localtime(event['begin'] + event['duration']))}"

	def current(self):
		cur = self["list"].getEntry()
		return self.events[cur[1]] if cur and 0 <= cur[1] < len(self.events) else None

	def selectionChanged(self):
		event = self.current()
		if not event:
			for name in ("channel", "time", "name"):
				self[name].setText("")
			self["data"].setText(_("No coming broadcast in the EPG of the receiver."))
			self["key_green"].setText("")
			self.showPic("picon", None)
			return
		self["channel"].setText(event["channel"])
		self["time"].setText(self.when(event))
		self["name"].setText(event["title"])
		self["data"].setText("\n\n".join(x for x in (event["short"], event["extended"]) if x) or Text.NO_DESCRIPTION)
		self["key_green"].setText(_("Change timer") if self.findTimer(event) else _("Add timer"))
		self.showPic("picon", getPiconName(event["ref"]))

	# ---------------------------------------------------------------- bouquet
	def chooseBouquet(self):
		def chosen(choice):
			if choice:
				self.setting.value = choice[1]
				self.setting.save()
				self.search()
		options = [(Epg.ALL_CHANNELS, "")] + Epg.bouquets()
		selected = next((i for i, x in enumerate(options) if x[1] == self.setting.value), 0)
		self.session.openWithCallback(chosen, ChoiceBox, title=Epg.CHOOSE_BOUQUET, list=options, selection=selected)

	# ---------------------------------------------------------------- timer
	def findTimer(self, event):
		begin, end = event["begin"], event["begin"] + event["duration"]
		for timer in self.session.nav.RecordTimer.timer_list:
			if eventHelper.serviceKey(timer.service_ref.ref.toString()) == event["key"] and (timer.eit == event["id"] or (timer.begin <= begin and timer.end >= end)):
				return timer
		return None

	def editTimer(self):
		event = self.current()
		if not event:
			return
		timer = self.findTimer(event)
		if timer:
			self.session.openWithCallback(self.timerChanged, TimerEntry, timer)
			return
		epgEvent = eEPGCache.getInstance().lookupEventId(eServiceReference(event["epg_ref"]), event["id"])
		if not epgEvent:  # the EPG was updated meanwhile
			self.search()
			return
		timer = RecordTimerEntry(ServiceReference(event["ref"]), checkOldTimers=True, dirname=preferredTimerPath(), *parseEvent(epgEvent))
		self.session.openWithCallback(self.addTimer, TimerEntry, timer)

	def addTimer(self, answer):
		"""answer: (True, timer), (False,) or True from the conflict screen."""
		if isinstance(answer, tuple) and answer[0]:
			if getattr(answer[1], "external", False):  # timer of the fallback receiver
				from Tools.FallbackTimer import FallbackTimerList  # not in OpenViX
				fallback = FallbackTimerList(self, lambda: fallback.addTimer(answer[1], self.refreshTimers))
				return
			conflicts = self.session.nav.RecordTimer.record(answer[1])
			if conflicts:
				for timer in conflicts:
					if timer.setAutoincreaseEnd(answer[1]):
						self.session.nav.RecordTimer.timeChanged(timer)
				conflicts = self.session.nav.RecordTimer.record(answer[1])
			if conflicts:
				self.session.openWithCallback(self.addTimer, TimerSanityConflict, conflicts)
				return
		self.refreshTimers()

	def timerChanged(self, answer=None):
		if isinstance(answer, tuple) and answer[0]:
			self.session.nav.RecordTimer.timeChanged(answer[1])
		self.refreshTimers()

	def refreshTimers(self):
		cur = self["list"].getEntry()
		self.fill(cur[1] if cur else 0)
