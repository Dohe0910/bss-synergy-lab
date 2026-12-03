#!/usr/bin/env bash
# Gives this server its own key for the GitHub repo: it can pull (also after the repo is made private) and push
# the page updates (server/publish_page.sh).
#   step 1:  server/deploykey.sh          makes the key and prints its public half
#   step 2:  add that line on GitHub (Settings > Deploy keys), with 'Allow write access' ticked
#   step 3:  server/deploykey.sh finish   switches this copy to the key and tests a pull
set -e
KEY=$HOME/.ssh/bss_deploy
mkdir -p "$HOME/.ssh"; chmod 700 "$HOME/.ssh"
if [ "${1:-}" != finish ]; then
  [ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N "" -C "bss-server0910" -f "$KEY"
  echo
  echo "Copy this whole line:"
  echo
  cat "$KEY.pub"
  echo
  echo "On GitHub: repository bss-synergy-lab > Settings > Deploy keys > Add deploy key."
  echo "Paste the line, TICK 'Allow write access' (the server pushes the page updates), press Add key."
  echo "Then run:  server/deploykey.sh finish"
  exit 0
fi
if ! grep -q "Host github-bss" "$HOME/.ssh/config" 2>/dev/null; then
  cat >> "$HOME/.ssh/config" <<CFG

Host github-bss
  HostName ssh.github.com
  Port 443
  User git
  IdentityFile $KEY
  IdentitiesOnly yes
  StrictHostKeyChecking accept-new
CFG
  chmod 600 "$HOME/.ssh/config"
fi
cd "$(dirname "$0")/.."
git remote set-url origin git@github-bss:Dohe0910/bss-synergy-lab.git
git fetch && git push --dry-run -q && echo "OK: pull and push work with the deploy key. You can make the repository private."
