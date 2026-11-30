// Features of N random teams from the same generator the battles use (for the synergy analysis).
// Usage: node src/random_team_features.js <n> <seed> > teams.jsonl   ({"entries": [...], "f": [...]})
'use strict';
const {buildPool, assembleTeam, sampleSpecies} = require('./sets');
const {features} = require('./team_features');
const n = +(process.argv[2] || 1000);
let seed = +(process.argv[3] || 7);
const rng = () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
const {pool} = buildPool();
for (let k = 0; k < n; k++) {
  const entries = sampleSpecies(rng, pool);
  const {team} = assembleTeam(pool, entries);
  process.stdout.write(JSON.stringify({entries, f: features(team)}) + '\n');
}
