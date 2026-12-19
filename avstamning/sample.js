/* Påhittad exempeldata (ingen verklig data). Ersätts av API-adapter i adapters.js */
(function (root) {
  let seed = 42; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const d = n => new Date(Date.UTC(2026, 10, 1 + n)).toISOString().slice(0, 10);
  const A = [], B = [];
  let id = 1;
  for (let p = 1; p <= 8; p++) {                       // 8 utbetalningar med 3-6 intäkter
    const n = 3 + Math.floor(rnd() * 4), pref = 'PAYOUT-' + (1000 + p); let tot = 0;
    for (let i = 0; i < n; i++) {
      const amt = Math.round((50 + rnd() * 950) * 100) / 100; tot += amt;
      A.push({ id: 'A' + id++, ref: 'STP-' + (5000 + id), payoutRef: pref, date: d(p * 3), amount: amt, currency: 'SEK' });
    }
    B.push({ id: 'B' + p, ref: pref, date: d(p * 3 + 2), amount: Math.round(tot * 100) / 100, currency: 'SEK' });
  }
  for (let i = 0; i < 6; i++) {                        // 1:1 på referens
    const amt = Math.round((100 + rnd() * 400) * 100) / 100, ref = 'DIRECT-' + (200 + i);
    A.push({ id: 'A' + id++, ref, date: d(30 + i), amount: amt, currency: 'SEK' });
    B.push({ id: 'B' + (20 + i), ref, date: d(31 + i), amount: amt, currency: 'SEK' });
  }
  B.find(b => b.ref === 'PAYOUT-1003').amount -= 37.5;           // avvikelse
  A.push({ id: 'A' + id++, ref: 'STP-NOREF', date: d(12), amount: 249, currency: 'SEK' });   // fuzzy-träff
  B.push({ id: 'B99', ref: 'BANKTXT-77', date: d(13), amount: 249, currency: 'SEK' });
  A.push({ id: 'A' + id++, ref: 'STP-MISSING', date: d(20), amount: 812.4, currency: 'SEK' }); // saknas i bank
  B.push({ id: 'B98', ref: 'OKAND-INBETALNING', date: d(22), amount: 1500, currency: 'SEK' });  // saknas i bokf.
  root.SAMPLE = { A, B };
})(typeof self !== 'undefined' ? self : this);
