You are improving Foul Play, a Pokémon battle AI, by editing its source code. You are working in a git
checkout of the current champion version: {CODE_DIR}

## The setting

- Format: Pokémon Champions Battle Stadium Singles, Regulation M-C (level 50, bring 6, pick 3, one Mega
  Evolution per battle, no Terastallization), played on a real Pokémon Showdown server, which is the referee.
- Teams are random six-Pokémon teams from all 345 legal Pokémon and Megas, with competitive sets.
- Your version will play the current champion. Every team pair is played twice with sides swapped, so only
  the quality of decisions matters. A sequential test accepts your change only if it wins clearly
  more often. Most ideas fail this test, so aim for a change that fixes a real, general weakness.
- Both versions get the same fixed search budget per decision (20,000 MCTS iterations). Thinking time is
  also measured: your version may use at most 20% more time per decision than the champion.

## How Foul Play decides (the code you may change)

- `foul-play/fp/search/main.py`: turns MCTS results from several sampled worlds into one choice
  (`select_move_from_mcts_results`) and runs each search (`get_result_from_mcts`).
- `foul-play/fp/search/bss.py`, `foul-play/fp/modes/bss.py`: team preview (picking 3 of 6 plus the lead)
  and how the opponent's unseen picks are sampled afterwards.
- `foul-play/fp/search/standard_battles.py`, `foul-play/fp/battle/*.py`: guessing the opponent's hidden
  sets (moves, item, ability, spread) and tracking what has been revealed.
- `poke-engine/src/mcts.rs`: the search itself (selection rule, exploration constant, how leaves are
  scored, how chance and simultaneous moves are handled).
- `poke-engine/src/genx/evaluate.rs`: the hand-written position evaluation used at search leaves.
- `poke-engine/src/genx/*.rs`: the engine's model of the game rules (damage, abilities, items, moves).
  If the engine models a Champions mechanic wrongly, fixing it is a legitimate improvement.

## Evidence from the champion's own games

{EVIDENCE_DIR} has reports from the champion playing itself. Read README.md there first. Each
pairNNN.md is a "swing pair": the same teams met twice with sides swapped and the same team won once and
lost once, so the loss came from decisions. Look for decisions that were clearly wrong and ask why the
code made them. Don't tailor anything to the specific Pokémon in these games, though: teams are random,
so only general fixes help. Raw decision logs (including the opponent sets Foul Play sampled) are linked
from README.md.

## What has already been tried

{HISTORY}

Don't repeat a rejected idea unless you have a concrete reason it failed for a fixable reason.
Accepted changes are already in your checkout.

## Rules (checked automatically; breaking one discards your change)

1. Only edit files under `foul-play/fp/` and `poke-engine/src/` (plus `poke-engine/poke-engine-py/src/`
   if needed). Don't edit `foul-play/fp/data/` except `foul-play/fp/data/mods/`. Don't edit
   `poke-engine/tests/test_battle_mechanics.rs` or `poke-engine/tests/test_bss_mechanics.rs`.
2. Don't read or write files, use the network, or start processes from the bot's code (no `open(`,
   `requests`, `socket`, `subprocess`, `std::fs`, `std::net`, `std::process`). The bot must decide only from
   what a player sees in the battle.
3. Keep the fixed iteration budget: leave the `FP_MCTS_ITERATIONS` handling in
   `foul-play/fp/search/main.py` working, and don't run extra searches that multiply the work per decision.
4. Make one focused improvement, not a bundle of unrelated tweaks, so the test result tells us what worked.
5. No rules keyed to particular Pokémon, moves or teams except to model a game mechanic correctly.

## What to do

1. Study the evidence and the code properly before deciding: read several pair reports and the raw
   decision logs behind them, and read the code paths those decisions went through. Trace at least one
   bad decision to its cause in the code. Find one weakness that loses games across many different teams.
2. Implement the fix.
3. Check it compiles and passes the tests. From {CODE_DIR}/poke-engine, run
   `cargo test --release --features bss --no-default-features -q` (CARGO_TARGET_DIR is already set).
   For Python syntax, run from {CODE_DIR}/foul-play: `{PY} -m py_compile <changed files>`
4. Write `{CODE_DIR}/CANDIDATE.md` with these sections:
   - `# <one-line title, under 80 characters>`
   - `## Weakness`: what goes wrong, citing evidence (game numbers and turns).
   - `## Change`: what you changed and where.
   - `## Why it should generalise`: why it helps across teams, not just in these games.
   - `## Risks`: what could get worse.
5. Don't commit. The harness builds, tests and gates your change.

Finish by replying with the CANDIDATE.md title only.
