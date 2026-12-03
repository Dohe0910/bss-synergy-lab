# Bocaj: self-improvement log

Bocaj's current champion: **cand02** (generation 2).

| # | Change | Result | Elo vs champion (95% CI) | Games | Think time cand/champ (s) |
|---|---|---|---|---|---|
| 1 | Pick the top-visited move instead of sampling among near-best moves | ACCEPTED | +31 (+7 to +54) | 662 | 0.1153/0.1138 |
| 2 | Pick the brought three from 1v1 matchups, not from a 60x60 preview search | ACCEPTED | +42 (+13 to +72) | 435 | 0.1173/0.1163 |
| 3 | Sample four opponent worlds per decision, splitting the same budget | rejected | -12 (-38 to +15) | 483 | 0.1142/0.1115 |
| 4 | Team preview 1v1 matchups: let setup, recovery and status openers count | rejected | -43 (-86 to -0) | 196 | 0.1114/0.1105 |

## Iteration 1: Pick the top-visited move instead of sampling among near-best moves

Outcome: ACCEPTED. 

# Pick the top-visited move instead of sampling among near-best moves

## Weakness
`select_move_from_mcts_results` kept every move within 75% of the best aggregated visit share and sampled randomly among them. In the evidence games this plays options the search itself ranked lower (e.g. pair001 game 2 turn 3: closecombat chosen at 26% share over flareblitz at 29%), throwing away search signal.

## Change
In `foul-play/fp/search/main.py`, the final choice is now the move with the highest aggregated visit share; the random draw is removed.

## Why it should generalise
Every decision in every game goes through this selection. Both sides get identical search, so removing sampling noise among near-ties gives better expected play against a non-exploiting opponent, independent of team.

## Risks
Deterministic play is more predictable to an opponent that models it, and in simultaneous-move situations mixing can matter; against the self-play champion this is unlikely to be exploited.

```
CANDIDATE.md                | 13 +++++++++++++
 foul-play/fp/search/main.py |  5 +++--
 2 files changed, 16 insertions(+), 2 deletions(-)
```

## Iteration 2: Pick the brought three from 1v1 matchups, not from a 60x60 preview search

Outcome: ACCEPTED. 

# Pick the brought three from 1v1 matchups, not from a 60x60 preview search

## Weakness
Team preview chooses which 3 of 6 to bring with the normal MCTS over a 60x60 root (20 trios x 3 leads per side). Each root pair gets very few visits, so the search tells the leads apart but not the two reserves. Every trio ends up with about 2.3–2.5% of visits and avg_score around 0.5 (g23_a log: "2.435%, 2.405%, 2.397%..."; Team Preview Affinities all ≈ 1.0). The brought trio is effectively random.

Evidence from the swing pairs: in 52 of the 60 team appearances in swing pairs, the same team brought a different trio in the two mirrored games, and the result followed the trio in pairs 15, 40, 42, 43 and 44 (g30/31, g80/81, g84/85, g86/87, g88/89). Examples: g25 brought two Grass/Fighting mons into Mega Espathra and benched Empoleon; g27 brought Baxcalibur, Avalugg and Steelix, all weak to Fighting, into Mega Medicham and benched Slowbro, the mon that won the mirrored game; g84 brought Lopunny, which had no attacking move; g30 left out Mimikyu, the only answer to a +2 Polteageist.

## Change
- `poke-engine/src/genx/team_preview.rs` (new, exported from `genx/mod.rs`): `team_preview_matchups(state)` plays out every 1v1 between our six and the opponent's six using the engine's own turn generation (`generate_instructions_from_move_pair`), with a greedy expected-damage move policy, up to 10 turns, most-likely branch. It returns, for each of our Pokémon (without and with Mega Evolution) against each opposing Pokémon, 0.5 + 0.5·(own HP% − opposing HP%) at the end. It uses only information the bot already holds. It costs about 1 ms per call.
- `poke-engine/poke-engine-py/src/lib.rs`: exposes `team_preview_matchups` to Python.
- `foul-play/fp/search/bss.py`: after the existing team-preview search, the matrices from the sampled opposing worlds are averaged. Each of the 20 trios is scored per opposing Pokémon as 0.5·(best answer in the trio) + 0.5·(trio average), averaged over the six opponents. At most one trio member gets its Mega matchups (one Mega per battle). The best trio is chosen. The lead is the trio member with the highest lead share in the existing search's visits. The opponent-affinity computation that drives later sampling is unchanged. If the binding is unavailable (ImportError) the original search choice is used.

## Why it should generalise
Every game starts with this decision, and every team pair has six Pokémon to choose from. Type and stat matchups across the whole opposing roster are the information a human uses at preview, and the current search discards them. The matchup simulation uses the engine's damage, ability, item and Mega code, so it covers any team without Pokémon-specific rules. Using the best answer per opposing Pokémon rewards trios without a hole, which covers the cases of benched answers and shared weaknesses seen above. The search still picks the lead.

## Risks
- The greedy 1v1 ignores switching, setup, hazards, and status moves, so it undervalues support and setup Pokémon and Pokémon that are only good in combination. The 0.5/0.5 best-answer/average blend is a guess and untuned.
- The opposing sets are sampled, so a wrong sampled item or Mega changes the matrix. Averaging over the sampled worlds mitigates this.
- Opponent Mega choice is assumed (it always Megas when able), which slightly overrates opposing Mega Pokémon.
- Extra time is about 0.2 s per game at team preview only (measured end to end including sampling), well inside the 20% decision-time allowance, and does not touch the in-battle search or the iteration budget.

```
CANDIDATE.md                          |  17 ++-
 foul-play/fp/search/bss.py            | 113 ++++++++++++++++++-
 poke-engine/poke-engine-py/src/lib.rs |   9 ++
 poke-engine/src/genx/mod.rs           |   1 +
 poke-engine/src/genx/team_preview.rs  | 199 ++++++++++++++++++++++++++++++++++
 5 files changed, 332 insertions(+), 7 deletions(-)
```

## Iteration 3: Sample four opponent worlds per decision, splitting the same budget

Outcome: rejected. SPRT H0: not clearly stronger

# Sample four opponent worlds per decision, splitting the same budget

## Weakness
After team preview the bot samples a single opponent world per decision (`search_params` returns `parallelism` = 1 battle, so one world gets all 20,000 iterations). That one world fixes which three Pokémon the opponent brought, their unrevealed moves, item, ability and spread. The whole decision then rests on that one guess, and the guess is redrawn every turn, so play flips with the draw.

Evidence in the swing pairs:
- Pair 5, game 10 turn 2: the sampled Morpeko held Focus Sash (it actually held Life Orb), so the bot chose Will-O-Wisp with Camerupt at 100% vs a Morpeko that Aura Wheel had just put at 90%. In game 11 the same position was played with Earthquake, which KO'd Morpeko.
- Pair 2, game 4 turns 6-9: the sampled Polteageist item changed from turn to turn (Mental Herb → None; Squawkabilly Lum Berry / Focus Sash / Life Orb), and each turn's search was built on a different guess.

Decisions from one sample are high-variance: a move that is best against the sampled set can be a blunder against the real one.

## Change
- `foul-play/fp/modes/bss.py`: new `WORLDS_PER_SEARCH = 4` and `BSSMode.search_split()` (4 after team preview, 1 during preview). `search_params` now returns `parallelism * 4` worlds and divides `search_time_ms` by the split.
- `foul-play/fp/modes/base.py`: default `search_split` returning 1, so other modes are unchanged.
- `foul-play/fp/search/main.py`: `get_result_from_mcts` takes `budget_split` and divides `FP_MCTS_ITERATIONS` by it (floor 1000). `find_best_move` passes the split.

The existing aggregation in `select_move_from_mcts_results` already sums each move's visit share over worlds weighted by `sample_chance` (1/num_battles), then plays the top-visited move. Total iterations per decision stay at 20,000 (4 × 5,000).

## Why it should generalise
Every battle has hidden information, whatever the team: unrevealed moves, items (Sash, Life Orb, Scarf, Choice), abilities, spreads, and which three the opponent brought. Averaging root visits over several sampled worlds picks the move that is good across the plausible opponents instead of one drawn at random. This is standard determinization practice for imperfect-information search. The model-sampling code is unchanged, so only the number of worlds changes, and the effect should appear in many positions in all games.

Cost: I benchmarked on a synthetic BSS state. Sampling is about 1 ms per world and state conversion under 1 ms. Search time is about 60 ms at 1×20k, and about 51-60 ms at 4×5k (smaller trees are no slower). That adds roughly 3-5 ms to a decision of about 80 ms, well under the 20% limit.

## Risks
- Each world gets a shallower search (5,000 iterations rather than 20,000), which could hurt in positions that need deep lookahead. This matters most when the opponent's information is already fully known and the extra worlds add no information.
- If wall-clock overhead in the real harness is larger than in my benchmark (e.g. a slow `deepcopy` of a large Battle), four samples could approach the 20% time limit.
- Averaging visits across worlds can favour a hedging move over a sharp one that is best in the most likely world.

```
CANDIDATE.md                | 29 ++++++++++++++++++-----------
 foul-play/fp/modes/base.py  |  4 ++++
 foul-play/fp/modes/bss.py   | 18 +++++++++++++++---
 foul-play/fp/search/main.py |  7 ++++++-
 4 files changed, 43 insertions(+), 15 deletions(-)
```

## Iteration 4: Team preview 1v1 matchups: let setup, recovery and status openers count

Outcome: rejected. SPRT H0: not clearly stronger

# Team preview 1v1 matchups: let setup, recovery and status openers count

## Weakness
The brought three are chosen from `team_preview_matchups`, which plays every 1v1 with a purely greedy
most-damage policy. That policy never uses a non-damaging move: if no damaging move is available it takes
whichever move is listed first. So any Pokémon whose value comes from Swords Dance / Calm Mind / Nasty Plot,
Recover / Roost, Toxic / Will-O-Wisp / Thunder Wave is rated as if it were a plain attacker with the same
attacks, and its matchups come out wrong in both directions. The same wrong ratings feed the opponent's
modelled picks.

The evidence games are full of these Pokémon doing exactly what the preview simulation cannot represent:
- pair042 game 85: Scizor-Mega alternates Swords Dance and Roost for turns 8-24 while winning the 1v1 race.
- pair040: Garganacl uses Recover at turns 7, 9, 10-15.
- pair005: Alcremie uses Calm Mind and Draining Kiss on turns 6-20.
- pair003: Altaria-Mega and Dragonite-Mega trade Roosts.

Pokémon like these are scored by what they would do as pure attackers, so the trio picked at team preview
under-weights or over-weights them. I could not measure the size of the effect from the logs; it is an
inference from how the matrix is built.

## Change
`poke-engine/src/genx/team_preview.rs` only (the Python binding and `bss.py` are unchanged).
- The greedy policy is split into `candidate_moves` / `choose_greedy_move`; turn play and scoring are
  factored into `play_turn`, `play_greedy`, `outcome`.
- New `choose_move`: each side starts from its greedy attack. For every non-damaging move it plays that
  move now (against the opponent's greedy move), lets both sides attack greedily for the rest of the 10
  turns on the most likely branch, and compares the final HP difference (`lookahead_value`). A status
  move replaces the greedy attack only if it ends at least `LOOKAHEAD_MARGIN` (0.02) better.
- `simulate_one_vs_one` uses `choose_move` for both sides each turn. Output format, mega handling and
  the matrix layout are unchanged.
- Three unit tests: a wall that outheals a weak attacker recovers instead of attacking, a winning
  attacker keeps attacking, and the wall's 1v1 outcome is not a loss.
- Cost: at most about 10 ms per `team_preview_matchups` call in a synthetic worst case (every Pokémon
  with 2-3 status moves), about 4-5 ms with none. It runs once per sampled world, once per game, so it
  adds well under 20% to mean time per decision.

## Why it should generalise
Every game starts with this choice, and the trio chosen affects every later turn. Many of the 345 legal
Pokémon carry a recovery, setup or status move, so random teams routinely contain them. The change
adds no Pokémon- or move-specific rule: it uses the engine's own move categories and turn generation. For
all-attack Pokémon it changes nothing, because the lookahead only considers non-damaging alternatives and
the margin has to be beaten. The previous iteration's gain came from replacing noise with 1v1
matchups, and this makes those matchups more faithful to what the Pokémon actually do.

## Risks
- The 1v1 model is still crude. It uses one most-likely branch, no switching and no hazards, and the
  opponent is assumed to attack greedily while we look ahead. Stall and setup Pokémon may now be
  over-rated if the 10-turn horizon flatters them (a long Roost loop looks like a held draw).
- Matchup values change for status users on both sides of the matrix, so the chosen trio changes in
  teams with such Pokémon. If the old attack-only ratings happened to be a better proxy for how these
  Pokémon really perform in the search, this could cost strength.
- The lead is still picked from the near-flat 60x60 search visits (about 2.0-2.35% per option); this change
  does not touch it.
- I did not run games. The checks done were the full `cargo test --release --features bss
  --no-default-features` run and a hand-built six-Pokémon matrix, where the recovery and setup Pokémon (Garganacl, Alcremie, Scizor) rated higher on average; matchups
  against them moved for the attackers too.

```
CANDIDATE.md                         |  58 +++++++--
 poke-engine/src/genx/team_preview.rs | 239 ++++++++++++++++++++++++++++++-----
 2 files changed, 252 insertions(+), 45 deletions(-)
```
