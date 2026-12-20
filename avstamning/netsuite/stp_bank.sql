-- EXEMPEL: bankposter som bokförts via camt-import på bankkontot. Anpassa konto och fält.
-- Referensen som matchar sida A (utbetalnings-ID) ligger ofta i memo, tranid eller ett eget fält
-- (t.ex. camt EndToEndId / AcctSvcrRef). Byt ut tl.memo nedan mot rätt kolumn.
SELECT
  t.id            AS id,
  tl.memo         AS ref,               -- ANPASSA: kolumn med utbetalningsreferens
  t.trandate      AS datum,
  tl.netamount    AS belopp,            -- positivt = insättning på bankkontot
  BUILTIN.DF(t.currency) AS valuta
FROM transaction t
JOIN transactionline tl ON tl.transaction = t.id
JOIN account a ON a.id = tl.account
WHERE a.acctnumber = '1930'             -- ANPASSA: bankkonto
  AND tl.netamount > 0
  AND t.trandate BETWEEN TO_DATE('{from}','YYYY-MM-DD') AND TO_DATE('{to}','YYYY-MM-DD')
ORDER BY t.id, tl.id
