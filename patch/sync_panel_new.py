# -*- coding: utf-8 -*-
"""Shop linking, sync status, connectivity test, and guarded backup restore."""

from __future__ import annotations

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hossgaming import sync_client


class _Worker(QThread):
    done = Signal(object)

    def __init__(self, function, db, parent=None):
        super().__init__(parent)
        self._function = function
        self._db = db

    def run(self):
        try:
            self.done.emit({"ok": True, "value": self._function()})
        except Exception as exc:
            sync_client.log_debug(self._db, "settings sync action failed", exc)
            self.done.emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})


class SyncPanel(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.client = sync_client.active_client_for(db) or sync_client.SyncClient(db)
        self._worker = None
        self._build()
        self.refresh()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(5000)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        box = QGroupBox("ربط المحل", self)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(16, 16, 16, 16)
        inner.setSpacing(12)

        self.status_label = QLabel("", box)
        self.status_label.setWordWrap(True)
        inner.addWidget(self.status_label)

        self.detail_label = QLabel("", box)
        self.detail_label.setWordWrap(True)
        inner.addWidget(self.detail_label)

        location_row = QHBoxLayout()
        location_row.addWidget(QLabel("موقع الفرع", box))
        self.location_edit = QLineEdit(box)
        self.location_edit.setPlaceholderText("مثال: سوهاج - فرع الجمهورية")
        self.location_edit.setMaxLength(60)
        location_row.addWidget(self.location_edit, 1)
        self.location_button = QPushButton("حفظ الموقع", box)
        self.location_button.clicked.connect(self.on_save_location)
        location_row.addWidget(self.location_button)
        self.location_update_button = QPushButton("تحديث الموقع", box)
        self.location_update_button.clicked.connect(self.on_update_location)
        location_row.addWidget(self.location_update_button)
        inner.addLayout(location_row)

        self.error_label = QLabel("", box)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #EF4444;")
        inner.addWidget(self.error_label)

        self.online_button = QPushButton("المزامنة: شغّالة", box)
        self.online_button.setObjectName("OnlineSwitch")
        self.online_button.setCheckable(True)
        self.online_button.setToolTip(
            "شغّل أو أوقف المزامنة مع السحابة. الحالة بتتحفظ بعد الإفلاق."
        )
        self.online_button.toggled.connect(self.on_toggle_online)
        inner.addWidget(self.online_button)

        self.code_edit = QLineEdit(box)
        self.code_edit.setPlaceholderText("كود ربط المحل")
        self.code_edit.setEchoMode(QLineEdit.EchoMode.Password)
        inner.addWidget(self.code_edit)

        actions = QHBoxLayout()
        self.link_button = QPushButton("ربط", box)
        self.link_button.clicked.connect(self.on_link)
        actions.addWidget(self.link_button)
        self.test_button = QPushButton("اختبار الاتصال", box)
        self.test_button.clicked.connect(self.on_test)
        actions.addWidget(self.test_button)
        inner.addLayout(actions)

        self.result_label = QLabel("", box)
        self.result_label.setWordWrap(True)
        inner.addWidget(self.result_label)
        outer.addWidget(box)

        self.skipped_box = QGroupBox("متروك", self)
        skipped_layout = QVBoxLayout(self.skipped_box)
        self.skipped_label = QLabel("", self.skipped_box)
        self.skipped_label.setWordWrap(True)
        skipped_layout.addWidget(self.skipped_label)
        self.skipped_box.setVisible(False)
        outer.addWidget(self.skipped_box)

        self.waiting_box = QGroupBox("مستني وردية", self)
        waiting_layout = QVBoxLayout(self.waiting_box)
        self.waiting_label = QLabel("", self.waiting_box)
        self.waiting_label.setWordWrap(True)
        waiting_layout.addWidget(self.waiting_label)
        self.waiting_box.setVisible(False)
        outer.addWidget(self.waiting_box)

        self.conflict_box = QGroupBox("تعارضات مسجلة", self)
        conflict_layout = QVBoxLayout(self.conflict_box)
        self.conflict_label = QLabel("", self.conflict_box)
        self.conflict_label.setWordWrap(True)
        conflict_layout.addWidget(self.conflict_label)
        self.conflict_box.setVisible(False)
        outer.addWidget(self.conflict_box)

        self.advanced_toggle = QPushButton("متقدم", self)
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(
            lambda visible: self.advanced.setVisible(visible)
        )
        outer.addWidget(self.advanced_toggle)

        self.advanced = QFrame(self)
        advanced_layout = QVBoxLayout(self.advanced)
        form = QFormLayout()
        self.url_edit = QLineEdit(self.advanced)
        self.url_edit.setPlaceholderText("https://xxxxx.supabase.co")
        form.addRow("رابط السحابة", self.url_edit)
        self.key_edit = QLineEdit(self.advanced)
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("sb_publishable_...")
        form.addRow("Publishable key", self.key_edit)
        self.branch_label = QLabel("-", self.advanced)
        form.addRow("مفتاح الفرع", self.branch_label)
        advanced_layout.addLayout(form)

        self.save_advanced_button = QPushButton("حفظ الإعدادات المتقدمة", self.advanced)
        self.save_advanced_button.clicked.connect(self.on_save_advanced)
        advanced_layout.addWidget(self.save_advanced_button)
        self.restore_button = QPushButton("استرجاع آخر نسخة", self.advanced)
        self.restore_button.clicked.connect(self.on_restore)
        advanced_layout.addWidget(self.restore_button)
        self.advanced.setVisible(False)
        outer.addWidget(self.advanced)
        outer.addStretch(1)
        self._fill_fields()

    def _fill_fields(self):
        config = self.client.config
        self.location_edit.setText(str(config.get("branch_location") or ""))
        code = str(config.get("activation_code") or "")
        if not sync_client.is_placeholder(code):
            self.code_edit.setText(code)
        if not sync_client.is_placeholder(config.get("project_url")):
            self.url_edit.setText(str(config.get("project_url") or ""))
        if not sync_client.is_placeholder(config.get("publishable_key")):
            self.key_edit.setText(str(config.get("publishable_key") or ""))

    def _linked(self, status) -> bool:
        return bool(status.get("tenant_id") and status.get("branch_id"))

    def _online(self, status) -> bool:
        """Online مش معناها إن فيه كود ربط: لازم المفتاح شغّال وفيه نت فعلاً."""
        if not self._linked(status):
            return False
        if not self.client.config.get("online", True):
            return False
        try:
            from . import ui21

            return ui21.internet_ready(self.db)
        except Exception:  # noqa: BLE001 — لو الطبقة مش موجودة نعتبره متصل
            return True

    def refresh(self):
        status = self.client.status()
        linked = self._linked(status)
        switch_on = bool(self.client.config.get("online", True))
        online = self._online(status)
        pending = int(status.get("pending") or 0)
        state = "Online" if online else "Offline"
        hint = ""
        if not linked:
            hint = " — اكتب كود الربط"
        elif not switch_on:
            hint = " — المزامنة متوقفة (الزرار فوق)"
        elif not online:
            hint = " — يعمل بدون إنترنت"
        self.status_label.setText(f"الحالة: {state}{hint}")
        if hasattr(self, "online_button"):
            self.online_button.blockSignals(True)
            self.online_button.setChecked(switch_on)
            self.online_button.blockSignals(False)
            self.online_button.setText(
                "المزامنة: شغّالة" if switch_on else "المزامنة: موقوفة"
            )
        branch_id = str(status.get("branch_id") or "")
        location = str(self.client.config.get("branch_location") or "").strip()
        branch = location or str(status.get("branch_name") or branch_id[:8] or "—")
        self.detail_label.setText(
            f"الفرع: {branch}    |    آخر مزامنة: "
            f"{status.get('last_ok_at') or status.get('last_pull_at') or 'لسه'}    "
            f"|    عمليات منتظرة: {pending}"
        )
        self.branch_label.setText(branch_id or "-")
        self.error_label.setText(
            f"آخر مشكلة: {status['last_error']}" if status.get("last_error") else ""
        )
        self.error_label.setVisible(bool(status.get("last_error")))
        skipped = status.get("skipped") or []
        self.skipped_label.setText("\n".join(
            f"{item['seq']} · {item['kind']} · {item['error']}"
            for item in skipped[:10]
        ))
        self.skipped_box.setVisible(bool(skipped))
        waiting = status.get("waiting") or []
        self.waiting_label.setText("\n".join(
            f"{item['seq']} · {item['kind']} · "
            + ("مستني وردية تفتح" if item.get("reason") == "missing_open_shift"
               else item.get("error") or "إعادة محاولة")
            for item in waiting[:10]
        ))
        self.waiting_box.setVisible(bool(waiting))
        conflicts = status.get("conflicts") or []
        self.conflict_label.setText("\n".join(
            f"{item.get('detected_at', '')} · {item.get('reason', '')} · "
            f"{item.get('entity', '')} {item.get('entity_id', '')}".strip()
            for item in conflicts[:10]
        ))
        self.conflict_box.setVisible(bool(conflicts))
        busy = self._worker is not None
        self.link_button.setText("إعادة الربط" if online else "أدخل كود الربط")
        self.link_button.setEnabled(not busy)
        self.test_button.setEnabled(not busy)

    def on_toggle_online(self, checked: bool) -> None:
        """شغّل/أوقف المزامنة، واحفظ الاختيار عشان يفضل بعد إعادة الفتح."""
        config = dict(self.client.config)
        if bool(config.get("online", True)) == bool(checked):
            return
        config["online"] = bool(checked)
        try:
            sync_client.save_config(config, self.db)
        except sync_client.SyncError as exc:
            self.result_label.setText(str(exc))
            return
        self.client.config = config
        if checked:
            if config.get("enabled"):
                self.client.request_sync()
            self.result_label.setText("تم تشغيل المزامنة.")
        else:
            self.client.stop()
            self.result_label.setText(
                "تم إيقاف المزامنة. البرنامج بيفضل شغّال بدون إنترنت."
            )
        self.refresh()

    def _run(self, function, on_done):
        if self._worker is not None:
            return
        self._worker = _Worker(function, self.db, self)
        self._worker.done.connect(lambda result: self._finish(result, on_done))
        self._worker.finished.connect(self._worker.deleteLater)
        self.link_button.setEnabled(False)
        self.test_button.setEnabled(False)
        self.result_label.setText("جارٍ التنفيذ...")
        self._worker.start()

    def _finish(self, result, on_done):
        self._worker = None
        try:
            on_done(result)
        finally:
            self.refresh()

    def on_link(self):
        code = self.code_edit.text().strip()
        if not code:
            self.result_label.setText("اكتب كود ربط المحل.")
            return

        def link():
            config = dict(self.client.config)
            config["activation_code"] = code
            config["enabled"] = True
            sync_client.save_config(config, self.db)
            self.client.config = config
            try:
                activation = self.client.activate(code)
            except Exception:
                # Keep the previous working sync path alive even if linking fails.
                if self.client.config.get("enabled"):
                    self.client.start()
                raise
            self.client.start()
            return activation

        self._run(link, self._show_link_result)

    def _show_link_result(self, result):
        if result.get("ok"):
            activation = result.get("value") or {}
            self.result_label.setText(
                "تم ربط المحل. ستظهر الحالة «متصل» بعد نجاح أول مزامنة."
                f" ({activation.get('branch_id') or activation.get('tenant_id') or 'تم التفعيل'})"
            )
        else:
            self.result_label.setText(f"تعذر الربط: {result.get('error', '')}")

    def on_test(self):
        self._run(self.client.run_once, self._show_test_result)

    def _show_test_result(self, result):
        if result.get("ok"):
            status = self.client.status()
            branch_id = str(status.get("branch_id") or "")
            location = str(self.client.config.get("branch_location") or "").strip()
            branch = location or str(status.get("branch_name") or branch_id[:8] or "—")
            self.result_label.setText(
                "الاتصال بالسحابة تمام"
                f"    |    الفرع: {branch}"
                f"    |    آخر push: {self.client.meta('last_push_at') or 'لا يوجد'}"
                f"    |    آخر pull: {self.client.meta('last_pull_at') or 'لا يوجد'} "
                f"({status.get('last_pull_received', 0)} عملية)"
                f"    |    عمليات منتظرة: {self.client.pending_count()}"
            )
        else:
            self.result_label.setText(
                f"فشل اختبار الاتصال: {result.get('error', 'خطأ غير محدد')}"
            )

    def on_save_location(self):
        location = self.location_edit.text().strip()[:60]
        try:
            from hossgaming import branchloc

            branchloc.publish_location(self.db, self.client, location)
        except sync_client.SyncError as exc:
            self.result_label.setText(str(exc))
            return
        except Exception as exc:  # noqa: BLE001 — الحفظ المحلي مش يوقف الشاشة
            sync_client.log_debug(self.db, "saving branch location failed", exc)
            self.result_label.setText(
                f"تعذر حفظ موقع الفرع: {type(exc).__name__}: {exc}"
            )
            return
        self.result_label.setText(
            "تم حفظ موقع الفرع وسيتبعت للسحابة."
            if location else "تم مسح موقع الفرع."
        )

    def on_update_location(self):
        try:
            from hossgaming import branchloc

            window = getattr(self, "window", None)
            if callable(window):
                window = window()
            if window is None:
                window = self
            branchloc.request_update(window)
            self.result_label.setText("تم فتح طلب تحديث الموقع.")
        except Exception as exc:  # noqa: BLE001
            sync_client.log_debug(self.db, "updating branch location failed", exc)
            self.result_label.setText(
                f"تعذر تحديث موقع الفرع: {type(exc).__name__}: {exc}"
            )
        self.refresh()

    def on_save_advanced(self):
        config = dict(self.client.config)
        config["project_url"] = self.url_edit.text().strip()
        config["publishable_key"] = self.key_edit.text().strip()
        try:
            sync_client.save_config(config, self.db)
        except sync_client.SyncError as exc:
            self.result_label.setText(str(exc))
            return
        self.client.config = config
        self.result_label.setText("تم حفظ الإعدادات المتقدمة.")
        self.refresh()

    def on_restore(self):
        answer = QMessageBox.question(
            self,
            "استرجاع آخر نسخة",
            "سيتم استبدال محتويات قاعدة البيانات بآخر نسخة احتياطية قبل تطبيق "
            "عمليات سحابية. هل تريد المتابعة؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        thread = self.client._thread
        self.client.stop()
        if thread is not None and thread.is_alive():
            self._restore_wait_thread = thread
            QMessageBox.warning(
                self, "تعذر الاسترجاع",
                "مزامنة الخلفية ما زالت تعمل. أعد المحاولة بعد انتهائها.",
            )
            QTimer.singleShot(1000, self._restart_when_stopped)
            return
        try:
            from hossgaming import remote_apply

            backup = remote_apply.restore_latest_backup(self.db)
        except Exception as exc:
            sync_client.log_debug(self.db, "backup restore failed", exc)
            QMessageBox.critical(
                self, "فشل الاسترجاع", f"{type(exc).__name__}: {exc}"
            )
        else:
            QMessageBox.information(self, "تم الاسترجاع", f"تم استرجاع:\n{backup}")
        finally:
            if self.client.config.get("enabled"):
                self.client.start()
            self.refresh()

    def _restart_when_stopped(self):
        thread = getattr(self, "_restore_wait_thread", None)
        if thread is not None and thread.is_alive():
            QTimer.singleShot(1000, self._restart_when_stopped)
            return
        self._restore_wait_thread = None
        if self.client.config.get("enabled"):
            self.client.start()
        self.refresh()


def open_sync_window(db, parent=None):
    dialog = QMessageBox(parent)
    dialog.setWindowTitle("ربط المحل")
    dialog.setText("استخدم قسم ربط المحل من إعدادات البرنامج.")
    dialog.exec()
    return dialog
