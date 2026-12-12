import { getMeta, getQueuedOperations, removeAcceptedOperations, setMeta } from './localDb'
import { isBookingKind } from './bookingOps'
import { cancelBookingRequest, lookupBookings, submitBookingRequest, type BookingRow } from './customer'

export type QueuedBooking = {
  op_id: string
  kind: 'booking_request' | 'booking_cancel'
  created_at: string
  payload: Record<string, unknown>
  status: string
  error?: string
}

function errorText(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'message' in error) {
    return String((error as { message?: unknown }).message ?? '')
  }
  return String(error)
}

/** يرسل طلبات العميل من الطابور. لا يمس عمليات صاحب المكان. */
export async function syncCustomerQueue(): Promise<{ sent: number; error: string }> {
  const queued = (await getQueuedOperations()).filter((operation) => isBookingKind(operation.kind))
  let sent = 0
  let error = ''
  for (const operation of queued) {
    try {
      if (operation.kind === 'booking_request') {
        const status = await submitBookingRequest({
          branchId: String(operation.payload.branch_id ?? ''),
          deviceId: String(operation.payload.device_id ?? ''),
          clientRef: String(operation.payload.client_ref ?? operation.op_id),
          name: String(operation.payload.name ?? ''),
          phone: String(operation.payload.phone ?? ''),
          startAt: String(operation.payload.start_at ?? ''),
          minutes: Number(operation.payload.minutes ?? 60),
        })
        await setMeta(`booking_status:${String(operation.payload.client_ref ?? operation.op_id)}`, status)
      } else {
        await cancelBookingRequest(String(operation.payload.client_ref ?? ''))
        await setMeta(`booking_status:${String(operation.payload.client_ref ?? '')}`, 'cancelled')
      }
      await removeAcceptedOperations([operation.op_id])
      sent += 1
    } catch (exc) {
      error = errorText(exc) || 'تعذر إرسال الطلب. سيُعاد تلقائيًا.'
    }
  }
  return { sent, error }
}

export async function customerQueueRows(): Promise<QueuedBooking[]> {
  const queued = (await getQueuedOperations()).filter((operation) => isBookingKind(operation.kind))
  const rows: QueuedBooking[] = []
  for (const operation of queued) {
    const ref = String(operation.payload.client_ref ?? operation.op_id)
    const status = operation.kind === 'booking_cancel'
      ? 'cancel_pending'
      : String(await getMeta<string>(`booking_status:${ref}`) ?? 'queued')
    rows.push({
      op_id: operation.op_id,
      kind: operation.kind as QueuedBooking['kind'],
      created_at: operation.created_at,
      payload: operation.payload,
      status,
      ...(operation.last_error ? { error: operation.last_error } : {}),
    })
  }
  return rows.sort((left, right) => right.created_at.localeCompare(left.created_at))
}

export async function refreshCustomerStatuses(): Promise<BookingRow[]> {
  const rows = await customerQueueRows()
  const refs = [...new Set(rows.map((row) => String(row.payload.client_ref ?? '')).filter(Boolean))]
  if (!refs.length) return []
  const remote = await lookupBookings(refs)
  for (const item of remote) {
    await setMeta(`booking_status:${item.client_ref}`, item.status)
  }
  return remote
}
