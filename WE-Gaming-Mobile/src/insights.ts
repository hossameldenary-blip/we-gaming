export type SourceRow = { entity: string; row: Record<string, unknown> }

export const SHIFT_REQUIRED = 'افتح وردية الأول'

export function asNumber(value: unknown, fallback = 0): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

export function roundMoney(value: number): number {
  return Math.round(value * 100) / 100
}

export function rowsOf(rows: SourceRow[], entity: string): Record<string, unknown>[] {
  return rows.filter((item) => item.entity === entity).map((item) => item.row)
}

export function isToday(value: unknown, now = new Date()): boolean {
  if (typeof value !== 'string') return false
  const candidate = new Date(value)
  return !Number.isNaN(candidate.getTime())
    && candidate.getFullYear() === now.getFullYear()
    && candidate.getMonth() === now.getMonth()
    && candidate.getDate() === now.getDate()
}

export function withinLastDays(days: number, now = Date.now()): (value: unknown) => boolean {
  const start = now - days * 24 * 60 * 60 * 1000
  return (value: unknown) => typeof value === 'string' && Date.parse(value) >= start
}

export function isOpenSession(row: Record<string, unknown>): boolean {
  return row.status === 'running' || row.status === 'paused' || row.status === 'open'
}

export function isOpenTab(row: Record<string, unknown>): boolean {
  return row.status === 'open'
}

export function elapsedSeconds(row: Record<string, unknown>, now = Date.now()): number {
  const accumulated = Math.max(0, asNumber(row.accumulated_seconds))
  if (row.status === 'paused') return accumulated
  const started = Date.parse(String(row.resumed_at || row.started_at || ''))
  if (!Number.isFinite(started)) return accumulated
  return accumulated + Math.max(0, Math.floor((now - started) / 1000))
}

export function billableCharge(
  row: Record<string, unknown>,
  minimumHour = true,
  now = Date.now(),
): number {
  if (row.booking_type === 'fixed') return asNumber(row.fixed_charge)
  const rate = asNumber(row.hourly_rate)
  const seconds = elapsedSeconds(row, now)
  if (!minimumHour) return rate * seconds / 3600
  // أقل من أو يساوي 60 دقيقة = ساعة كاملة. الأكثر من ساعة = السعر × (الثواني ÷ 3600).
  if (seconds <= 3600) return rate
  return rate * seconds / 3600
}

export function currentCharge(row: Record<string, unknown>, now = Date.now()): number {
  return billableCharge(row, true, now)
}

export function hallDeviceLabel(row: Record<string, unknown>): string {
  const snapshot = row.device_name_snapshot || row.device_name
  if (snapshot) return String(snapshot)
  const id = row.device_id
  return id === undefined || id === null || id === '' ? 'جهاز' : `جهاز ${id}`
}

export function cafeTableLabel(row: Record<string, unknown>): string {
  const explicit = row.table_name || row.name
  if (explicit) return String(explicit)
  const id = row.table_id
  return id === undefined || id === null || id === '' ? 'طاولة' : `طاولة ${id}`
}

export function itemsOfTab(rows: SourceRow[], entity: string, tabId: unknown): Record<string, unknown>[] {
  return rowsOf(rows, entity).filter((row) => String(row.tab_id) === String(tabId))
}

export function itemsTotal(items: Record<string, unknown>[]): number {
  return roundMoney(items.reduce((sum, item) => sum + asNumber(item.line_total), 0))
}

export function hallTabTotal(rows: SourceRow[], tabId: unknown): number {
  return itemsTotal(itemsOfTab(rows, 'device_tab_items', tabId))
}

export function cafeTabTotal(rows: SourceRow[], tabId: unknown): number {
  return itemsTotal(itemsOfTab(rows, 'table_tab_items', tabId))
}

export function sessionTabTotal(rows: SourceRow[], sessionId: unknown): number {
  const tab = rowsOf(rows, 'device_tabs').find(
    (row) => String(row.session_id) === String(sessionId),
  )
  return tab ? hallTabTotal(rows, tab.id) : 0
}

export function sessionPayments(rows: SourceRow[], sessionId: unknown): number {
  const deposits = rowsOf(rows, 'session_deposits')
    .filter((row) => String(row.session_id) === String(sessionId))
    .reduce((sum, row) => sum + asNumber(row.amount), 0)
  const movements = rowsOf(rows, 'cash_movements')
    .filter((row) => String(row.session_id) === String(sessionId) && row.kind !== 'out')
    .reduce((sum, row) => sum + asNumber(row.amount), 0)
  return roundMoney(deposits + movements)
}

export function isCafeSale(row: Record<string, unknown>): boolean {
  return row.source === 'cafe' || (row.table_id !== undefined && row.table_id !== null)
}

export type Summary = {
  hallValue: number
  hallCollected: number
  cafeValue: number
  cafeCollected: number
  hallSalesValue: number
  collected: number
  expenses: number
  net: number
  salesCount: number
  sessionsOpen: number
  sessionsEnded: number
  cafeOpen: number
  cafeClosed: number
}

export function summarize(rows: SourceRow[], within: (value: unknown) => boolean): Summary {
  const sessions = rowsOf(rows, 'sessions')
  const sales = rowsOf(rows, 'sales').filter((row) => within(row.created_at))
  const movements = rowsOf(rows, 'cash_movements').filter((row) => within(row.created_at))
  const deposits = rowsOf(rows, 'session_deposits').filter((row) => within(row.created_at))
  const withdrawals = rowsOf(rows, 'employee_product_withdrawals').filter((row) => within(row.created_at))
  const tabs = rowsOf(rows, 'table_tabs')

  const endedSessions = sessions.filter(
    (row) => row.ended_at && within(row.ended_at) && !isOpenSession(row),
  )
  const cafeSales = sales.filter(isCafeSale)
  const hallSales = sales.filter((row) => !isCafeSale(row))
  const hallMovements = movements.filter((row) => row.kind === 'session')

  const hallValue = endedSessions.reduce((sum, row) => sum + asNumber(row.charge), 0)
  const hallCollected = hallMovements.reduce((sum, row) => sum + asNumber(row.amount), 0)
    + deposits.reduce((sum, row) => sum + asNumber(row.amount), 0)
  const cafeValue = cafeSales.reduce((sum, row) => sum + asNumber(row.total), 0)
  const cafeCollected = cafeSales.reduce((sum, row) => sum + asNumber(row.paid_amount), 0)
  const hallSalesValue = hallSales.reduce((sum, row) => sum + asNumber(row.total), 0)
  const salesPaid = sales.reduce((sum, row) => sum + asNumber(row.paid_amount), 0)
  const expenses = movements
    .filter((row) => row.kind === 'out' || row.kind === 'withdraw')
    .reduce((sum, row) => sum + asNumber(row.amount), 0)
    + withdrawals.reduce((sum, row) => sum + asNumber(row.total), 0)

  return {
    hallValue: roundMoney(hallValue),
    hallCollected: roundMoney(hallCollected),
    cafeValue: roundMoney(cafeValue),
    cafeCollected: roundMoney(cafeCollected),
    hallSalesValue: roundMoney(hallSalesValue),
    collected: roundMoney(hallCollected + salesPaid),
    expenses: roundMoney(expenses),
    net: roundMoney(hallCollected + salesPaid - expenses),
    salesCount: sales.length,
    sessionsOpen: sessions.filter(isOpenSession).length,
    sessionsEnded: endedSessions.length,
    cafeOpen: tabs.filter(isOpenTab).length,
    cafeClosed: tabs.filter((row) => row.status === 'closed' && within(row.closed_at)).length,
  }
}

export type ShiftAccount = {
  shiftId: string
  movements: number
  cashIn: number
  cashOut: number
  net: number
  openSessions: number
}

export function shiftAccounts(rows: SourceRow[]): ShiftAccount[] {
  const accounts = new Map<string, ShiftAccount>()
  const ensure = (shiftId: string): ShiftAccount => {
    let account = accounts.get(shiftId)
    if (!account) {
      account = { shiftId, movements: 0, cashIn: 0, cashOut: 0, net: 0, openSessions: 0 }
      accounts.set(shiftId, account)
    }
    return account
  }

  for (const row of rowsOf(rows, 'cash_movements')) {
    const shiftId = row.shift_id === null || row.shift_id === undefined || row.shift_id === ''
      ? 'بدون وردية' : String(row.shift_id)
    const account = ensure(shiftId)
    account.movements += 1
    const amount = asNumber(row.amount)
    if (row.kind === 'out') account.cashOut += amount
    else account.cashIn += amount
    account.net = account.cashIn - account.cashOut
  }

  for (const row of rowsOf(rows, 'sessions')) {
    if (!isOpenSession(row)) continue
    const shiftId = row.shift_id === null || row.shift_id === undefined || row.shift_id === ''
      ? 'بدون وردية' : String(row.shift_id)
    ensure(shiftId).openSessions += 1
  }

  const sessions = rowsOf(rows, 'sessions')
  for (const deposit of rowsOf(rows, 'session_deposits')) {
    const session = sessions.find((row) => String(row.id) === String(deposit.session_id))
    const shiftId = session?.shift_id === null || session?.shift_id === undefined || session?.shift_id === ''
      ? 'بدون وردية' : String(session?.shift_id)
    const account = ensure(shiftId)
    account.cashIn += asNumber(deposit.amount)
    account.movements += 1
    account.net = account.cashIn - account.cashOut
  }

  return [...accounts.values()]
    .map((account) => ({
      ...account,
      cashIn: roundMoney(account.cashIn),
      cashOut: roundMoney(account.cashOut),
      net: roundMoney(account.cashIn - account.cashOut),
    }))
    .sort((left, right) => {
      const leftId = Number(left.shiftId)
      const rightId = Number(right.shiftId)
      if (Number.isFinite(leftId) && Number.isFinite(rightId)) return rightId - leftId
      return right.shiftId.localeCompare(left.shiftId)
    })
}

export function topProducts(rows: SourceRow[], limit = 5): [string, number][] {
  const totals = new Map<string, number>()
  for (const entity of ['device_tab_items', 'table_tab_items']) {
    for (const item of rowsOf(rows, entity)) {
      const name = String(item.product_name ?? 'منتج')
      totals.set(name, (totals.get(name) ?? 0) + asNumber(item.quantity))
    }
  }
  return [...totals.entries()].sort((left, right) => right[1] - left[1]).slice(0, limit)
}

export function saleOfTab(rows: SourceRow[], tab: Record<string, unknown>): Record<string, unknown> | undefined {
  const saleId = tab.sale_id
  if (saleId === null || saleId === undefined || saleId === '') return undefined
  return rowsOf(rows, 'sales').find((row) => String(row.id) === String(saleId))
}

// ---------------------------------------------------------------------------
// الوردية: هي الفترة المفتوحة اللي كل الحسابات بتتقاس عليها.

function newestFirst(rows: Record<string, unknown>[], field: string): Record<string, unknown>[] {
  return [...rows].sort((left, right) => {
    const byTime = String(right[field] ?? '').localeCompare(String(left[field] ?? ''))
    return byTime || asNumber(right.id) - asNumber(left.id)
  })
}

export function openShiftOf(rows: SourceRow[]): Record<string, unknown> | null {
  const shift = newestFirst(
    rowsOf(rows, 'shifts').filter((row) => row.status === 'open'),
    'opened_at',
  )[0]
  return shift ?? null
}

export function shiftOwner(shift: Record<string, unknown> | null | undefined): string {
  if (!shift) return ''
  const name = shift.display_name || shift.username || shift.user_name
  if (name) return String(name)
  const userId = shift.user_id
  return userId === null || userId === undefined || userId === ''
    ? 'موظف'
    : `موظف ${userId}`
}

export function withinShift(
  shift: Record<string, unknown> | null | undefined,
): (value: unknown) => boolean {
  if (!shift) return () => false
  const start = Date.parse(String(shift.opened_at ?? ''))
  if (!Number.isFinite(start)) return () => false
  const closed = Date.parse(String(shift.closed_at ?? ''))
  const end = Number.isFinite(closed) ? closed : Number.POSITIVE_INFINITY
  return (value: unknown) => {
    if (typeof value !== 'string') return false
    const moment = Date.parse(value)
    return Number.isFinite(moment) && moment >= start && moment <= end
  }
}

const SHIFT_CASH_IN_KINDS = new Set(['in', 'sale', 'session'])

export type ShiftLedger = {
  id: string
  shift: Record<string, unknown>
  owner: string
  opened_at: string
  closed_at: string
  status: string
  collected: number
  expenses: number
  openSessions: number
}

export function shiftLedger(rows: SourceRow[]): ShiftLedger[] {
  const sessionShift = new Map<string, string>()
  for (const session of rowsOf(rows, 'sessions')) {
    if (session.shift_id === null || session.shift_id === undefined || session.shift_id === '') continue
    sessionShift.set(String(session.id), String(session.shift_id))
  }
  const collected = new Map<string, number>()
  const expenses = new Map<string, number>()
  const add = (store: Map<string, number>, key: string, amount: number) => {
    store.set(key, (store.get(key) ?? 0) + amount)
  }
  for (const movement of rowsOf(rows, 'cash_movements')) {
    const shiftId = String(movement.shift_id ?? '')
    if (!shiftId) continue
    if (movement.kind === 'out' || movement.kind === 'withdraw') add(expenses, shiftId, asNumber(movement.amount))
    else if (SHIFT_CASH_IN_KINDS.has(String(movement.kind))) add(collected, shiftId, asNumber(movement.amount))
  }
  for (const withdrawal of rowsOf(rows, 'employee_product_withdrawals')) {
    const shiftId = String(withdrawal.shift_id ?? '')
    if (shiftId) add(expenses, shiftId, asNumber(withdrawal.total))
  }
  for (const deposit of rowsOf(rows, 'session_deposits')) {
    const shiftId = sessionShift.get(String(deposit.session_id))
    if (shiftId) add(collected, shiftId, asNumber(deposit.amount))
  }
  const openSessions = new Map<string, number>()
  for (const session of rowsOf(rows, 'sessions')) {
    if (!isOpenSession(session)) continue
    const shiftId = String(session.shift_id ?? '')
    if (shiftId) openSessions.set(shiftId, (openSessions.get(shiftId) ?? 0) + 1)
  }
  return newestFirst(rowsOf(rows, 'shifts'), 'opened_at').map((shift) => {
    const id = String(shift.id)
    return {
      id,
      shift,
      owner: shiftOwner(shift),
      opened_at: String(shift.opened_at ?? ''),
      closed_at: String(shift.closed_at ?? ''),
      status: String(shift.status ?? ''),
      collected: roundMoney(collected.get(id) ?? 0),
      expenses: roundMoney(expenses.get(id) ?? 0),
      openSessions: openSessions.get(id) ?? 0,
    }
  })
}
