import { createOperation, offsetIso, rowChange, temporaryId } from './operationFactory.ts'
import { openShiftOf, SHIFT_REQUIRED } from './insights.ts'
import { newId } from './utils.ts'
import type { Identity, MirrorRow, QueuedOperation, RowChange } from './types'

function positiveInt(value: unknown): number | null {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function shiftContext(rows: MirrorRow[], identity: Identity | null): {
  shiftId: number | null
  userId: number | null
} {
  const shift = openShiftOf(rows)
  return {
    shiftId: positiveInt(shift?.id) ?? positiveInt(identity?.shift_id),
    userId: positiveInt(shift?.user_id) ?? positiveInt(identity?.user_id),
  }
}

export function buildTableOpenOperation(
  table: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  const shift = openShiftOf(rows)
  const shiftId = positiveInt(shift?.id) ?? positiveInt(identity?.shift_id)
  if (shiftId === null) {
    return createOperation('table_open', { table_id: table.id }, [], false, `${SHIFT_REQUIRED} قبل فتح الطاولة.`)
  }
  return createOperation('table_open', {
    table_id: table.id,
    table_name: table.name,
  }, [
    rowChange('table_tabs', {
      id: temporaryId(),
      table_id: Number(table.id),
      opened_at: offsetIso(),
      closed_at: null,
      status: 'open',
      sale_id: null,
    }, 'insert'),
  ])
}

export function buildTableOrderOperation(
  tab: Record<string, unknown>,
  product: Record<string, unknown>,
  quantity: number,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  const shift = openShiftOf(rows)
  const shiftId = positiveInt(shift?.id) ?? positiveInt(identity?.shift_id)
  if (shiftId === null) {
    return createOperation('table_order_add', { tab_id: tab.id }, [], false, `${SHIFT_REQUIRED} قبل إضافة صنف.`)
  }
  const amount = Math.floor(Number(quantity))
  if (!Number.isInteger(amount) || amount < 1) {
    return createOperation('table_order_add', { tab_id: tab.id }, [], false, 'اكتب كمية صحيحة.')
  }
  const available = Number(product.quantity ?? 0)
  if (Boolean(product.track_stock) && amount > available) {
    return createOperation(
      'table_order_add', { tab_id: tab.id }, [], false,
      `الكمية المتاحة من ${String(product.name ?? 'الصنف')} هي ${available}.`,
    )
  }
  const price = Number(product.selling_price ?? 0)
  const changes: RowChange[] = [rowChange('table_tab_items', {
    id: temporaryId(),
    tab_id: Number(tab.id),
    product_id: Number(product.id),
    product_name: String(product.name ?? ''),
    quantity: amount,
    unit_price: price,
    line_total: Math.round(price * amount * 100) / 100,
    cost_price: Number(product.purchase_price ?? 0),
  }, 'insert')]
  if (Boolean(product.track_stock)) {
    changes.push(rowChange('products', { ...product, quantity: available - amount }, 'update'))
  }
  return createOperation('table_order_add', {
    tab_id: tab.id,
    product_id: product.id,
    quantity: amount,
    total: Math.round(price * amount * 100) / 100,
  }, changes)
}

export function buildTableCloseOperation(
  tab: Record<string, unknown>,
  rows: MirrorRow[],
  identity: Identity | null,
): QueuedOperation {
  const items = rows
    .filter((item) => item.entity === 'table_tab_items')
    .map((item) => item.row)
    .filter((item) => String(item.tab_id) === String(tab.id))
  if (!items.length) {
    return createOperation('table_close', { tab_id: tab.id }, [], false, 'لا توجد أصناف على الطاولة.')
  }
  const context = shiftContext(rows, identity)
  if (context.shiftId === null) {
    return createOperation('table_close', { tab_id: tab.id }, [], false, `${SHIFT_REQUIRED} قبل قفل الحساب.`)
  }
  const total = Math.round(items.reduce((sum, item) => sum + Number(item.line_total ?? 0), 0) * 100) / 100
  const cost = Math.round(items.reduce(
    (sum, item) => sum + Number(item.cost_price ?? 0) * Number(item.quantity ?? 0), 0,
  ) * 100) / 100
  const saleId = temporaryId()
  const at = offsetIso()
  const invoice = `M-${newId().slice(0, 8).toUpperCase()}`
  const saleItems: RowChange[] = items.map((item) => rowChange('sale_items', {
    id: temporaryId(),
    sale_id: saleId,
    product_id: Number(item.product_id),
    product_name: String(item.product_name ?? ''),
    quantity: Number(item.quantity),
    unit_price: Number(item.unit_price),
    line_total: Number(item.line_total),
    item_type: 'product',
    cost_price: Number(item.cost_price ?? 0),
  }, 'insert'))
  return createOperation('table_close', {
    tab_id: tab.id,
    sale_id: saleId,
    total,
    invoice_no: invoice,
  }, [
    rowChange('sales', {
      id: saleId,
      created_at: at,
      total,
      paid_amount: total,
      change_amount: 0,
      source: 'cafe',
      payment_method: 'نقدي',
      table_id: Number(tab.table_id),
      session_id: null,
      invoice_no: invoice,
      status: 'completed',
      cost_total: cost,
      shift_id: context.shiftId,
    }, 'insert'),
    ...saleItems,
    rowChange('table_tabs', {
      ...tab,
      status: 'closed',
      closed_at: at,
      sale_id: saleId,
    }, 'update'),
    rowChange('cash_movements', {
      id: temporaryId(),
      shift_id: context.shiftId,
      user_id: context.userId,
      created_at: at,
      kind: 'sale',
      amount: total,
      reason: `فاتورة كافيه ${invoice}`,
    }, 'insert'),
  ])
}
