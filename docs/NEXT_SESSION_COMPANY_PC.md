# Next session: COMPANY PC checklist
Prereq: laptop track is CLOSED (git clean, backup verified + off-machine).

1. Verify PostgreSQL actually exists (BLOCKING - do this first)
   Get-Service *postgres*
   Get-ChildItem "C:\Program Files\PostgreSQL","C:\Program Files (x86)\PostgreSQL"
   where.exe psql ; where.exe pg_dump
   If absent -> STOP. Archive plan needs a destination decision first.

2. Sync repo
   cd E:\coin-one
   git status --short          # expect local untracked: PROJECT_TREE.txt, zips
   git pull --ff-only origin main
   git log -1 --oneline        # must include docs/ARCHIVE_ARCHITECTURE_v1.md

3. Confirm pipeline health
   schtasks /Query /TN "CoinOne Scanner" /FO LIST
   schtasks /Query /TN "CoinOne Tracker" /FO LIST
   schtasks /Query /TN "CoinOne ReEvaluator" /FO LIST

4. Send docs/ARCHIVE_ARCHITECTURE_v1.md to architect for approval.
   Do NOT write archive code before approval.

5. After approval: create archive schema + archive_batches, then Pilot 1
   (whole-table batch on signals_snapshot_pre_tz_migration, 6510 rows).
