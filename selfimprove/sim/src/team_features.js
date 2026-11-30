// Team-level features for the synergy analysis: how a team's six fit together, from the species
// (Mega form for stone holders), their moves and abilities. No battle results involved.
'use strict';
const {dex} = require('./sets');

const TYPES = dex.types.names().filter(t => t !== 'Stellar');
const IMMUNE_ABILITY = {levitate: 'Ground', eartheater: 'Ground', flashfire: 'Fire', waterabsorb: 'Water',
  stormdrain: 'Water', dryskin: 'Water', voltabsorb: 'Electric', lightningrod: 'Electric', motordrive: 'Electric',
  sapsipper: 'Grass'};
const SPEED_CONTROL = new Set(['thunderwave', 'glare', 'nuzzle', 'icywind', 'electroweb', 'tailwind', 'trickroom', 'stringshot']);
const HAZARDS = new Set(['stealthrock', 'spikes', 'toxicspikes', 'stickyweb']);
const REMOVAL = new Set(['rapidspin', 'defog', 'mortalspin', 'tidyup', 'courtchange']);
const RECOVERY = new Set(['roost', 'recover', 'softboiled', 'slackoff', 'moonlight', 'morningsun', 'synthesis', 'shoreup',
  'wish', 'milkdrink', 'healorder', 'strengthsap', 'rest', 'junglehealing', 'lifedew', 'lunarblessing']);
const SETUP = new Set(['swordsdance', 'nastyplot', 'dragondance', 'calmmind', 'bulkup', 'quiverdance', 'shellsmash', 'coil',
  'agility', 'bellydrum', 'curse', 'victorydance', 'tidyup', 'irondefense', 'amnesia', 'workup', 'growth', 'honeclaws',
  'rockpolish', 'autotomize', 'cosmicpower', 'tailglow', 'geomancy', 'filletaway', 'clangoroussoul']);
const STATUS = new Set(['willowisp', 'toxic', 'thunderwave', 'spore', 'sleeppowder', 'glare', 'yawn', 'hypnosis', 'nuzzle',
  'stunspore', 'darkvoid', 'poisonpowder', 'lovelykiss', 'sing', 'toxicthread']);
const PIVOT = new Set(['uturn', 'voltswitch', 'flipturn', 'partingshot', 'teleport', 'batonpass', 'chillyreception', 'shedtail']);
const SETTER = new Set(['drought', 'drizzle', 'sandstream', 'snowwarning', 'orichalcumpulse', 'hadronengine', 'electricsurge',
  'grassysurge', 'psychicsurge', 'mistysurge', 'desolateland', 'primordialsea', 'deltastream']);

const NAMES = ['weakStackMax', 'nUnresisted', 'nWeak3', 'seCoverage', 'stabTypes', 'fastCount', 'slowCount', 'speedControl',
  'hazards', 'hazardRemoval', 'recovery', 'setup', 'statusers', 'pivots', 'priority', 'weatherSetter', 'attackBalance',
  'avgBulk', 'avgBST', 'hasMega'];

function entrySpecies(set) {
  const sp = dex.species.get(set.species || set.name);
  const it = dex.items.get(set.item);
  const mega = it.megaStone && (it.megaStone[sp.name] || it.megaStone[sp.baseSpecies]);
  return {sp: mega ? dex.species.get(mega) : sp, mega: !!mega};
}

function features(team) {
  const mons = team.map(s => {
    const {sp, mega} = entrySpecies(s);
    const moves = (s.moves || []).map(m => dex.moves.get(m));
    return {sp, mega, moves, ability: dex.toID(s.ability || sp.abilities[0] || '')};
  });
  // defensive profile
  const stack = {}, weak = {}, resisted = {};
  for (const t of TYPES) {
    let w = 0, r = 0;
    for (const m of mons) {
      const imm = IMMUNE_ABILITY[m.ability] === t;
      const mult = imm ? 0 : Math.pow(2, m.sp.types.reduce((a, ty) => {
        const e = dex.types.get(ty).damageTaken[t];
        return a + (e === 1 ? 1 : e === 2 ? -1 : e === 3 ? -10 : 0);
      }, 0));
      if (mult > 1) w++; else if (mult < 1) r++;
    }
    weak[t] = w; resisted[t] = r; stack[t] = w - r;
  }
  // offensive coverage: types hit super-effectively by at least one damaging move
  const hit = new Set(), stab = new Set();
  for (const m of mons) for (const mv of m.moves) {
    if (mv.category === 'Status' || (!mv.basePower && !mv.damage && !mv.ohko)) continue;
    if (m.sp.types.includes(mv.type)) stab.add(mv.type);
    for (const t of TYPES) {
      const e = dex.types.get(t).damageTaken[mv.type];
      if (e === 1) hit.add(t);
    }
  }
  const count = set => mons.filter(m => m.moves.some(mv => set.has(mv.id))).length;
  const total = set => mons.reduce((a, m) => a + m.moves.filter(mv => set.has(mv.id)).length, 0);
  const phys = mons.filter(m => m.sp.baseStats.atk >= m.sp.baseStats.spa).length;
  const bs = m => m.sp.baseStats;
  const f = {
    weakStackMax: Math.max(0, ...Object.values(stack)),
    nUnresisted: TYPES.filter(t => resisted[t] === 0).length,
    nWeak3: TYPES.filter(t => weak[t] >= 3).length,
    seCoverage: hit.size,
    stabTypes: stab.size,
    fastCount: mons.filter(m => bs(m).spe >= 100).length,
    slowCount: mons.filter(m => bs(m).spe <= 50).length,
    speedControl: total(SPEED_CONTROL),
    hazards: total(HAZARDS),
    hazardRemoval: count(REMOVAL),
    recovery: count(RECOVERY),
    setup: count(SETUP),
    statusers: count(STATUS),
    pivots: count(PIVOT),
    priority: mons.filter(m => m.moves.some(mv => mv.priority > 0 && mv.category !== 'Status')).length,
    weatherSetter: mons.some(m => SETTER.has(m.ability)) ? 1 : 0,
    attackBalance: 1 - Math.abs(2 * phys / mons.length - 1),
    avgBulk: mons.reduce((a, m) => a + Math.cbrt(bs(m).hp * bs(m).def * bs(m).spd), 0) / mons.length,
    avgBST: mons.reduce((a, m) => a + m.sp.bst, 0) / mons.length,
    hasMega: mons.some(m => m.mega) ? 1 : 0,
  };
  return NAMES.map(n => +f[n].toFixed(4));
}

module.exports = {features, FEATURE_NAMES: NAMES, entrySpecies};
