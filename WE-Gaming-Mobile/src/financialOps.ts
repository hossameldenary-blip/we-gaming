import { createOperation, offsetIso, rowChange, temporaryId } from './operationFactory'
import { openShiftOf, SHIFT_REQUIRED } from './insights'
import type { Identity, MirrorRow, OperationKind, QueuedOperation, RowChange } from './types'

type FinancialKind = Extract<
  OperationKind,
  'payment' | 'expense_add' | 'balance_withdraw' | 'balance_add' | 'advance_add' | 'withdrawal_add'
>

export type FinancialContext = {
  shiftId: number | null
  userId: number | null
}

function positiveInt(value: unknown): number | null {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function entityRows(rows: MirrorRow[], entity: string): Record<string, unknown>[] {
  return rows.filter((item) => item.entity === entity).map((item) => item.row)
}

function newestFirst(rows: Record<string, unknown>[], field: string): Record<string, unknown>[] {
  return [...rows].sort((left, right) => String(right[field] ?? '').localeCompare(String(left[field] ?? '')))
}

export function resolveFinancialContext(
  rows: MirrorRow[],
  identity: Identity | null,
): FinancialContext {
  const openShift = openShiftOf(rows)
  // لو وصلت أي وردية في المزامنة، المفتوحة بس هي الصالحة؛ الوردية القديمة لا تُستخدم.
  const shiftsKnown = rows.some((item) => item.entity === 'shifts')
  const movements = newestFirst(entityRows(rows, 'cash_movements'), 'created_at')
  const userFromMovements = movements.find((row) => positiveInt(row.user_id))
  const userFromDeposits = newestFirst(
    entityRows(rows, 'session_deposits').filter((row) => positiveInt(row.user_id)),
    'created_at',
  )[0]

  return {
    shiftId: positiveInt(openShift?.id)
      ?? (shiftsKnown ? null : positiveInt(identity?.shift_id)),
    userId: positiveInt(openShift?.user_id)
      ?? positiveInt(identity?.user_id)
      ?? positiveInt(userFromMovements?.user_id)
      ?? positiveInt(userFromDeposits?.user_id),
  }
}

function sessionForPayment(
  rows: MirrorRow[],
  targetType: string,
  targetId: string,
): Record<string, unknown> | undefined {
  if (targetType === 'order') {
    const tab = entityRows(rows, 'device_tabs').find((row) => String(row.id) === targetId)
    const sessionId = tab?.session_id
    if (sessionId === null || sessionId === undefined) return undefined
    return entityRows(rows, 'sessions').find((row) => String(row.id) === String(sessionId))
  }
  return entityRows(rows, 'sessions').find((row) => String(row.id) === targetId)
}

function buildPayment(
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): { changes: RowChange[]; ready: boolean; reason?: string } {
  const targetType = String(payload.target_type ?? 'session')
  const targetId = String(payload.target_id ?? '')
  const amount = Number(payload.amount)
  const context = resolveFinancialContext(rows, identity)
  if (context.shiftId === null) {
    return {
      changes: [],
      ready: false,
      reason: `${SHIFT_REQUIRED} قبل تسجيل التحصيل.`,
    }
  }
  const session = sessionForPayment(rows, targetType, targetId)
  if (!session) {
    return {
      changes: [],
      ready: false,
      reason: 'التحصيل يحتاج جلسة مفتوحة مرتبطة بالطلب؛ لم تُعرف الجلسة بعد.',
    }
  }
  const depositId = temporaryId()
  const change = rowChange('session_deposits', {
    id: depositId,
    session_id: Number(session.id),
    customer_name: String(session.customer_name ?? ''),
    amount,
    created_at: offsetIso(),
    user_id: context.userId ?? positiveInt(identity?.user_id),
  }, 'insert')
  return { changes: [change], ready: true }
}

function buildExpense(
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): { changes: RowChange[]; ready: boolean; reason?: string } {
  const context = resolveFinancialContext(rows, identity)
  if (context.shiftId === null) {
    return {
      changes: [],
      ready: false,
      reason: `${SHIFT_REQUIRED} قبل تسجيل المصروف.`,
    }
  }
  const missing = [context.userId === null ? 'user_id' : ''].filter(Boolean)
  if (missing.length) {
    return {
      changes: [],
      ready: false,
      reason: `المصروف يحتاج ${missing.join(' و ')} من وردية ظهرت في بيانات المزامنة؛ لم يُرسل بعد.`,
    }
  }
  const change = rowChange('cash_movements', {
    id: temporaryId(),
    shift_id: context.shiftId,
    user_id: context.userId,
    created_at: offsetIso(),
    kind: 'out',
    amount: Number(payload.amount),
    reason: String(payload.note ?? ''),
  }, 'insert')
  return { changes: [change], ready: true }
}

function buildBalance(
  kind: 'balance_withdraw' | 'balance_add',
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): { changes: RowChange[]; ready: boolean; reason?: string } {
  const context = resolveFinancialContext(rows, identity)
  if (context.shiftId === null) {
    return {
      changes: [],
      ready: false,
      reason: `${SHIFT_REQUIRED} قبل تعديل الرصيد.`,
    }
  }
  const missing = [context.userId === null ? 'user_id' : ''].filter(Boolean)
  if (missing.length) {
    return {
      changes: [],
      ready: false,
      reason: `تعديل الرصيد يحتاج ${missing.join(' و ')} من وردية ظهرت في بيانات المزامنة؛ لم يُرسل بعد.`,
    }
  }
  const isWithdraw = kind === 'balance_withdraw'
  const change = rowChange('cash_movements', {
    id: temporaryId(),
    shift_id: context.shiftId,
    user_id: context.userId,
    created_at: offsetIso(),
    kind: isWithdraw ? 'out' : 'in',
    amount: Number(payload.amount),
    reason: String(payload.note ?? (isWithdraw ? 'سحب من الرصيد' : 'إضافة إلى الرصيد')),
  }, 'insert')
  return { changes: [change], ready: true }
}

function buildAdvance(
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): { changes: RowChange[]; ready: boolean; reason?: string } {
  const context = resolveFinancialContext(rows, identity)
  if (context.shiftId === null) {
    return { changes: [], ready: false, reason: `${SHIFT_REQUIRED} قبل تسجيل السلفة.` }
  }
  if (context.userId === null) {
    return { changes: [], ready: false, reason: 'السلفة تحتاج مستخدمًا من وردية ظهرت في المزامنة.' }
  }
  const change = rowChange('cash_movements', {
    id: temporaryId(),
    shift_id: context.shiftId,
    user_id: context.userId,
    beneficiary_id: context.userId,
    created_at: offsetIso(),
    kind: 'withdraw',
    amount: Number(payload.amount),
    reason: String(payload.note ?? 'سلفة'),
  }, 'insert')
  return { changes: [change], ready: true }
}

function buildWithdrawal(
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): { changes: RowChange[]; ready: boolean; reason?: string } {
  const context = resolveFinancialContext(rows, identity)
  if (context.shiftId === null) {
    return { changes: [], ready: false, reason: `${SHIFT_REQUIRED} قبل تسجيل سحب الصنف.` }
  }
  if (context.userId === null) {
    return { changes: [], ready: false, reason: 'سحب الصنف يحتاج مستخدمًا من وردية ظهرت في المزامنة.' }
  }
  const quantity = positiveInt(payload.quantity)
  if (quantity === null) {
    return { changes: [], ready: false, reason: 'اكتب كمية أكبر من صفر.' }
  }
  const product = entityRows(rows, 'products').find(
    (row) => String(row.id) === String(payload.product_id),
  )
  if (!product) {
    return { changes: [], ready: false, reason: 'اختر منتجًا ظهر في المزامنة.' }
  }
  const available = Number(product.quantity ?? 0)
  if (Boolean(product.track_stock) && quantity > available) {
    return { changes: [], ready: false, reason: `الكمية المتاحة من ${String(product.name ?? 'المنتج')} هي ${available}.` }
  }
  const unitPrice = Number(product.selling_price ?? 0)
  const total = Math.round(unitPrice * quantity * 100) / 100
  const changes: RowChange[] = [rowChange('employee_product_withdrawals', {
    id: temporaryId(),
    shift_id: context.shiftId,
    employee_id: context.userId,
    actor_id: context.userId,
    product_id: Number(product.id),
    product_name: String(product.name ?? ''),
    quantity,
    unit_price: unitPrice,
    total,
    reason: String(payload.note ?? 'سحب صنف'),
    created_at: offsetIso(),
  }, 'insert')]
  if (Boolean(product.track_stock)) {
    changes.push(rowChange('products', { ...product, quantity: available - quantity }, 'update'))
  }
  return { changes, ready: true }
}

export function buildFinancialOperation(
  kind: FinancialKind,
  payload: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  let built: { changes: RowChange[]; ready: boolean; reason?: string }
  if (kind === 'payment') built = buildPayment(payload, rows, identity)
  else if (kind === 'expense_add') built = buildExpense(payload, rows, identity)
  else if (kind === 'advance_add') built = buildAdvance(payload, rows, identity)
  else if (kind === 'withdrawal_add') built = buildWithdrawal(payload, rows, identity)
  else built = buildBalance(kind, payload, rows, identity)
  return createOperation(kind, payload, built.changes, built.ready, built.reason)
}

export function rebuildFinancialOperation(
  operation: QueuedOperation,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  if (operation.kind !== 'payment' && operation.kind !== 'expense_add'
    && operation.kind !== 'balance_withdraw' && operation.kind !== 'balance_add'
    && operation.kind !== 'advance_add' && operation.kind !== 'withdrawal_add') return operation
  const built = buildFinancialOperation(operation.kind as FinancialKind, operation.payload, rows, identity)
  const { last_error: _lastError, blocked_reason: _oldReason, ...rest } = operation
  return {
    ...rest,
    changes: built.changes,
    ready: built.ready,
    ...(built.ready ? {} : { blocked_reason: built.blocked_reason }),
  }
}
