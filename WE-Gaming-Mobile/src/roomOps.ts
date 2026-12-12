import { createOperation, rowChange, temporaryId } from './operationFactory.ts'
import { sessionSnapshot, deviceTabSnapshot } from './snapshotFactory.ts'
import type { Identity, QueuedOperation } from './types'

/** حجز أوضة: جلسة + تاب مفتوح، ويتحفظوا في الطابور حتى لو النت قطع. */
export function buildRoomBookingOperation(values: {
  identity: Identity
  roomId: number
  roomName: string
  customerName: string
  startedAt: string
  hourlyRate: number
  shiftId: number | null
}): QueuedOperation {
  const sessionId = temporaryId()
  const tabId = temporaryId()
  const session = sessionSnapshot({
    id: sessionId,
    device_id: values.roomId,
    device_name_snapshot: values.roomName,
    hourly_rate: values.hourlyRate,
    started_at: values.startedAt,
    customer_name: values.customerName,
    shift_id: values.shiftId,
  })
  const tab = deviceTabSnapshot({
    id: tabId,
    device_id: values.roomId,
    session_id: sessionId,
    device_name_snapshot: values.roomName,
    opened_at: values.startedAt,
  })
  return createOperation('session_open', {
    device_id: values.roomId,
    device_name_snapshot: values.roomName,
    session_id: sessionId,
    offline_booking: true,
  }, [
    rowChange('sessions', session, 'insert'),
    rowChange('device_tabs', tab, 'insert'),
  ])
}

export function buildRoomAddOperation(values: {
  identity: Identity
  name: string
  hourlyRate: number
}): QueuedOperation {
  const id = temporaryId()
  return createOperation('device_add', {
    device_id: id,
    name: values.name,
  }, [
    rowChange('devices', {
      id,
      name: values.name,
      hourly_rate: values.hourlyRate,
      sort_order: 0,
      category: 'ps5',
      maintenance: 0,
      is_active: 1,
      is_archived: 0,
    }, 'insert'),
  ])
}

export function buildRoomDeleteOperation(values: {
  deviceId: number
}): QueuedOperation {
  return createOperation('device_delete', {
    device_id: values.deviceId,
  }, [
    rowChange('devices', { id: values.deviceId }, 'delete'),
  ])
}
