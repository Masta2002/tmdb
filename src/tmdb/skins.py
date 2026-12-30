# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - hybrid skin
#
# Every screen is designed once on a 1920x1080 grid and scaled at runtime
# to the real OSD size (HD 1280x720, FHD 1920x1080, WQHD 2560x1440).
#
# Semi-transparent panels are PNG files generated for the exact size with
# PIL and drawn with alphatest="blend": an eLabel with an alpha colour
# would punch a hole into the OSD and show the live TV picture.
#
# "Hybrid": a <screen name="..."> with one of the class names below in the
# active skin (TmdbScreen, TmdbScreenMovie, TmdbScreenCast, TmdbScreenPerson,
# TmdbScreenSeason, TmdbScreenReviews, TmdbScreenTrailers, TmdbScreenGallery,
# TmdbScreenBroadcasts, TmdbScreenAbout) replaces the built-in one; every widget is optional there.
#
# Pictures for the colour keys only: key_red.png, key_green.png, key_yellow.png
# and key_blue.png in the folder "tmdb" of the active skin, for example
# /etc/enigma2/MetrixHD/tmdb/key_red.png. Without them: coloured bars.
#######################################################################
from os import makedirs, remove, replace
from os.path import dirname, exists, join
from re import search, sub
from xml.sax.saxutils import escape

try:
	from PIL import Image, ImageDraw
except ImportError:
	Image = ImageDraw = None

try:
	from enigma import getDesktop
except ImportError:  # unit tests
	getDesktop = None

try:
	from Components.config import config
	from Tools.Directories import SCOPE_CONFIG, SCOPE_SKIN, resolveFilename
except ImportError:  # unit tests
	config = None


class SkinBuilder:
	"""Built-in screens, scaled to the current OSD size"""
	BASE_WIDTH = 1920.0
	PIC_DIR = "/usr/lib/enigma2/python/Plugins/Extensions/tmdb/pic/"
	UI_CACHE = "/tmp/tmdb_ui/"
	C_ACCENT = "#00ffc107"
	C_TEXT = "#00f2f2f2"
	C_DIM = "#00a8b0b8"
	C_BASE = "#00101418"
	C_BLACK = "#00000000"
	TRANSPARENT = 'transparent="1"'
	NOWRAP = 'noWrap="1"'
	FONT = "Regular"
	PANEL_RGBA = {
		"panel": (12, 15, 22, 196),
		"card": (22, 26, 36, 220),
		"bar": (0, 0, 0, 200),
	}
	SCREEN_OPEN = f'<screen position="0,0" size="1920,1080" flags="wfNoBorder" backgroundColor="{C_BASE}" title="TMDB - The Movie Database">'
	BUTTON_COLORS = {"red": "#00e53935", "green": "#0043a047", "yellow": "#00fdd835", "blue": "#001e88e5"}
	BUTTON_X = {"red": 60, "green": 400, "yellow": 740, "blue": 1080}
	CAST_STRIP = "<!-- cast strip -->"  # filled in by getSkin(), it depends on the font size

	def __init__(self):
		self.textScale = 1.0  # setting "Font size"
		self.backdropDim = 100  # setting "Darkness of the backdrop", percent
		self.cache = {}
		self.incomplete = False  # a picture could not be written
		self.updateScale()

	def updateScale(self):
		"""Follow the current OSD size: the skin resolution can be changed without a GUI restart."""
		self.factor = (getDesktop(0).size().width() if getDesktop else self.BASE_WIDTH) / self.BASE_WIDTH
		self.fontFactor = self.factor if self.factor >= 1 else self.factor * 1.06
		return self.factor

	def setTextScale(self, percent):
		self.textScale = percent / 100.0

	def setBackdropDim(self, percent):
		self.backdropDim = percent

	def px(self, value):
		return int(round(value * self.factor))

	def save(self, img, name):
		path = join(self.UI_CACHE, name)
		part = f"{path}.part"
		try:
			makedirs(self.UI_CACHE, exist_ok=True)
			img.save(part, "PNG")
			replace(part, path)
		except OSError as err:  # /tmp is full: the screen opens with plain areas
			print(f"[TMDB] {path}: {err}")
			if exists(part):
				remove(part)
			self.incomplete = True
			path = None
		return path

	def makePanel(self, kind, width, height):
		"""Rounded semi-transparent rectangle of the exact size. None without PIL."""
		if Image is None or width <= 0 or height <= 0:
			return None
		name = f"{kind}_{width}x{height}.png"
		if exists(join(self.UI_CACHE, name)):
			return join(self.UI_CACHE, name)
		img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
		radius = 0 if kind == "bar" else max(2, self.px(12))
		ImageDraw.Draw(img).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=self.PANEL_RGBA.get(kind, self.PANEL_RGBA["panel"]))
		return self.save(img, name)

	def makeOverlay(self, width, height):
		"""Dark vignette over the backdrop: stronger on the left and at the bottom."""
		if Image is None:
			return None
		name = f"overlay_{width}x{height}_{self.backdropDim}.png"
		if exists(join(self.UI_CACHE, name)):
			return join(self.UI_CACHE, name)
		small = Image.new("RGBA", (96, 54))
		pixels = small.load()
		for y in range(54):
			for x in range(96):
				alpha = 150 + int(60 * (1 - x / 95.0) ** 2) + int(45 * (y / 53.0) ** 3)
				pixels[x, y] = (8, 10, 16, min(250, min(240, alpha) * self.backdropDim // 100))
		return self.save(small.resize((width, height), Image.BILINEAR), name)

	def makeBar(self, kind, width, height):
		"""Coloured bar of a colour key, kind: "bar_red" ... A picture and no eLabel, so that it can be hidden with its text."""
		if Image is None:
			return None
		name = f"{kind}_{width}x{height}.png"
		if exists(join(self.UI_CACHE, name)):
			return join(self.UI_CACHE, name)
		return self.save(Image.new("RGB", (width, height), f"#{self.BUTTON_COLORS[kind[4:]][3:]}"), name)

	def makePlay(self, size):
		if Image is None:
			return None
		name = f"play_{size}.png"
		if exists(join(self.UI_CACHE, name)):
			return join(self.UI_CACHE, name)
		big = size * 4
		img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
		draw = ImageDraw.Draw(img)
		draw.ellipse((0, 0, big - 1, big - 1), fill=(0, 0, 0, 150), outline=(255, 255, 255, 230), width=max(2, big // 24))
		third = big // 3
		draw.polygon([(third + big // 16, third - big // 20), (third + big // 16, big - third + big // 20), (big - third + big // 10, big // 2)], fill=(255, 255, 255, 240))
		return self.save(img.resize((size, size), Image.LANCZOS), name)

	def makeLogo(self, width, height):
		"""TMDB logo of the title bar, resized from pic/tmdb_logo.png for a sharp picture at every OSD size."""
		if Image is None or not exists(join(self.PIC_DIR, "tmdb_logo.png")):
			return None
		name = f"logo_{width}x{height}.png"
		if exists(join(self.UI_CACHE, name)):
			return join(self.UI_CACHE, name)
		with Image.open(join(self.PIC_DIR, "tmdb_logo.png")) as src:
			return self.save(src.convert("RGBA").resize((width, height), Image.LANCZOS), name)

	def scaleCoords(self, match, factor):
		parts = [int(round(int(x) * factor)) if x.strip().lstrip("-").isdigit() else x.strip() for x in match.group(2).split(",")]
		return f'{match.group(1)}="{",".join(str(x) for x in parts)}"'

	def panelTag(self, match):
		attrs = {key: value.strip('"') for key, value in (x.split("=", 1) for x in match.group(1).split())}
		x, y = (int(x) for x in attrs["position"].split(","))
		w, h = (int(x) for x in attrs["size"].split(","))
		kind = attrs.get("kind", "panel")
		z = attrs.get("z", "-3")
		makers = {"overlay": lambda: self.makeOverlay(w, h), "play": lambda: self.makePlay(w), "logo": lambda: self.makeLogo(w, h)}
		if kind[4:] in self.BUTTON_COLORS:
			makers[kind] = lambda: self.makeBar(kind, w, h)
		path = makers.get(kind, lambda: self.makePanel(kind, w, h))()
		name = f' name="{attrs["name"]}"' if "name" in attrs else ""
		if path:
			tag = "widget" if name else "ePixmap"
			return f'<{tag}{name} pixmap="{path}" position="{x},{y}" size="{w},{h}" zPosition="{z}" alphatest="blend"/>'
		if kind in ("play", "logo"):
			return ""
		color = self.BUTTON_COLORS.get(kind[4:]) or (self.C_BASE if kind != "bar" else self.C_BLACK)
		return f'<eLabel position="{x},{y}" size="{w},{h}" backgroundColor="{color}" zPosition="{z}"/>'

	def fitFont(self, match):
		"""Larger text: labels for one or two lines grow up to their height only, castStrip() has its own sizes."""
		tag = match.group(0)
		height = int(search(r'\bsize="\d+,(\d+)"', tag).group(1))
		normal = int(match.group(2))
		size = int(round(normal * self.textScale))
		if self.NOWRAP in tag:
			size = max(normal, min(size, int(height * 0.8)))
		elif 'name="castname' in tag:
			size = normal
		elif height <= self.px(100):
			size = max(normal, min(size, int(height / 2.8)))
		return f"{match.group(1)}{size}{match.group(3)}"

	def scaleSkin(self, xml, factor=None, fontFactor=None):
		factor = self.factor if factor is None else factor
		fontFactor = self.fontFactor if fontFactor is None else fontFactor
		if factor != 1 or fontFactor != 1:
			xml = sub(r'\b(position|size)="([^"]+)"', lambda m: self.scaleCoords(m, factor) if factor != 1 else m.group(0), xml)
			xml = sub(r'\bfont="([^;"]+);(\d+)"', lambda m: f'font="{m.group(1)};{max(12, int(round(int(m.group(2)) * fontFactor)))}"', xml)
		if self.textScale != 1:
			xml = sub(r'(<widget name="[^>]*\bfont="[^;"]+;)(\d+)("[^>]*>)', self.fitFont, xml)
		return sub(r'<panel ([^>]*)/>', self.panelTag, xml)

	# building blocks (1920x1080 coordinates)
	def label(self, name, x, y, w, h, font=27, color=C_TEXT, extra=""):
		return f'<widget name="{name}" position="{x},{y}" size="{w},{h}" font="{self.FONT};{font}" foregroundColor="{color}" {extra} {self.TRANSPARENT}/>'

	def pixmap(self, name, x, y, w, h, z=0):
		return f'<widget name="{name}" position="{x},{y}" size="{w},{h}" zPosition="{z}" alphatest="blend"/>'

	def listbox(self, x, y, w, h, scrollbar="showOnDemand"):
		return (f'<widget name="list" position="{x},{y}" size="{w},{h}" scrollbarMode="{scrollbar}" foregroundColor="{self.C_TEXT}" '
			f'foregroundColorSelected="{self.C_BLACK}" backgroundColorSelected="{self.C_ACCENT}" {self.TRANSPARENT}/>')

	def panel(self, x, y, w, h, kind="panel", name=None, z=-3):
		return f'<panel position="{x},{y}" size="{w},{h}" kind="{kind}" z="{z}"{f" name={chr(34)}{name}{chr(34)}" if name else ""}/>'

	def background(self):
		return "\n\t".join((
			f'<eLabel position="0,0" size="1920,1080" backgroundColor="{self.C_BASE}" zPosition="-6"/>',
			'<widget name="backdrop" position="0,0" size="1920,1080" zPosition="-5" alphatest="on"/>',
			self.panel(0, 0, 1920, 1080, "overlay", z=-4),
			self.panel(0, 0, 1920, 100, "bar"),
			self.panel(0, 1000, 1920, 80, "bar"),
			f'<eLabel position="60,98" size="1800,2" backgroundColor="{self.C_ACCENT}" zPosition="-2"/>',
			self.panel(60, 39, 197, 26, "logo", z=-1),  # TMDB logo (486x64 source), also the attribution TMDB asks for
			self.label("searchinfo", 281, 22, 1259, 60, 38, self.C_ACCENT, f'valign="center" {self.NOWRAP}'),
			f'<widget source="global.CurrentTime" render="Label" position="1560,22" size="300,60" font="{self.FONT};34" foregroundColor="{self.C_TEXT}" '
			f'halign="right" valign="center" {self.TRANSPARENT}><convert type="ClockToText">Format:%H:%M</convert></widget>',
		))

	def buttonPictures(self):
		"""{"red": path, ...}: the pictures the active skin has for this plugin, first those in /etc/enigma2."""
		found = {}
		if config and Image:
			folder = join(dirname(config.skin.primary_skin.value), "tmdb")
			for key in self.BUTTON_X:
				for scope in (SCOPE_CONFIG, SCOPE_SKIN):
					path = resolveFilename(scope, join(folder, f"key_{key}.png"))
					if path and exists(path):
						found[key] = path
						break
		return found

	def button(self, key, picture=None):
		"""Colour key: a coloured bar or the picture of the skin, and its text."""
		x = self.BUTTON_X[key]
		width = 8
		mark = self.panel(x, 1022, 8, 38, f"bar_{key}", f"mark_{key}", 0)
		if picture:
			try:
				with Image.open(picture) as img:
					ratio = img.width / img.height
				width, height = (max(1, round(46 * ratio)), 46) if ratio <= 1.5 else (69, max(1, round(69 / ratio)))
				mark = f'<widget name="mark_{key}" position="{x},{1041 - height // 2}" size="{width},{height}" pixmap="{escape(picture, {chr(34): "&quot;"})}" scale="1" alphatest="blend"/>'
			except (OSError, ValueError) as err:
				print(f"[TMDB] {picture}: {err}")
		# blue is short ("Lists", "More"): room for the key hint, which is longer in other languages
		text = self.label(f"key_{key}", x + width + 12, 1018, (218 if key == "blue" else 318) - width, 46, 30, self.C_TEXT, f'valign="center" {self.NOWRAP}')
		return f"{mark}\n\t{text}"

	def buttons(self, keys=("red", "green", "yellow", "blue")):
		out = [f"<!-- key {x} -->" for x in keys]  # filled in by getSkin(), it depends on the active skin
		out.append(self.label("hint", 1320, 1018, 540, 46, 25, self.C_DIM, f'halign="right" valign="center" {self.NOWRAP}'))
		return "\n\t".join(out)

	def screen(self, *parts, keys=("red", "green", "yellow", "blue")):
		return "\n\t".join((self.SCREEN_OPEN, self.background()) + parts + (self.buttons(keys), "</screen>"))

	def infoRow(self, name, y):
		return self.label(f"{name}_txt", 470, y, 210, 40, 27, self.C_DIM, self.NOWRAP) + "\n\t" + self.label(name, 690, y, 1170, 40, 27, self.C_TEXT, self.NOWRAP)

	def castStrip(self):
		"""Photos with name and role: the larger the text, the fewer people side by side."""
		if self.textScale < 1.1:
			count, font, height = 6, 25, 136
		elif self.textScale < 1.25:
			count, font, height = 5, 26, 139
		else:
			count, font, height = 4, 31, 126
		step = 1400 // count
		return "\n\t".join(
			self.pixmap(f"castpic{x}", 460 + x * step, 848, 90, 135) + "\n\t" + self.label(f"castname{x}", 556 + x * step, 846, step - 102, height, font)  # from the top: a long role is cut off, never the name
			for x in range(count))

	def rawSkins(self):
		"""Built-in screens, {name: XML on the 1920x1080 grid}"""
		search = self.screen(
			self.panel(40, 115, 1080, 870), self.listbox(60, 125, 1040, 850),
			self.panel(1140, 115, 740, 870),
			self.pixmap("cover", 1160, 135, 320, 480),
			self.label("title_txt", 1500, 135, 360, 36, 25, self.C_DIM, self.NOWRAP), self.label("title", 1500, 171, 360, 80, 28),
			self.label("date_txt", 1500, 265, 360, 36, 25, self.C_DIM, self.NOWRAP), self.label("date", 1500, 301, 360, 40, 28, extra=self.NOWRAP),
			self.label("lang_txt", 1500, 355, 360, 36, 25, self.C_DIM, self.NOWRAP), self.label("lang", 1500, 391, 360, 40, 28, extra=self.NOWRAP),
			self.label("rating_txt", 1500, 445, 360, 36, 25, self.C_DIM, self.NOWRAP), self.label("rating", 1500, 481, 360, 40, 28, self.C_ACCENT, self.NOWRAP),
			self.label("overview", 1160, 635, 700, 335, 27),
		)
		movie = self.screen(
			self.pixmap("titlelogo", 281, 16, 1259, 70, 1),  # instead of the title text, see TmdbScreenMovie.setStatus()
			self.pixmap("cover", 60, 120, 360, 540),
			f'<ePixmap position="55,680" size="130,130" pixmap="{self.PIC_DIR}star.png" scale="1" alphatest="blend"/>',
			self.label("rating", 55, 727, 130, 40, 32, self.C_BLACK, f'halign="center" zPosition="2" {self.NOWRAP}'),
			self.label("votes_brackets", 40, 812, 160, 32, 26, extra=f'halign="center" {self.NOWRAP}'),
			self.label("fsk", 250, 680, 130, 130, 30, extra='halign="center" valign="center"'),
			self.pixmap("fsklogo", 250, 680, 130, 130),
			self.panel(40, 852, 400, 140, "card"),
			self.pixmap("trailerpic", 50, 862, 213, 120, 1),
			self.panel(132, 898, 48, 48, "play", name="trailerplay", z=2),
			self.label("trailer", 275, 862, 160, 120, 24, extra='valign="center"'),
			self.panel(450, 115, 1430, 870),
			self.infoRow("year", 125), self.infoRow("runtime", 165), self.infoRow("country", 205), self.infoRow("genre", 245),
			self.infoRow("director", 285), self.infoRow("author", 325), self.infoRow("studio", 365), self.infoRow("extra", 405),
			self.infoRow("providers", 445),
			'<eLabel position="470,492" size="1390,1" backgroundColor="#00505860"/>',
			self.label("fulldescription", 470, 502, 1390, 330, 27),
			'<eLabel position="470,838" size="1390,1" backgroundColor="#00505860"/>',
			self.CAST_STRIP,
		)
		cast = self.screen(
			self.panel(40, 115, 980, 870), self.listbox(60, 125, 940, 850),
			self.panel(1040, 115, 840, 870, "card"),
			self.pixmap("cover", 1060, 135, 300, 450),
			self.label("name", 1380, 135, 480, 90, 34, self.C_ACCENT),
			self.label("role", 1380, 230, 480, 80, 26, self.C_TEXT),
			self.label("facts", 1380, 320, 480, 265, 26, self.C_DIM),
			'<eLabel position="1060,600" size="800,1" backgroundColor="#00505860"/>',
			self.label("data", 1060, 612, 800, 360, 27),
		)
		person = self.screen(
			self.panel(40, 115, 1360, 870), self.label("fulldescription", 60, 125, 1320, 850, 28),
			self.panel(1420, 115, 460, 870, "card"),
			self.pixmap("cover", 1450, 135, 400, 600),
			self.label("data", 1440, 750, 420, 230, 26, self.C_DIM),
		)
		season = self.screen(
			self.panel(40, 115, 860, 560), self.listbox(60, 125, 820, 540),
			self.panel(920, 115, 960, 560, "card"), self.pixmap("cover", 940, 135, 920, 520),
			self.panel(40, 690, 1840, 295),
			self.label("info", 60, 700, 1800, 40, 27, self.C_ACCENT, self.NOWRAP),
			self.label("data", 60, 745, 1800, 232, 27),
		)
		reviews = self.screen(
			self.panel(40, 115, 620, 870, name="listpanel"), self.listbox(55, 125, 590, 850, "showAlways"),
			self.panel(680, 115, 1200, 870, "card"),
			self.pixmap("cover", 705, 140, 150, 150),
			self.label("author", 880, 140, 980, 50, 36, self.C_ACCENT, self.NOWRAP),
			self.label("rating", 880, 195, 980, 44, 30, self.C_TEXT, self.NOWRAP),
			self.label("date", 880, 245, 980, 40, 27, self.C_DIM, self.NOWRAP),
			'<eLabel position="705,305" size="1150,1" backgroundColor="#00505860"/>',
			self.label("data", 705, 320, 1155, 650, 28),
			self.label("empty", 680, 400, 1200, 300, 34, self.C_DIM, 'halign="center" valign="center"'),
			keys=("red",),
		)
		trailers = self.screen(
			self.panel(40, 115, 760, 870), self.listbox(55, 125, 730, 850),
			self.panel(820, 115, 1060, 870, "card"),
			self.pixmap("cover", 840, 135, 1020, 574),
			self.panel(1302, 374, 96, 96, "play", name="play", z=2),
			self.label("name", 840, 725, 1020, 90, 32, self.C_ACCENT),
			self.label("meta", 840, 820, 1020, 40, 26, self.C_TEXT, self.NOWRAP),
			self.label("data", 840, 868, 1020, 110, 27, self.C_DIM),
			keys=("red", "green"),
		)
		thumbs = "\n\t".join(self.pixmap(f"thumb{x}", 60 + x * 202, 892, 178, 100, 1) for x in range(9))
		gallery = self.screen(
			self.panel(40, 115, 1840, 720),
			self.pixmap("cover", 50, 125, 1820, 700),
			self.label("info", 60, 842, 1800, 40, 26, self.C_TEXT, self.NOWRAP),
			# frame of the current thumbnail as four edges: a filled box shows through transparent logos
			f'<eLabel position="864,887" size="186,4" backgroundColor="{self.C_ACCENT}" zPosition="0"/>',
			f'<eLabel position="864,993" size="186,4" backgroundColor="{self.C_ACCENT}" zPosition="0"/>',
			f'<eLabel position="864,887" size="4,110" backgroundColor="{self.C_ACCENT}" zPosition="0"/>',
			f'<eLabel position="1046,887" size="4,110" backgroundColor="{self.C_ACCENT}" zPosition="0"/>',
			thumbs,
		)
		broadcasts = self.screen(
			self.panel(40, 115, 1080, 870), self.listbox(60, 125, 1040, 850),
			self.panel(1140, 115, 740, 870, "card"),
			self.pixmap("picon", 1160, 135, 220, 132),
			self.label("channel", 1400, 135, 460, 80, 32, self.C_ACCENT),
			self.label("time", 1400, 220, 460, 44, 27, extra=self.NOWRAP),
			self.label("name", 1160, 285, 700, 80, 30),
			'<eLabel position="1160,375" size="700,1" backgroundColor="#00505860"/>',
			self.label("data", 1160, 387, 700, 585, 27),
			keys=("red", "green", "yellow"),
		)
		about = self.screen(
			self.panel(40, 115, 1840, 870),
			self.label("description", 70, 135, 1780, 90, 32, self.C_ACCENT, 'valign="center"'),
			'<eLabel position="70,235" size="1780,1" backgroundColor="#00505860"/>',
			self.label("names", 70, 260, 430, 560, 29, self.C_DIM),
			self.label("values", 510, 260, 1340, 560, 29),
			'<eLabel position="70,840" size="1780,1" backgroundColor="#00505860"/>',
			self.label("notice", 70, 855, 1780, 115, 27, self.C_DIM, 'valign="center"'),
			keys=("red",),
		)
		return {
			"TmdbScreen": search,
			"TmdbScreenMovie": movie,
			"TmdbScreenCast": cast,
			"TmdbScreenPerson": person,
			"TmdbScreenSeason": season,
			"TmdbScreenReviews": reviews,
			"TmdbScreenTrailers": trailers,
			"TmdbScreenGallery": gallery,
			"TmdbScreenBroadcasts": broadcasts,
			"TmdbScreenAbout": about,
		}

	def getSkin(self, name):
		"""Skin XML scaled to the current OSD size, built (and its PNGs generated) once per OSD and font size."""
		pictures = self.buttonPictures()
		key = (name, self.updateScale(), self.textScale, self.backdropDim, tuple(pictures.items()))
		xml = self.cache.get(key)
		if xml is None:
			self.incomplete = False
			xml = self.rawSkins()[name].replace(self.CAST_STRIP, self.castStrip())
			for color in self.BUTTON_X:
				xml = xml.replace(f"<!-- key {color} -->", self.button(color, pictures.get(color)))
			xml = self.scaleSkin(xml)
			if not self.incomplete:  # else the next screen tries again
				self.cache[key] = xml
		return xml

	def listFonts(self):
		"""Font sizes of the first and second list line at the current scale."""
		return max(14, int(round(32 * self.fontFactor * self.textScale))), max(12, int(round(26 * self.fontFactor * self.textScale)))

	def itemHeight(self, twoLines=False):
		return self.px((82 if twoLines else 46) * self.textScale)


skinBuilder = SkinBuilder()
