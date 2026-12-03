#!/usr/bin/env bash
# Rebuilds the BSS Synergy Lab page from every battle played so far and pushes the results and the built page
# to GitHub. A scheduled task in the cloud then republishes site/index.html to the page's link.
# Runs every 3 days from bss-publish.timer (see install-publish.sh); safe to run by hand: server/publish_page.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"
echo "== $(date -Is) rebuilding the page"
analysis/run_all.sh
git config user.name  >/dev/null || git config user.name  "server0910"
git config user.email >/dev/null || git config user.email "server0910@users.noreply.github.com"
git add runs analysis site/index.html
if git diff --cached --quiet; then
  echo "nothing new to publish"; exit 0
fi
n=$(wc -l < analysis/battles.jsonl)
git commit -q -m "Page data update: $n battles ($(date -u +%Y-%m-%d))"
git pull -q --rebase
git push -q
echo "pushed: $n battles"
