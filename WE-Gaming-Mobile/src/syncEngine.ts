import {
  applyPulledOperations, countPendingOperations, getIdentity, getMeta,
  getQueuedOperations, recordConflict, removeAcceptedOperations, saveSyncMetrics,
  setMeta, setOperationError,
} from './localDb'
import { pullOperationsPage } from './cloudApi'
import { assignCloudSequence, isSequenceConflict, pushableOperations } from './operationFactory'
import { isSupportedEntity } from './entities'
import { callRpc, cloudBaseUrl, explainCloudError, requestSession, supabase } from './supabase'
import type { CloudOperation, Identity, SyncSummary } from './types'

let syncInProgress: Promise<SyncSummary> | null = null

function asStringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.map((item) => {
    if (typeof item === 'string') return item
    if (typeof item === 'object' && item !== null && 'op_id' in item) return String(item.op_id)
    return ''
  }).filter(Boolean)
}

function errorMessage(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'object' && value !== null && 'error' in value) {
    return String(value.error)
  }
  if (typeof value === 'object' && value !== null && 'message' in value) {
    return String(value.message)
  }
  return JSON.stringify(value)
}

async function cloudHead(identity: Identity): Promise<number> {
  if (!supabase) throw new Error('إعدادات السحابة غير مكتملة.')
  const session = await requestSession()
  const url = new URL(`${cloudBaseUrl()}/rest/v1/operations`)
  url.searchParams.set('select', 'seq')
  url.searchParams.set('branch_id', `eq.${identity.branch_id}`)
  url.searchParams.set('order', 'seq.desc')
  url.searchParams.set('limit', '1')
  const response = await fetch(url, {
    headers: {
      apikey: import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY,
      Authorization: `Bearer ${session.access_token}`,
    },
  })
  if (!response.ok) {
    const body = await response.text()
    throw new Error(`قراءة تسلسل الفرع فشلت (${response.status}): ${body}`)
  }
  const rows = await response.json() as Array<{ seq?: number }>
  return rows.length ? Number(rows[0]?.seq ?? 0) : 0
}

async function pushReadyOperations(identity: Identity): Promise<number> {
  const allQueued = await getQueuedOperations()
  const queued = pushableOperations(allQueued).slice(0, 100)
  if (!queued.length) return 0

  let acceptedCount = 0
  let batch = queued
  for (let attempt = 0; attempt < 2 && batch.length; attempt += 1) {
    const head = await cloudHead(identity)
    const numbered = assignCloudSequence(batch, head)
    for (const operation of numbered) {
      const queuedOperation = batch.find((item) => item.op_id === operation.op_id)
      if (queuedOperation) queuedOperation.seq = operation.seq
    }
    try {
      const response = await callRpc<Record<string, unknown>>(
        'push_operations',
        { p_operations: numbered },
      )
      const accepted = asStringList(response.accepted)
      const duplicate = asStringList(response.duplicate)
      const completed = [...new Set([...accepted, ...duplicate])]
      await removeAcceptedOperations(completed)
      acceptedCount += completed.length

      const failed = Array.isArray(response.failed) ? response.failed : []
      const failedIds = failed
        .map((item) => typeof item === 'object' && item !== null && 'op_id' in item
          ? String(item.op_id) : '')
        .filter(Boolean)
      const reportedIds = new Set([...completed, ...failedIds])
      const unreported = batch.filter((operation) => !reportedIds.has(operation.op_id))
      if (failed.length === 0 && unreported.length === 0) {
        batch = []
        break
      }
      const failedText = [
        ...failed.map(errorMessage),
        ...(unreported.length ? [`No result returned for ${unreported.map((item) => item.op_id).join(', ')}`] : []),
      ].join(' | ')
      if (attempt === 0 && isSequenceConflict(failedText)) {
        await recordConflict('تعارض ترتيب مع جهاز آخر أثناء رفع العمليات', failedText)
        const finished = new Set(completed)
        batch = batch.filter((operation) => !finished.has(operation.op_id))
        continue
      }
      const retryIds = [...new Set([...failedIds, ...unreported.map((item) => item.op_id)])]
      if (retryIds.length) await setOperationError(retryIds, failedText)
      await setMeta('last_error', failedText)
      throw new Error(failedText)
    } catch (error) {
      const message = explainCloudError(error)
      if (attempt === 0 && isSequenceConflict(message)) {
        await recordConflict('تعارض ترتيب مع جهاز آخر أثناء رفع العمليات', message)
        continue
      }
      await setOperationError(batch.map((operation) => operation.op_id), message)
      throw error
    }
  }

  return acceptedCount
}

function parseChanges(value: unknown): {
  changes: CloudOperation['changes']
  skippedEntities: string[]
} {
  let candidate = value
  if (typeof candidate === 'string') {
    try {
      candidate = JSON.parse(candidate) as unknown
    } catch {
      throw new Error('تعذر قراءة changes من العملية السحابية.')
    }
  }
  if (!Array.isArray(candidate)) throw new Error('العملية السحابية لا تحتوي قائمة changes.')
  const skippedEntities: string[] = []
  const changes = candidate.flatMap((item, index) => {
    if (typeof item !== 'object' || item === null) throw new Error('change غير صالح.')
    const change = item as Record<string, unknown>
    const entity = String(change.entity ?? '')
    const snapshotRecord = typeof change.snapshot === 'object' && change.snapshot !== null
      ? change.snapshot as Record<string, unknown> : null
    const entityId = String(change.entity_id ?? snapshotRecord?.id ?? '')
    const action = String(change.action ?? '')
    const snapshot = change.snapshot
    if (!entity || !entityId || !['insert', 'update', 'delete'].includes(action)) {
      throw new Error(`change رقم ${index + 1} ناقص البيانات.`)
    }
    // إعدادات الفرع مش صف جدول: بتتطبق على meta المحلي في localDb.
    if (entity !== 'branch_settings' && !isSupportedEntity(entity)) {
      skippedEntities.push(entity)
      return []
    }
    if (typeof snapshot !== 'object' || snapshot === null || Array.isArray(snapshot)) {
      throw new Error(`snapshot رقم ${index + 1} غير صالح.`)
    }
    return [{
      position: Number(change.position ?? index),
      entity: entity as CloudOperation['changes'][number]['entity'],
      entity_id: entityId,
      action: action as CloudOperation['changes'][number]['action'],
      snapshot: snapshot as Record<string, unknown>,
    }]
  })
  return { changes, skippedEntities }
}

const PULL_PAGE = 200

/**
 * السحب بمؤشر id مش seq: الكتابة من التليفون بتحجز seq كبيرة (أكبر seq + 100000)،
 * فلو المؤشر كان seq الصفوف الجديدة كانت هتقع ورا المؤشر ومش هتتقري.
 * الصفوف بتتطبق من غير تكرار، فالبداية من id = 0 مرة واحدة آمنة.
 */
async function pullOperations(identity: Identity, full = false): Promise<number> {
  const cursorKey = `pull_id:${identity.branch_id}`
  const savedCursor = Number(await getMeta<number>(cursorKey) ?? 0)
  const skippedEntities = new Set<string>()
  let cursor = full ? 0 : savedCursor
  let received = 0

  for (;;) {
    const rows = await pullOperationsPage(identity, cursor, PULL_PAGE)
    if (!rows.length) break

    const operations: CloudOperation[] = []
    let lastSeq = 0
    for (const raw of rows) {
      const opId = String(raw.op_id ?? '')
      const seq = Number(raw.seq)
      if (!opId || !Number.isInteger(seq)) {
        throw new Error('رد المزامنة يحتوي op_id أو seq غير صالح.')
      }
      if (String(raw.branch_id ?? '') !== identity.branch_id) {
        throw new Error('رد المزامنة احتوى عملية من فرع مختلف.')
      }
      const parsedChanges = parseChanges(raw.operation_changes ?? [])
      parsedChanges.skippedEntities.forEach((entity) => skippedEntities.add(entity))
      operations.push({
        op_id: opId,
        seq,
        kind: String(raw.kind ?? 'unknown') as CloudOperation['kind'],
        payload: {},
        status: 'applied',
        created_at: String(raw.created_at ?? ''),
        changes: parsedChanges.changes,
      })
      lastSeq = Math.max(lastSeq, seq)
    }
    operations.sort((left, right) => left.seq - right.seq)
    await applyPulledOperations(operations, identity.branch_id, lastSeq)
    received += operations.length
    cursor = Number(rows[rows.length - 1].id)
    await saveSyncMetrics({
      [`${cursorKey}`]: cursor,
      last_pull_at: new Date().toISOString(),
      last_pull_received: operations.length,
    })
    if (rows.length < PULL_PAGE) break
  }

  await setMeta('last_pull_warning', skippedEntities.size
    ? `تم تجاهل جداول غير مدعومة: ${[...skippedEntities].join(', ')}`
    : '')
  if (!received) {
    await saveSyncMetrics({
      [`${cursorKey}`]: cursor,
      last_pull_at: new Date().toISOString(),
      last_pull_received: 0,
    })
  }
  return received
}

async function runSyncNow(fullPull = false): Promise<SyncSummary> {
  const identity = await getIdentity()
  if (!identity?.tenant_id || !identity.branch_id) {
    throw new Error('الجهاز غير مربوط بفرع.')
  }
  const startedAt = new Date().toISOString()
  await setMeta('last_attempt_at', startedAt)
  let pushed = 0
  let pulled = 0
  let errorTextValue = ''

  try {
    pushed = await pushReadyOperations(identity)
    if (pushed > 0) await setMeta('last_push_at', new Date().toISOString())
  } catch (error) {
    errorTextValue = explainCloudError(error)
  }
  try {
    pulled = await pullOperations(identity, fullPull)
  } catch (error) {
    errorTextValue = [errorTextValue, explainCloudError(error)].filter(Boolean).join(' | ')
  }

  const pending = await countPendingOperations()
  const conflicts = Number(await getMeta<number>('conflict_count') ?? 0)
  const completed = !errorTextValue
  const lastSyncAt = completed ? new Date().toISOString() : await getMeta<string>('last_sync_at')
  const summary: SyncSummary = {
    ok: completed,
    pushed,
    pulled,
    pending,
    branch: identity.branch_name || identity.branch_id.slice(0, 8),
    last_push_at: await getMeta<string>('last_push_at'),
    last_pull_at: await getMeta<string>('last_pull_at'),
    last_sync_at: lastSyncAt,
    ...(errorTextValue ? { error: errorTextValue } : {}),
    ...(conflicts > 0
      ? { conflicts, last_conflict: await getMeta<string>('last_conflict') ?? undefined }
      : {}),
    ...(await getMeta<string>('last_pull_warning')
      ? { warning: await getMeta<string>('last_pull_warning') ?? undefined } : {}),
  }
  await saveSyncMetrics({
    last_sync_ok: completed,
    last_sync_at: completed ? new Date().toISOString() : await getMeta<string>('last_sync_at'),
    last_error: errorTextValue,
    last_pending_count: pending,
  })
  return summary
}

/**
 * قناة realtime على جدول operations للفرع.
 * أول ما يوصل صف جديد بنسحب على طول بدل ما نستنى الـ polling.
 * بترجّع دالة بتقفل الاشتراك؛ ناديها عند تسجيل الخروج أو إغلاق الشاشة.
 */
export function subscribeToBranch(identity: Identity, onChange: () => void): () => void {
  if (!supabase || !identity.branch_id) return () => {}
  const client = supabase
  const channel = client
    .channel(`branch-operations-${identity.branch_id}`)
    .on(
      'postgres_changes',
      {
        event: 'INSERT',
        schema: 'public',
        table: 'operations',
        filter: `branch_id=eq.${identity.branch_id}`,
      },
      () => onChange(),
    )
    .subscribe((status) => {
      // لو القناة وقعت، الـ polling كل 8 ثواني بيكمل الشغل.
      void setMeta('realtime_state', status)
    })
  return () => {
    void client.removeChannel(channel)
  }
}

export function runSync(fullPull = false): Promise<SyncSummary> {
  if (syncInProgress) return syncInProgress
  syncInProgress = runSyncNow(fullPull).finally(() => {
    syncInProgress = null
  })
  return syncInProgress
}

export async function testConnection(): Promise<SyncSummary> {
  return runSync(true)
}

export async function readSyncSummary(): Promise<SyncSummary | null> {
  const identity = await getIdentity()
  if (!identity) return null
  const lastPush = await getMeta<string>('last_push_at')
  const lastPull = await getMeta<string>('last_pull_at')
  const lastSync = await getMeta<string>('last_sync_at')
  const pending = await countPendingOperations()
  const conflicts = Number(await getMeta<number>('conflict_count') ?? 0)
  return {
    ok: Boolean(await getMeta<boolean>('last_sync_ok')),
    pushed: 0,
    pulled: Number(await getMeta<number>('last_pull_received') ?? 0),
    pending,
    branch: identity.branch_name || identity.branch_id.slice(0, 8),
    last_push_at: lastPush,
    last_pull_at: lastPull,
    last_sync_at: lastSync,
    error: await getMeta<string>('last_error') ?? undefined,
    ...(conflicts > 0
      ? { conflicts, last_conflict: await getMeta<string>('last_conflict') ?? undefined }
      : {}),
    warning: await getMeta<string>('last_pull_warning') ?? undefined,
  }
}
