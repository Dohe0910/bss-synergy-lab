// One record per finished battle of a simulator batch: teams, the three brought (lead first), winner,
// how close it was, and team features for both sides.
// Usage: node src/extract_battles.js <runDir>... > battles.jsonl      (e.g. ../runs/mvp/b01)
'use strict';
const fs = require('fs');
const path = require('path');
const {dex, PS} = require('./sets');
const {features, entrySpecies} = require('./team_features');

const LOGS = path.join(PS, 'logs');
const logIndex = {};
(function walk(d) {
  for (const f of fs.readdirSync(d, {withFileTypes: true})) {
    const p = path.join(d, f.name);
    if (f.isDirectory()) walk(p);
    else if (f.name.endsWith('.log.json') && p.includes('gen9championsbssregmc')) logIndex[f.name.replace('.log.json', '')] = p;
  }
})(LOGS);

const entryOf = set => { const {sp, mega} = entrySpecies(set); return sp.name; };
let n = 0, skipped = 0;
for (const runDir of process.argv.slice(2)) {
  const batch = path.basename(runDir);
  const games = {};
  for (const l of fs.readFileSync(path.join(runDir, 'games.jsonl'), 'utf8').split('\n').filter(Boolean)) {
    const g = JSON.parse(l); games[g.g] = g;
  }
  const rooms = {};
  for (const f of fs.readdirSync(runDir).filter(f => /^w\d+_[ab]\.jsonl$/.test(f))) {
    for (const l of fs.readFileSync(path.join(runDir, f), 'utf8').split('\n').filter(Boolean)) {
      const r = JSON.parse(l);
      if (r.room && r.won !== null && !r.skipped && !r.error) rooms[r.g] = r.room;
    }
  }
  for (const [g, room] of Object.entries(rooms)) {
    const file = logIndex[room.replace(/^battle-/, '')];
    let d;
    try { d = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { skipped++; continue; }
    if (!d.winner || !d.p1team || !d.p2team || (d.endType && d.endType !== 'normal')) { skipped++; continue; }
    const picks = {};
    for (const l of d.inputLog) {
      const m = l.match(/^>(p[12]) team (.+)$/);
      if (m) picks[m[1]] = m[2].split(',').map(x => +x.trim() - 1);
    }
    if (!picks.p1 || !picks.p2) { skipped++; continue; }
    const hp = {p1: {}, p2: {}}, mega = {p1: null, p2: null};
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
      } else if (parts[1] === 'faint') hp[side][nick] = 0;
      else if (parts[1] === '-mega') mega[side] = nick;
    }
    const gm = games[g];
    const out = {batch, g: +g, pair: gm.pair, swap: gm.swap, room, turns: d.turns};
    for (const [side, key] of [['p1', 'A'], ['p2', 'B']]) {
      const team = side === 'p1' ? d.p1team : d.p2team;
      const entries = team.map(entryOf);
      const brought = picks[side].map(i => entries[i]);
      const nicks = picks[side].map(i => team[i].name || team[i].species);
      const left = nicks.map(nk => (hp[side][nk] === undefined ? 1 : hp[side][nk]));
      out[key] = {team: entries, brought, alive: left.filter(v => v > 0).length,
        hp: +left.reduce((a, b) => a + b, 0).toFixed(3),
        mega: mega[side] ? brought[nicks.indexOf(mega[side])] || null : null, f: features(team)};
    }
    out.winner = d.winner === d.p1 ? 'A' : d.winner === d.p2 ? 'B' : null;
    if (!out.winner) { skipped++; continue; }
    process.stdout.write(JSON.stringify(out) + '\n');
    n++;
  }
}
process.stderr.write(`extracted ${n} battles, skipped ${skipped}\n`);
