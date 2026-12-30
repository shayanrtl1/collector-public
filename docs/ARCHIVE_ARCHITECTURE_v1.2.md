# coin_one - Archive Architecture v1.2
Supersedes v1.1. Date: 2026-12-30. Author: Qwen (Quant/Strategy)
Status: implements architect decision of 2026-12-30. PRUNE STILL FORBIDDEN.

## 0. STANDING SAFETY RULES
R1 Before ANY database write: fresh emergency_backup3.py + verify_backup3.py must pass.
   Read-only steps may rely on the most recent verified backup.
R2 Only Supabase project khlcjygdeebjxjatlydy. Only local database coin_one.
   NEVER touch naghshclick or postgres (other projects on same server).
R3 Live pipeline and GitHub Actions must not stop. Company scheduled tasks stay Disabled.
R4 Data integrity outranks storage relief. If gates fail near the cap, escalate - do not prune.

## 1. RETRACTIONS (formal, per architect Q7/Q8/Q9)
X1 "99.67% of the remaining 905,337 pools are garbage / 0.329% coverage is by design"
   -> RETRACTED. Liquidity, volume, activity, age of that population were never measured.
X2 All progress percentages (90% collection, 5% edge, "1.5 of 8 stages") -> RETRACTED.
   No operational definition. Replaced by gate-based status in section 2.
X3 "20x on paper becomes 5-8x in pocket" -> RETRACTED. Directionally right, numerically
   unfounded. Requires reserve-based execution model (section 11).
X4 "Same PG major version 17 closes the hash risk" -> RETRACTED. See section 7.
X5 "The two snapshot tables are duplicates" -> was unproven when claimed; NOW PROVEN
   (section 9). Still must not be titled "delete duplicate".
X6 z=0.76 uniformity test -> only covers the overlap dimension. Does NOT establish
   representativeness for liquidity, age, activity or decoder accuracy.

## 2. GATE-BASED STATUS (replaces percentages)
Collection            OPERATIONAL   tick_lag seconds; single writer confirmed
Backup                VERIFIED      SHA + binary structure + counts; NOT restore-tested
Archive destination   READY, EMPTY  coin_one created, auth verified
Token/pair identity   INCOMPLETE    D1 lowercase, D3 mint naming open
Universe coverage     UNPROVEN      independent-sample distributions not measured
Decoder accuracy      PARTIAL       311 overlap pools only
Sellability           UNPROVEN      no funded test
Slippage model        NOT BUILT
Edge                  UNPROVEN      no out-of-sample test
Paper / Live          NOT STARTED / DISABLED

## 3. MEASURED FACTS
Supabase: db_bytes 422,532,787 (2026-12-30 14:11:38Z) | 28 public base tables
  price_ticks 1,126,346 rows | server_version 17.11
  Growth: 40,716 ticks/day (3-day baseline); 10.9-11.6 MiB/day
  Headroom to 500 MiB = 97.0 MiB -> 8.4-8.9 days; to 500 MB decimal = 73.9 MiB -> 6.8 days
  PLANNING DEADLINE: 7 days
Local: postgresql-x64-17 Running, 17.10, E:\Program Files\PostgreSQL\17
  data dir on E:, 776.6 GB free, auth scram-sha-256 verified
  database coin_one exists, 0 base tables, EMPTY
Verified backup of record: logical_2026-12-30_135514.zip
  99.7 MB | 1,308,733 rows | 28 tables | 50 files | 0 hash/struct/count failures

## 4. Q2 REVISED - HIGH-WATERMARK IS INVALID FOR price_ticks
Architect approved per-chunk + high_watermark CONDITIONAL on append-only + monotonic id.
BOTH CONDITIONS FAIL, measured:
F1 tick_id is UUID DEFAULT gen_random_uuid(), NOT a monotonic bigint.
   A late row gets a random UUID that can be BELOW max(tick_id) -> it would fall INSIDE
   the batch range. high_watermark cannot act as a time fence.
F2 Append-only DISPROVEN: pg_stat_user_tables over a 92-day window shows
   price_ticks n_tup_ins=1,125,827 n_tup_upd=108 n_tup_hot_upd=1 n_tup_del=0.
   107 non-HOT updates => an INDEXED column changed (token_id / observed_at / tick_id).
   CAUSE UNKNOWN. Code audit found no UPDATE/upsert/merge on PriceTick.
   BLIND SPOT: grep cannot see manual SQL run in the Supabase editor, nor deleted
   one-off scripts. We do not claim the cause.
F3 price_ticks has NO updated_at column -> mutation cannot be detected by timestamp,
   only by content comparison.
F4 EMPIRICAL late arrival: during the 2026-12-30 backup, 60 rows entered price_ticks
   outside the frozen window (plan 1,126,035 vs end 1,126,095). The architect's
   late-arrival concern is observed, not theoretical.

DESIGN THAT DOES NOT DEPEND ON APPEND-ONLY:
S1 Selection: one short query captures the EXACT eligible key set -> archive_batch_items
   in the DESTINATION. cutoff_frozen recorded.
S2 Extraction: WHERE tick_id = ANY($1::uuid[]) in chunks of 5000. Index-driven,
   membership-exact, no range assumption.
S3 Verification: logical content hash source vs destination.
S4 VERIFY-BEFORE-DELETE: immediately before pruning, re-read each member's content and
   compare to the archived logical hash. Changed -> EXCLUDE from prune and flag.
S5 Late arrivals are not members -> they survive automatically.
Keyset pagination on UUID is still valid for READING (total order, unique PK);
only the watermark-as-time-fence semantics are rejected.
Small static tables may use a single REPEATABLE READ transaction.
pg_export_snapshot() ids are NOT durable across days; never store one for later resume.

## 5. Q3 RETENTION
30 days hot in Supabase. Historical archive unlimited for now.
Retention is driven by REAL data age AND batch state, never by timestamp alone.
A 40-day-old row not in a RESTORE_TESTED batch is NOT deleted.
If archive stalls, no scheduled job may blind-delete.
Do not rely on the ~45 MB estimate: run legacy pilots first, then re-measure growth.

## 6. Q4 UNIVERSE B -> PARQUET + DUCKDB
Primary research dataset = Parquet on company PC; DuckDB for analysis.
Do NOT drop universe_b_pools yet. Four consumers must be migrated and tested first:
  decode_pumpswap_evidence.py, probe_universe_b_coverage_gap.py,
  universe_b_collector.py, universe_b_collector_v3.py
Pin duckdb version in requirements. The collector must NOT depend on duckdb to run.

## 7. HASH - TWO DISTINCT CONCEPTS (mandatory split)
Transport Hash: SHA-256 of the binary COPY / Parquet FILE. Proves the file did not change
  in transit. Says nothing about logical equality across engines.
Logical Content Hash: SHA-256 over a DETERMINISTIC, VERSIONED serialization of records.
  Must pin: column order, row order (full PK tuple), NULL marker, float repr, timestamp
  + timezone normalization, text encoding, hash algorithm version.
Measured constraint: PostgreSQL type json has NO equality operator.
  EXCEPT ALL on signals failed with "could not identify an equality operator for type json".
  price_ticks has NO json/jsonb column -> its logical hash is straightforward.
  signals has jsonb (features_vector, reject_reasons, reject_reason_codes).
  Both legacy snapshots store features_vector as json (pre-migration state).
A cross-version 17.11 vs 17.10 test is required before production, but a passing test
does NOT replace the stable logical hash definition.

## 8. Q5 PRE-FLIGHT (mandatory, fail-closed)
1 service Running  2 connect 127.0.0.1:5432  3 current_database() == 'coin_one' exactly
4 server_version matches expected  5 role + privileges  6 destination schema exists
7 destination disk space sufficient  8 other databases untouched
Any failure -> ABORT. Archive stops, prune stops, batch state recorded.
Laptop never auto-promotes to primary.

## 9. Q10 LEGACY SNAPSHOT - PROVEN, AND CORRECTLY TITLED
Title: "Archive and Retirement of Unused Legacy Snapshot Table" (NOT "delete duplicate").
Measured: schema comparison returned 0 differences (columns, types, ordinal positions).
Multiset comparison via row::text EXCEPT ALL both directions:
  snap_rows 6510 | bak_rows 6510 | only_in_snap 0 | only_in_bak 0 -> CONTENT IDENTICAL.
Historical value: both preserve features_vector as json while live signals is jsonb.
They are pre-migration-type states, not mere copies.
Dependency audit (pg_depend/pg_rewrite/pg_trigger/pg_proc/pg_constraint) on
signals_snapshot_pre_tz_migration and outcomes_archive_pre_v06 returned ONLY OWNER_ACL:
no incoming FK, no view, no trigger, no function. pg_rules: 0 rows.
Security note: ACL grants anon and authenticated full arwdDxtm on both legacy tables.
signals_backup_pre_timezone_migration stays UNTOUCHED until migrate_timezone.py
dependency is resolved.

## 10. DUAL DELETION PATH ON price_ticks (new finding)
DB level: FK token_id -> tokens ON DELETE CASCADE.
ORM level: Token.price_ticks relationship cascade="all, delete-orphan".
delete-orphan can delete a tick merely by detaching it from the collection, with no
SQL DELETE written anywhere. TWO independent reasons to never prune tokens.
Also: token_id and pair_id are NULLABLE on PriceTick; orphan_audit exists because of that.
orphan_audit: all columns text, no PK, 108 rows / 108 distinct ticks,
written by sprint_audits.py (CREATE line 48, INSERT line 105).

## 11. Q9 SLIPPAGE MODEL (required before any profit claim)
Constant product: dy = y*dx/(x+dx). Requires MEASURED quote and base reserves at entry
and at exit, pool type/AMM formula, real fee, tokens bought, tokens sellable, exit
slippage, transaction cost, MEV where possible, revert/route-failure probability.
Halving total liquidity to guess the quote reserve is an approximation, not measurement.
Keep three concepts separate: observed price, executable price, net realizable profit.
Required experiment: for every decision with a valid outcome, model at least three exits
(Hold, fixed USD size, fixed % of holdings), compute net return with fee+slippage,
and run it on WINNERS AND LOSERS.

## 12. MEMBERSHIP AND MANIFEST
Membership must be the EXACT key set, not a range. Ranges are only acceptable when they
provably and unambiguously cover the selection.
Manifest lives in coin_one (archive schema), NEVER in Supabase.
archive_batches(batch_id, table_name, real_pk_columns, cutoff_frozen, selection_predicate,
  row_count, transport_hash, logical_hash, logical_hash_version, source_pg_version,
  dest_pg_version, created_at, exported_at, verified_at, restore_tested_at, committed_at,
  pruned_at, status)
archive_batch_items(batch_id, table_name, record_pk)
Record the REAL PK per table. Never infer it from the first column.
State machine: PENDING -> EXPORTED -> VERIFIED -> RESTORE_TESTED -> COMMITTED -> PRUNED
Failure -> FAILED / RETRYABLE; resume from last valid state.
Forbidden: VERIFIED -> PRUNED without a real PostgreSQL restore.
SHA + row count alone is NOT RESTORE_TESTED.

## 13. PRUNE RULES
Allowed: DELETE WHERE pk = ANY($1) restricted to verified batch members, after S4.
Forbidden: date-only DELETE; ON CONFLICT DO NOTHING without content comparison
  (same PK + different content must RAISE); any DELETE on tokens.

## 14. Q6 CODE LAYOUT
New: src/archive/{archive_batch,batch_manager,source_reader,destination_writer,
  manifest_repository,hash_verifier,restore_validator,prune_executor,preflight}.py
Legacy archive_export.py and parquet_restore_test.py: KEEP, mark DEPRECATED, never in
the new prune path. Proven defects B1..B6 remain documented in v1.1 section 6.

## 15. Q11 OLD PARQUET
Stay QUARANTINED (archive_parquet_PARTIAL_20261222_no_manifest). Do not delete.
Order: restore the verified backup into coin_one -> rebuild schema from migrations or a
structural backup -> verify counts + logical hashes -> build NEW Parquet from the restored
database -> only then decide about the old copy.

## 16. BACKUP VERIFIER INVARIANT (fixed)
Correct invariant: rows_at_plan <= backup_rows <= rows_at_end.
Comparing only to rows_at_end produced a false MISMATCH on price_ticks (drift 60).
Verifier now reports plan, end, drift and backup per table. Third verifier bug fixed.

## 17. OPEN ITEMS
O1 Cause of the 108 price_ticks UPDATEs - under investigation; design does not depend on it.
O2 Supabase cap unit (500 MB decimal vs 500 MiB) - planning uses the stricter reading.
O3 Universe B independent-sample distributions (liquidity, volume, age, active, overlap).
O4 Decoder validation on NON-overlap pools.
O5 D1 lowercase repair (701 mints / 733 signals; leak closed; 0 collisions; 71 recoverable
   from our own on-chain mints).
O6 check_db_identity.py exists only in the private repo - needs public sync.

## 18. EXECUTION ORDER (architect)
1 v1.2 (this document)  2 build src/archive + tests  3 real restore of verified backup
4 Pilot 1 legacy snapshot  5 Universe B -> Parquet+DuckDB  6 Pilot price_ticks
7 controlled prune, manual approval only
