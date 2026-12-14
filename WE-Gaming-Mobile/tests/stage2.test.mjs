import 'fake-indexeddb/auto'
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  applyPulledOperations, enqueueOperation, getMeta, getMirrorRows, getQueuedOperations,
} from '../src/localDb.ts'
import { buildRoomBookingOperation } from '../src/roomOps.ts'
import { buildTableCloseOperation, buildTableOpenOperation, buildTableOrderOperation } from '../src/cafeOps.ts'
import { buildCreditOperation, buildCustomerAddOperation, customerBalances } from '../src/customerOps.ts'

const identity = {
  tenant_id: 'tenant', branch_id: 'branch', device_id: 'device', role: 'owner',
  activation_code: 'x', fingerprint: 'x', shift_id: 90, user_id: 7,
}
const row = (entity, value) => ({ key: `${entity}:${value.id}`, entity, entity_id: String(value.id), seq: 0, row: value })

test('room booking stays in the outbox without a network call', async () => {
  const booking = buildRoomBookingOperation({
    identity, roomId: 4, roomName: 'أوضة 4', customerName: 'عميل',
    startedAt: '2026-12-11T20:00:00+02:00', hourlyRate: 40, shiftId: 90,
  })
  await enqueueOperation(booking)

  const queued = await getQueuedOperations()
  assert.equal(queued.some((operation) => operation.op_id === booking.op_id), true)
  const rows = await getMirrorRows('sessions')
  assert.equal(rows.some((item) => item.entity_id === String(booking.changes[0].snapshot.id)), true)
})

test('a room deleted on the desktop stays as an inactive row', async () => {
  await applyPulledOperations([{
    op_id: 'room-insert', seq: 500, kind: 'device_add', payload: {}, status: 'applied',
    created_at: '2026-12-11T19:00:00+02:00',
    changes: [{
      position: 0, entity: 'devices', entity_id: '9', action: 'insert',
      snapshot: { id: 9, name: 'أوضة 9', hourly_rate: 30, is_active: 1, is_archived: 0 },
    }],
  }], 'branch', 1)
  await applyPulledOperations([{
    op_id: 'room-delete', seq: 501, kind: 'device_delete', payload: {}, status: 'applied',
    created_at: '2026-12-11T19:05:00+02:00',
    changes: [{ position: 0, entity: 'devices', entity_id: '9', action: 'delete', snapshot: { id: 9 } }],
  }], 'branch', 2)

  const devices = await getMirrorRows('devices')
  const deleted = devices.find((item) => item.entity_id === '9')
  assert.equal(Boolean(deleted), true)
  assert.equal(Number(deleted.row.is_archived), 1)
  assert.equal(Number(deleted.row.is_active), 0)
  assert.equal(deleted.row.name, 'أوضة 9')
})

test('cafe open, add item, and close produce journaled operations and balances', async () => {
  await applyPulledOperations([{
    op_id: 'shift-for-cafe', seq: 90, kind: 'shift_open', payload: {}, status: 'applied',
    created_at: '2026-12-11T19:00:00+02:00',
    changes: [{
      position: 0, entity: 'shifts', entity_id: '90', action: 'insert',
      snapshot: { id: 90, status: 'open', user_id: 7, opened_at: '2026-12-11T19:00:00+02:00' },
    }],
  }], 'branch', 90)

  const table = { id: 3, name: 'طاولة 3' }
  const open = buildTableOpenOperation(table, [], identity)
  assert.equal(open.ready, true)
  const tab = open.changes[0].snapshot
  const product = { id: 5, name: 'بيبسي', quantity: 10, selling_price: 10, purchase_price: 4, track_stock: 1 }
  const order = buildTableOrderOperation(tab, product, 2, [row('shifts', { id: 90, status: 'open', user_id: 7 })], identity)
  assert.equal(order.ready, true)
  assert.equal(order.changes[0].snapshot.line_total, 20)
  const item = order.changes[0].snapshot
  const close = buildTableCloseOperation(tab, [
    row('shifts', { id: 90, status: 'open', user_id: 7 }),
    row('table_tab_items', item),
  ], identity)
  assert.equal(close.ready, true)
  assert.equal(close.changes[0].snapshot.total, 20)
  assert.equal(close.changes[0].snapshot.cost_total, 8)

  await enqueueOperation(open)
  await enqueueOperation(order)
  await enqueueOperation(close)
  const queued = await getQueuedOperations()
  assert.equal(queued.some((operation) => operation.kind === 'table_open'), true)
  assert.equal(queued.some((operation) => operation.kind === 'table_close'), true)
})

test('all eight missing entities are supported and applied to the mirror', async () => {
  const entities = [
    'purchases', 'purchase_items', 'stock_adjustments', 'session_time_log',
    'session_transfer_log', 'order_edit_log', 'qr_orders', 'qr_order_items',
  ]
  const changes = entities.map((entity, index) => ({
    position: index, entity, entity_id: String(700 + index), action: 'insert',
    snapshot: { id: 700 + index },
  }))
  await applyPulledOperations([{
    op_id: 'missing-entities', seq: 700, kind: 'order_edit_log', payload: {}, status: 'applied',
    created_at: '2026-12-11T20:00:00+02:00', changes,
  }], 'branch', 700)
  const rows = await getMirrorRows()
  for (const entity of entities) {
    assert.equal(rows.some((item) => item.entity === entity), true, entity)
  }
})

test('applies safe desktop settings, logo, users, and permissions', async () => {
  await applyPulledOperations([{
    op_id: 'settings-sync', seq: 701, kind: 'settings_sync', payload: {}, status: 'applied',
    created_at: '2026-12-11T20:00:00+02:00',
    changes: [{
      position: 0, entity: 'branch_settings', entity_id: 'main', action: 'update',
      snapshot: {
        id: 'main', location: 'سوهاج', booking_rates: { multi: 40, per_visit: 30, individual: 20 },
        receipt: { business_name: 'WE', phone: '0100' }, logo_data: 'data:image/png;base64,AA==',
        users: [{ id: 1, username: 'u', display_name: 'حسام', role: 'owner', is_active: true, permissions: [] }],
      },
    }],
  }], 'branch', 701)
  const settings = await getMeta('branch_settings')
  assert.equal(settings.booking_rates.multi, 40)
  assert.equal(settings.users[0].display_name, 'حسام')
  assert.equal((await getMeta('branch_location')), 'سوهاج')
})

test('customers and credit balances use charge minus payment', async () => {
  const add = buildCustomerAddOperation('أحمد')
  const customer = { id: add.changes[0].snapshot.id, name: 'أحمد' }
  const rows = [row('shifts', { id: 90, status: 'open', user_id: 7 })]
  const charge = buildCreditOperation('credit_charge', customer, 120, 'شهر 12', rows, identity)
  const payment = buildCreditOperation('credit_payment', customer, 20, 'دفعة', rows, identity)
  assert.equal(charge.ready, true)
  assert.equal(payment.ready, true)
  await enqueueOperation(add)
  await enqueueOperation(charge)
  await enqueueOperation(payment)

  const credits = await getMirrorRows('customer_credits')
  const balances = customerBalances([
    { entity: 'customers', row: add.changes[0].snapshot },
    ...credits.map((item) => ({ entity: item.entity, row: item.row })),
  ])
  assert.equal(balances.find((entry) => entry.name === 'أحمد')?.balance, 100)
})
