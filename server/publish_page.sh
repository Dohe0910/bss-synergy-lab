#!/usr/bin/env bash
# Rebuilds the BSS Synergy Lab page from every battle played so far and pushes the results and the built page
# to GitHub. The web host (Cloudflare Pages) serves docs/ from this repository, so the web page updates itself after the push.
# Runs every day from bss-publish.timer (see install-publish.sh); safe to run by hand: server/publish_page.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.cargo/bin:$PATH"
# network steps are tried several times: a glitch on the connection must only delay the upload, never lose it
retry() { local i; for i in 1 2 3 4 5; do "$@" && return 0; echo "network step failed (try $i of 5); waiting 2 minutes"; sleep 120; done; return 1; }
echo "== $(date -Is) rebuilding the page"
analysis/run_all.sh
git config user.name  >/dev/null || git config user.name  "server0910"
git config user.email >/dev/null || git config user.email "server0910@users.noreply.github.com"
python3 tools/check_page.py
mkdir -p docs && cp site/preview.html docs/index.html && touch docs/.nojekyll
git add runs analysis site/index.html docs
if git diff --cached --quiet; then
  echo "nothing new to publish"
  # an earlier upload may have failed: push it now
  if [ -n "$(git log origin/main..HEAD --oneline 2>/dev/null)" ]; then retry git push -q && echo "pushed earlier changes"; fi
  exit 0
fi
n=$(wc -l < analysis/battles.jsonl)
git commit -q -m "Page data update: $n battles ($(date -u +%Y-%m-%d))"
retry git pull -q --rebase --autostash -X theirs || { echo "no connection: the update is saved here and goes up with the next run"; exit 0; }
retry git push -q || { echo "could not push: it goes up with the next run"; exit 0; }
echo "pushed: $n battles"
