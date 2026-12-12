export type Entity =
  | 'sessions'
  | 'sales'
  | 'device_tabs'
  | 'device_tab_items'
  | 'table_tabs'
  | 'table_tab_items'
  | 'session_deposits'
  | 'products'
  | 'cash_movements'
  | 'shifts'
  | 'branch_settings'
  | 'devices'
  | 'employee_product_withdrawals'
  | 'sale_items'
  | 'expenses'
  | 'cafe_tables'
  | 'customers'
  | 'customer_credits'
  | 'purchases'
  | 'purchase_items'
  | 'stock_adjustments'
  | 'session_time_log'
  | 'session_transfer_log'
  | 'order_edit_log'
  | 'qr_orders'
  | 'qr_order_items'

export type OperationKind =
  | 'session_open'
  | 'session_close'
  | 'order_add'
  | 'order_update'
  | 'order_cancel'
  | 'payment'
  | 'expense_add'
  | 'shift_open'
  | 'shift_close'
  | 'device_add'
  | 'device_update'
  | 'device_delete'
  | 'balance_withdraw'
  | 'balance_add'
  | 'advance_add'
  | 'withdrawal_add'
  | 'product_add'
  | 'product_update'
  | 'product_delete'
  | 'table_open'
  | 'table_order_add'
  | 'table_close'
  | 'customer_add'
  | 'credit_charge'
  | 'credit_payment'
  | 'booking_request'
  | 'booking_cancel'

export type RowChange = {
  position: number
  entity: Entity
  entity_id: string
  action: 'insert' | 'update' | 'delete'
  snapshot: Record<string, unknown>
}

export type CloudOperation = {
  op_id: string
  seq: number
  /** الفرع والجهاز اللي بيتبعتوا مع العملية للسحابة. */
  branch_id?: string
  device_id?: string
  kind: OperationKind
  payload: Record<string, unknown>
  status: 'applied'
  created_at: string
  changes: RowChange[]
}

export type QueuedOperation = CloudOperation & {
  ready: boolean
  blocked_reason?: string
  last_error?: string
}

export type MirrorRow = {
  key: string
  entity: Entity
  entity_id: string
  seq: number
  row: Record<string, unknown>
}

export type Identity = {
  tenant_id: string
  branch_id: string
  device_id: string
  role: string
  branch_name?: string
  activation_code: string
  fingerprint: string
  /** الاسم اللي بيتسجل مع كود التفعيل ويظهر في الهيدر. */
  username?: string
  shift_id?: number
  user_id?: number
}

export type LocalEvent = {
  id: string
  op_id: string
  kind: OperationKind
  created_at: string
  payload: Record<string, unknown>
  state: 'pending' | 'waiting_context' | 'synced'
}

export type SyncSummary = {
  ok: boolean
  pushed: number
  pulled: number
  pending: number
  branch: string
  last_push_at: string | null
  last_pull_at: string | null
  last_sync_at?: string | null
  error?: string
  warning?: string
  conflicts?: number
  last_conflict?: string
}
