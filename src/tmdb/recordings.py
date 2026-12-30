# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - titles that are already recorded
# This plugin is free software, you are allowed to modify it
# (if you keep the license), but you are not allowed to distribute/
# publish it without source code (this version and your modifications).
#######################################################################
"""Which titles are already there as a recording or as a movie file: marks them in the lists."""

from os import walk
from os.path import basename, dirname, islink, join, splitext
from threading import Lock
from time import monotonic

from Components.config import config
from Components.UsageConfig import defaultMoviePath

from .tmdbdata import formatHelper, titleHelper


class Recordings:
	"""Index of the movie folders, built in a worker thread and kept for all screens."""
	MAX_AGE = 600  # seconds until the folders are read again
	MAX_TIME = 60  # a very slow network drive: what was found until then is used
	MAX_DEPTH = 5

	def __init__(self):
		self.lock = Lock()
		self.index = {}  # title key -> [file, ...]
		self.meta = {}  # path of a recording -> (title, description) of its .meta file, it does not change
		self.read = None  # monotonic time of the last scan

	def fresh(self):
		return self.read is not None and monotonic() - self.read < self.MAX_AGE

	@staticmethod
	def folders():
		"""The folders of the movie list. One inside of another one is not read twice."""
		movielist = getattr(config, "movielist", None)
		paths = [defaultMoviePath()]
		if movielist:
			paths += [movielist.last_videodir.value, *movielist.videodirs.value]
		paths = sorted({f"{x.rstrip('/')}/" for x in paths if x and x.rstrip("/")})
		return [x for x in paths if not any(x != y and x.startswith(y) for y in paths)]

	def update(self):
		"""Runs in a worker thread. A second screen waits here and finds the finished index."""
		with self.lock:
			if self.fresh():
				return
			end = monotonic() + self.MAX_TIME
			index = {}
			meta = {}
			for root in self.folders():
				for path, stem, folder in self.videos(root, end):
					meta[path] = self.meta.get(path) or self.readMeta(path)
					item = titleHelper.videoFacts(stem, basename(folder), basename(dirname(folder)), *meta[path])
					item["path"] = path
					for key in item["keys"]:
						index.setdefault(key, []).append(item)
			self.index, self.meta, self.read = index, meta, monotonic()

	def videos(self, root, end):
		"""-> (path, file name without extension, folder)"""
		depth = root.count("/") + self.MAX_DEPTH
		for folder, folders, names in walk(root):
			folders[:] = [x for x in folders if not x.startswith(".") and x.lower() != "trashcan" and not islink(join(folder, x))] if folder.count("/") < depth else []
			for name in names:
				if monotonic() > end:
					print(f"[TMDB] recordings: {root} takes too long, stopped in {folder}")
					return
				stem, ext = splitext(name)
				if ext.lower() in titleHelper.VIDEO_EXT and not name.startswith((".", "timeshift")):
					yield join(folder, name), stem, folder.rstrip("/")

	@staticmethod
	def readMeta(path):
		if not path.endswith(".ts"):
			return "", ""
		try:
			with open(f"{path}.meta", encoding="utf-8", errors="replace") as handle:
				lines = [handle.readline().strip() for x in range(3)]
			return lines[1], lines[2]
		except OSError:
			return "", ""

	def find(self, row, ignore=""):
		"""Path of the first recording of this list row, "" without one. ignore: the file the list was opened for"""
		names = formatHelper.unique([row["title"], row["otitle"]])
		for key in set().union(*(titleHelper.titleKeys(x) for x in names)):
			for item in self.index.get(key, ()):
				if item["path"] != ignore and titleHelper.videoIs(item, row["media"], row["year"], names):
					return item["path"]
		return ""


recordings = Recordings()
