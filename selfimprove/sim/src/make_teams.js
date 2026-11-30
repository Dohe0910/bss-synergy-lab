// Writes random team pairs for self-play as JSON lines:
//   {"pair": k, "a": {"entries": [...], "export": "..."}, "b": {...}}
// Usage: node src/make_teams.js <numPairs> <seed> > pairs.jsonl
'use strict';
const {buildPool, assembleTeam, sampleSpecies, Teams} = require('./sets');

const n = +(process.argv[2] || 100);
let seed = +(process.argv[3] || 1);
const rng = () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };

const {pool} = buildPool();
const side = () => {
  const entries = sampleSpecies(rng, pool);
  const {team, setNames} = assembleTeam(pool, entries);
  // Champions has no Tera; Foul Play's parser still expects a valid export
  return {entries, setNames, export: Teams.export(team.map(s => ({...s, teraType: undefined})))};
};
for (let k = 0; k < n; k++) process.stdout.write(JSON.stringify({pair: k, a: side(), b: side()}) + '\n');
