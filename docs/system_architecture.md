# System Architecture and Data Flow

The product has two independent EOD publication channels. Historical Analytics is pinned
to its accepted release; Provisional Analytics displays the observed valid subset with
coverage and blocked dependencies. WebSocket VN-Index and the 20-stock realtime trial
remain separate collectors. Neither is a substitute for full-market EOD validation.

```mermaid
flowchart TD
  GH[GitHub Actions: 17:30 / 20:30 / 07:30 Vietnam] --> R[Isolated cloud runtime]
  D[Private Google Drive API: bootstrap and channel heads] --> R
  R --> L[Calendar, session ledger and bounded retry planner]
  L -->|Eligible missing sessions| SSI[SSI REST collection and immutable raw]
  L -->|Nothing eligible| NO[NO_OP: zero SSI calls]
  SSI --> Q[Pairing, availability, quarantine and coverage]
  Q --> G[Scoped indicator and regime gates]
  G --> H[Historical release only if verified]
  G --> P[Independent Provisional release]
  H --> D
  P --> D
  D --> C[Dashboard: staged restore, SHA-256, channel contract]
  C --> UI[Historical and Provisional panels]
  W[VN-Index WebSocket] --> I[Separate intraday raw and charts]
```

The cloud runner restores bootstrap, overlays both current channels, and verifies producer
contracts before planning. Bootstrap now carries referenced quarantine evidence and
declared PNG/SVG/HTML outputs. A consumer may hydrate missing immutable bootstrap files;
an existing file with the wrong hash is rejected. Evidence recovery requires the exact
producer-declared SHA-256; it never synthesizes a price.

Release payloads and transport manifests are distinct. The transport manifest supplies
path/size/hash; the producer manifest supplies financial status and output hashes. The
channel head binds both. Paths are normalized and confined to approved roots. A release
with the same ID is checked again rather than automatically trusted. Each channel sync
reports its own result, so failure of Historical does not stop Provisional.

The nine existing indicators feed five rule groups plus UNCLASSIFIED. ALL uses VN-Index
Return as a **HOSE reference**, while breadth and returns retain HOSE, HNX and UPCOM scope.
No three-exchange composite index is inferred. Financial formulas and thresholds were
not changed in Stage F. See [dictionary and ledger](data_dictionary.md) and
[quality policies](eod_quality_policies.md).

Drive for desktop ZIP backups under `G:\Drive của tôi\MarketPulseVietnam_Backup` and
the Drive API `marketpulse/` object namespace are separate mechanisms. GitHub runners
use the API and do not depend on drive letter G: or a running laptop. The local Dashboard
still requires its own server to be running.
