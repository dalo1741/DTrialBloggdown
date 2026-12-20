-- Sida B: avräkning på clearingkonton = KREDIT clearing.
--   betalning: debet bank, kredit clearing (camt-import)  -> kind = 'payment'
--   avgift:    bokas mot avgiftskonto                      -> kind = 'fee'
-- Belopp = kredit - debet, d.v.s. tecknet som posten faktiskt har på clearingkontot,
-- så en avgift ger rätt effekt oavsett hur den bokas.
-- Bank = kontotyp Bank med kontonummer 19xxxx (exkl. 1999xx migration). Avgiftskonto = 4900. ANPASSA fältet som bär utbetalningsreferensen
-- (camt EndToEndId/AcctSvcrRef eller memo) så att den matchar payoutref på sida A.
SELECT
  t.id                       AS id,
  NVL(t.custbody_payout_ref, tal.memo) AS ref,   -- ANPASSA
  t.trandate                 AS datum,
  a.acctnumber               AS konto,
  (NVL(tal.credit,0) - NVL(tal.debit,0)) AS belopp,
  CASE WHEN EXISTS (SELECT 1 FROM transactionaccountingline x JOIN account xa ON xa.id = x.account
                    WHERE x.transaction = t.id AND x.posting = 'T' AND xa.acctnumber = '4900')
       THEN 'fee' ELSE 'payment' END AS kind,
  BUILTIN.DF(t.currency)     AS valuta
FROM transaction t
JOIN transactionaccountingline tal ON tal.transaction = t.id AND tal.posting = 'T'
JOIN account a ON a.id = tal.account
WHERE a.acctnumber IN ('1551','1552','1555','1556')
  AND t.trandate BETWEEN TO_DATE('{from}','YYYY-MM-DD') AND TO_DATE('{to}','YYYY-MM-DD')
  AND EXISTS (SELECT 1 FROM transactionaccountingline x JOIN account xa ON xa.id = x.account
              WHERE x.transaction = t.id AND x.posting = 'T' AND ((xa.accttype = 'Bank' AND xa.acctnumber LIKE '19%' AND xa.acctnumber NOT LIKE '1999%') OR xa.acctnumber = '4900'))
ORDER BY t.id, tal.account
