// Turns the Showdown server's saved battle logs into one JSON line per battle, in the same
// shape the synergy analysis uses:
//   {seed, A: {team, sets, brought, alive, hp, tera}, B: {...}, winner: 'A'|'B', turns, ...}
// A = p1, B = p2. `team` and `brought` use roster entry names (Mega formes for stone holders),
// `hp` is the total HP fraction left across the three brought, `tera` holds the Pokémon that
// Mega Evolved (kept under that name so analyze.py works unchanged).
// Usage: node src/extract_logs.js <logsDir> > battles.jsonl
'use strict';
const fs = require('fs');
const path = require('path');
const {dex} = require('./sets');

const root = process.argv[2] || path.join(__dirname, '..', 'pokemon-showdown', 'logs');
const files = [];
(function walk(d) {
  for (const f of fs.readdirSync(d, {withFileTypes: true})) {
    const p = path.join(d, f.name);
    if (f.isDirectory()) walk(p);
    else if (f.name.endsWith('.log.json') && p.includes('gen9championsbssregmc')) files.push(p);
  }
})(root);

function entryOf(set) {
  const sp = dex.species.get(set.species || set.name);
  const it = dex.items.get(set.item);
  const mega = it.megaStone && (it.megaStone[sp.name] || it.megaStone[sp.baseSpecies]);
  return mega || sp.name;
}

let n = 0, skipped = 0;
for (const file of files) {
  let d;
  try { d = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { skipped++; continue; }
  // only clean self-play games (a forfeit means a bot crashed: that game is void)
  if (!d.winner || !/^sp/.test(d.p1) || !d.p1team || !d.p2team || (d.endType && d.endType !== 'normal')) {
    skipped++; continue;
  }
  const sides = {p1: d.p1team, p2: d.p2team};
  const picks = {};
  for (const l of d.inputLog) {
    const m = l.match(/^>(p[12]) team (.+)$/);
    if (m) picks[m[1]] = m[2].split(',').map(x => +x.trim() - 1);
  }
  if (!picks.p1 || !picks.p2) { skipped++; continue; }
  // HP tracking by nickname (the name shown in the log)
  const hp = {p1: {}, p2: {}}, fainted = {p1: new Set(), p2: new Set()}, mega = {p1: null, p2: null};
  for (const l of d.log) {
    const parts = l.split('|');
    const who = parts[2] && parts[2].match(/^(p[12])a: (.+)$/);
    if (!who) continue;
    const [, side, nick] = who;
    if (parts[1] === 'switch' || parts[1] === 'drag') {
      const [cur, max] = (parts[4] || '').split(' ')[0].split('/').map(Number);
      if (max) hp[side][nick] = cur / max;
    } else if (parts[1] === '-damage' || parts[1] === '-heal' || parts[1] === '-sethp') {
      const v = parts[3] || '';
      if (/fnt/.test(v) || v.startsWith('0 ')) hp[side][nick] = 0;
      else { const [cur, max] = v.split(' ')[0].split('/').map(Number); if (max) hp[side][nick] = cur / max; }
    } else if (parts[1] === 'faint') {
      hp[side][nick] = 0; fainted[side].add(nick);
    } else if (parts[1] === '-mega') {
      mega[side] = nick;
    }
  }
  const out = {seed: path.basename(file, '.log.json'), file: path.relative(root, file), turns: d.turns,
    timestamp: d.timestamp, players: {A: d.p1, B: d.p2}};
  for (const [side, key] of [['p1', 'A'], ['p2', 'B']]) {
    const team = sides[side];
    const entries = team.map(entryOf);
    const brought = picks[side].map(i => entries[i]);
    const nicks = picks[side].map(i => team[i].name || team[i].species);
    // a brought Pokémon that never came in is still at full HP
    const left = nicks.map(nk => (hp[side][nk] === undefined ? 1 : hp[side][nk]));
    const megaIdx = mega[side] ? nicks.indexOf(mega[side]) : -1;
    out[key] = {
      team: entries, sets: team.map(() => 'Foul Play self-play'), brought,
      alive: left.filter(v => v > 0).length, hp: +left.reduce((a, b) => a + b, 0).toFixed(3),
      tera: megaIdx >= 0 ? dex.species.get(brought[megaIdx]).baseSpecies : null,
    };
  }
  out.winner = d.winner === d.p1 ? 'A' : d.winner === d.p2 ? 'B' : null;
  if (!out.winner) { skipped++; continue; }
  process.stdout.write(JSON.stringify(out) + '\n');
  n++;
}
process.stderr.write(`extracted ${n} battles, skipped ${skipped}\n`);
