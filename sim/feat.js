// In-browser team features: the same 20 numbers as sim/src/team_features.js, computed from the compact
// per-Pokémon attributes in site_data.json. Shared by the page and the node check (check_feat.js).
function teamFeatures(A, chart) {
  // A: array of attribute objects (one per member); chart[def][atk]: 1 weak, 2 resist, 3 immune, 0 neutral
  const T = chart.length, n = A.length;
  let weakStackMax = 0, nUnresisted = 0, nWeak3 = 0;
  for (let t = 0; t < T; t++) {
    let w = 0, r = 0;
    for (const m of A) {
      let e = 0;
      if (m.imm === t) e = -99;
      else for (const ty of m.t) { const c = chart[ty][t]; e += c === 1 ? 1 : c === 2 ? -1 : c === 3 ? -10 : 0; }
      if (e > 0) w++; else if (e < 0) r++;
    }
    weakStackMax = Math.max(weakStackMax, w - r);
    if (r === 0) nUnresisted++;
    if (w >= 3) nWeak3++;
  }
  const hit = new Set(), stab = new Set();
  for (const m of A) { for (const ty of m.dmg) for (let t = 0; t < T; t++) if (chart[t][ty] === 1) hit.add(t); for (const s of m.stab) stab.add(s); }
  const sum = k => A.reduce((a, m) => a + m[k], 0);
  const phys = sum('phys');
  return {
    weakStackMax, nUnresisted, nWeak3, seCoverage: hit.size, stabTypes: stab.size,
    fastCount: A.filter(m => m.spe >= 100).length, slowCount: A.filter(m => m.spe <= 50).length,
    speedControl: sum('spc'), hazards: sum('haz'), hazardRemoval: sum('rem'), recovery: sum('rec'), setup: sum('set'),
    statusers: sum('sta'), pivots: sum('piv'), priority: sum('pri'), weatherSetter: A.some(m => m.wx) ? 1 : 0,
    attackBalance: 1 - Math.abs(2 * phys / n - 1), avgBulk: sum('bulk') / n, avgBST: sum('bst') / n,
    hasMega: A.some(m => m.mega) ? 1 : 0,
  };
}
if (typeof module !== 'undefined') module.exports = {teamFeatures};
