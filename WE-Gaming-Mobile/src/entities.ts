import type { Entity } from './types'

export const SUPPORTED_ENTITIES: ReadonlySet<Entity> = new Set<Entity>([
  'sessions',
  'sales',
  'device_tabs',
  'device_tab_items',
  'table_tabs',
  'table_tab_items',
  'session_deposits',
  'products',
  'cash_movements',
  'shifts',
  'devices',
  'employee_product_withdrawals',
  'sale_items',
  'expenses',
  'cafe_tables',
  'customers',
  'customer_credits',
  'purchases',
  'purchase_items',
  'stock_adjustments',
  'session_time_log',
  'session_transfer_log',
  'order_edit_log',
  'qr_orders',
  'qr_order_items',
])

export function isSupportedEntity(value: string): value is Entity {
  return SUPPORTED_ENTITIES.has(value as Entity)
}
