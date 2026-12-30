

# <p align="center">tmdb Plugin for Enigma2 (E²)</p>

<p align="center">
  <a href="https://github.com/oe-alliance-plugins/tmdb"><img alt="Repository size" src="https://img.shields.io/github/repo-size/oe-alliance-plugins/tmdb.svg"></a>
  <a href="https://visitorbadge.io/status?path=https://github.com/oe-alliance-plugins/tmdb"><img alt="Views" src="https://api.visitorbadge.io/api/visitors?path=https://github.com/oe-alliance-plugins/tmdb&label=Views&countColor=blue&style=flat"></a>
  <a href="https://visitorbadge.io/status?path=https://github.com/oe-alliance-plugins/tmdb"><img alt="Visitors today" src="https://api.visitorbadge.io/api/daily?path=https://github.com/oe-alliance-plugins/tmdb&label=Visitors%20Today&countColor=blue&style=flat"></a>
</p>

---

### 📦 Overview

Shows information about movies and series from The Movie Database (TMDB).

**Key features**
- **Search:** movies and series by title, from the EPG, the movie list or by hand
- **Lists:** trending, current and upcoming movies, popular and best rated movies and series, popular people, own favourites; can be sorted and filtered; titles that are already recorded are marked
- **Discover:** movies and series by genre, streaming provider or free of charge, and the series that run on the channels of a bouquet
- **Broadcast dates:** when the title runs, from the EPG of the receiver, with picons and timers
- **Details:** cast and crew, age rating, streaming providers, reviews, collections, recommendations
- **Series:** seasons and episodes
- **Pictures and trailers:** gallery with posters and backdrops, trailers from YouTube and IMDb, YouTube optionally in 720p or 1080p
- **Recordings:** saves the cover, backdrop and description next to the recording, also as EIT file and for single episodes; any picture of the gallery and the logo can be saved, saved files can be deleted again
- **Subtitles:** opens the search of SubsSupport with title and year, if it is installed
- **Font size:** three sizes for the texts
- **Colour keys:** a skin can bring its own pictures: `key_red.png`, `key_green.png`, `key_yellow.png` and `key_blue.png` in the folder `tmdb` of the skin, for example `/etc/enigma2/MetrixHD/tmdb/key_red.png`

Package: `enigma2-plugin-extensions-tmdb`

---

<div align="center">
<table>
  <tr>
    <td><b>🏗️ Build</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/buildbot.yml"><img alt="Build" src="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/buildbot.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/compile.yml"><img alt="Compile" src="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/compile.yml/badge.svg"></a>
      <br>
      <a href="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/pylint.yml"><img alt="Lint" src="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/pylint.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/ruff.yml"><img alt="Ruff" src="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/ruff.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/autotag.yml"><img alt="Autotag" src="https://github.com/oe-alliance-plugins/tmdb/actions/workflows/autotag.yml/badge.svg"></a>
    </td>
  </tr>
  <tr>
    <td><b>🔍 Code quality</b></td>
    <td>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Quality Gate" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=alert_status"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Reliability" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=reliability_rating"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Security" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=security_rating"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Maintainability" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=sqale_rating"></a>
      <br>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Bugs" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=bugs"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Vulnerabilities" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=vulnerabilities"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Code smells" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=code_smells"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Duplicated lines" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=duplicated_lines_density"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="Lines of code" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_tmdb&metric=ncloc"></a>
    </td>
  </tr>
  <tr>
    <td><b>📦 Releases</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/tmdb/tags"><img alt="Latest version" src="https://img.shields.io/github/v/tag/oe-alliance-plugins/tmdb?label=Latest%20version&color=darkviolet"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/releases/latest"><img alt="Release date" src="https://img.shields.io/github/release-date/oe-alliance-plugins/tmdb?label=From&color=darkviolet"></a>
    </td>
  </tr>
  <tr>
    <td><b>📈 Activity</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/tmdb/commits"><img alt="Last commit" src="https://img.shields.io/github/last-commit/oe-alliance-plugins/tmdb"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/commits"><img alt="Commits per year" src="https://img.shields.io/github/commit-activity/y/oe-alliance-plugins/tmdb.svg?label=commits%2Fyear"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/commits"><img alt="Commits per month" src="https://img.shields.io/github/commit-activity/m/oe-alliance-plugins/tmdb.svg?label=commits%2Fmonth"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/graphs/contributors"><img alt="Contributors" src="https://img.shields.io/github/contributors/oe-alliance-plugins/tmdb?style=flat"></a>
    </td>
  </tr>
  <tr>
    <td><b>🤝 Community</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/tmdb/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/oe-alliance-plugins/tmdb?style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/forks"><img alt="Forks" src="https://img.shields.io/github/forks/oe-alliance-plugins/tmdb?style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/issues"><img alt="Issues" src="https://img.shields.io/github/issues/oe-alliance-plugins/tmdb?color=blue&style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/tmdb/pulls"><img alt="Pull requests welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat"></a>
    </td>
  </tr>
  <tr>
    <td><b>🧾 Project</b></td>
    <td>
      <a href="LICENSE.txt"><img alt="License GPLv3" src="https://img.shields.io/badge/License-GPLv3-blue.svg"></a>
      <img alt="Platform Enigma2" src="https://img.shields.io/badge/Platform-Enigma2-orange.svg">
      <a href="https://python.org"><img alt="Python 3" src="https://img.shields.io/badge/Python-3.x-darkviolet.svg?style=flat"></a>
    </td>
  </tr>
</table>
<a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_tmdb"><img alt="SonarQube Cloud" src="https://sonarcloud.io/images/project_badges/sonarcloud-light.svg"></a>
</div>

---

### 📜 License Information [![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

This is free software; you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation

This plugin is released under GPLv3. See [LICENSE](https://www.gnu.org/licenses/gpl-3.0.html#license-text) for full details.

<img width="120" height="58" alt="GPLv3_Logo svg" src="https://github.com/user-attachments/assets/67d32b0a-2a44-4fa9-a972-202daf28808e" />

---

### 🙏 Credits

**🧑‍💻 Maintainer**
- **schomi**

**Special thanks**
- All contributors and testers
- Open source community
- Enigma2 developers
- [The Movie Database (TMDB)](https://www.themoviedb.org) for the data and pictures, [tmdbsimple](https://github.com/celiao/tmdbsimple) for the access to it

---

### 🤝 Contributing & Contact

tmdb is created by users for users and we welcome every contribution. There are no highly paid developers. There are only users who have seen a problem and done their best to fix it. This means tmdb will always need the contributions of users like you. How can you get involved?

For questions or feedback, feel free and please open an issue or contribute with a Pull Request!

Pull requests are very welcome for:
- **Coding:** Developers can help by fixing a bug, adding new features, Integration improvements, Feature enhancements
- **Localization:** Translate into your native language.
- **Helping users:** Our support process relies on enthusiastic contributors like you to help others.

Your contribution is very welcome! Follow these steps:

1. 🍴 Fork this repository
2. 🔄 Create a branch for your feature
3. 💻 Make your changes
4. ✅ Commit using conventional messages
5. 📤 Push to your branch
6. 🔍 Open a Pull Request

Enjoy and help us improve it today. :)

### 🚨 Disclaimer

The project author is not responsible for how this software is used by others. It is not intended to be used for accessing or distributing copyrighted materials without authorization.
Users are solely responsible for determining the legality of their actions.

This repository has no control over the streams, links, or the legality of the content provided by the different hosts (including all mirror sites). It is the end user's responsibility to ensure the legal use of these streams, and we strongly recommend verifying that the content complies with all applicable laws, including copyright laws and regulations of your country's jurisdiction before use.

---

### 🤝 Contributing Details

For detailed contributing guidelines including testing procedures and AI policy, please see [CONTRIBUTING.md](https://github.com/oe-alliance-plugins/.github/blob/main/docs/CONTRIBUTING.md).

---

⭐️ If you find this plugin useful, please give it a star on GitHub!
Thanks! ❤️ 💞 💖 ❤️‍🔥 💗
