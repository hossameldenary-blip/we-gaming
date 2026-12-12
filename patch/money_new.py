"""Exact decimal helpers and oplog hooks for WE Gaming payment operations."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")


def _log_oplog_failure(db, kind: str, exc: BaseException) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, f"oplog {kind} failed; running original operation", exc)
    except Exception:
        pass


def _log_hook_fired(db, kind: str) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, f"hook fired: {kind}")
    except Exception:
        pass


def _run_logged_operation(db, kind: str, payload: dict, action):
    _log_hook_fired(db, kind)
    try:
        from hossgaming import oplog
    except Exception as exc:
        _log_oplog_failure(db, kind, exc)
        return action()

    action_started = False
    action_error = None
    result = None
    try:
        with oplog.operation(db, kind, payload):
            action_started = True
            try:
                result = action()
            except Exception as exc:
                action_error = exc
                raise
        return result
    except Exception as exc:
        if action_error is exc:
            raise
        _log_oplog_failure(db, kind, exc)
        if action_error is not None:
            raise action_error
        if action_started:
            return result
        return action()


def _argument(args, kwargs, index: int, name: str, default=None):
    return args[index] if len(args) > index else kwargs.get(name, default)


def install() -> None:
    from .db import Database

    for method in (
        "complete_sale",
        "add_session_deposit",
        "close_table_tab",
        "add_cash_movement",
        "record_employee_advance",
        "record_employee_product_withdrawal",
        "add_product",
        "update_product",
        "delete_product",
    ):
        original = getattr(Database, method, None)
        if (
            not callable(original)
            or getattr(original, "_money_oplog", False)
            or getattr(original, "_premium_activity", False)
        ):
            continue

        def wrapped(self, *args, _method=method, _original=original, **kwargs):
            if _method == "add_cash_movement":
                kind = _argument(args, kwargs, 1, "kind")
                payload = {
                    "kind": kind,
                    "amount": _argument(args, kwargs, 2, "amount"),
                    "reason": _argument(args, kwargs, 3, "reason"),
                }
                operation = {
                    "out": "expense_add",
                    "in": "balance_add",
                    "deposit": "balance_add",
                    "withdraw": "balance_withdraw",
                    "sale": "payment",
                    "session": "payment",
                }.get(str(kind), "balance_add")
            elif _method == "record_employee_advance":
                payload = {
                    "employee": _argument(args, kwargs, 1, "employee_id"),
                    "amount": _argument(args, kwargs, 2, "amount"),
                    "reason": _argument(args, kwargs, 3, "reason"),
                }
                operation = "advance_add"
            elif _method == "record_employee_product_withdrawal":
                payload = {
                    "employee": _argument(args, kwargs, 1, "employee_id"),
                    "product": _argument(args, kwargs, 2, "product_id"),
                    "quantity": _argument(args, kwargs, 3, "quantity"),
                    "reason": _argument(args, kwargs, 4, "reason"),
                }
                operation = "withdrawal_add"
            elif _method == "add_product":
                payload = {
                    "name": _argument(args, kwargs, 0, "name"),
                    "selling_price": _argument(args, kwargs, 2, "selling_price"),
                    "quantity": _argument(args, kwargs, 3, "quantity"),
                }
                operation = "product_add"
            elif _method == "update_product":
                payload = {
                    "product": _argument(args, kwargs, 0, "product_id"),
                    "name": _argument(args, kwargs, 1, "name"),
                    "selling_price": _argument(args, kwargs, 3, "selling_price"),
                    "quantity": _argument(args, kwargs, 4, "quantity"),
                }
                operation = "product_update"
            elif _method == "delete_product":
                payload = {"product": _argument(args, kwargs, 0, "product_id")}
                operation = "product_delete"
            elif _method == "complete_sale":
                items = _argument(args, kwargs, 0, "items", ())
                try:
                    item_count = len(items)
                except TypeError:
                    item_count = None
                payload = {
                    "item_count": item_count,
                    "paid_amount": _argument(args, kwargs, 1, "paid_amount"),
                    "payment_method": _argument(
                        args, kwargs, 2, "payment_method", "نقدي"
                    ),
                    "source": _argument(args, kwargs, 3, "source", "cashier"),
                }
                operation = "payment"
            elif _method == "add_session_deposit":
                payload = {
                    "device": _argument(args, kwargs, 0, "device_id"),
                    "customer": _argument(args, kwargs, 1, "customer_name"),
                    "amount": _argument(args, kwargs, 2, "amount"),
                }
                operation = "payment"
            elif _method == "close_table_tab":
                payload = {
                    "table_id": _argument(args, kwargs, 0, "table_id"),
                    "user_id": _argument(args, kwargs, 1, "user_id"),
                }
                operation = "payment"
            else:
                raise RuntimeError(f"unhandled money operation: {_method}")
            return _run_logged_operation(
                self, operation, payload, lambda: _original(self, *args, **kwargs)
            )

        wrapped._money_oplog = True
        setattr(Database, method, wrapped)


def dec(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    try:
        text = str(value).strip().replace(",", "")
        return Decimal(text)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def money(value) -> Decimal:
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def money_float(value) -> float:
    return float(money(value))


def multiply(unit_price, quantity) -> Decimal:
    return money(dec(unit_price) * Decimal(str(int(quantity))))
