const assert = require('assert');
const { reconcile } = require('./engine');
const mk = (id, ref, amount, extra) => Object.assign({ id, ref, date: '2026-11-10', amount, currency: 'SEK' }, extra);

// Gruppmatch: tre intäkter -> en utbetalning
let r = reconcile([mk('A1','x1',100,{payoutRef:'P1'}), mk('A2','x2',50.5,{payoutRef:'P1'})], [mk('B1','P1',150.5)]);
assert.equal(r.matches.length, 1); assert.equal(r.matches[0].status, 'matchad'); assert.equal(r.matches[0].a.length, 2);

// Avvikelse i grupp
r = reconcile([mk('A1','x1',100,{payoutRef:'P1'})], [mk('B1','P1',90)]);
assert.equal(r.matches[0].status, 'avvikelse'); assert.equal(r.matches[0].diff, 10); assert.equal(r.summary.avvikelseBelopp, 10);

// Avgiftstolerans
r = reconcile([mk('A1','x1',100,{payoutRef:'P1'})], [mk('B1','P1',98)], { feeTolerancePct: 3 });
assert.equal(r.matches[0].status, 'matchad_avgift');

// 1:1 referens
r = reconcile([mk('A1','R9',70)], [mk('B1','R9',70)]);
assert.equal(r.matches[0].rule.slice(0,2), 'R2');

// Fuzzy inom fönster, men inte utanför, och inte annan valuta
r = reconcile([mk('A1','a',249)], [mk('B1','b',249,{date:'2026-11-12'})]);
assert.equal(r.matches[0].status, 'matchad_osaker');
r = reconcile([mk('A1','a',249)], [mk('B1','b',249,{date:'2026-11-20'})]);
assert.equal(r.matches.length, 0); assert.equal(r.summary.omatchadA, 1); assert.equal(r.summary.omatchadB, 1);
r = reconcile([mk('A1','a',249)], [mk('B1','b',249,{currency:'EUR'})]);
assert.equal(r.matches.length, 0);

// Varje rad används högst en gång
r = reconcile([mk('A1','a',10), mk('A2','b',10)], [mk('B1','c',10)]);
assert.equal(r.matches.length, 1); assert.equal(r.unmatchedA.length, 1);

// Betalning + avgift med samma ref summeras mot försäljning (per konto, reversal nettar)
const { reconcileByAccount } = require('./engine');
r = reconcileByAccount(
  [mk('A1','s1',1000,{payoutRef:'P1',account:'1555'}), mk('A2','s2',-50,{payoutRef:'P1',account:'1555'}), mk('A3','s3',200,{payoutRef:'Q1',account:'1556'})],
  [mk('B1','P1',930,{account:'1555',kind:'payment'}), mk('B2','P1',20,{account:'1555',kind:'fee'}), mk('B3','Q1',150,{account:'1556',kind:'payment'})]);
assert.equal(r.accounts.length, 2);
const a1555 = r.accounts.find(a => a.account === '1555'), a1556 = r.accounts.find(a => a.account === '1556');
assert.equal(a1555.saldo, 0); assert.equal(a1555.reversals, -50); assert.equal(a1555.avgifterB, 20); assert.equal(a1555.avvikelser, 0);
assert.equal(a1556.avvikelser, 1); assert.equal(r.summary.avvikelseBelopp, 50);

// Exempeldata
global.self = global; require('./sample');
r = reconcile(SAMPLE.A, SAMPLE.B);
assert.equal(r.summary.avvikelser, 1); assert.equal(r.summary.osakra, 1);
assert.equal(r.summary.omatchadA, 1); assert.equal(r.summary.omatchadB, 1);
console.log('OK', JSON.stringify(r.summary));
