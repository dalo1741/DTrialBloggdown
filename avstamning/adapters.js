/* Datakällor. Alla adaptrar returnerar {A:[...], B:[...]} enligt formatet i engine.js.
 * API-adaptern är en mall: fyll i URL, auth och fältmappning när API-specen finns. */
(function (root) {
  const num = v => Number(String(v).replace(/\s/g, '').replace(',', '.'));

  function parseCSV(text) {
    const sep = text.indexOf(';') > -1 && text.indexOf(';') < text.indexOf('\n') ? ';' : ',';
    const lines = text.trim().split(/\r?\n/); const head = lines.shift().split(sep).map(s => s.trim().toLowerCase());
    return lines.map(l => { const c = l.split(sep); const o = {}; head.forEach((h, i) => o[h] = (c[i] || '').trim()); return o; });
  }
  const mapRow = (r, i, pre) => ({
    id: r.id || pre + (i + 1), ref: r.ref || r.referens || '', payoutRef: r.payoutref || r.utbetalningsref || '',
    date: r.date || r.datum, amount: num(r.amount || r.belopp), currency: r.currency || r.valuta || 'SEK'
  });
  const fromCSV = (textA, textB) => ({
    A: parseCSV(textA).map((r, i) => mapRow(r, i, 'A')), B: parseCSV(textB).map((r, i) => mapRow(r, i, 'B'))
  });

  // MALL: ersätt med riktiga endpoints. Anropas från webbläsaren, så API:t måste tillåta CORS
  // eller gå via en proxy. Lägg aldrig hemliga nycklar i klientkod.
  async function fromAPI(cfg) {
    const get = async u => (await fetch(u, { headers: cfg.headers || {} })).json();
    const [rev, bank] = await Promise.all([get(cfg.revenueUrl), get(cfg.bankUrl)]);
    return {
      A: rev.map((r, i) => ({ id: r.id, ref: r.reference, payoutRef: r.payoutId, date: r.date, amount: r.amount, currency: r.currency })),
      B: bank.map((b, i) => ({ id: b.id, ref: b.reference, date: b.bookingDate, amount: b.amount, currency: b.currency }))
    };
  }
  root.Adapters = { fromCSV, fromAPI, parseCSV };
})(typeof self !== 'undefined' ? self : this);
