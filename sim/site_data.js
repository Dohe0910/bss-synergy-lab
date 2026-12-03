// Per-Pokémon data for the page and the team model: every option's sets, plus the compact attributes
// teamFeatures() (sim/feat.js) needs, taken from each option's default set.
//   node sim/site_data.js > analysis/site_data.json
'use strict';
const fs = require('fs');
const path = require('path');
const ROOT = path.join(__dirname, '..');
const {Dex} = require(path.join(ROOT, 'ps', 'dist', 'sim'));
const RULES = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'ruleset.json'), 'utf8'));   // the rule set being played now
const dex = Dex.forFormat(process.env.FORMAT || RULES.id);
const POOL = JSON.parse(fs.readFileSync(process.env.SETS || path.join(ROOT, RULES.sets), 'utf8')).pokemon;

const TYPES = dex.types.names().filter(t => t !== 'Stellar');
const IMMUNE_ABILITY = {levitate: 'Ground', eartheater: 'Ground', flashfire: 'Fire', waterabsorb: 'Water',
  stormdrain: 'Water', dryskin: 'Water', voltabsorb: 'Electric', lightningrod: 'Electric', motordrive: 'Electric',
  sapsipper: 'Grass'};
const S = a => new Set(a);
const SPEED_CONTROL = S(['thunderwave', 'glare', 'nuzzle', 'icywind', 'electroweb', 'tailwind', 'trickroom', 'stringshot']);
const HAZARDS = S(['stealthrock', 'spikes', 'toxicspikes', 'stickyweb']);
const REMOVAL = S(['rapidspin', 'defog', 'mortalspin', 'tidyup', 'courtchange']);
const RECOVERY = S(['roost', 'recover', 'softboiled', 'slackoff', 'moonlight', 'morningsun', 'synthesis', 'shoreup',
  'wish', 'milkdrink', 'healorder', 'strengthsap', 'rest', 'junglehealing', 'lifedew', 'lunarblessing']);
const SETUP = S(['swordsdance', 'nastyplot', 'dragondance', 'calmmind', 'bulkup', 'quiverdance', 'shellsmash', 'coil',
  'agility', 'bellydrum', 'curse', 'victorydance', 'tidyup', 'irondefense', 'amnesia', 'workup', 'growth', 'honeclaws',
  'rockpolish', 'autotomize', 'cosmicpower', 'tailglow', 'geomancy', 'filletaway', 'clangoroussoul']);
const STATUS = S(['willowisp', 'toxic', 'thunderwave', 'spore', 'sleeppowder', 'glare', 'yawn', 'hypnosis', 'nuzzle',
  'stunspore', 'darkvoid', 'poisonpowder', 'lovelykiss', 'sing', 'toxicthread']);
const PIVOT = S(['uturn', 'voltswitch', 'flipturn', 'partingshot', 'teleport', 'batonpass', 'chillyreception', 'shedtail']);
const SETTER = S(['drought', 'drizzle', 'sandstream', 'snowwarning', 'orichalcumpulse', 'hadronengine', 'electricsurge',
  'grassysurge', 'psychicsurge', 'mistysurge', 'desolateland', 'primordialsea', 'deltastream']);

// damageTaken codes as teamFeatures reads them: 1 = weak, 2 = resists, 3 = immune, 0 = neutral
const chart = TYPES.map(def => TYPES.map(atk => dex.types.get(def).damageTaken[atk] || 0));

const attrsOf = (set, mega) => {
  // the Pokémon as it is at team preview (normal form); holding a Mega Stone only sets the mega flag
  const sp = dex.species.get(set.species);
  const moves = (set.moves || []).map(m => dex.moves.get(m));
  const ability = dex.toID(set.ability && set.ability !== 'No Ability' ? set.ability : sp.abilities[0] || '');
  const dmg = moves.filter(mv => !(mv.category === 'Status' || (!mv.basePower && !mv.damage && !mv.ohko)));
  const has = s => moves.some(mv => s.has(mv.id));
  const n = s => moves.filter(mv => s.has(mv.id)).length;
  const b = sp.baseStats;
  return {
    t: sp.types.map(t => TYPES.indexOf(t)),
    imm: IMMUNE_ABILITY[ability] ? TYPES.indexOf(IMMUNE_ABILITY[ability]) : -1,
    dmg: [...new Set(dmg.map(mv => TYPES.indexOf(mv.type)))],
    stab: [...new Set(dmg.filter(mv => sp.types.includes(mv.type)).map(mv => TYPES.indexOf(mv.type)))],
    spc: n(SPEED_CONTROL), haz: n(HAZARDS), rem: +has(REMOVAL), rec: +has(RECOVERY), set: +has(SETUP),
    sta: +has(STATUS), piv: +has(PIVOT), pri: +moves.some(mv => mv.priority > 0 && mv.category !== 'Status'),
    wx: +SETTER.has(ability), phys: +(b.atk >= b.spa), spe: b.spe,
    bulk: Math.cbrt(b.hp * b.def * b.spd), bst: sp.bst, mega: +mega,
  };
};
const out = {types: TYPES, chart, pokemon: {}};
// forms shown as one Pokémon on the page (data/form_groups.json): their set lists are joined under the group name
const GROUPS = Object.entries(JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'form_groups.json'), 'utf8'))).filter(([g]) => !g.startsWith('_'));
const groupOf = sp => (GROUPS.find(([, fs]) => fs.includes(sp)) || [sp])[0];
const merged = {};
for (const [species, info] of Object.entries(POOL)) {
  const g = groupOf(species);
  if (!merged[g]) { merged[g] = {first: species, info: {...info, forms: info.forms.map(f => ({...f, sets: [...f.sets]}))}}; continue; }
  for (const f of info.forms) {
    const same = merged[g].info.forms.find(x => x.label === f.label);
    if (same) same.sets.push(...f.sets); else merged[g].info.forms.push({...f, sets: [...f.sets]});
  }
}
for (const [name, {first, info}] of Object.entries(merged)) {
  const species = first;
  const sp = dex.species.get(species);
  out.pokemon[name] = {
    types: sp.types, bst: sp.bst, hasStone: info.forms.some(f => f.mega),
    forms: info.forms.map(f => ({
      entry: f.entry, label: f.label, mega: f.mega, megaName: f.megaName,
      megaTypes: f.mega ? dex.species.get(f.megaName).types : null, a: attrsOf(f.sets[0], f.mega),
      // most attacking moves in any of this option's sets (the page flags Pokémon with fewer than two)
      atk: Math.max(...f.sets.map(v => v.moves.filter(m => { const mv = dex.moves.get(m); return mv.exists && mv.category !== 'Status'; }).length)),
      sets: f.sets.map(v => ({name: v.name, source: v.source, species: v.species, item: v.item,
        ability: v.ability, nature: v.nature, evs: v.evs, moves: v.moves})),
    })),
  };
}
process.stdout.write(JSON.stringify(out));
