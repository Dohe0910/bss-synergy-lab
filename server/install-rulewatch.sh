#!/usr/bin/env bash
# Installs the daily rule-set watcher (server/rulewatch.sh) at 01:00 UTC (03:00 in South Africa), before the page rebuild.
# Also: lets the watcher pause/restart the battle services without a password, and sets up phone alerts:
# install the free "ntfy" app on your phone and subscribe to the topic this prints.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
chmod +x "$ROOT/server/rulewatch.sh" "$ROOT/tools/current_bss.py" "$ROOT/tools/new_ruleset.sh" "$ROOT/tools/update_sets.sh"
[ -s "$ROOT/server/.ntfy_topic" ] || echo "bocaj-$(head -c 8 /dev/urandom | od -An -tx1 | tr -d ' \n')" > "$ROOT/server/.ntfy_topic"
SC=$(command -v systemctl)
sudo tee /etc/sudoers.d/bss-rulewatch >/dev/null <<S
$USER ALL=(root) NOPASSWD: $SC stop bss-battles, $SC start bss-battles, $SC restart bss-showdown
S
sudo chmod 440 /etc/sudoers.d/bss-rulewatch
sudo visudo -cf /etc/sudoers.d/bss-rulewatch >/dev/null
sudo tee /etc/systemd/system/bss-rulewatch.service >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab: switch to a new Champions BSS regulation when Showdown has one
After=network-online.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$ROOT
ExecStart=/bin/sh -c '$ROOT/server/rulewatch.sh >> $ROOT/runs/rulewatch.out 2>&1'
UNIT
sudo tee /etc/systemd/system/bss-rulewatch.timer >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab rule-set check every day

[Timer]
OnCalendar=*-*-* 01:00:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-rulewatch.timer
T=$(cat "$ROOT/server/.ntfy_topic")
curl -fsS -m 20 -H "Title: Bocaj rule watcher" -d "Alerts are working. You will get a message here when a new season starts." "https://ntfy.sh/$T" >/dev/null && echo "Test alert sent."
echo
echo "Phone alerts: install the ntfy app, tap +, and subscribe to this topic:"
echo "    $T"
echo
systemctl list-timers bss-rulewatch.timer --no-pager | head -2
echo "Check now without changing anything:  DRY=1 server/rulewatch.sh"
