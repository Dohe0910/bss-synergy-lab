#!/usr/bin/env bash
# Quick page refresh: rebuilds only the page (site/index.html) from the template and the data already
# analysed, then pushes it. Use after the template changes (new layout, banners). Takes seconds.
#   server/refresh_page.sh
set -euo pipefail
cd "$(dirname "$0")/.."
git pull -q --rebase --autostash -X theirs
PY=${PY:-foul-play/venv/bin/python}
$PY analysis/build_site.py
python3 tools/check_page.py
mkdir -p docs && cp site/preview.html docs/index.html && touch docs/.nojekyll
git config user.name  >/dev/null || git config user.name  "server0910"
git config user.email >/dev/null || git config user.email "server0910@users.noreply.github.com"
git add site/index.html docs
if git diff --cached --quiet; then echo "page already up to date"; exit 0; fi
git commit -q -m "Page refresh ($(date -u +%Y-%m-%d))"
git pull -q --rebase --autostash -X theirs
git push -q
echo "pushed the refreshed page"
