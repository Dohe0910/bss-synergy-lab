// Rebuilds the Champions BSS Reg M-C set pool from the newest Smogon ladder statistics.
// Usage: node tools/build_sets.js <previous sets json> <stats.json> <smogon sets.json> <out dir>
// (tools/update_sets.sh runs it with the newest Smogon data)
// Writes <out>/sets_regmc.json (same shape as the site's D.sets) and <out>/set_changes.csv.
'use strict';
const fs = require('fs');
const path = require('path');
const {Dex} = require(path.join(__dirname, '..', 'ps', 'dist', 'sim'));
const RULES = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'ruleset.json'), 'utf8'));   // the rule set being played now
const dex = Dex.forFormat(RULES.id);
const [oldFile, statsFile, smogonSetsFile, outDir] = process.argv.slice(2);
const OLD = JSON.parse(fs.readFileSync(oldFile, 'utf8'));
const STATS = JSON.parse(fs.readFileSync(statsFile, 'utf8'));
const SMOGON = JSON.parse(fs.readFileSync(smogonSetsFile, 'utf8'));
const RANDOM = JSON.parse(fs.readFileSync(process.env.RANDOM_SETS ||
  path.join(__dirname, '..', 'ps', 'data', 'random-battles', 'champions', 'sets.json'), 'utf8'));
const MIN_TEAMS = 100;       // ladder entries used by fewer teams are too noisy to build a set from
const ATTACK_MIN_USE = 0.05; // an attack must be on at least 5% of teams to be swapped in

const isAttack = m => { const mv = dex.moves.get(m); return mv.exists && mv.category !== 'Status'; };
const isStone = it => { const i = dex.items.get(it); return i.exists && !!i.megaStone; };
const top = (o, ok = () => true) => Object.entries(o || {}).filter(([k]) => k !== 'Nothing' && ok(k)).sort((a, b) => b[1] - a[1]);
const KEYS = ['hp', 'atk', 'def', 'spa', 'spd', 'spe'];
const spreadOf = s => { const [nature, sp] = s.split(':'); const v = sp.split('/').map(Number); return {nature, evs: Object.fromEntries(KEYS.map((k, i) => [k, v[i]]))}; };

// Most-used set for one ladder entry: top 4 moves, but never fewer than two attacks when players use them.
function ladderSet(entry, species, item) {
  const moves = top(entry.moves).map(([m]) => m).filter(m => dex.moves.get(m).exists);
  const pick = moves.slice(0, 4);
  const want = Math.min(2, top(entry.moves, m => isAttack(m) && entry.moves[m] >= ATTACK_MIN_USE).length);
  for (const [m] of top(entry.moves, m => isAttack(m) && entry.moves[m] >= ATTACK_MIN_USE && !pick.includes(m))) {
    if (pick.filter(isAttack).length >= want) break;
    // replace the least-used status move (never the most-used move)
    for (let i = pick.length - 1; i > 0; i--) if (!isAttack(pick[i])) { pick[i] = m; break; }
  }
  // Choice items and Assault Vest lock out status moves: fill those slots with the most-used attacks
  if (/^(Choice |Assault Vest)/.test(item)) {
    const atks = top(entry.moves, m => isAttack(m)).map(([m]) => m);
    for (let i = 0; i < pick.length; i++) if (!isAttack(pick[i])) {
      const next = atks.find(m => !pick.includes(m));
      if (next) pick[i] = next;
    }
  }
  const sp = top(entry.spreads)[0];
  const {nature, evs} = sp ? spreadOf(sp[0]) : {nature: 'Hardy', evs: {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0}};
  return {name: 'Most-used ladder set', source: `Ladder usage stats (${process.env.STATS_MONTH || 'latest'})`, species, item,
    ability: top(entry.abilities)[0]?.[0] || dex.species.get(species).abilities[0], nature, evs, moves: pick};
}
const smogonSets = (species, stone) => Object.entries(SMOGON[species] || {}).filter(([, s]) => {
  const items = [].concat(s.item || []);
  return stone ? items.includes(stone) : !items.some(isStone);
}).map(([name, s]) => ({name, source: 'Smogon research set', species, item: [].concat(s.item)[0],
  ability: [].concat(s.ability)[0], nature: [].concat(s.nature)[0],
  evs: {hp: 0, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, ...[].concat(s.evs)[0]},
  moves: s.moves.map(m => [].concat(m)[0])}));

const out = {}, rows = [['species', 'option', 'old default', 'old attacks', 'new default', 'new attacks', 'source', 'teams in data', 'moves']];
for (const [species, info] of Object.entries(OLD.sets || OLD.pokemon)) {
  out[species] = {...info, forms: info.forms.map(f => {
    const entryKey = f.mega ? f.megaName : species;
    const st = STATS.pokemon[entryKey];
    const stone = f.mega ? f.label : null;
    const sets = [];
    if (st && st.count >= MIN_TEAMS) {
      const item = stone || top(st.items, i => !isStone(i))[0]?.[0] || 'Leftovers';
      sets.push(ladderSet(st, species, item));
    }
    sets.push(...smogonSets(species, stone));
    // keep the old sets as alternatives, except an old ladder set (it is superseded) or one already present
    for (const s of f.sets) if (!/Ladder/.test(s.source) && !sets.some(x => x.name === s.name)) sets.push(s);
    // with no fresh data and no other set, keep the old ladder set
    if (!sets.length) sets.push(...f.sets);
    // no fresh ladder data and the default still has fewer than two attacks: build one from
    // Showdown's Champions random-battle movepools, picking the role with the most attacks
    const fresh = sets[0].source.startsWith('Ladder usage stats (') && sets[0].name === 'Most-used ladder set' && !!st && st.count >= MIN_TEAMS;
    const rb = RANDOM[dex.species.get(species).id];
    if (!fresh && rb && sets[0].moves.filter(isAttack).length < 2) {
      const role = [...rb.sets].sort((a, b) => b.movepool.filter(isAttack).length - a.movepool.filter(isAttack).length)[0];
      const atks = role.movepool.filter(isAttack).slice(0, 3), rest = role.movepool.filter(m => !isAttack(m));
      const moves = [...atks, ...rest].slice(0, 4);
      const base = sets[0];
      sets.unshift({name: `Generated ${role.role.toLowerCase()} set`, source: 'Showdown Champions random battles', species,
        item: stone || (isStone(base.item) ? 'Leftovers' : base.item), ability: role.abilities[0], nature: base.nature, evs: base.evs, moves});
    }
    const o = f.sets[0], n = sets[0], atk = s => s.moves.filter(isAttack).length;
    rows.push([species, f.label, `${o.name} (${o.source})`, atk(o), `${n.name} (${n.source})`, atk(n), n.source, st ? st.count : 0, n.moves.join(' / ')]);
    return {...f, sets};
  })};
}
fs.mkdirSync(outDir, {recursive: true});
fs.writeFileSync(path.join(outDir, path.basename(RULES.sets)), JSON.stringify({format: RULES.id, statsMonth: process.env.STATS_MONTH || '', battles: STATS.battles, pokemon: out}, null, 1));
fs.writeFileSync(path.join(outDir, 'set_changes.csv'), rows.map(r => r.map(c => /[",]/.test(String(c)) ? `"${String(c).replace(/"/g, '""')}"` : c).join(',')).join('\n'));
const opts = rows.slice(1);
console.log('options', opts.length, '| new default from ladder', opts.filter(r => /Ladder/.test(r[6])).length,
  '| research', opts.filter(r => /research/.test(r[6])).length, '| other', opts.filter(r => !/Ladder|research/.test(r[6])).length);
console.log('default sets with <2 attacks: old', opts.filter(r => r[3] < 2).length, 'new', opts.filter(r => r[5] < 2).length);
console.log('still <2 attacks:', opts.filter(r => r[5] < 2).map(r => `${r[0]} [${r[1]}] ${r[8]} (${r[6]})`).join('\n  '));
