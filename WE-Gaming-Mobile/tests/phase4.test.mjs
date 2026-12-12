import test from 'node:test'
import assert from 'node:assert/strict'
import { billableCharge } from '../src/insights.ts'
import { buildBookingRequestOperation, buildBookingCancelOperation } from '../src/bookingOps.ts'

function rowAt(minutes, rate = 40) {
  const started = Date.parse('2026-12-11T10:00:00Z')
  return [{
    status: 'running',
    hourly_rate: rate,
    started_at: new Date(started).toISOString(),
    resumed_at: new Date(started).toISOString(),
    accumulated_seconds: 0,
    booking_type: 'hourly',
  }, started + minutes * 60_000]
}

test('minimum billed hour: 20 minutes costs one full hour', () => {
  const [row, now] = rowAt(20)
  assert.equal(billableCharge(row, true, now), 40)
})

test('minimum billed hour: 59 minutes costs one full hour', () => {
  const [row, now] = rowAt(59)
  assert.equal(billableCharge(row, true, now), 40)
})

test('over one hour is calculated exactly by minutes without rounding', () => {
  const [row, now] = rowAt(61)
  assert.ok(Math.abs(billableCharge(row, true, now) - 40.67) < 0.01)
})

test('90 minutes at 40 per hour costs 60', () => {
  const [row, now] = rowAt(90)
  assert.ok(Math.abs(billableCharge(row, true, now) - 60) < 0.001)
})

test('turning the minimum hour off bills the exact duration', () => {
  const [row, now] = rowAt(20)
  assert.ok(Math.abs(billableCharge(row, false, now) - 13.333333) < 0.01)
})

test('customer booking request is queued with no direct row changes', () => {
  const operation = buildBookingRequestOperation({
    branch_id: 'b1',
    device_id: 'd1',
    client_ref: 'ref-1',
    name: 'أحمد',
    phone: '01000000000',
    start_at: '2026-12-12T18:00:00.000Z',
    minutes: 60,
  })
  assert.equal(operation.kind, 'booking_request')
  assert.equal(operation.changes.length, 0)
  assert.equal(operation.payload.client_ref, 'ref-1')
})

test('cancelling a booking is also a queue operation', () => {
  const operation = buildBookingCancelOperation('ref-1')
  assert.equal(operation.kind, 'booking_cancel')
  assert.deepEqual(operation.changes, [])
})
