# BSS Synergy Lab

Foul Play, the open-source Pokémon Showdown AI, plays Pokémon Champions Battle Stadium Singles
(Regulation M-C) against itself with random teams. The results feed a team synergy model and the
BSS Synergy Lab page.

## What is where

| Folder | What it does |
|---|---|
| `data/` | The set pool (`sets_regmc.json`, built from Smogon's monthly ladder statistics), the priority list `focus.txt`, and set change reports |
| `sim/` | Team builder (`make_teams.js`), per-Pokémon page data (`site_data.js`), team features shared with the page (`feat.js`, `team_features.js`) |
| `runner/` | `simulate.py`: plays batches of battles on the local Showdown server; resumes after restarts |
| `analysis/` | `run_all.sh` rebuilds everything: collects battles, fits the team synergy model, builds the page. `preview_check.py` compares Foul Play's team preview choices with real players' |
| `replays/` | Collects public Showdown replays and turns them into training data (decisions, team preview choices, revealed sets) |
| `server/` | One-command setup for an Ubuntu server, background services, the battle queue, status |
| `tools/` | Set rebuilding from new Smogon statistics; a stats converter for offline testing |
| `site/` | Page template; `index.html` is the built page |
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

To rebuild the sets when Smogon publishes a new month: `tools/update_sets.sh`.

## Pinned versions

Pokémon Showdown `1ce9b34f`, Foul Play `8f541f8` (plus `server/foulplay_local.patch`: local login,
graceful offline data loading, a Mega sampling fix), poke-engine `f7b147f1` built with the `bss` feature.
