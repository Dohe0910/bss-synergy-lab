// Writes random team pairs for Foul Play self-play, as JSON lines:
//   {"pair": k, "a": {"species": [...], "options": [...], "export": "..."}, "b": {...}}
//
//   node sim/make_teams.js --pairs 500 --seed 1 [--needs needs.json] [--focus focus.txt] > pairs.jsonl
//
// Default: each team is six different species drawn evenly, then one option per species drawn evenly
// (no Mega Stone, or one of its Mega Stones), then that option's default set.
// --needs {species: team slots}: deals teams so each species gets that many slots (a balanced top-up).
// --focus a file with one species per line: every team gets one of them (taken in turn), so Pokémon
//   with few battles get played first.
// Every team is checked with Showdown's own validator for the format; any set it rejects is reported
// on stderr and never used.
'use strict';
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const {Dex, Teams, TeamValidator} = require(path.join(ROOT, 'ps', 'dist', 'sim'));

const args = Object.fromEntries(process.argv.slice(2).reduce((a, x, i, all) =>
  x.startsWith('--') ? [...a, [x.slice(2), all[i + 1] && !all[i + 1].startsWith('--') ? all[i + 1] : true]] : a, []));
const RULES = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'ruleset.json'), 'utf8'));   // the rule set being played now
const FORMAT = args.format || RULES.id;
const N = +(args.pairs || 100);
let seed = +(args.seed || 1);
const rng = () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
const pickOne = a => a[Math.floor(rng() * a.length)];

const dex = Dex.forFormat(FORMAT);
const validator = TeamValidator.get(FORMAT);
const POOL = JSON.parse(fs.readFileSync(args.sets || path.join(ROOT, RULES.sets), 'utf8')).pokemon;
const SPECIES = Object.keys(POOL);
const num = s => dex.species.get(s).num;
// items to fall back on when Item Clause blocks a set's own item
const SPARE_ITEMS = ['Leftovers', 'Sitrus Berry', 'Lum Berry', 'Focus Sash', 'Life Orb', 'Expert Belt', 'Shuca Berry',
  'Chople Berry', 'Yache Berry', 'Wacan Berry', 'Occa Berry', 'Mental Herb', 'White Herb', 'Rocky Helmet', 'Quick Claw'];

const toSet = s => ({name: '', species: s.species, item: s.item,
  ability: s.ability && s.ability !== 'No Ability' ? s.ability : dex.species.get(s.species).abilities[0], nature: s.nature,
  evs: {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...s.evs}, ivs: undefined, moves: s.moves, level: 50, gender: ''});

// check every set once on its own (with five filler Pokémon it cannot clash with), so a team is never
// built from a set the validator rejects
const bad = new Set();
{
  const fillers = ['Pikachu', 'Eevee', 'Snorlax', 'Lapras', 'Ditto', 'Gengar'];
  for (const [sp, info] of Object.entries(POOL)) info.forms.forEach((f, fi) => f.sets.forEach((s, si) => {
    const filler = fillers.filter(x => num(x) !== num(sp)).slice(0, 5).map(x => toSet(POOL[x]?.forms[0].sets[0] || {species: x, moves: ['Tackle'], ability: '', nature: 'Hardy', item: ''}))
      .map((x, i) => ({...x, item: SPARE_ITEMS.filter(it => it !== s.item)[i]}));
    const probs = validator.validateTeam([{...toSet(s)}, ...filler]);
    const mine = (probs || []).filter(p => p.includes(s.species) || !filler.some(x => p.includes(x.species)));
    if (mine.length) { bad.add(`${sp}|${fi}|${si}`); process.stderr.write(`rejected ${sp} [${f.label}] ${s.name}: ${mine.join('; ')}\n`); }
  }));
}
const usableSets = (sp, fi) => POOL[sp].forms[fi].sets.filter((_, si) => !bad.has(`${sp}|${fi}|${si}`));
const usableForms = sp => POOL[sp].forms.map((_, fi) => fi).filter(fi => usableSets(sp, fi).length);
const PLAYABLE = SPECIES.filter(sp => usableForms(sp).length);

function build(species) {
  const used = new Set(), sets = [], options = [];
  for (const sp of species) {
    const fi = pickOne(usableForms(sp));
    const cand = usableSets(sp, fi);
    let s = cand.find(x => !used.has(x.item)) || {...cand[0], item: SPARE_ITEMS.find(i => !used.has(i))};
    used.add(s.item);
    sets.push(toSet(s));
    options.push(POOL[sp].forms[fi].label);
  }
  const probs = validator.validateTeam(sets);
  if (probs) return null;
  return {species, options, export: Teams.export(sets)};
}
function sixFrom(first) {
  const team = [...first], nums = team.map(num);
  while (team.length < 6) { const s = pickOne(PLAYABLE); if (!nums.includes(num(s))) { team.push(s); nums.push(num(s)); } }
  return team;
}
const make = first => { for (let k = 0; k < 20; k++) { const t = build(sixFrom(first)); if (t) return t; } throw new Error('no valid team'); };

const teams = [];
if (args.needs) {
  const left = {};
  for (const [s, v] of Object.entries(JSON.parse(fs.readFileSync(args.needs, 'utf8')))) if (PLAYABLE.includes(s) && v > 0) left[s] = v;
  while (Object.keys(left).length) {
    const order = Object.keys(left).map(s => [s, left[s] + rng()]).sort((a, b) => b[1] - a[1]).map(x => x[0]);
    const first = [], nums = [];
    for (const s of order) { if (first.length === 6) break; if (!nums.includes(num(s))) { first.push(s); nums.push(num(s)); } }
    const t = make(first);
    for (const s of t.species) if (left[s] !== undefined && --left[s] <= 0) delete left[s];
    teams.push(t);
  }
  if (teams.length % 2) teams.push(make([]));
  // shuffle within blocks so opponents are random, while the most-owed species still come first
  for (let s = 0; s < teams.length; s += 240) {
    const e = Math.min(teams.length, s + 240);
    for (let i = e - 1; i > s; i--) { const j = s + Math.floor(rng() * (i - s + 1)); [teams[i], teams[j]] = [teams[j], teams[i]]; }
  }
} else {
  const focus = args.focus ? fs.readFileSync(args.focus, 'utf8').split('\n').map(x => x.trim()).filter(x => PLAYABLE.includes(x)) : [];
  for (let k = 0; k < 2 * N; k++) teams.push(make(focus.length ? [focus[k % focus.length]] : []));
}
for (let k = 0; k < teams.length / 2; k++) process.stdout.write(JSON.stringify({pair: k, a: teams[2 * k], b: teams[2 * k + 1]}) + '\n');
process.stderr.write(`${teams.length / 2} pairs; ${bad.size} sets rejected by the validator; ${PLAYABLE.length} playable species\n`);
