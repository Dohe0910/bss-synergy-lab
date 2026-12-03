#!/usr/bin/env bash
# Sets up Bocaj to play on the real Pokémon Showdown from this server. It asks for the bot account's name and password
# (typed here, kept only in server/live.env on this machine, never sent to GitHub), installs the service, and does NOT
# start it. A bot that only accepts challenges needs no registration (a Showdown admin, DaWoblefet, confirmed this on 2026-12-03);
# a bot that searches the ladder must be registered with staff first (type /ht on Showdown). Never set LIVE_MODE=search_ladder before that.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
chmod +x "$ROOT/server/live.sh" "$ROOT/tools/make_live_teams.sh"
if [ ! -f "$ROOT/server/live.env" ]; then
  read -r -p "Showdown account name of the bot: " U
  read -r -s -p "Its password (not shown): " P; echo
  umask 077
  printf '# accept_challenge = plays whoever challenges it. NEVER use search_ladder unless Showdown staff have registered the bot.\nLIVE_USER=%q\nLIVE_PASS=%q\nLIVE_MODE=accept_challenge\n' "$U" "$P" > "$ROOT/server/live.env"
fi
chmod 600 "$ROOT/server/live.env"
SC=$(command -v systemctl)
sudo tee /etc/systemd/system/bss-live.service >/dev/null <<UNIT
[Unit]
Description=Bocaj on the real Pokemon Showdown (accepts challenges)
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$ROOT
ExecStart=$ROOT/server/live.sh
Restart=always
RestartSec=60
Nice=0

[Install]
WantedBy=multi-user.target
UNIT
sudo tee /etc/systemd/system/bss-live-restart.service >/dev/null <<UNIT
[Unit]
Description=Restart Bocaj live so it picks up the newest champion and rules
[Service]
Type=oneshot
ExecStart=$SC try-restart bss-live
UNIT
sudo tee /etc/systemd/system/bss-live-restart.timer >/dev/null <<UNIT
[Unit]
Description=Restart Bocaj live every day
[Timer]
OnCalendar=*-*-* 02:30:00 UTC
[Install]
WantedBy=timers.target
UNIT
sudo tee /etc/sudoers.d/bss-live >/dev/null <<S
$USER ALL=(root) NOPASSWD: $SC try-restart bss-live, $SC restart bss-live
S
sudo chmod 440 /etc/sudoers.d/bss-live
sudo systemctl daemon-reload
sudo systemctl enable bss-live >/dev/null 2>&1
sudo systemctl enable --now bss-live-restart.timer >/dev/null 2>&1
echo
echo "Installed, not started yet."
echo "A bot that only accepts challenges needs no registration with Showdown staff."
echo "Start it:        sudo systemctl start bss-live"
echo "Watch it:        journalctl -u bss-live -f"
