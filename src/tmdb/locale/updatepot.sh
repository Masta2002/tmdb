#!/bin/bash
# Script to generate po files outside of the normal build process
#
# Pre-requisite:
# The following tools must be installed on your system and accessible from path
# gawk, find, xgettext, sed, python, msguniq, msgmerge, msgattrib, msgfmt, msginit
#
# Run this script from within the po folder.
#
# Author: Pr2 for OpenPLi Team, jbleyel
# Version: 2.1
#
localgsed="sed"
findoptions=()

#
# Script only runs with GNU sed: on Mac OSX it is called gsed.
#
if [[ "$OSTYPE" == "darwin"* ]]; then
	printf "Script running on Mac OSX [%s]\n" "$OSTYPE"
	findoptions=(-s -X)
	localgsed="gsed"
fi
if ! "$localgsed" --version 2> /dev/null | grep -q "GNU"; then
	printf "GNU sed not found as [%s], please install it first.\n" "$localgsed"
	exit 1
fi

python_cmd=""
if command -v python > /dev/null 2>&1; then
	python_cmd="python"
elif command -v python3 > /dev/null 2>&1; then
	python_cmd="python3"
else
	printf "python not found on this system, please install it first or ensure that it is in the PATH variable.\n"
	exit 1
fi

if ! command -v xgettext > /dev/null 2>&1; then
	printf "xgettext not found on this system, please install it first or ensure that it is in the PATH variable.\n"
	exit 1
fi

#
# Extract the plugin language domain from __init__.py or plugin.py
#
PLUGIN_DOMAIN=$(grep -r "PluginLanguageDomain\s*=" .. | head -1 | "$localgsed" "s/.*PluginLanguageDomain\s*=\s*['\"]\\([^'\"]*\\)['\"].*/\\1/")

if [[ -z "$PLUGIN_DOMAIN" ]]; then
	printf "Error: Could not find PluginLanguageDomain in __init__.py or plugin.py\n"
	exit 1
fi
printf "Using plugin domain: %s\n" "$PLUGIN_DOMAIN"

# Create backup of existing pot file if it exists
if [[ -f "${PLUGIN_DOMAIN}.pot" ]]; then
	cp -- "${PLUGIN_DOMAIN}.pot" "${PLUGIN_DOMAIN}.pot.bak"
	printf "Backup created: %s.pot.bak\n" "$PLUGIN_DOMAIN"
fi

printf "Getting list of languages\n"
languages=()
for po in ./*.po; do
	[[ -e "$po" ]] || continue
	name=$(basename -- "$po")
	languages+=("${name%.po}")
done

printf "Creating temporary file %s-py.pot\n" "$PLUGIN_DOMAIN"
find "${findoptions[@]}" .. -name "*.py" -exec xgettext --no-wrap -L Python --from-code=UTF-8 -kpgettext:1c,2 --add-comments="TRANSLATORS:" -d "$PLUGIN_DOMAIN" --package-name="$PLUGIN_DOMAIN" -s -o "${PLUGIN_DOMAIN}-py.pot" {} \+
"$localgsed" --in-place "${PLUGIN_DOMAIN}-py.pot" --expression=s/CHARSET/UTF-8/

printf "Creating temporary file %s-xml.pot\n" "$PLUGIN_DOMAIN"
find "${findoptions[@]}" .. -name "*.xml" -exec "$python_cmd" xml2po.py {} \+ > "${PLUGIN_DOMAIN}-xml.pot"

printf "Merging pot files to create: %s.pot\n" "$PLUGIN_DOMAIN"
cat -- "${PLUGIN_DOMAIN}-py.pot" "${PLUGIN_DOMAIN}-xml.pot" | msguniq -s --no-wrap -o "${PLUGIN_DOMAIN}.pot" -
printf "remove temp pot files\n"
rm -f -- "${PLUGIN_DOMAIN}-py.pot" "${PLUGIN_DOMAIN}-xml.pot"

# Check if only POT-Creation-Date changed
if [[ -f "${PLUGIN_DOMAIN}.pot.bak" ]]; then
	grep -v "^\"POT-Creation-Date:" "${PLUGIN_DOMAIN}.pot" > "${PLUGIN_DOMAIN}.pot.tmp1"
	grep -v "^\"POT-Creation-Date:" "${PLUGIN_DOMAIN}.pot.bak" > "${PLUGIN_DOMAIN}.pot.tmp2"

	if diff -q "${PLUGIN_DOMAIN}.pot.tmp1" "${PLUGIN_DOMAIN}.pot.tmp2" > /dev/null; then
		printf "No content changes detected (only POT-Creation-Date changed), restoring backup\n"
		mv -- "${PLUGIN_DOMAIN}.pot.bak" "${PLUGIN_DOMAIN}.pot"
	else
		printf "Content changes detected, keeping new pot file\n"
		rm -f -- "${PLUGIN_DOMAIN}.pot.bak"
		for lang in "${languages[@]}"; do
			if [[ -f "./${lang}.po" ]]; then
				printf "Updating existing translation file %s.po\n" "$lang"
				msgmerge --backup=none --no-wrap -s -U "./${lang}.po" "${PLUGIN_DOMAIN}.pot" && touch -- "./${lang}.po"
				msgattrib --no-wrap --no-obsolete "./${lang}.po" -o "./${lang}.po"
			else
				printf "New file created: %s.po, please add it to github before commit\n" "$lang"
				msginit -l "$lang" -o "./${lang}.po" -i "${PLUGIN_DOMAIN}.pot" --no-translator
			fi
		done
	fi
	rm -f -- "${PLUGIN_DOMAIN}.pot.tmp1" "${PLUGIN_DOMAIN}.pot.tmp2"
fi

printf "pot update from script finished!\n"
