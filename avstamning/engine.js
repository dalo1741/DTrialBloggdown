/* Avstämningsmotor: STP-intäkter (sida A, bokförda intäktstransaktioner)
 * mot bank/utbetalning (sida B). Ren logik utan DOM, testbar i Node.
 *
 * A: {id, ref, payoutRef?, date:'YYYY-MM-DD', amount, currency}
 * B: {id, ref, date, amount, currency}
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Engine = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  const DEFAULTS = {
    amountTolerance: 0.01,   // absolut tolerans (valuta) för "exakt" match
    feeTolerancePct: 0,      // tillåten avvikelse i % (t.ex. avgift som dragits) för gruppmatch
    dateWindowDays: 3,       // fönster för fuzzy-match på belopp+datum
    useFuzzy: true
  };

  const round2 = n => Math.round(n * 100) / 100;
  const dayDiff = (a, b) => Math.abs((Date.parse(a) - Date.parse(b)) / 86400000);

  function reconcile(A, B, opts) {
    const o = Object.assign({}, DEFAULTS, opts || {});
    const usedA = new Set(), usedB = new Set();
    const matches = [];

    const add = (rule, as, bs, status) => {
      const sumA = round2(as.reduce((s, x) => s + x.amount, 0));
      const sumB = round2(bs.reduce((s, x) => s + x.amount, 0));
      as.forEach(x => usedA.add(x.id)); bs.forEach(x => usedB.add(x.id));
      matches.push({ rule, status, a: as, b: bs, sumA, sumB, diff: round2(sumA - sumB) });
    };
    const classify = (sumA, sumB) => {
      const d = Math.abs(sumA - sumB);
      if (d <= o.amountTolerance) return 'matchad';
      if (o.feeTolerancePct > 0 && d <= Math.abs(sumA) * o.feeTolerancePct / 100) return 'matchad_avgift';
      return 'avvikelse';
    };

    // Regel 1: gruppmatch via payoutRef (många intäkter -> en utbetalning)
    const byPayout = new Map();
    A.forEach(a => { if (a.payoutRef) (byPayout.get(a.payoutRef) || byPayout.set(a.payoutRef, []).get(a.payoutRef)).push(a); });
    const bByRefAll = new Map();
    B.forEach(b => { if (b.ref) (bByRefAll.get(b.ref) || bByRefAll.set(b.ref, []).get(b.ref)).push(b); });
    for (const [pref, group] of byPayout) {            // betalning + avgifter med samma ref summeras
      const bs = (bByRefAll.get(pref) || []).filter(b => !usedB.has(b.id));
      if (!bs.length) continue;
      const sumA = round2(group.reduce((s, x) => s + x.amount, 0));
      add('R1 Utbetalningsreferens', group, bs, classify(sumA, round2(bs.reduce((s, x) => s + x.amount, 0))));
    }

    // Regel 2: 1:1 på exakt referens
    const freeB = () => B.filter(b => !usedB.has(b.id));
    const bRef = new Map(freeB().map(b => [b.ref, b]));
    for (const a of A) {
      if (usedA.has(a.id) || !a.ref) continue;
      const b = bRef.get(a.ref);
      if (b && !usedB.has(b.id)) add('R2 Referens', [a], [b], classify(a.amount, b.amount));
    }

    // Regel 3: fuzzy på belopp + datumfönster (+ samma valuta), 1:1
    if (o.useFuzzy) {
      for (const a of A) {
        if (usedA.has(a.id)) continue;
        let best = null, bestD = Infinity;
        for (const b of B) {
          if (usedB.has(b.id) || b.currency !== a.currency) continue;
          if (Math.abs(a.amount - b.amount) > o.amountTolerance) continue;
          const d = dayDiff(a.date, b.date);
          if (d <= o.dateWindowDays && d < bestD) { best = b; bestD = d; }
        }
        if (best) add('R3 Belopp+datum', [a], [best], 'matchad_osaker');
      }
    }

    const unmatchedA = A.filter(a => !usedA.has(a.id));
    const unmatchedB = B.filter(b => !usedB.has(b.id));
    const sum = xs => round2(xs.reduce((s, x) => s + x.amount, 0));
    const summary = {
      totalA: sum(A), totalB: sum(B), totalDiff: round2(sum(A) - sum(B)),
      matchat: matches.filter(m => m.status === 'matchad' || m.status === 'matchad_avgift').length,
      osakra: matches.filter(m => m.status === 'matchad_osaker').length,
      avvikelser: matches.filter(m => m.status === 'avvikelse').length,
      omatchadA: unmatchedA.length, omatchadB: unmatchedB.length,
      omatchatBeloppA: sum(unmatchedA), omatchatBeloppB: sum(unmatchedB),
      avgifterB: sum(B.filter(b => b.kind === 'fee')),
      avvikelseBelopp: round2(matches.filter(m => m.status === 'avvikelse').reduce((s, m) => s + m.diff, 0))
    };
    return { matches, unmatchedA, unmatchedB, summary, options: o };
  }

  /* Avstämning per clearingkonto. A = bokförd försäljning (debet clearing, netto efter reversals),
   * B = avräkning (kredit clearing: betalningar + avgifter). Saldo = A - B ska vara 0. */
  function reconcileByAccount(A, B, opts) {
    const accts = [...new Set([...A, ...B].map(x => x.account || ''))].sort();
    const all = { matches: [], unmatchedA: [], unmatchedB: [], accounts: [] };
    for (const acc of accts) {
      const r = reconcile(A.filter(x => (x.account || '') === acc), B.filter(x => (x.account || '') === acc), opts);
      r.matches.forEach(m => m.account = acc); r.unmatchedA.forEach(x => all.unmatchedA.push(x)); r.unmatchedB.forEach(x => all.unmatchedB.push(x));
      all.matches.push(...r.matches);
      const reversals = round2(A.filter(x => (x.account || '') === acc && x.amount < 0).reduce((s, x) => s + x.amount, 0));
      all.accounts.push(Object.assign({ account: acc, reversals }, r.summary, { saldo: r.summary.totalDiff }));
    }
    const sumK = k => round2(all.accounts.reduce((s, a) => s + a[k], 0));
    const cnt = k => all.accounts.reduce((s, a) => s + a[k], 0);
    all.summary = { totalA: sumK('totalA'), totalB: sumK('totalB'), totalDiff: sumK('totalDiff'), matchat: cnt('matchat'), osakra: cnt('osakra'),
      avvikelser: cnt('avvikelser'), omatchadA: cnt('omatchadA'), omatchadB: cnt('omatchadB'), omatchatBeloppA: sumK('omatchatBeloppA'),
      omatchatBeloppB: sumK('omatchatBeloppB'), avvikelseBelopp: sumK('avvikelseBelopp'), avgifterB: sumK('avgifterB') };
    return all;
  }

  return { reconcile, reconcileByAccount, DEFAULTS };
});
