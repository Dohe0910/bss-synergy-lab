# Bocaj: the Foul Play self-improvement AI (free)

Foul Play, an open-source Pokémon Showdown battle AI, plays itself on your own Pokémon Showdown
server and improves its own source code. A free coding agent studies the games Foul Play lost through
its own play and edits the code that decides moves and team preview. Each edit is kept only if the new
version clearly beats the previous one on random teams. Everything here is free: the Showdown server,
Foul Play, its Rust engine, the team data, and the code-writing agent.

Format: Pokémon Champions Battle Stadium Singles, Regulation M-C (level 50, bring 6, pick 3,
one Mega Evolution per battle). Foul Play plays singles only.

## How a round works

1. **Study.** The current champion plays itself: 80 random team pairs, each played twice with the
   sides swapped, with full decision logs.
2. **Diagnose.** "Swing pairs" become readable reports. In a swing pair the same teams met twice and
   each team won once, so play, not the team, decided the result. Each report shows both games turn
   by turn, with every decision and the alternatives the search considered.
3. **Propose.** The coding agent reads the reports and the source, finds one general weakness in how
   Foul Play decides, and edits the code to fix it. It can change Foul Play's Python (move choice, team
   preview, guessing hidden sets) and its Rust engine (search, position evaluation, game rules).
   Fixes keyed to particular Pokémon are not allowed: teams are random, so only general fixes help.
4. **Check.** These run automatically. A failing change goes back to the agent for repair, up to twice.
   - Only decision code may change. Data, the harness and the engine's mechanics tests are protected.
   - No file, network or process access may be added to the bot. It decides only from what a player sees.
   - The fixed search budget (20,000 iterations per decision) must stay.
   - The engine must compile and pass its 884 mechanics tests. No new Foul Play test failures are allowed.
   - A 16-game test match must run without crashes.
5. **Gate.** The candidate plays the champion on fresh random teams under a sequential probability
   ratio test (the method chess engines use to accept patches): H0 no better, H1 20 Elo better,
   α 5%, β 10%, up to 700 team pairs. It is accepted only if clearly stronger and at most 20% slower
   per decision. Accepted code is merged into `bot/` (tagged `genN`) and becomes the new champion.

Every match is fair: random teams from all 345 legal Pokémon and Megas, every team pair played from
both sides, each bot sees only its own team (plus the opponent's six at preview), and both get the
same search budget.

## Results so far

| # | Change | Result | Elo vs champion |
|---|---|---|---|
| 1 | Pick the top-visited move instead of sampling among near-best moves | accepted | +31 (+7 to +54) |
| 2 | Pick the brought three from 1v1 matchups, not a 60x60 preview search | accepted | +42 (+13 to +72) |
| 3 | Sample four opponent worlds per decision, splitting the same budget | rejected | −12 |
| 4 | Team preview 1v1 matchups: let setup, recovery and status openers count | rejected | −43 |

Checked on 300 fresh team pairs (600 games), the current champion beats the original Foul Play in 63%
of games: +93 Elo (95% range +66 to +120), with the same thinking time per decision.

These four were written by Claude (paid). The loop now uses free agents and resumes at round 5, with
change 2 as the champion. Full write-ups are in `runs/evolve/LOG.md`.

## Setup (once)

You need git, Node.js 20+, Python 3.11+ and Rust (<https://rustup.rs>), on Linux, macOS, or Windows
through WSL. Then:

```bash
./setup.sh                 # add --with-aider to use a local model (see below)
agents/node_modules/.bin/gemini   # sign in once: "Sign in with Google", finish in the browser, then /quit
./selftest.sh              # checks the whole loop without using any quota (about 10 minutes)
```

## Running

```bash
./run.sh --iterations 20
```

Leave it running; it can take hours. Each round took 20–40 minutes on the 2-core machine used to build this,
mostly games. It is safe to stop at any time (Ctrl-C) and run the same command again: it resumes.
To run it in the background: `nohup ./run.sh --iterations 50 > /dev/null 2>&1 &`.
Progress: `runs/evolve/evolve.out` (live) and `runs/evolve/LOG.md` (each attempt and its result).
More game workers speed it up on bigger machines: `--workers 4`.

## Choosing the free agent

| Agent | Cost | What you need | Notes |
|---|---|---|---|
| **Gemini CLI** (default) | free | a Google account | Google's open-source coding agent. Free personal-account quota: 1,000 requests a day. Each step the agent takes is one request; expect roughly 30–150 per round, so several rounds fit in a day. Explores the code, builds and tests by itself. |
| **Aider + Ollama** | free, fully offline | a strong computer | Your own model; nothing leaves your machine. `--with-aider` at setup. |
| **Aider + free API key** | free tier | a free API key | e.g. a Gemini API key from Google AI Studio (Flash models are free with daily limits). |

Gemini CLI with a free API key instead of a Google sign-in: `export GEMINI_API_KEY=...` before `./run.sh`
(free keys get Flash models only and fewer requests a day). To pick a model: `--agent-model gemini-3.5-flash`.

**Local model with Ollama** (install from <https://ollama.com>):

```bash
OLLAMA_CONTEXT_LENGTH=65536 ollama serve &      # a long context matters: the evidence and code are large
ollama pull qwen3-coder:30b                       # 24 GB graphics card; or devstral:24b (16 GB), gpt-oss:20b (16 GB RAM)
./run.sh --iterations 20 --agent aider --agent-model ollama_chat/qwen3-coder:30b --evidence-chars 25000
```

Aider works in two steps because it can't explore on its own: first the model reads a summary of the
evidence and an index of the decision code, and names the weakness and up to four files; then it edits
those files. Lower `--evidence-chars` for models with a short context.

**Aider with a free API key**: `export GEMINI_API_KEY=...` then
`./run.sh --agent aider --agent-model gemini/gemini-3.5-flash`.

Smaller local models write weaker changes, so more of them will be rejected. The gate guarantees
that bad changes are thrown away, not that good ones will be found quickly.

**Quotas.** When a free quota runs out, the loop waits an hour and continues (`--wait-on-quota 60`;
use `0` to stop instead). If the agent can't sign in or isn't installed, the loop stops and says so;
fix it and run the same command again.

**Privacy.** Free cloud tiers (Gemini) may use what you send to improve Google's products. What is
sent is Foul Play's open-source code and battle logs. For complete privacy use Ollama.

## Battle simulator and team synergy

The same machinery doubles as a simulator: Foul Play plays Foul Play on random Champions teams, and the
battles are mined for team synergy (how well six Pokémon fit together, beyond how strong each is alone).

```bash
# Showdown server must be running on port 8000: (cd ps && node pokemon-showdown start --no-security 8000 &)
venv/bin/python runner/simulate.py --batch b01 --pairs 1000 --seed 101   # 2,000 battles, about 90 minutes on 2 cores
venv/bin/python runner/simulate.py --batch b02 --pairs 1000 --seed 202   # more batches add up; resumable
venv/bin/python analysis/team_synergy.py       # fits the model, writes analysis/team_report.json
venv/bin/python analysis/build_dashboard.py    # writes dashboard/index.html (open it in a browser)
```

`--version cand02` is the current champion (default); `--version gen0` is the original Foul Play.
Pair synergy has been removed; see the Method tab of the dashboard for how team synergy is computed.

## Files

| Path | What it is |
|---|---|
| `bot/` | Git repo of the bot: `foul-play/` (Python) and `poke-engine/` (Rust). `main` is the champion lineage; tags `gen0`, `gen1`, … mark accepted versions; branches `candNN` keep every attempt. |
| `runner/evolve.py` | The self-improvement loop (`--help` lists every option). |
| `runner/agents.py` | The code-writing agents (Gemini CLI, Aider, and Claude, which is paid and off by default). |
| `runner/arena.py` | Matches between versions, with the SPRT gate. |
| `runner/bot.py` | One Foul Play process on the local server. |
| `runner/diagnose.py` | Turns decision and battle logs into evidence reports. |
| `runner/proposer_prompt.md` | The agent's instructions. |
| `runs/evolve/` | `LOG.md` (history), `state.json` (loop state), per-round games, evidence and agent logs. |
| `sim/` | Random team generator (Smogon research sets, ladder usage stats, Showdown's generator). |
| `shared_data/` | Opponent-knowledge data (usage stats, common sets), shared by all versions and not editable. |
| `tests/` | Stand-in model servers used by `selftest.sh`. |

Compare any two versions head to head:
`venv/bin/python runner/arena.py runs/check --a gen0 --b gen2 --pairs 300 --seed 123`
(start the server first: `cd ps && node pokemon-showdown start --no-security 8000 &`).

## Limits

- The ideas come from the agent; the games are the judge. A weaker free model finds fewer improvements.
- The gate is statistical: about 1 in 20 changes that are no better could still pass. Comparing the
  latest version with `gen0` now and then confirms the cumulative gain.
- Improvement is measured against earlier versions of the same bot, not against human players.
