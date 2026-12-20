#!/bin/sh
echo ""

cd "$(dirname "$0")/../src/tmdb/locale" || exit 1
./updatepot.sh
cd - > /dev/null || exit 1

git add -u
git add -- ./*
git commit -m "PO/POT update"

echo "PO Update Done!"
echo ""
