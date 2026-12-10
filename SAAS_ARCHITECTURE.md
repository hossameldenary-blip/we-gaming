# W Gaming SaaS — Phase 2: Architecture & Data Design

**Status:** design only. No application code, database, installer, or customer data was changed in this phase. This document is not an executable migration.

## 1. Decisions and boundaries

- Keep the existing Windows Desktop application and its SQLite database as the branch's offline operating system. Preserve its session pricing, cashier, inventory, QR, and reporting behavior.
- Use one centrally managed Supabase project for PostgreSQL, Auth, Edge Functions, and Realtime. The W Gaming operator owns the project and its credentials; customers do not create cloud projects or enter server settings.
- Treat the current Desktop data model as the source for compatibility mapping, not the existing web migration. The two schemas differ materially.
- Do not put a Supabase `service_role` secret, signing private key, or activation secret in either APK or Desktop package. Public client configuration is not authorization; backend policy is.
- Use the cloud as a tenant-isolated projection and synchronization service. The branch Desktop continues local transactions while offline; the first mobile release should remain read-only for financial records.
- Keep financial facts append-only in the cloud. Corrections are reversal/adjustment entries, never silent edits or deletes.

## 2. Target topology

```text
Desktop (existing SQLite, one branch installation)
  ├─ existing business transaction
  ├─ same-transaction local outbox event
  └─ HTTPS device sync ──> Edge Function ──> idempotent PostgreSQL ingest
                                                  ├─ tenant-scoped read models
                                                  ├─ financial/audit records
                                                  └─ Realtime notifications

Android / web (preconfigured public client)
  ├─ Supabase Auth ──> tenant and branch membership
  └─ RLS-protected reads / authorized Edge Function commands

W Gaming platform-admin panel
  └─ separate operator identity ──> privileged server-side functions
       (tenants, plans, activations, subscriptions, health, support)
```

The central API derives tenant and branch identity from an authenticated user membership or registered-device record. It must not trust a `tenant_id`, `branch_id`, role, price, or subscription status supplied by an untrusted client.

## 3. Logical data model

All tenant-owned records carry `tenant_id`. Branch-owned records also carry `branch_id`, with composite foreign keys to prevent a row from referencing another tenant's branch. IDs are UUIDs in the cloud; legacy local integer IDs are retained as source identifiers and mapped, not reused as global cloud IDs.

| Area | Proposed entities | Important constraints |
|---|---|---|
| Tenant and identity | `tenants`, `profiles`, `tenant_memberships`, `branches`, `branch_memberships` | Membership roles and branch scopes are server-checked. A platform operator is not a tenant role. |
| Registration | `activation_codes`, `registered_devices`, `device_credentials`, `source_id_map` | Store activation/credential hashes, not redeemable plaintext secrets. Bind a desktop installation to one tenant and branch at activation. |
| Operations | `devices`, `sessions`, `products`, `inventory_movements`, `shifts` | Preserve source IDs and status history; enforce tenant/branch composite references. |
| Finance | `sales`, `sale_items`, `expenses`, `cash_movements`, `financial_entries` | Append-only posted entries; integer minor units and explicit currency in cloud; corrections reference the original entry. |
| Sync | `sync_operations`, `sync_cursors`, `sync_rejections` | Unique `(tenant_id, device_id, operation_id)`; retain schema version, source time, server receipt time, result, and retry state. |
| Subscription | `plans`, `subscriptions`, `subscription_events`, `license_leases` | Server-owned start/end/status/limits; verified payment and admin actions are audited. |
| Audit and UX | `audit_events`, `notifications`, `support_cases` | Tenant-scoped; platform support access is explicit, time-bounded, and audited. |

### Mapping the existing Desktop schema

The SQLite database currently has local `users`, `devices`, `sessions`, `sales`, `sale_items`, `expenses`, `products`, `cash_movements`, `shifts`, QR, and other operational tables. It does not have a tenant or branch foreign key on those records. The cloud registration therefore supplies the tenant/branch binding; submitted event payloads cannot override it.

The current cloud migration is only a starter schema (`organizations`, `branches`, `profiles`, `devices`, `sessions`, `products`, `operations`, `audit_log`). It does not model the Desktop sales, expenses, shifts, cashier, or full inventory history. It is not safe to treat it as a migration target until the mapping and data-retention rules are approved.

## 4. Tenant isolation and authorization

1. Authenticated mobile users receive access only through active `tenant_memberships` and, where applicable, `branch_memberships`.
2. PostgreSQL RLS applies to every tenant-owned table. Policies compare the authenticated identity to server-maintained memberships; clients cannot grant themselves roles or membership.
3. Writes that affect subscriptions, device registration, sync ingestion, or posted financial records go through Edge Functions / narrowly scoped database functions. The function resolves tenant and branch from the verified identity or device registration.
4. Foreign keys include tenant identity (for example `(tenant_id, branch_id)`) so application mistakes cannot cross-link tenants.
5. Platform-admin APIs use a separate operator identity and server-only credentials. Normal owner accounts cannot access platform administration.
6. Realtime subscriptions are private and use the same tenant/branch authorization. “Online” requires a recent server heartbeat; cached data must show its last successful sync time.
7. Rate limits, token rotation, activation-code attempt limits, audit records, and backup/restore monitoring are enforced server-side.

The existing RLS migration is not production-ready as-is: several tables lack policies, available policies are mostly read-only, and provisioning/write flows are absent. Policy correctness needs adversarial tests with two isolated tenants before release.

## 5. Offline-first delivery and conflict rules

### Local write contract

- Keep each current business transaction and its outbox event in one SQLite transaction. If a business write rolls back, its event must also roll back.
- Assign one stable `operation_id` when the business event is first committed locally. Retries reuse it. Do not generate a new ID for a retry.
- Record `source_local_id`, event/schema version, local wall-clock timestamp, and relevant source references. Preserve existing source rows and calculation results.
- Do not store an access token or activation secret in the outbox payload.

### Cloud ingestion

- The authenticated device identity determines tenant, branch, and registered device. The client cannot choose another tenant by editing request JSON.
- Insert the operation and its projected effects atomically. A repeated operation ID returns the original result without applying its effects twice. Reusing an ID with a different payload is rejected and audited.
- Acknowledge locally only after a committed server response. Keep retryable failures pending with bounded exponential backoff; expose permanent validation failures for operator review rather than silently dropping them.
- Maintain a server cursor per device and ordered stream. Use periodic reconciliation snapshots to detect drift, not as a substitute for individual financial events.
- Desktop-originated financial events are authoritative. Remote administrative changes become explicit, authorized commands for the branch Desktop; do not overwrite local financial records from a phone.

### Time and stale-data handling

Store `local_occurred_at` and server-generated `server_received_at` separately. Subscription and server ordering decisions use server time. Do not claim a local wall clock proves when an offline sale occurred. Preserve the Desktop's current time/pricing calculations until compatibility tests establish a required change.

Client connection states are derived from observable data:

- **Online:** authenticated heartbeat and recent successful sync.
- **Syncing:** one or more operations are in flight.
- **Offline:** no server heartbeat; local Desktop operation remains available.
- **Sync failed:** last attempt failed; show queued count, last attempt, and error state.

Android must display the last server update time and never label a cached snapshot “live.”

## 6. Subscription and activation design

- Plans are server-defined. Monthly is exactly 30 days and annual exactly 365 days, as requested; dates are calculated from server time.
- A subscription record contains plan, status, start/end timestamps, branch/device limits, grace policy, and immutable status-change events.
- Activation codes are high-entropy, single-use, expiring values. Store only a cryptographic hash, limit guesses, and atomically redeem once to create/attach the tenant owner and initial device grant.
- Desktop activation uses a short-lived enrollment exchange. The registered device receives a revocable credential; store its protected local form with Windows DPAPI/Credential Manager. The APK never receives a server service-role key.
- Offline operation uses a signed, device-bound entitlement lease with a server-issued time anchor and bounded validity/grace. A clock rollback is detected and recorded; it must not delete data or stop active local sessions.
- A signature alone cannot provide a tamper-proof clock on a generic PC. Strong rollback resistance requires a hardware-backed monotonic source (for example supported TPM) or periodic online verification. This limitation must be accepted and threat-modeled before promising “cannot bypass” licensing.
- Expiry restricts cloud/paid services according to entitlement policy; it does not erase the local database, stop a running session, or prevent data export/recovery.

## 7. Backup and migration safety gate

**No migration was run and no new backup was created in Phase 2.** The current operational SQLite database has a WAL sidecar containing changes newer than the existing audit backup. The audit backup matches the main `.db` file hash but does not contain the later QR migration state observed through SQLite. The main database file must not be copied by itself as a current backup.

Before any migration:

1. Take a consistent snapshot with SQLite's online backup API while connected to the active database; this incorporates committed WAL state. Keep it outside the application/data directory and do not overwrite existing backups.
2. Record SHA-256, file size, migration IDs, table/row counts, `integrity_check`, and `foreign_key_check`. Compare financial totals by date and preserve a pre-migration manifest.
3. Restore that snapshot into a disposable location and repeat integrity, foreign-key, and reconciliation checks. A backup is not approved until restore verification succeeds.
4. Run additive migrations against a disposable copy first. Preserve every legacy primary key and row; create mappings rather than rewriting IDs. No automatic financial edits/deletes.
5. Exercise the current Desktop workflows and test recovery from the snapshot before a single-tenant canary. Production rollout requires a separately approved rollback and write-capture plan.

## 8. Proposed implementation and acceptance gates

| Gate | Deliverable | Required evidence before proceeding |
|---|---|---|
| Phase 3 — Central backend | Centrally owned project, environments, Auth, Edge Functions, monitoring, backups | Secrets only in server secret storage; deployed health check and verified restore |
| Phase 4 — Tenant model | Tenant/member/branch/device provisioning, RLS and audit | Cross-tenant read/write denial tests using altered IDs and direct API calls |
| Phase 5 — Sync engine | Transactional local outbox, authenticated ingest, cursors, retries, dedupe | Offline/reconnect tests; duplicate and out-of-order delivery tests; exact financial reconciliation |
| Phase 6 — Desktop connector | Activation, device binding, sync status, remote command inbox | Existing Desktop cashier/session/QR/report regression tests; local data unchanged on outage |
| Phase 7 — Android | Live tenant dashboard, branch/session/inventory, truthful sync state | Real backend login, membership denial, stale-data indication, Android build/install test |
| Phase 8 — Subscription | Monthly/annual plans, activations, renewals, grace and signed leases | Server-time expiry, duplicate activation, revocation, clock rollback and no-data-loss tests |
| Phase 9 — Operator panel | Separate owner-product console | Tenant-owner isolation, platform-admin audit, support-access review |
| Phase 10/11 — UI/security | Complete Android surfaces and security hardening | Accessibility/responsive review; RLS/API abuse tests; backup restore drill |
| Phase 12 — Release | Installer/APK release and migration playbook | Signed artifacts, canary sign-off, rollback rehearsal and production monitoring |

## 9. Unresolved decisions before implementation

- Select the production hosting region/domain and approve who owns billing, access, and recovery contacts for the central Supabase project.
- Confirm whether each Desktop installation maps to exactly one branch, and how multiple cashier PCs in one branch share an authoritative local ledger.
- Approve customer onboarding identity requirements, subscription payment provider, tax/invoice obligations, data retention/export/deletion policy, and support-access policy.
- Decide the supported offline license lease/grace duration and whether TPM-backed clock protection is a release requirement.
- Supply a non-production backend environment for integration tests. Do not use the existing operational database or real activation credentials as test fixtures.

## Phase 2 exit status

Architecture and logical schema are documented. No SQL migration, live deployment, production configuration, or data movement is included. Phase 3 must not begin until the hosting/region and operator-access decisions are approved; no schema migration may begin until the fresh, restore-verified SQLite backup gate above passes.
