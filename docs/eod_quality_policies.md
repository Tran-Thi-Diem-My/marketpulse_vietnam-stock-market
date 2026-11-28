# Coverage and Publication Policies

Policy version: `EOD_QUALITY_1C_V1`. Stage F does not relax policy to increase coverage.

Availability has seven states: VALID, VERIFIED_NO_TRADE, INELIGIBLE, EMPTY_UNRESOLVED,
MISSING_DATA, INVALID_DATA and UNPAIRED_OR_CONFLICTING. No-trade and ineligible require
time-valid, reviewed evidence with a matching file SHA and interval coverage. An empty
SSI response alone remains unresolved.

Expected universe size, proven eligible universe size, valid observations and unresolved
observations are separate quantities. `eligibleCount` can be null even when
`expectedCount` is known. Observed coverage uses the disclosed expected universe; it
must not be presented as complete eligible-population coverage. Whole-day quarantine
removes an observation from the analytical copy, not from expected ledger membership.
Bounds for unresolved directions are conditional diagnostics, never substituted inputs.

Historical/Verified requires the producer PASS contract and scoped dependencies. The
pre-existing `all_vnindex_confirmed_ea470857f4` release through 17/11/2026 is a documented
legacy migration exception: its BNW 14/04/2026 limitation is still disclosed. Restoring
that immutable release does not certify BNW or authorize a new exception.

Provisional can publish available single-session indicators while unresolved coverage
is disclosed. It cannot replace Historical. On the accepted 27/11 release, seven
single-session indicators are PROVISIONAL; MA5, A/D Line and official Market Regime are
BLOCKED. The official regime label remains null / INDETERMINATE. A calculated research
value or five-rule match alone cannot override a blocked publication gate.

MA5 requires the actual five expected sessions. A/D Line requires the entire declared
origin chain. Regime dependencies also include previous-session MA20 liquidity and lagged
quantile windows/minimum counts. Insufficient history remains a reason for withholding
classification. See [existing rule definitions](market_regime_rules.md).

The Dashboard labels Historical, Provisional and opt-in Preview independently. Preview
selects a validated saved candidate containing the requested session, even after a newer
single-day candidate arrives. It never fills UNKNOWN prices and does not claim that a
preview session is confirmed. The market-state card uses the latest confirmed state
for the selected scope. ALL references VN-Index (HOSE), not a three-exchange index.
