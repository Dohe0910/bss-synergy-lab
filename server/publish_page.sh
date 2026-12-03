#!/usr/bin/env bash
# Rebuilds the BSS Synergy Lab page from every battle played so far and pushes the results and the built page
# to GitHub. The web host (Cloudflare Pages) serves docs/ from this repository, so the web page updates itself after the push.
# Runs every 3 days from bss-publish.timer (see install-publish.sh); safe to run by hand: server/publish_page.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"
echo "== $(date -Is) rebuilding the page"
analysis/run_all.sh
git config user.name  >/dev/null || git config user.name  "server0910"
git config user.email >/dev/null || git config user.email "server0910@users.noreply.github.com"
python3 tools/check_page.py
mkdir -p docs && cp site/index.html docs/index.html && touch docs/.nojekyll
git add runs analysis site/index.html docs
if git diff --cached --quiet; then
  echo "nothing new to publish"; exit 0
fi
n=$(wc -l < analysis/battles.jsonl)
git commit -q -m "Page data update: $n battles ($(date -u +%Y-%m-%d))"
git pull -q --rebase --autostash -X theirs
git push -q
echo "pushed: $n battles"
