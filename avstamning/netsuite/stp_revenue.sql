-- Sida A: bokförd försäljning på clearingkonton = DEBET clearing (kredit intäkt, debet clearing),
-- netto efter reversals (debet - kredit). Transaktioner som berör bank eller avgiftskonto räknas
-- som avräkning (sida B) och exkluderas här.
-- Bank = kontotyp Bank med kontonummer 19xxxx (exkl. 1999xx migration). Avgiftskonto = 4900. ANPASSA fältet för utbetalnings-/settlementref.
SELECT
  t.id                       AS id,
  t.tranid                   AS ref,
  t.custbody_payout_ref      AS payoutref,      -- ANPASSA: batch-/settlement-ID från inlösaren
  t.trandate                 AS datum,
  a.acctnumber               AS konto,
  (NVL(tal.debit,0) - NVL(tal.credit,0)) AS belopp,
  BUILTIN.DF(t.currency)     AS valuta
FROM transaction t
JOIN transactionaccountingline tal ON tal.transaction = t.id AND tal.posting = 'T'
JOIN account a ON a.id = tal.account
WHERE a.acctnumber IN ('1551','1552','1555','1556')
  AND t.trandate BETWEEN TO_DATE('{from}','YYYY-MM-DD') AND TO_DATE('{to}','YYYY-MM-DD')
  AND NOT EXISTS (SELECT 1 FROM transactionaccountingline x JOIN account xa ON xa.id = x.account
                  WHERE x.transaction = t.id AND x.posting = 'T' AND ((xa.accttype = 'Bank' AND xa.acctnumber LIKE '19%' AND xa.acctnumber NOT LIKE '1999%') OR xa.acctnumber = '4900'))
ORDER BY t.id, tal.account
