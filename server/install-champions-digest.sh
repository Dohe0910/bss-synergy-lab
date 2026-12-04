#!/usr/bin/env bash
# Installs the daily Champions digest (server/champions-digest.sh) at 08:10 UTC (10:10 in South Africa) and runs it once now.
# It reads public pages about the current and next regulation, lets a free AI (DeepSeek, Gemini or Groq key from ~/.bss-keys)
# turn changed pages into facts, and sends a phone alert (your ntfy topic) when something is new. It only reports.
# Add or change the AI keys with selfimprove/setkeys.sh. Safe to run again.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
chmod +x "$ROOT/server/champions-digest.sh" "$ROOT/tools/champions_digest.py"
mkdir -p "$ROOT/runs"
if ! grep -qE "^(DEEPSEEK|GEMINI|GROQ)_API_KEY=" "$HOME/.bss-keys" 2>/dev/null; then
  echo "No AI key found in ~/.bss-keys. Run selfimprove/setkeys.sh first (a DeepSeek, Gemini or Groq key), then run this again."
  exit 1
fi
sudo tee /etc/systemd/system/bss-champions.service >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab: daily Pokemon Champions digest (free AI reads the new data)
After=network-online.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$ROOT
ExecStart=/bin/sh -c '$ROOT/server/champions-digest.sh >> $ROOT/runs/champions.out 2>&1'
UNIT
sudo tee /etc/systemd/system/bss-champions.timer >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab Champions digest every day

[Timer]
OnCalendar=*-*-* 08:10:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-champions.timer
sudo systemctl restart bss-champions.timer
echo "First digest now (a minute or two)..."
sudo systemctl start bss-champions.service || true
echo
tail -n 12 "$ROOT/runs/champions.out" 2>/dev/null || true
echo
echo "Result: $("$ROOT/tools/champions_digest.py" --show)"
echo "Read everything it found:  less $ROOT/runs/champions/latest.md"
