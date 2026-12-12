import { createOperation, offsetIso } from './operationFactory.ts'
import type { QueuedOperation } from './types.ts'

export type BookingRequestPayload = {
  branch_id: string
  device_id: string
  client_ref: string
  name: string
  phone: string
  start_at: string
  minutes: number
}

/** طلب حجز العميل: عملية في الطابور، مش إرسال مباشر من الشاشة. */
export function buildBookingRequestOperation(values: BookingRequestPayload): QueuedOperation {
  return createOperation('booking_request', {
    ...values,
    requested_at: offsetIso(),
  }, [])
}

export function buildBookingCancelOperation(clientRef: string): QueuedOperation {
  return createOperation('booking_cancel', {
    client_ref: clientRef,
    requested_at: offsetIso(),
  }, [])
}

export function isBookingKind(kind: string): boolean {
  return kind === 'booking_request' || kind === 'booking_cancel'
}

export function bookingKindLabel(kind: string): string {
  return kind === 'booking_cancel' ? 'إلغاء طلب' : 'طلب حجز'
}
