#!/usr/bin/env bash
# Offline mode: for when the server has no internet for a while (for example the phone that gives it internet is switched off for a
# weekend). It stops everything that needs the internet, so nothing fails, retries or piles up, and starts it again afterwards.
#   server/offline.sh on 2026-12-07    stop it all now; everything comes back BY ITSELF on that date at 06:00 UTC (08:00 in South Africa)
#   server/offline.sh on               same, but you switch it back on yourself
#   server/offline.sh off              switch everything back on now (also what the automatic date runs)
#   server/offline.sh                  show the state
# Stopped: Bocaj on the real Showdown (bss-live) and its nightly restart, the self-improvement loop (needs the free AI services),
#          and the daily jobs that fetch from or push to the internet: page publishing, the rule watcher, the public Showdown watchdog,
#          the Champions digest and the replay collector.
# Keeps running: the local Showdown and the self-play battles (all local) and bss-netwatch, which brings the connection back when
#          the phone is back. Units are stopped AND disabled, so even a power cut over the weekend does not start them again.
# What was running is written to runs/offline.state; "off" puts back exactly that.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
STATE=runs/offline.state
UNIT_DIR=${UNIT_DIR:-/etc/systemd/system}
UNITS="bss-live.service bss-live-restart.timer bss-improve.service bss-publish.timer bss-rulewatch.timer bss-publicwatch.timer bss-champions.timer bss-replays.timer"
NOT_NOW="bss-rulewatch.service bss-publish.service"       # a job like this must not be cut off in the middle (a half-done switch)

is_root() { [ "$(id -u)" = 0 ]; }
SC() { if is_root; then systemctl "$@"; else sudo systemctl "$@"; fi; }
exists() { systemctl cat "$1" >/dev/null 2>&1; }
running() { case "$(systemctl show -p ActiveState --value "$1" 2>/dev/null || true)" in active|activating|reloading) return 0 ;; *) return 1 ;; esac; }

show() {
  if [ -f "$STATE" ]; then
    IFS=$'\t' read -r _ since until_ < "$STATE"
    echo "OFFLINE MODE since $since. Back on: ${until_:--} (or run: server/offline.sh off)"
    echo "stopped: $(awk -F'\t' 'NR>1{printf "%s ", $1}' "$STATE")"
    echo "still running: local Showdown, self-play battles, network watcher"
  else
    echo "normal (nothing is switched off)"
  fi
}

on() {
  [ ! -f "$STATE" ] || { echo "Already in offline mode."; show; exit 0; }
  local until_="" want="${1:-}"
  if [ -n "$want" ]; then
    [[ "$want" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "the date must look like 2026-12-07"; exit 1; }
    local ts; ts=$(date -u -d "$want 06:00:00 UTC" +%s 2>/dev/null) || { echo "not a real date: $want"; exit 1; }
    [ "$ts" -gt "$(date +%s)" ] || { echo "that date is already past; use a later one"; exit 1; }
    until_="$want 06:00 UTC"
  fi
  local s
  for s in $NOT_NOW; do
    if running "$s"; then echo "$s is running right now and must not be cut off. Try again in a few minutes."; exit 1; fi
  done
  is_root || sudo -v                                        # one password prompt, up front
  mkdir -p runs
  local tmp; tmp=$(mktemp)
  printf 'offline\t%s\t%s\n' "$(date -u '+%Y-%m-%d %H:%M UTC')" "${until_:--}" > "$tmp"
  local u en act
  for u in $UNITS; do
    exists "$u" || continue
    en=$(systemctl is-enabled "$u" 2>/dev/null || true); act=$(systemctl is-active "$u" 2>/dev/null || true)
    if [ "$en" = enabled ] || [ "$act" = active ]; then printf '%s\t%s\t%s\n' "$u" "$en" "$act" >> "$tmp"; fi   # only what is on now
  done
  mv "$tmp" "$STATE"                                        # written BEFORE anything is stopped: "off" can always undo it
  tail -n +2 "$STATE" | while IFS=$'\t' read -r u en act; do
    SC disable --now "$u" >/dev/null 2>&1 || SC stop "$u" >/dev/null 2>&1 || true
  done
  if [ -n "$until_" ]; then
    printf '[Unit]\nDescription=Bocaj: end offline mode\n[Service]\nType=oneshot\nWorkingDirectory=%s\nExecStart=%s/server/offline.sh off\n' "$ROOT" "$ROOT" \
      | if is_root; then tee "$UNIT_DIR/bss-offline-resume.service" >/dev/null; else sudo tee "$UNIT_DIR/bss-offline-resume.service" >/dev/null; fi
    printf '[Unit]\nDescription=Bocaj: end offline mode on the chosen date\n[Timer]\nOnCalendar=%s 06:00:00 UTC\nPersistent=true\n[Install]\nWantedBy=timers.target\n' "$want" \
      | if is_root; then tee "$UNIT_DIR/bss-offline-resume.timer" >/dev/null; else sudo tee "$UNIT_DIR/bss-offline-resume.timer" >/dev/null; fi
    SC daemon-reload
    SC enable --now bss-offline-resume.timer >/dev/null 2>&1
  fi
  echo "Offline mode is ON. Switched off:"; tail -n +2 "$STATE" | cut -f1 | sed 's/^/  /'
  echo "Still running: the local Showdown and the self-play battles, and the network watcher."
  if [ -n "$until_" ]; then echo "Everything comes back by itself on $until_."; else echo "Switch it back on with: server/offline.sh off"; fi
}

off() {
  [ -f "$STATE" ] || { echo "Not in offline mode: nothing to switch on."; exit 0; }
  if exists bss-offline-resume.timer || [ -f "$UNIT_DIR/bss-offline-resume.timer" ]; then
    SC disable bss-offline-resume.timer >/dev/null 2>&1 || true
    SC stop bss-offline-resume.timer >/dev/null 2>&1 || true
    if is_root; then rm -f "$UNIT_DIR"/bss-offline-resume.timer "$UNIT_DIR"/bss-offline-resume.service
    else sudo rm -f "$UNIT_DIR"/bss-offline-resume.timer "$UNIT_DIR"/bss-offline-resume.service; fi
    SC daemon-reload
  fi
  is_root || sudo -v
  local u en act
  tail -n +2 "$STATE" | while IFS=$'\t' read -r u en act; do
    [ "$en" = enabled ] && SC enable "$u" >/dev/null 2>&1 || true
    [ "$act" = active ] && SC start "$u" >/dev/null 2>&1 || true
    echo "  back on: $u"
  done
  rm -f "$STATE"
  echo "Offline mode is OFF."
}

case "${1:-}" in
  on) on "${2:-}" ;;
  off) off ;;
  "") show ;;
  *) echo "use: server/offline.sh on [2026-12-07] | off"; exit 1 ;;
esac
