# coin_one - Archive Architecture v1.1 (DRAFT for architect approval)
Supersedes v1.0. Date: 2026-12-29 | Author: Qwen (Quant/Strategy)
RULE: No archive implementation until this document is approved.

## 0. WHAT CHANGED FROM v1.0
- Q1 RESOLVED: local PostgreSQL EXISTS, is RUNNING, authenticated, destination created.
- Version compatibility CONFIRMED (both major 17) -> binary COPY hash strategy is valid.
- Pagination bug in existing archive_export.py PROVEN with data, not theorised.
- Company-side partial Parquet archive QUARANTINED (no manifest).
- Database isolation rule added (other projects on same server).

## 1. MEASURED FACTS
Supabase (project ref khlcjygdeebjxjatlydy):
- db_bytes = 410,531,507 = 391.5 MiB | free cap 500 MiB | headroom 108.5 MiB
- public schema: 28 base tables, 1,178,786 rows at last verified backup
- price_ticks = 1,082,153 rows (+81,511 since 2026-12-27 backup)
- server_version = 17.11
- Growth observed: 385 -> 392 MB in ~1 day = ~7 MB/day  -> ~15 days
- Growth from rows: ~40,755 rows/day x 257 B = ~10.5 MB/day -> ~10 days
- PLANNING DEADLINE: 10 days (conservative)

Local destination (company PC):
- Service postgresql-x64-17 : Running, StartType Automatic
- Binaries: E:\Program Files\PostgreSQL\17\bin  (NOT in PATH)
- Data dir: E:\Program Files\PostgreSQL\17\data
- Version 17.10 | listening 0.0.0.0:5432 and [::]:5432
- Auth: scram-sha-256 (all lines in pg_hba.conf). Password verified OK.
- Disk E: 777 GB free
- Target database coin_one CREATED, owner postgres, UTF8, 0 base tables
- Requires Administrator (UAC) to start/stop the service.

Verified backup (reference of record):
- logical_2026-12-27_120606.zip | 88.4 MB | 1,178,786 rows | 28 tables
- SHA256 OK + binary COPY structure OK + per-table counts OK. Copied off-machine.

## 2. DATABASE ISOLATION (HARD RULE)
This local server hosts other projects. NEVER touch:
  naghshclick (31 MB)  -- other project
  postgres    (97 MB)  -- default db, may hold other objects
Only coin_one is our workspace. Every query must confirm current_database()=coin_one.
On Supabase, only project khlcjygdeebjxjatlydy is ours. Another project in the same
browser account has 288 public tables and must never receive our SQL.

## 3. ROLES - one writer per table
| Node | Role | Writer |
| Supabase | cloud ingestion buffer, hot data | YES (GitHub Actions) |
| Company coin_one PG | PRIMARY archive, research source of truth | archive loader only |
| Laptop PG | independent backup, offline analysis | NO - restore target only |
No two-way sync. If company node unavailable, archive AND prune STOP.
Single-writer confirmed: all 3 CoinOne scheduled tasks are Disabled since 2026-12-13,
yet ticks are seconds old -> GitHub Actions is the sole writer. Do NOT enable tasks.

## 4. TABLE OWNERSHIP (consumer-audited by grep)
Keep in Supabase: tokens, pairs, signals, outcomes, outcome_revisions,
  security_field_corrections, orphan_audit, feature_vectors_v2, capability_shadow,
  capability_matrix_snapshot, concentration_audits, concentration_probes,
  sellability_static, sellability_test, re_evaluation_queue
Archive candidates (ZERO live-pipeline consumers):
  signals_snapshot_pre_tz_migration      6,510 rows  5.7 MB  refs=0
  outcomes_archive_pre_v06               3,497 rows  0.6 MB  refs=0
  signals_backup_pre_timezone_migration  6,510 rows  5.4 MB  refs=1 (migrate_timezone.py)
  universe_b_pools                     105,152 rows   93 MB  refs=4 (UB tooling only)
  + 6 other dead backup/legacy tables   ~1,300 rows  ~0.6 MB
Rolling target: price_ticks (85% of rows). job_runs optional after audit.

## 5. REAL KEYS (measured)
price_ticks        PK tick_id | FK pair_id->pairs (no cascade) | FK token_id->tokens CASCADE
signals            PK id | UQ decision_id | UQ idempotency_key | UQ(pair_address,evaluation_stage)
tokens             PK token_id | UQ(chain, token_address)   <-- column is "chain"
pairs              PK pair_id | UQ(token_id,pair_address) | FK token_id CASCADE
outcomes           PK outcome_id | UQ(decision_id,horizon_minutes)
outcome_revisions  COMPOSITE PK (decision_id, horizon_minutes, calculation_version)
job_runs           PK run_id
universe_b_pools   PK id (uuid) | UQ(pool_address)
orphan_audit       NO PK
signals_snapshot_pre_tz_migration / outcomes_archive_pre_v06 : NO PK (CTAS)
DANGER: price_ticks.token_id ON DELETE CASCADE. Deleting a token deletes its ticks.
        NEVER prune tokens.

## 6. PROVEN DEFECTS IN EXISTING archive_export.py (must fix before reuse)
B1 CRITICAL: pagination uses FIRST COLUMN, not the PK:
     pk = SELECT column_name ... ORDER BY ordinal_position LIMIT 1
     WHERE "{pk}" > last ORDER BY "{pk}" LIMIT 20000
   PROOF: outcome_revisions has 7,586 rows but only 4,089 distinct decision_id.
   First column decision_id is NOT unique -> keyset pagination silently drops rows.
   Currently harmless ONLY because 7,586 < 20,000 (single chunk). Becomes data loss
   the moment that table exceeds 20,000 rows. orphan_audit has no PK at all.
B2 HIGH: OUT hardcoded to C:\Users\USER\Coin one\... (laptop path). On the company PC
   mkdir(parents=True) would silently create a phantom folder on C:.
B3 MEDIUM: manifest snapshot_id = txid_current() -> that is a TRANSACTION id, not a
   snapshot id. Not resumable. Misleading label.
B4 MEDIUM: whole table accumulated in RAM before DataFrame. Last run 871k ticks;
   now 1,082,153.
B5 MEDIUM: restore_test checks SHA + row count only. No actual PostgreSQL restore.
   Architect's RESTORE_TESTED gate is therefore NOT satisfied.
B6 LOW: in parquet_restore_test.py, frames[table]=df inside the file loop keeps only
   the LAST monthly partition for price_ticks.
Also: company-side data_backup\archive_parquet had 5 files / 3.34 MB and NO manifest
-> quarantined as archive_parquet_PARTIAL_20261222_no_manifest. Not trustworthy.

## 7. BATCH STATE MACHINE
PENDING -> EXPORTED -> VERIFIED -> RESTORE_TESTED -> COMMITTED -> PRUNED
Failure -> FAILED or RETRYABLE. Resume from last valid state, never restart.
Forbidden: VERIFIED -> PRUNED without RESTORE_TESTED.

## 8. MANIFEST (in coin_one archive schema, NEVER in Supabase)
archive_batches(batch_id, source_snapshot_id, table_name, cutoff_frozen, row_count,
  content_hash, pk_range, source_pg_version, dest_pg_version, created_at, exported_at,
  verified_at, restore_tested_at, committed_at, pruned_at, status)
archive_batch_items(batch_id, table_name, record_pk)
Membership must NOT live in Supabase (it would consume the space we are freeing).

## 9. HASH DEFINITION (version risk now closed)
content_hash = SHA256( binary_COPY( SELECT <cols> FROM <t> WHERE <membership> ORDER BY <pk> ) )
Source 17.11 and destination 17.10 share major version 17 -> binary COPY format compatible.
Binary COPY is exact for float8 and timestamptz (no rounding).
Record both versions in manifest. For composite PKs, ORDER BY the FULL key tuple.

## 10. PRUNE RULES
FORBIDDEN: DELETE WHERE observed_at < NOW() - INTERVAL '30 days'
REQUIRED:  DELETE WHERE pk = ANY($1) using ONLY verified batch members (chunks of 5000)
Reason: a late-arriving tick with an old timestamp is not a batch member and must survive.
FORBIDDEN: ON CONFLICT DO NOTHING without content comparison. Same PK + different
           content must RAISE, not silently skip.
FORBIDDEN: any DELETE on tokens (cascades to price_ticks).

## 11. WHOLE-TABLE BATCH (tables without PK)
Membership = entire table at snapshot. Verify by full-table count + content hash.
Prune = DROP TABLE only after verified restore. Atomic, no per-row membership needed.

## 12. PILOT SEQUENCE
P1 signals_snapshot_pre_tz_migration (whole-table)   frees 5.7 MB   zero consumers
P2 universe_b_pools (PK id)                          frees  93 MB   UB tooling only
P3 outcomes_archive_pre_v06 + 6 dead tables          frees ~1.2 MB  zero consumers
P4 price_ticks rolling by tick_id                    ongoing        exact membership
P1+P2+3 ~= 100 MB freed -> headroom 108 -> 208 MiB -> ~20 days instead of 10.

## 13. OPEN QUESTIONS FOR ARCHITECT
Q2 Shared snapshot: pg_export_snapshot() + SET TRANSACTION SNAPSHOT on session pooler
   (5432) for small tables. For price_ticks (1.08M rows) a long read-only transaction
   risks timeout/bloat. Per-chunk with recorded drift instead? Which do you require?
Q3 Retention window for price_ticks: 30 days frees only ~45 MB because ~81% of volume
   is in the last 3 weeks. Is 14 days acceptable for research, or must we keep 30?
Q4 universe_b_pools: land in coin_one PostgreSQL, or Parquet+DuckDB as you recommended?
   It is research data, not operational. Note pyarrow 26.0.1 already installed,
   duckdb NOT installed.
Q5 NEW: local service StartType=Automatic but was Stopped since 2026-12-16. After the
   next reboot, will it auto-start? If not, archive jobs must fail closed (which the
   state machine already requires). Do you want an explicit pre-flight check?
Q6 NEW: given B1..B6, do you want archive_export.py repaired in place, or a new
   archive_batch.py written to the state-machine spec with the old script retired?

## 14. EXPLICIT NON-GOALS
No two-way sync. No date-based prune. No direct write to main table without staging.
No change to APPROVED/REJECTED/UNVERIFIED thresholds. No upper()/lower() base58 "fix".
No stopping the live pipeline. No enabling the CoinOne scheduled tasks.
No reset of the local postgres password. No edits to pg_hba.conf.

## 15. KNOWN DEBTS (logged, NOT fixed)
D1 701 lowercase Solana mints in tokens (of 4,528); 733 signals affected; 339 also
   contain invalid base58 chars. case_collision_groups=0 -> repair is collision-safe.
   recoverable_from_universe_b=71 (10%). Remaining 630 need external canonical source.
   NEW LEAK CLOSED: lowercase_n=0 in all of the last 8 weeks.
D2 Decoder validated only on 311 overlap pools (REAL_MISMATCH=0). Independent sampling
   of NON-overlap pools still required before claiming full accuracy.
D3 Offsets 43/75 are BYTE-SORTED, not semantic. Rename to mint_a/mint_b; derive
   base/quote only via the settlement-asset rule.
D4 PumpSwap census = 905,337 pools (complete pagination). Stored slice 105,147 (11.61%).
   Full baseline ~801 MiB -> impossible on Supabase free tier. Now possible in coin_one.
D5 Bulk insert used executemany = 24.15 ms/row (42 min for 105k rows). Must use
   COPY + staging + INSERT ON CONFLICT.
