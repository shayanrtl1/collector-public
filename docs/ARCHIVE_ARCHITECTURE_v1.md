# coin_one - Archive Architecture v1.0 (DRAFT for architect approval)
Date: 2026-12-28 | Author: Qwen (Quant/Strategy)
RULE: No archive implementation until this document is approved.

## 0. MEASURED FACTS (not estimates)
- Supabase db_size = 385 MB / 500 MB free cap -> headroom 115 MB
- public schema total = 372.7 MiB, 28 tables, 1,178,786 rows
- price_ticks: 1,000,642 rows | 189 MB table + 57 MB index = 246 MB | 257 B/row
- universe_b_pools: 105,152 rows | 59 MB + 34 MB = 93 MB | 923 B/row
- Daily ticks (last 3 full days): 46,154 / 39,710 / 39,488 -> avg ~41,800
- Growth = ~10.25 MiB/day ticks + ~0.5 MiB/day other = ~10.75 MiB/day
- TIME TO CAP: ~11 days (range 9-13)
- Verified backup: logical_2026-12-27_120606.zip | 88.4 MB | 1,178,786 rows
  SHA256 OK, binary-COPY structure OK, per-table counts OK. Copied off-machine.

## 1. ROLES - one writer per table
| Node | Role | Writer |
|---|---|---|
| Supabase | cloud ingestion buffer, hot data | YES (live pipeline) |
| Company PostgreSQL | PRIMARY archive, research source of truth | archive loader only |
| Laptop PostgreSQL | independent backup, offline analysis | NO - restore target only |

No two-way sync. If company node is unavailable, archive AND prune STOP.
Laptop never auto-promotes to primary.

## 2. TABLE OWNERSHIP (consumer-audited)
Keep in Supabase (live pipeline reads/writes):
  tokens, pairs, signals, outcomes, outcome_revisions,
  security_field_corrections, orphan_audit, feature_vectors_v2,
  capability_shadow, capability_matrix_snapshot,
  concentration_audits, concentration_probes,
  sellability_static, sellability_test, re_evaluation_queue

Archive candidates (ZERO live-pipeline consumers, verified by grep):
  signals_snapshot_pre_tz_migration      6,510 rows  5.7 MB  refs=0
  outcomes_archive_pre_v06               3,497 rows  0.6 MB  refs=0
  signals_backup_pre_timezone_migration  6,510 rows  5.4 MB  refs=1 (migrate_timezone.py only)
  universe_b_pools                     105,152 rows   93 MB  refs=4 (UB tooling only)
  + 6 other dead backup/legacy tables   ~1,300 rows  ~0.6 MB

Rolling archive target:
  price_ticks (85% of all rows) - hot window in Supabase, cold in archive
  job_runs - optional, after consumer audit

## 3. REAL KEYS (measured, NOT assumed)
| table | PK | other constraints |
|---|---|---|
| price_ticks | tick_id | FK pair_id->pairs (no cascade); FK token_id->tokens ON DELETE CASCADE |
| signals | id | UQ decision_id; UQ idempotency_key; UQ(pair_address,evaluation_stage); self-FK parent_decision_id |
| tokens | token_id | UQ(chain, token_address)  <-- column is "chain", NOT "chain_id" |
| pairs | pair_id | UQ(token_id,pair_address); FK token_id->tokens CASCADE |
| outcomes | outcome_id | UQ(decision_id,horizon_minutes) |
| job_runs | run_id | - |
| universe_b_pools | id (uuid) | UQ(pool_address) |
| signals_snapshot_pre_tz_migration | NONE | created by CTAS - no PK |
| outcomes_archive_pre_v06 | NONE | created by CTAS - no PK |

DANGER: price_ticks.token_id has ON DELETE CASCADE.
Deleting a token silently deletes all its ticks. NEVER prune tokens.

## 4. BATCH STATE MACHINE
PENDING -> EXPORTED -> VERIFIED -> RESTORE_TESTED -> COMMITTED -> PRUNED
Failure -> FAILED or RETRYABLE. Resume from last valid state, never restart.
Forbidden: jumping VERIFIED -> PRUNED without RESTORE_TESTED.

## 5. MANIFEST (lives in ARCHIVE, never in Supabase)
archive_batches(batch_id, source_snapshot_id, table_name, cutoff_frozen,
  row_count, content_hash, pk_range, pg_version, created_at, exported_at,
  verified_at, restore_tested_at, committed_at, pruned_at, status)
archive_batch_items(batch_id, table_name, record_pk)

Membership table must NOT live in Supabase (it would consume the space we free).

## 6. HASH DEFINITION
content_hash = SHA256( binary_COPY( SELECT <cols> FROM <t>
                                    WHERE <membership> ORDER BY <pk> ) )
Binary COPY is exact for float8 and timestamptz (no rounding).
Same query, same order, same PG major version on both sides.
Record pg_version in manifest.

## 7. PRUNE RULES
FORBIDDEN: DELETE WHERE observed_at < NOW() - INTERVAL '30 days'
REQUIRED:  DELETE WHERE pk = ANY($1) using ONLY verified batch members
           (chunks of 5000 ids)
Reason: a late-arriving tick with an old timestamp is NOT a batch member
        and must survive.
FORBIDDEN: ON CONFLICT DO NOTHING without content comparison.
           Same PK + different content must RAISE, not silently skip.

## 8. WHOLE-TABLE BATCH (for tables without PK)
For CTAS tables with no PK, membership = entire table at snapshot.
Verify by full-table count + content hash. Prune = DROP TABLE after
verified restore. Atomic, no per-row membership needed.

## 9. PILOT SEQUENCE
| phase | target | frees | risk |
|---|---|---|---|
| P1 | signals_snapshot_pre_tz_migration (whole-table) | 5.7 MB | zero consumers, duplicate of sibling table |
| P2 | universe_b_pools (has PK id) | 93 MB | UB tooling only |
| P3 | outcomes_archive_pre_v06 + 6 dead tables | ~1.2 MB | zero consumers |
| P4 | price_ticks rolling by tick_id | ongoing | needs exact membership |

P1+P2+3 = ~100 MB freed -> headroom 115 -> 215 MB -> ~20 days instead of 11.

## 10. OPEN QUESTIONS FOR ARCHITECT
Q1. PostgreSQL presence on company PC is UNVERIFIED. An earlier audit found
    no pg_dump.exe / psql on that machine. Must confirm before any transfer.
Q2. Shared snapshot: pg_export_snapshot() + SET TRANSACTION SNAPSHOT on
    session pooler (5432) for small tables. For price_ticks (1M rows) a long
    transaction risks timeout/bloat. Per-chunk with recorded drift instead?
Q3. Retention window for price_ticks: 30 days frees only ~45 MB because 81%
    of volume is in the last 3 weeks. Is 14 days acceptable for research?
Q4. universe_b_pools: move to archive PostgreSQL, or to Parquet+DuckDB as
    architect recommended? It is research data, not operational.

## 11. EXPLICIT NON-GOALS
- No two-way database sync
- No date-based prune
- No direct write to main table without staging
- No change to APPROVED/REJECTED/UNVERIFIED thresholds
- No upper()/lower() "fix" for base58 addresses
- No stopping the live pipeline (only manual migrations/prunes are gated)

## 12. KNOWN DEBTS (logged, NOT fixed)
D1. 701 lowercase Solana mints in tokens (of 4,528); 733 signals affected.
    339 addresses also contain invalid base58 chars [0OIl].
    case_collision_groups = 0  -> repair is collision-safe.
    recoverable_from_universe_b = 71 (10%) using our own on-chain mints.
    Remaining 630 need an external canonical source (DexScreener baseToken.address).
    NEW LEAK IS CLOSED: lowercase_n = 0 in all of the last 8 weeks.
D2. Decoder validation is limited to 311 overlap pools (REAL_MISMATCH=0).
    Architect requires independent sampling of NON-overlap pools, old vs new,
    WSOL vs unusual mints, before claiming full accuracy.
D3. Mint naming: offsets 43/75 are BYTE-SORTED, not semantic.
    Rename to mint_a / mint_b; derive base/quote only from settlement-asset rule.
D4. PumpSwap census = 905,337 pools (complete pagination). Stored slice =
    105,147 (11.61%). Full baseline needs ~801 MiB -> impossible on free tier.
D5. Bulk insert used executemany = 24.15 ms/row (42 min for 105k rows).
    Must switch to COPY + staging + INSERT ON CONFLICT.
