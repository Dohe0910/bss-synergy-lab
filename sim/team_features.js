// Team features for every battle side, and for random teams (to measure each Pokémon's team fit).
// Uses the same teamFeatures() as the page (sim/feat.js), so the page and the model agree exactly.
//   node sim/team_features.js analysis/battles.jsonl analysis/site_data.json [randomTeams] > analysis/features.json
'use strict';
const fs = require('fs');
const path = require('path');
const {teamFeatures} = require(path.join(__dirname, 'feat.js'));
const [battlesFile, siteFile, nRandom = '20000'] = process.argv.slice(2);
const SD = JSON.parse(fs.readFileSync(siteFile, 'utf8'));
const attrs = (sp, label) => {
  const forms = SD.pokemon[sp].forms;
  return (forms.find(f => f.label === label) || forms[0]).a;
};
const feats = (team, options) => teamFeatures(team.map((s, i) => attrs(s, options[i])), SD.chart);

const battles = fs.readFileSync(battlesFile, 'utf8').split('\n').filter(Boolean).map(JSON.parse);
const out = {battles: battles.map(b => ({A: feats(b.A.team, b.A.options), B: feats(b.B.team, b.B.options)}))};
out.featureNames = Object.keys(out.battles[0]?.A || teamFeatures([attrs(Object.keys(SD.pokemon)[0], '')], SD.chart));

// random teams from the same builder rule: six different species drawn evenly, then an option evenly
let seed = 98765;
const rng = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
const names = Object.keys(SD.pokemon);
const base = s => s.split('-')[0];
out.random = [];
for (let k = 0; k < +nRandom; k++) {
  const team = [], options = [];
  while (team.length < 6) {
    const s = names[Math.floor(rng() * names.length)];
    if (team.some(t => base(t) === base(s))) continue;
    const forms = SD.pokemon[s].forms;
    team.push(s);
    options.push(forms[Math.floor(rng() * forms.length)].label);
  }
  out.random.push({team, options, f: feats(team, options)});
}
process.stdout.write(JSON.stringify(out));
