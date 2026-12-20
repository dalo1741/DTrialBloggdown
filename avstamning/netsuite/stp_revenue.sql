-- EXEMPEL: anpassa konto, transaktionstyp och fält till era STP-intäkter.
-- {from} och {to} ersätts av servern (validerade YYYY-MM-DD). Behåll ORDER BY på unik nyckel.
SELECT
  t.id            AS id,
  t.tranid        AS ref,
  t.custbody_payout_ref AS payoutref,   -- ANPASSA: fält som kopplar intäkt till utbetalning
  t.trandate      AS datum,
  tl.netamount * -1 AS belopp,
  BUILTIN.DF(t.currency) AS valuta
FROM transaction t
JOIN transactionline tl ON tl.transaction = t.id
JOIN account a ON a.id = tl.account
WHERE a.acctnumber = '3522'              -- ANPASSA: intäktskonto
  AND t.trandate BETWEEN TO_DATE('{from}','YYYY-MM-DD') AND TO_DATE('{to}','YYYY-MM-DD')
  AND tl.mainline = 'F'
ORDER BY t.id
