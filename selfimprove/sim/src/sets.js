// Builds the competitive set pool for Pokémon Champions Battle Stadium Singles (Reg M-C).
// Sources, in order of preference:
//   1. Smogon's researched Champions BSS sets            (smogon/data/sets/championsbattlestadiumsingles.json)
//   2. Champions BSS ladder usage statistics             (smogon/data/stats/gen9championsbattlestadiumsingles.json)
//   3. Pokémon Showdown's Champions set generator, with a role-based stat-point spread
// Champions mechanics: no IVs (every stat is fixed at max), and EVs are replaced by Stat Points
// (66 in total, up to 32 per stat). In Showdown sets, the `evs` field holds Stat Points.
'use strict';
const path = require('path');
const PS = process.env.PS_PATH || path.join(__dirname, '..', 'pokemon-showdown');
const {Dex, TeamValidator, Teams} = require(path.join(PS, 'dist', 'sim'));

const FORMAT = 'gen9championsbssregmc';
const SETS = require('../smogon/data/sets/championsbattlestadiumsingles.json');
const STATS = require('../smogon/data/stats/gen9championsbattlestadiumsingles.json').pokemon;
const dex = Dex.forFormat(FORMAT);
const validator = new TeamValidator(FORMAT);

const STAT_KEYS = ['hp', 'atk', 'def', 'spa', 'spd', 'spe'];
const IVS = Object.fromEntries(STAT_KEYS.map(k => [k, 31]));
const asArr = x => (x == null ? [] : Array.isArray(x) ? x : [x]);
const use = (key, field, name) => (STATS[key] && STATS[key][field] && STATS[key][field][name]) || 0;
const byUsage = (key, field, opts) => [...opts].sort((a, b) => use(key, field, b) - use(key, field, a));

// ---------- roster: every species / form legal in Reg M-C, cosmetic variants merged ----------
// Foul Play cannot track Illusion (Zoroark) in this format: its battle state breaks and it crashes.
const EXCLUDE = new Set((process.env.EXCLUDE_SPECIES || 'Zoroark,Zoroark-Hisui').split(',').filter(Boolean));

function roster() {
  const rt = dex.formats.getRuleTable(dex.formats.get(FORMAT));
  const out = [];
  for (const s of dex.species.all()) {
    if (EXCLUDE.has(s.name)) continue;
    if (s.isNonstandard || s.tier === 'Illegal' || (s.battleOnly && !s.isMega)) continue;
    if (validator.checkSpecies({species: s.name}, s, s, {}) || rt.isBannedSpecies(s)) continue;
    if (s.forme && !s.isMega) {
      const base = dex.species.get(s.baseSpecies);
      const same = JSON.stringify(base.baseStats) === JSON.stringify(s.baseStats) &&
        base.types.join() === s.types.join() && JSON.stringify(base.abilities) === JSON.stringify(s.abilities);
      if (same) continue; // Vivillon patterns, Alcremie flavours, Maushold-Four, etc.
    }
    out.push(s.name);
  }
  return out;
}

// ---------- stat-point spreads ----------
function roleSpread(species, moves) {
  const s = dex.species.get(species), bs = s.baseStats;
  const mv = moves.map(m => dex.moves.get(m));
  const phys = mv.filter(m => m.category === 'Physical').length, spec = mv.filter(m => m.category === 'Special').length;
  const trick = mv.some(m => m.id === 'trickroom');
  const attacking = phys + spec >= 2;
  const atkStat = phys >= spec ? 'atk' : 'spa';
  if (attacking && !trick) {
    const fast = bs.spe >= 70;
    const nature = atkStat === 'atk' ? (fast ? 'Jolly' : 'Adamant') : (fast ? 'Timid' : 'Modest');
    return {nature, evs: {hp: 2, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, [atkStat]: 32, spe: fast ? 32 : 0, ...(fast ? {} : {hp: 32, def: 2})}};
  }
  if (trick) return {nature: atkStat === 'atk' ? 'Brave' : 'Quiet', evs: {hp: 32, atk: 0, def: 1, spa: 0, spd: 1, spe: 0, [atkStat]: 32}};
  const phyDef = bs.def <= bs.spd;
  const nature = atkStat === 'atk' ? (phyDef ? 'Impish' : 'Careful') : (phyDef ? 'Bold' : 'Calm');
  return {nature, evs: {hp: 32, atk: 0, def: phyDef ? 32 : 2, spa: 0, spd: phyDef ? 2 : 32, spe: 0}};
}
function statsSpread(key) {
  const s = STATS[key];
  if (!s || !s.spreads) return null;
  const [top] = Object.entries(s.spreads).sort((a, b) => b[1] - a[1]);
  const [nature, nums] = top[0].split(':');
  const v = nums.split('/').map(Number);
  return {nature, evs: Object.fromEntries(STAT_KEYS.map((k, i) => [k, v[i]]))};
}

function baseAndStone(name) {
  const s = dex.species.get(name);
  if (!s.isMega) return {species: s.name, stone: null};
  const stone = asArr(s.requiredItem || s.requiredItems)[0];
  return {species: s.baseSpecies === s.name ? s.name : dex.species.get(s.changesFrom || s.baseSpecies).name, stone};
}

function finish(entry, set, source, setName, altItems = []) {
  const {species, stone} = baseAndStone(entry);
  const full = {
    name: species, species, level: 50, ivs: {...IVS}, gender: '',
    ...set,
    evs: Object.fromEntries(STAT_KEYS.map(k => [k, (set.evs && set.evs[k]) || 0])),
  };
  if (stone) { full.item = stone; altItems = []; }
  full.species = species; full.name = species;
  return {entry, setName, source, set: full, altItems};
}

function legal(r) {
  let errs = validator.validateSet(r.set, {});
  if (!errs) return true;
  const sp = dex.species.get(r.set.species);
  const learnable = m => !validator.checkCanLearn(dex.moves.get(m), sp, validator.allSources(sp), r.set);
  r.set.moves = r.set.moves.filter(learnable);
  if (!Object.values(sp.abilities).includes(r.set.ability)) {
    r.set.ability = byUsage(r.entry, 'abilities', Object.values(sp.abilities))[0];
  }
  errs = validator.validateSet(r.set, {});
  return !errs || (r.errors = errs, false);
}

let generator = null;
function generated(entry) {
  generator = generator || Teams.getGenerator('gen9championsrandombattle', [7, 7, 7, 7]);
  const s = dex.species.get(entry);
  try {
    let g;
    try { g = generator.randomSet(s, {}, false, false); } catch {
      g = generator.randomSet(dex.species.get(s.baseSpecies), {}, false, false);
      g.species = s.name; g.ability = s.abilities[0];
    }
    const spread = roleSpread(g.species, g.moves.map(m => dex.moves.get(m).name));
    return {moves: g.moves.map(m => dex.moves.get(m).name), ability: g.ability, item: g.item, ...spread};
  } catch (e) { return null; }
}

function buildEntry(entry) {
  const variants = [];
  const {species, stone} = baseAndStone(entry);
  const statsKey = STATS[entry] ? entry : null;

  const smogonSources = [];
  if (SETS[entry]) smogonSources.push(...Object.entries(SETS[entry]));
  if (stone && SETS[species]) smogonSources.push(...Object.entries(SETS[species]).filter(([, r]) => asArr(r.item).includes(stone)));
  for (const [setName, raw] of smogonSources) {
    if (!stone && asArr(raw.item).some(i => dex.items.get(i).megaStone)) continue;
    const key = statsKey || entry;
    const moves = [];
    for (const slot of raw.moves) {
      const o = byUsage(key, 'moves', asArr(slot)).filter(m => !moves.includes(m));
      if (o.length) moves.push(o[0]);
    }
    const items = byUsage(key, 'items', asArr(raw.item));
    const nature = asArr(raw.nature)[0];
    let evs = asArr(raw.evs)[0], nat = nature;
    if (!evs) { const sp = statsSpread(key) || roleSpread(species, moves); evs = sp.evs; nat = nat || sp.nature; }
    const r = finish(entry, {moves, item: items[0] || '', ability: byUsage(key, 'abilities', asArr(raw.ability))[0], nature: nat || 'Serious', evs},
      'Smogon research set', setName, items.slice(1));
    if (legal(r)) variants.push(r);
  }

  if (!variants.length && statsKey) {
    const st = STATS[statsKey];
    const moves = Object.entries(st.moves).sort((a, b) => b[1] - a[1]).map(([m]) => m).filter(m => m && m !== 'Nothing' && dex.moves.get(m).exists);
    const items = Object.entries(st.items).sort((a, b) => b[1] - a[1]).map(([i]) => i).filter(i => i && i !== 'Nothing' && dex.items.get(i).exists);
    const ability = Object.entries(st.abilities).sort((a, b) => b[1] - a[1])[0][0];
    const sp = statsSpread(statsKey) || roleSpread(species, moves.slice(0, 4));
    const r = finish(entry, {moves: moves.slice(0, 4), item: items[0] || '', ability, ...sp}, 'Ladder usage stats', 'Most-used ladder set', items.slice(1, 4));
    if (!legal(r)) {
      r.set.moves = [...new Set([...r.set.moves, ...moves.slice(4)])].slice(0, 8);
      legal(r); r.set.moves = r.set.moves.slice(0, 4);
    }
    if (legal(r) && r.set.moves.length >= 2) variants.push(r);
  }

  if (!variants.length) {
    const g = generated(entry);
    if (g) {
      const r = finish(entry, g, 'Showdown generator', 'Generated set');
      if (legal(r)) variants.push(r);
    }
  }
  return variants;
}

function buildPool() {
  const pool = {}, report = {entries: 0, bySource: {}, failed: []};
  for (const entry of roster()) {
    const v = buildEntry(entry);
    if (!v.length) { report.failed.push(entry); continue; }
    pool[entry] = v;
    report.entries++;
    report.bySource[v[0].source] = (report.bySource[v[0].source] || 0) + 1;
  }
  return {pool, report};
}

// ---------- team-aware set choice ----------
const ROLE_MOVES = {screens: ['reflect', 'lightscreen', 'auroraveil'], trickroom: ['trickroom'], hazards: ['stealthrock', 'spikes', 'toxicspikes']};
const roles = set => { const ids = set.moves.map(m => dex.moves.get(m).id); return Object.keys(ROLE_MOVES).filter(r => ROLE_MOVES[r].some(m => ids.includes(m))); };
const GENERIC = ['Leftovers', 'Sitrus Berry', 'Lum Berry', 'Focus Sash', 'Life Orb', 'Expert Belt', 'Shell Bell', 'Mental Herb', 'Quick Claw', 'Bright Powder'];
function assembleTeam(pool, entries) {
  const team = [], names = [], usedItems = new Set(), usedRoles = new Set();
  for (const e of entries) {
    let chosen = null;
    for (const pass of [0, 1]) {
      for (const v of pool[e]) {
        if (pass === 0 && roles(v.set).some(r => usedRoles.has(r))) continue;
        const item = [v.set.item, ...v.altItems].find(i => !i || !usedItems.has(i));
        if (item === undefined) continue;
        chosen = {...v, set: {...v.set, item}}; break;
      }
      if (chosen) break;
    }
    if (!chosen) {
      const v = pool[e][0];
      chosen = {...v, set: {...v.set, item: GENERIC.find(i => !usedItems.has(i) && dex.items.get(i).exists) || ''}};
    }
    if (chosen.set.item) usedItems.add(chosen.set.item);
    roles(chosen.set).forEach(r => usedRoles.add(r));
    team.push(chosen.set); names.push(chosen.setName);
  }
  return {team, setNames: names};
}

// Random six with Species Clause by Pokédex number (covers Megas and regional forms).
function sampleSpecies(rng, pool, n = 6) {
  const all = Object.keys(pool), out = [];
  while (out.length < n) {
    const s = all[Math.floor(rng() * all.length)];
    const num = dex.species.get(s).num;
    if (out.some(x => dex.species.get(x).num === num)) continue;
    out.push(s);
  }
  return out;
}

module.exports = {buildPool, assembleTeam, sampleSpecies, FORMAT, dex, PS, Teams, TeamValidator};

if (require.main === module) {
  const {pool, report} = buildPool();
  console.log(report);
}
