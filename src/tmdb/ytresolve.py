#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#######################################################################
# TMDB plugin - YouTube stream resolver, run as a separate process:
#   python3 ytresolve.py https://www.youtube.com/watch?v=KEY
# prints one JSON line {"url": ..., "user_agent": ...} on stdout (exit code 0)
# or the error on stderr (exit code 1). The stream is signed for the player
# client that resolved it, so the player must send the same User-Agent.
#
# Running yt-dlp outside enigma2 keeps the GUI responsive (no GIL
# contention) and gives its memory back to the box when it ends.
# JavaScript runtimes are disabled: on receivers the QuickJS/deno solver
# is often killed for lack of memory (returncode -9) and then no format is
# left. The player clients below do not need the JavaScript player.
#######################################################################
import json
import os
import sys
from contextlib import suppress
from importlib.util import find_spec

FORMATS = "b[height<=1080][protocol^=http]/b[height<=1080]/b/best"
CLIENT_ATTEMPTS = (["android_vr"], ["visionos"], ["ios"], None)


def log(text):
	sys.stderr.write(f"{text}\n")


def stream_url(info):
	"""-> {"url", "user_agent"} of a single (audio+video) stream, or None."""
	if not info:
		return None
	candidates = [info] + list(reversed(info.get("requested_formats") or []))
	for fmt in candidates:
		if fmt.get("url") and fmt.get("acodec") != "none" and fmt.get("vcodec") != "none":
			headers = fmt.get("http_headers") or info.get("http_headers") or {}
			return {"url": fmt["url"], "user_agent": headers.get("User-Agent", "")}
	return None


def with_yt_dlp(url):
	from yt_dlp import YoutubeDL
	last_error = None
	for clients in CLIENT_ATTEMPTS:
		params = {"format": FORMATS, "quiet": True, "no_warnings": True, "noplaylist": True,
			"cachedir": False, "socket_timeout": 15, "js_runtimes": {}}
		if clients:
			params["extractor_args"] = {"youtube": {"player_client": clients}}
		try:
			with YoutubeDL(params) as ydl:
				found = stream_url(ydl.extract_info(url, download=False))
		except Exception as err:  # try the next client
			last_error = err
			log(f"client {clients or 'default'}: {err}")
			continue
		if found:
			return found
	raise RuntimeError(str(last_error or "no playable format"))


def with_youtube_dl(url):
	from youtube_dl import YoutubeDL
	ydl = YoutubeDL({"format": "best", "quiet": True, "noplaylist": True})
	found = stream_url(ydl.extract_info(url, download=False))
	if not found:
		raise RuntimeError("no playable format")
	return found


def main(argv):
	if len(argv) < 2:
		log("usage: ytresolve.py URL")
		return 2
	with suppress(OSError):  # not allowed: run at normal priority
		os.nice(10)
	try:  # youtube_dl only when yt-dlp is not installed: a broken yt-dlp shows its own error
		found = with_yt_dlp(argv[1]) if find_spec("yt_dlp") else with_youtube_dl(argv[1])
	except Exception as err:
		log(f"ERROR: {err}")
		return 1
	sys.stdout.write(json.dumps(found) + "\n")
	return 0


if __name__ == "__main__":
	sys.exit(main(sys.argv))
