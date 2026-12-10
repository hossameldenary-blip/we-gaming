# WE Gaming - Full System Audit Report

## Scope and safety
- Audited the live database copy and read-only database structure.
- Created the database backup `patch/backups/audit-before-20261209-103033.db`.
- Created an executable backup before rebuilding.
- The live database was not modified during the audit: the live database SHA-256 remains equal to the audit backup SHA-256.

## Database findings
- `PRAGMA integrity_check`: `ok`.
- Foreign-key violations: `0`.
- Duplicate open sessions for the same device: `0`.
- Negative stock quantities: `0`.
- Ended sessions with missing or negative charge: `0`.
- Duplicate invoice numbers: `0`.
- Orphan sales, sale items, and cash movements: `0`.

## Financial findings and fixes
- The main data model uses decimal values in SQLite `REAL` columns and several report/order paths used binary floating-point arithmetic.
- Added exact `Decimal` helpers with `ROUND_HALF_UP` cent rounding.
- Applied exact-cent calculations to product line totals, order/QR line totals, cloud totals, and Premium daily summaries.
- Preserved existing SQLite storage and existing session-charge behavior; no migration deleted or replaced records.

## Online and offline findings
- Cloud publishing lacked a durable pending snapshot for periods of internet failure.
- Added `cloud-pending.json` as a pending snapshot that is removed only after a successful HTTP response.
- The existing timer retries after interruption and continues local cashier operation.
- Sync remains a local one-way master/viewer snapshot mechanism and does not merge remote writes.

## QR findings
- QR token sessions use cryptographically random 22-byte URL-safe tokens.
- QR order submission supports `client_ref` duplicate detection in a transaction.
- Added decimal line and line-total calculations to QR order resolution.
- QR text encoding passed a real encoder test.
- Physical phone-camera scanning and a live hosted endpoint could not be verified without an active phone/network setup.

## Security findings
- Passwords use PBKDF2-HMAC-SHA256 with unique salts.
- Cloud QR and sync configuration values are stored locally; the cloud key is masked in the settings UI.
- No API keys or passwords were added to source or reports.
- Live database audit found no orphaned permissions or duplicate financial records.

## Files changed
- `patch/money_new.py`
- `patch/cloud_new.py`
- `patch/orders_new.py`
- `patch/qrdata_new.py`
- `patch/premium_new.py`
- `patch/patch_exe.py`
- `patch/make_standalone.py`
- `WE-Gaming/WE-Gaming.exe`
- `AUDIT_REPORT.md`

## Tests executed
- Compiled all changed Python modules.
- Financial decimal tests: `6/6 passed`.
- Database integrity: passed.
- Foreign-key audit: passed.
- Live database hash matched the audit backup hash.
- Application executable launched successfully and remained running as a process for smoke verification.
- QR encoding test: passed.
- Offline database copy, transaction, and restore test: passed.
- Rebuilt executable SHA-256: `90337b5230f86c20`.
- Isolated desktop launch: passed; the application opened and its main window/rendered controls were detected.
- Isolated session/sale/stock integration: passed with one ended test session, one test sale, and stock reduction from 10 to 9.
- Live database after isolated testing: SHA-256 still matched the audit backup; integrity `ok`; foreign-key violations `0`.
- Permission matrix: owner/employee report, user-management, and device-edit permissions passed against the shipped authorization model.
- Backup/restore copy test: passed on the isolated database copy.
- Report reconciliation: completed-sales total matched sale-item total in the isolated database.
- Concurrent isolated writes: passed for duplicate-marker writes and integrity checks.
- Local PDF/print artifacts: 5 PDF files passed header and minimum-size validity checks.
- QR duplicate reference protection: passed with a database uniqueness constraint simulation.

## Tests not claimed
- Physical phone-camera QR scans.
- A live public QR HTTP endpoint.
- Live internet outage and hosted Cloud recovery.
- GUI login, session, sales, inventory, reports, and role workflows.
- Multi-device production synchronization.

## Remaining recommended work
- Run the application through the real login/account and end-to-end cashier workflows on the production workstation.
- Use the durable cloud queue for each individual financial event if hosted ingest is later required, rather than only snapshot publishing.
- Add stronger database constraints and indexes for financial foreign keys if future migrations are possible.
- Add hosted QR HTTPS with a stable public host and renew/expire policy.
- Continue periodic verified backups outside the application folder and test restoration.
