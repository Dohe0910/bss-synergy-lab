// Writes Foul Play's opponent-knowledge cache files from our team generator.
// Every team in self-play comes from assembleTeam(), so we sample many generated teams and
// record exactly how often each set, spread, item, ability, moveset and teammate appears.
// That is the "meta knowledge" Foul Play uses to guess the opponent's hidden sets.
'use strict';
const fs = require('fs');
const path = require('path');
const {buildPool, assembleTeam, sampleSpecies, dex, FORMAT} = require('./sets');

const N = +(process.argv[2] || 200000);
const FP = process.argv[3] || path.join(__dirname, '..', '..', 'foul-play');
const id = s => dex.toID(s);

// deterministic RNG (mulberry32)
function rng(seed) {
  return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

const {pool} = buildPool();
const r = rng(20261001);
const chaos = {}; // keyed by display name; megas keyed by Mega forme (as Smogon's stats do)
const fullSets = {}; // normalized species -> set string -> count
const movesets = {}; // normalized species -> "m1|m2|m3|m4" -> count
const bump = (o, k, by = 1) => { o[k] = (o[k] || 0) + by; };

for (let t = 0; t < N; t++) {
  const entries = sampleSpecies(r, pool);
  const {team} = assembleTeam(pool, entries);
  const keys = team.map((set, i) => entries[i]); // roster entry name (Mega forme for stone holders)
  team.forEach((set, i) => {
    const key = keys[i];
    const c = chaos[key] = chaos[key] || {'Raw count': 0, Abilities: {}, Items: {}, Spreads: {}, Moves: {}, Teammates: {},
      'Tera Types': {nothing: 0}, 'Checks and Counters': {}};
    c['Raw count']++;
    c['Tera Types'].nothing++;
    bump(c.Abilities, id(set.ability));
    bump(c.Items, id(set.item) || 'nothing');
    const ev = ['hp', 'atk', 'def', 'spa', 'spd', 'spe'].map(k => set.evs[k] || 0).join('/');
    bump(c.Spreads, `${set.nature}:${ev}`);
    for (const m of set.moves) bump(c.Moves, id(m));
    keys.forEach((other, j) => { if (j !== i) bump(c.Teammates, other); });

    const moves = set.moves.map(id).sort();
    const setString = `|${id(set.ability)}|${id(set.item) || 'none'}|${id(set.nature)}|${ev.replace(/\//g, ',')}|${moves.join('|')}`;
    // store under the species shown at team preview and, for Megas, the Mega forme too
    const names = new Set([id(set.species), id(key)]);
    for (const n of names) {
      fullSets[n] = fullSets[n] || {}; bump(fullSets[n], setString);
      movesets[n] = movesets[n] || {}; bump(movesets[n], moves.join('|'));
    }
  });
}

const mode = FORMAT;
const setsDir = path.join(FP, 'fp', 'data', 'pkmn_sets_cache', mode);
const statsDir = path.join(FP, 'fp', 'data', 'smogon_stats_cache');
fs.mkdirSync(setsDir, {recursive: true});
fs.mkdirSync(statsDir, {recursive: true});
fs.writeFileSync(path.join(setsDir, 'showdown_sets.json'), JSON.stringify({dex: {}, stats: {}}));
fs.writeFileSync(path.join(setsDir, 'pokemon_full_sets.json'), JSON.stringify(fullSets));
fs.writeFileSync(path.join(setsDir, 'replay_moves.json'), JSON.stringify(movesets));
fs.writeFileSync(path.join(statsDir, `${mode}-0.json`), JSON.stringify(chaos));
console.log(JSON.stringify({teams: N, species: Object.keys(chaos).length, fullSetSpecies: Object.keys(fullSets).length, dir: setsDir}));
