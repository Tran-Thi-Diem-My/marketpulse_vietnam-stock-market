# EOD Data Dictionary and Session Ledger Schema

Canonical field contracts are implemented in `src/eod_sync/core.py`,
`src/eod_sync/scoped_quality.py` and existing [indicator methodology](methodology.md).
CSV trading dates are exchange-session dates in `YYYY-MM-DD`; operational timestamps
include a timezone. Scheduling and ledger evaluation use Asia/Ho_Chi_Minh (UTC+7).

| Artifact / fields | Meaning and constraints |
|---|---|
| `raw/` SSI payloads | Source responses and request evidence; immutable inputs, not corrected in place |
| `board`, `symbol`, `tradingDate` | Stock-day identity; a duplicate/conflicting pair is not silently accepted |
| `refPrice`, `priceChange`, `return_pct` | Official current-reference return method; do not infer return from an unverified close basis |
| `totalMatch`, `totalMatchValue` | Matched shares / matched value in source contract; no conversion into foreign flow or market capitalization |
| `stock_day_audit.csv` | Pairing/validity per stock-day, including invalid and missing observations |
| `coverage_sidecar.csv` | Expected, eligible, valid, unresolved counts and observed/effective coverage; denominator certainty remains explicit |
| `scoped_readiness.csv` | One indicator/scope/session gate: VERIFIED, PROVISIONAL or BLOCKED and reason |
| Quarantine registry | Whole-stock-day or scoped exclusions with source SHA, evidence reference and review provenance; raw is retained |
| Producer `manifest.json` | Release status, channel quality contract, declared output hashes and lineage |
| Transport `storage-manifest.json` | File paths, byte counts, SHA-256 and packed-object references |
| Channel `active.json` | Release identity and immutable bundle binding; independent for Historical and Provisional |

Nine indicator keys (plus the separately gated `market_regime` result):

| Key | Unit / meaning |
|---|---|
| `net_breadth_pct` | %: 100 × (A − D) / valid return observations; distinct from realtime count A − D |
| `median_return_pct` | % median of finite valid returns |
| `ew_return_pct` | % equal-weight mean of finite valid returns |
| `ad_ratio` | A / D, special undefined/infinite cases are explicit |
| `avg_absolute_return_pct` | % mean absolute return |
| `return_dispersion_pct` | Percentage-point cross-sectional return dispersion, existing methodology |
| `up_down_value_ratio` | Up matched value / down matched value, gated on valid paired values |
| `net_breadth_ma5` | Five expected-session moving average; missing sessions cannot be compressed away |
| `ad_line` | Cumulative net advances from the declared origin; whole chain required |

`data/eod_sync/session_ledger.json` is schema version **2**, policy **EOD_QUALITY_1C_V1**.
Top-level fields include `schema_version`, `policy_version`, `timezone`, `updated_at`,
`active_release`, `provisional_active_release`, `latest_published_trading_date`,
`evaluated_through`, `summary_counts`, `sessions` and `board_entries`.
`sessions` is keyed by date; `board_entries` is a list of per-board records.
Each entry records calendar and session status, collection/validation/indicator/regime
readiness, release IDs by channel, attempt/success timestamps, retry count,
`retry_eligibility` and `next_eligible_retry_at`. A PROVISIONAL release does not turn an
unresolved session into a fully PUBLISHED Historical session.

Calendar status and availability status are different dimensions. A closed day is not a
missing trading session. Calendar coverage outside the verified range fails explicitly.
Ledger retry planning respects cooldown, retry budget and newer verified evidence.
The expected-source contract is checked per board; HTTP 200 or a nonempty response alone
does not prove completeness.

JSON `null` means missing, blocked or undefined as accompanied by metadata. It is not
zero or an unchanged stock. For valid observations A + D + U = valid count; unresolved
stocks remain outside that identity and are disclosed separately.
