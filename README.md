# BSS Synergy Lab

Foul Play, the open-source Pokémon Showdown AI, plays Pokémon Champions Battle Stadium Singles
(Regulation M-C) against itself with random teams. The results feed a team synergy model and the
BSS Synergy Lab web page. A second loop, **Bocaj**, is the self-improving version of the bot: it proposes
changes to Foul Play, tests each one against the current champion in a statistical gate, and keeps only
changes that win (see `selfimprove/README.md`).

## The web page

The page (`site/template.html`, built into `site/index.html`) has an overview, a Pokémon table, team synergy,
a team checker, a scouting tab (best partners, counters, matchups), sample battle logs and a method note.

- It is a single static file. `docs/index.html` is the copy that gets served (a full page with its character set declared, made from `site/preview.html`).
- Every day the server rebuilds it from all battles, checks it (`tools/check_page.py`) and pushes it.
  The web host then publishes the new version by itself. Nothing needs doing by hand.
- Two banner spaces (top and bottom) are built in. To show ads, put the ad code for each slot into the `ADS`
  object near the end of `site/template.html`, then run `server/refresh_page.sh` on the server.

### Which battles the page counts

The page holds **every battle played under the current rule set**, from every day and every bot version, and keeps adding
to them each night (the page lists how many battles each version played). It starts again from zero **only when the rules
change**. The current rules are in `data/ruleset.json`; every batch remembers the rules it was played under, so older
battles stay in `runs/` but are not counted once the rules change. To start a new rule set:

```
tools/new_ruleset.sh gen9championsbssregmd "Regulation M-D"      # a Showdown format id, and its short name
tools/update_sets.sh                                             # refresh the set pool from Smogon's statistics
```

then commit, push, and on the server `git pull && sudo systemctl restart bss-battles`. Until 500 battles exist under the
new rules the nightly update leaves the last page up. Battles for the page are played by Bocaj's current champion
(`--version champion` in `server/queue.txt`; the original is `gen0`).

**This happens by itself.** `server/rulewatch.sh` runs every night at 01:00 UTC (installed with `server/install-rulewatch.sh`).
It reads Pokémon Showdown's own format list, where past regulations are hidden with `searchShow: false`. When the current
Champions BSS regulation is newer than ours, it then asks the **public** Showdown server (`tools/public_formats.py`, which reads
the format list every visitor receives, with no login) whether that regulation can be searched for yet. New formats reach GitHub
before the public server, so it waits, and checks again the next night, until the public server offers it. If the public server
cannot be read it changes nothing and sends an alert. Once both agree it updates Showdown, plays a short trial, runs the two
commands below, pushes, and sends a phone alert through the free ntfy app. If any step fails it puts everything back and sends
an alert instead. `DRY=1 server/rulewatch.sh` only checks. To see what the public server offers right now:
`foul-play/venv/bin/python tools/public_formats.py --list`.

**Public-server watchdog.** `server/install-publicwatch.sh` installs `server/publicwatch.sh`, which asks the public Showdown
server once a day (17:00 UTC) which Champions BSS regulation it offers, keeps the last answer in `runs/publicwatch.state` (shown by
`server/status.sh` under "Public Showdown"), and sends a phone alert when the answer changes (a new regulation appears, or
the server stops offering one). It changes nothing else; the nightly switch above uses the same check.

**Daily Champions digest (free AI).** `server/install-champions-digest.sh` installs `tools/champions_digest.py`, which runs every
day at 08:10 UTC. It reads public pages about the current and the next regulation (`data/champions_sources.json`), and a free AI
(a DeepSeek, Gemini or Groq key in `~/.bss-keys`, added with `selfimprove/setkeys.sh`; the first that answers is used, DeepSeek
first because its balance is separate from the Gemini/Groq quotas Bocaj's loop uses) turns each page that changed into facts:
dates, new Pokémon, Megas, items, balance changes. Every name the AI reports must literally appear on the page or it is dropped.
It also lists Showdown's recent changes to the Champions engine (from `ps/`) and which new Pokémon have no sets in our pool.
Everything lands in `runs/champions/latest.md` (a dated `digest-<date>.md` when there is news) and a phone alert is sent only when
something is new. It only reports: it never changes the rule set, the sets or the battle queue.

Forms that play the same are shown as one Pokémon (`data/form_groups.json`, e.g. Squawkabilly Green/Blue and Yellow/White).

### Hosting (Cloudflare Pages, free)

The repository is private, so GitHub Pages is not used. Cloudflare Pages serves the `docs/` folder:

1. Cloudflare dashboard > Workers & Pages > Create > Pages > Connect to Git, and pick this repository.
2. Production branch `main`. Framework preset: None. Build command: leave empty. Build output directory: `docs`.
3. Save and Deploy. Every push to `main` that changes `docs/` redeploys the site.

## What is where

| Folder | What it does |
|---|---|
| `data/` | The set pool (`sets_regmc.json`, built from Smogon's monthly ladder statistics), the priority list `focus.txt`, and set change reports |
| `sim/` | Team builder (`make_teams.js`), per-Pokémon page data (`site_data.js`), team features shared with the page (`feat.js`, `team_features.js`) |
| `runner/` | `simulate.py`: plays batches of battles on the local Showdown server; resumes after restarts |
| `analysis/` | `run_all.sh` rebuilds everything: collects battles, fits the team synergy model, builds the page. `preview_check.py` compares Foul Play's team preview choices with real players' |
| `replays/` | Collects public Showdown replays and turns them into training data (decisions, team preview choices, revealed sets) |
| `selfimprove/` | Bocaj: the self-improvement loop, its runner, dashboard and services |
| `server/` | One-command setup for an Ubuntu server, background services, the battle queue, page publishing, status |
| `tools/` | Set rebuilding from new Smogon statistics; the page safety check; a stats converter for offline testing |
| `site/` | Page template; `index.html` is the built page |
| `docs/` | The copy of the page that the web host serves |
| `runs/` | Battle results, one folder per batch (kept in git; Showdown's raw logs are not) |

## Running it on a server

```
git clone <this repository> bss-synergy-lab && cd bss-synergy-lab
server/setup.sh          # once: installs everything and starts the background services
server/status.sh         # any time: what is running, how far each batch is
```

Batches are listed in `server/queue.txt` and played in order. Add a line to queue another batch.
After a reboot or power cut the services start by themselves and each batch carries on from where
it stopped. New Showdown replays are collected every day at 03:17.

Page publishing from the server needs a GitHub deploy key with write access: `server/deploykey.sh`, add the
key on GitHub, then `server/deploykey.sh finish` and `server/install-publish.sh` (a timer: every day at
02:00 UTC). `server/publish_page.sh` does the same thing on demand; `server/refresh_page.sh` only rebuilds the
page after a template change.

To rebuild the sets when Smogon publishes a new month: `tools/update_sets.sh`.

## Pinned versions

Pokémon Showdown `1ce9b34f`, Foul Play `8f541f8` (plus `server/foulplay_local.patch`: local login,
graceful offline data loading, a Mega sampling fix), poke-engine `f7b147f1` built with the `bss` feature.

Pokémon and related names belong to Nintendo, Game Freak and The Pokémon Company. This is a fan research project,
not affiliated with or endorsed by them.

## Bocaj on the real Showdown

`server/install-live.sh` sets Bocaj's current champion up to play on the real Pokémon Showdown from this server, one game at a
time. It asks for the bot account's name and password (kept only in `server/live.env`, never in GitHub) and installs the
`bss-live` service without starting it; start it with `sudo systemctl start bss-live`. It accepts challenges in the current
format, so anyone can challenge the account directly. A Showdown admin confirmed (2026-12-03) that a bot that only accepts
challenges does not need to be registered. **Searching the ladder is different:** it needs staff registration first (type `/ht`
on Showdown), and players must opt in to play bots, so never set `LIVE_MODE=search_ladder` in `server/live.env` before that.
It restarts every night and after a season switch, so it always plays the newest champion under the current rules.

Bocaj AI is registered with Showdown staff as a bot (DaWoblefet, 2026-12-03). `server/live-mode.sh ladder` makes it also search the
ladder; `server/live-mode.sh challenges` goes back to challenges only. Players must tick "Allow matching into bots on the ladder"
to be matched with it.

### What Bocaj says in private messages

Three texts, each in its own file in `server/` (one single message each; an empty file switches that message off; the files are read
again for every message, so after a `git pull` new words are used at once, with no restart):

| File | When | What happens |
|---|---|---|
| `live-greeting.txt` | a player sends the bot a private message while it is free | the bot answers with this text |
| `live-busy.txt` | a player challenges it, or writes to it, while it is in a battle | the challenge is turned down (`/reject`, so nothing stays hanging) and the player gets this text, once per battle |
| `live-back.txt` | the battle is over and the bot waits for challenges again | everybody who was told "busy" and is still online (checked with `/cmd userdetails`) gets this text |

The bot never writes first: it only answers a message or challenge sent to it. It never answers other commands (invites, server
notices), greets each player at most once an hour (the "I'm back" counts as the greeting), and sends at most 30 of these messages in
an hour (`server/live_greet.py`). In `ladder` mode the bot is never "busy" (it does not wait for challenges). The texts name the
format to challenge, so check them whenever `server/live-format.sh` changes the format. Player names are held in memory only, for the
rules above; they are never printed or written to disk. If Showdown refuses a message (for example its internet-provider chat
restriction), `journalctl -u bss-live` says so without any name.

### What the live bot records

Every live battle is written to `selfimprove/live-games/` on the server (never to GitHub): `<room>.log` holds the battle as Showdown
sent it plus each choice the bot made, and `<room>.decisions.txt` holds the bot's own reasoning lines. **No names are stored:** the
opponent's username is replaced with "Opponent" before anything is written, and chat, spectator joins and leaves, and html/raw
lines are dropped. Only the bot's own name is kept. `python3 tools/live_report.py` turns the recordings into `REPORT.md` (wins,
losses, and which opposing Pokémon show up most in lost games). `server/live_bot.py` wraps Foul Play's `run.py` to do this.
The server's normal system journal (what `journalctl -u bss-live` shows) is Foul Play's own console output and is not filtered.

## Games of the best players (ladder leaderboard)

`replays/collect_leaderboard.py` reads the ladder's top list (`pokemonshowdown.com/ladder/<format>.json`), asks the replay site
for each of the top 100 players' newest public replays in that format, and saves the games they really played. It runs inside the
daily replay job (`server/collect_replays.sh`, 03:17) for our current rule set and, when different, the format the public server has
open. Only games a player chose to upload as a public replay can be found; a top player who never uploads gives nothing.

**Names are removed before anything is saved:** both players become "Player 1" and "Player 2", and chat, spectator joins and
leaves, and html/raw lines are dropped (`replays/anonymise.py`). Each game is tagged `"source": "leaderboard"` and a
`rank_bucket` (the best rank of the players in it: 10, 25, 50, 100 ...), never a name. Player names are used only to ask the replay
site and are never written to disk or to the log. It stops with a clear message if the replay search ever stops filtering by player
(the API changed), instead of saving other people's games. `server/status.sh` shows the totals; `LB_PAGES=3 server/collect_replays.sh`
goes further back in each player's history once (a backfill).

## When the server has no internet for a while

`server/offline.sh on 2026-12-07` stops everything that needs the internet, so nothing fails, retries or piles up: Bocaj on the real
Showdown (`bss-live`) and its nightly restart, the self-improvement loop (`bss-improve`, which needs the free AI services), page
publishing, the rule watcher, the public Showdown watchdog, the Champions digest and the replay collector. They are stopped **and**
disabled, so a power cut does not start them again. The local Showdown and the self-play battles keep running (they are all local),
and so does `bss-netwatch`, which brings the connection back when it returns. Everything comes back **by itself** on the given date
at 06:00 UTC (a real systemd timer that survives a reboot); `server/offline.sh off` does it at once, and `server/offline.sh` shows
the state (`server/status.sh` too). What was running is remembered in `runs/offline.state`, so only that is switched back on. It refuses
to start while the rule watcher or the publisher is in the middle of a job. Run it **before** the connection goes away: there is no way
in once the server is offline.

