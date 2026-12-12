import { createOperation, offsetIso, rowChange, temporaryId } from './operationFactory.ts'
import { openShiftOf, roundMoney, SHIFT_REQUIRED } from './insights.ts'
import type { Identity, MirrorRow, QueuedOperation } from './types'

function rowsOf(rows: MirrorRow[], entity: string): Record<string, unknown>[] {
  return rows.filter((item) => item.entity === entity).map((item) => item.row)
}

function positiveInt(value: unknown): number | null {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

export function buildCustomerAddOperation(name: string): QueuedOperation {
  const clean = name.trim()
  if (!clean) {
    return createOperation('customer_add', {}, [], false, 'اكتب اسم العميل.')
  }
  const at = offsetIso()
  return createOperation('customer_add', { name: clean }, [
    rowChange('customers', {
      id: temporaryId(),
      name: clean,
      created_at: at,
      updated_at: at,
    }, 'insert'),
  ])
}

export function buildCreditOperation(
  kind: 'credit_charge' | 'credit_payment',
  customer: Record<string, unknown>,
  amountValue: number,
  note: string,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  const amount = roundMoney(Number(amountValue))
  if (!Number.isFinite(amount) || amount <= 0) {
    return createOperation(kind, { customer_id: customer.id }, [], false, 'اكتب مبلغًا أكبر من صفر.')
  }
  const shift = openShiftOf(rows)
  const shiftId = positiveInt(shift?.id) ?? positiveInt(identity?.shift_id)
  if (shiftId === null) {
    return createOperation(kind, { customer_id: customer.id }, [], false, `${SHIFT_REQUIRED} قبل تسجيل الآجل.`)
  }
  const userId = positiveInt(shift?.user_id) ?? positiveInt(identity?.user_id)
  return createOperation(kind, {
    customer_id: customer.id,
    customer_name: customer.name,
    amount,
    note: note.trim(),
  }, [
    rowChange('customer_credits', {
      id: temporaryId(),
      customer_id: Number(customer.id),
      customer_name: String(customer.name ?? ''),
      kind: kind === 'credit_charge' ? 'charge' : 'payment',
      amount,
      note: note.trim(),
      created_at: offsetIso(),
      shift_id: shiftId,
      user_id: userId,
    }, 'insert'),
  ])
}

export type CustomerBalance = {
  id: string
  name: string
  charged: number
  paid: number
  balance: number
}

export function customerBalances(rows: MirrorRow[]): CustomerBalance[] {
  const customers = rowsOf(rows, 'customers')
  const credits = rowsOf(rows, 'customer_credits')
  const byName = new Map<string, CustomerBalance>()
  const ensure = (id: string, name: string): CustomerBalance => {
    const key = id || name
    let entry = byName.get(key)
    if (!entry) {
      entry = { id, name, charged: 0, paid: 0, balance: 0 }
      byName.set(key, entry)
    }
    return entry
  }
  for (const customer of customers) {
    ensure(String(customer.id ?? ''), String(customer.name ?? 'عميل'))
  }
  for (const credit of credits) {
    const id = String(credit.customer_id ?? '')
    const entry = ensure(id, String(credit.customer_name ?? 'عميل'))
    if (credit.kind === 'payment') entry.paid += Number(credit.amount ?? 0)
    else entry.charged += Number(credit.amount ?? 0)
  }
  return [...byName.values()]
    .map((entry) => ({
      ...entry,
      charged: roundMoney(entry.charged),
      paid: roundMoney(entry.paid),
      balance: roundMoney(entry.charged - entry.paid),
    }))
    .sort((left, right) => right.balance - left.balance || left.name.localeCompare(right.name, 'ar'))
}
