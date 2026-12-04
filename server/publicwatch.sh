#!/usr/bin/env bash
# Watchdog for the PUBLIC Pokémon Showdown server (installed by server/install-publicwatch.sh, runs once a day at 17:00 UTC = 19:00 in South Africa).
# It asks the server which Champions BSS regulation players can search for right now (tools/public_formats.py, no login),
# writes the answer down, and sends a phone alert (free ntfy app) the moment the answer changes, for example when the server
# starts offering a new regulation. It changes nothing else. The nightly switch (server/rulewatch.sh, 03:00 in South
# Africa) uses the same check and only moves to a new regulation once the public server offers it.
#   server/publicwatch.sh           check now
#   server/publicwatch.sh --show    one line: what the public server offered at the last check
set -uo pipefail
cd "$(dirname "$0")/.."
STATE=runs/publicwatch.state      # kind <TAB> format id <TAB> short name <TAB> since <TAB> last checked ("-" = empty)
stamp() { date -u '+%Y-%m-%d %H:%M UTC'; }
log() { echo "$(stamp) $*"; }
notify() {
  log "ALERT: $*"
  local t; t=$(cat server/.ntfy_topic 2>/dev/null || true)
  [ -n "$t" ] && curl -fsS -m 20 -H "Title: Bocaj Showdown watchdog" -d "$*" "https://ntfy.sh/$t" >/dev/null 2>&1 || true
}
describe() {   # kind id short
  case "$1" in
    OK)   echo "offers $3 ($2)" ;;
    NONE) echo "lists no Champions BSS format for search" ;;
    *)    echo "lists several Champions BSS formats ($2)" ;;
  esac
}
if [ "${1:-}" = --show ]; then
  if [ -f "$STATE" ]; then
    IFS=$'\t' read -r k i s since checked < "$STATE"
    echo "$(describe "$k" "$i" "$s"), since $since, checked $checked"
  else
    echo "not checked yet"
  fi
  exit 0
fi

mkdir -p runs
PY=foul-play/venv/bin/python; [ -x "$PY" ] || PY=python3
if ! out=$("$PY" tools/public_formats.py ${PUBFMT_FILE:+--file "$PUBFMT_FILE"} 2>runs/publicwatch.err); then
  if [ ! -f runs/publicwatch.failing ]; then   # say it once per streak, not every day
    log "could not read the public Showdown server: $(tail -1 runs/publicwatch.err)"
    touch runs/publicwatch.failing
  fi
  exit 0
fi
if [ -f runs/publicwatch.failing ]; then rm -f runs/publicwatch.failing; log "the public Showdown server can be read again"; fi

IFS=$'\t' read -r kind id short <<<"$out"
id=${id:--}; short=${short:--}
pk=""; pi=""; ps_=""; psince=""
[ -f "$STATE" ] && IFS=$'\t' read -r pk pi ps_ psince _ < "$STATE"
now=$(stamp)
if [ "$kind" = "$pk" ] && [ "$id" = "$pi" ]; then
  since=$psince                                   # nothing changed
else
  since=$now
  CUR=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])" 2>/dev/null || echo "?")
  if [ -z "$pk" ]; then
    notify "Watchdog started. The public Showdown server $(describe "$kind" "$id" "$short") right now. We play $CUR."
  elif [ "$kind" = OK ] && [ "$id" != "$CUR" ]; then
    notify "The public Showdown server now offers $short ($id). We play $CUR. The nightly switch at 03:00 tonight moves us over."
  elif [ "$kind" = OK ]; then
    notify "The public Showdown server offers our rules, $short ($id)."
  else
    notify "The public Showdown server now $(describe "$kind" "$id" "$short"). It used to: $(describe "$pk" "$pi" "$ps_"). We play $CUR."
  fi
fi
printf '%s\t%s\t%s\t%s\t%s\n' "$kind" "$id" "$short" "$since" "$now" > "$STATE"
