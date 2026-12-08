from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

from ..models.overtime import local_input, local_time


@tagged("post_install", "-at_install", "niupack_overtime")
class TestOvertime(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jose = cls.env.ref("niupack_overtime.demo_jose")
        cls.ana = cls.env.ref("niupack_overtime.demo_ana")
        cls.tablet = cls.env.ref("niupack_overtime.demo_tablet")
        cls.production = cls.env.ref("niupack_overtime.demo_production")
        cls.admin = cls.env.ref("niupack_overtime.demo_admin")
        cls.hr = cls.env.ref("niupack_overtime.demo_hr")
        cls.section = cls.env.ref("niupack_overtime.demo_section")
        cls.records = cls.env["niupack.overtime.record"]
        cls.tokens = cls.env["niupack.overtime.token"]
        cls.months = cls.env["niupack.overtime.month"]
        cls.corrections = cls.env["niupack.overtime.correction"]
        cls.day = date(2025, 11, 30)
        cls.entry = local_input("2025-11-30T23:57:02")
        cls.exit = local_input("2025-12-01T00:10:42")

    def authorize(self, employees=None):
        with patch.object(fields.Datetime, "now", return_value=self.entry):
            self.env["niupack.overtime.batch"].with_user(self.production).create({
                "section_id": self.section.id, "employee_ids": (employees or self.jose).ids,
                "work_date": self.day, "start_time": "22:00", "end_time": "01:00",
            }).action_authorize()
        return self.records.search([("employee_id", "=", self.jose.id), ("work_date", "=", self.day)])

    def mark(self, row, at):
        raw, token = self.tokens._issue(row, self.tablet, at)
        with patch.object(fields.Datetime, "now", return_value=at):
            self.tokens._lookup(raw, row.employee_id.user_id)._confirm(row.employee_id.user_id)
        return token

    def test_midnight_originals_and_idempotency(self):
        row = self.authorize(self.jose | self.ana)
        self.assertEqual(row.planned_out.date(), date(2025, 12, 1))
        self.assertEqual(local_time(row.planned_out).hour, 1)
        self.assertEqual(self.entry, datetime(2025, 12, 1, 2, 57, 2))
        token = self.mark(row, self.entry)
        with patch.object(fields.Datetime, "now", return_value=self.entry + timedelta(minutes=3)):
            token._confirm(self.jose.user_id)
        self.assertEqual(row.original_in, self.entry)
        self.assertEqual(row.state, "pending")
        self.mark(row, self.exit)
        self.assertEqual(row.state, "closed")
        self.assertEqual(row.original_out, self.exit)
        self.assertEqual(row.recorded_seconds, 820)
        self.assertEqual(row.reviewed_seconds, 820)
        self.assertEqual(row.approved_seconds, 0)
        self.assertEqual(row.month_id.start_date, date(2025, 11, 1))

    def test_expiry_wrong_actor_and_exit_without_entry(self):
        row = self.authorize()
        raw, token = self.tokens._issue(row, self.tablet, self.entry)
        with self.assertRaises(AccessError):
            self.tokens._lookup(raw, self.ana.user_id)
        with self.assertRaises(AccessError):
            self.tokens._lookup(raw, self.tablet)
        with patch.object(fields.Datetime, "now", return_value=self.entry + timedelta(seconds=90)):
            with self.assertRaisesRegex(UserError, "vencido"), self.env.cr.savepoint():
                token._confirm(self.jose.user_id)
        self.assertFalse(row.original_in)
        token.write({"action": "out"})
        with patch.object(fields.Datetime, "now", return_value=self.entry):
            with self.assertRaises(UserError), self.env.cr.savepoint():
                token._confirm(self.jose.user_id)
        self.assertFalse(row.original_out)
        self.assertFalse(token.used_at)

    def test_revocation_requires_a_new_code(self):
        row = self.authorize()
        _, old = self.tokens._issue(row, self.tablet, self.entry)
        row.with_user(self.production).action_revoke()
        self.authorize()
        self.assertFalse(row.cancelled)
        with patch.object(fields.Datetime, "now", return_value=self.entry):
            with self.assertRaises(UserError), self.env.cr.savepoint():
                old._confirm(self.jose.user_id)
        self.assertFalse(row.original_in)
        self.mark(row, self.entry)
        self.assertEqual(row.original_in, self.entry)

    def test_section_and_portal_isolation(self):
        row = self.authorize(self.jose | self.ana)
        self.mark(row, self.entry)
        self.assertEqual(self.records._for_employee(self.jose.user_id), row)
        self.assertFalse(self.records._for_employee(self.ana.user_id))
        with self.assertRaises(AccessError):
            row.with_user(self.ana.user_id).read(["original_in"])
        with self.assertRaises(AccessError):
            row.with_user(self.jose.user_id).write({"effective_in": self.exit})

        department = self.env["hr.department"].create({"name": "Otra sección", "company_id": self.section.company_id.id})
        other = self.section.copy({"department_id": department.id, "production_ids": [], "tablet_ids": []})
        foreign = row.copy({"section_id": other.id, "original_in": False, "effective_in": False})
        with self.assertRaises(AccessError):
            foreign.with_user(self.production).read(["work_date"])
        with self.assertRaises(AccessError):
            self.tokens._issue(foreign, self.tablet, self.entry)
        self.assertEqual(foreign.with_user(self.admin).read(["work_date"])[0]["work_date"], self.day)

    def test_correction_approval_and_month(self):
        row = self.authorize()
        self.mark(row, self.entry)
        next_month = self.exit + timedelta(days=1)
        with patch.object(fields.Datetime, "now", return_value=next_month):
            with self.assertRaisesRegex(UserError, "pendientes"), self.env.cr.savepoint():
                row.month_id.with_user(self.hr).action_close()
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                self.corrections._request(row.id, self.ana.user_id, "2025-11-30T23:57:02", "2025-12-01T00:10:42", "Ajeno")
            self.corrections._request(row.id, self.jose.user_id, "2025-11-30T23:57:02", "2025-12-01T00:10:42", "Faltó la salida")
            correction = row.correction_ids
            self.assertEqual(correction.requested_by, self.jose.user_id)
            self.assertFalse(correction.before_out)
            with self.assertRaises(AccessError):
                correction.with_user(self.admin).write({"state": "approved"})
            with self.assertRaises(AccessError):
                row.month_id.with_user(self.admin).action_close()
            self.env["niupack.overtime.decision"].with_user(self.hr).create({
                "correction_id": correction.id, "decision": "approved", "note": "Verificado en turno",
            }).action_resolve()
            self.assertEqual(correction.resolved_by, self.hr)
            self.assertEqual(correction.resolved_at, next_month)
            self.assertEqual(correction.decision_note, "Verificado en turno")
            self.assertEqual(row.original_in, self.entry)
            self.assertFalse(row.original_out)
            self.assertEqual(self.records._for_employee(self.jose.user_id).effective_out, self.exit)
            self.assertEqual(row.with_user(self.admin).read(["effective_out"])[0]["effective_out"], self.exit)
            row.with_user(self.hr).action_approve_day(str(row.work_date))
            row.month_id.with_user(self.hr).action_close()
            self.assertEqual(row.state, "approved")
            self.assertEqual(row.month_id.summary_ids.recorded_seconds, 0)
            self.assertEqual(row.month_id.summary_ids.approved_seconds, 820)
            with self.assertRaises(UserError), self.env.cr.savepoint():
                self.corrections._request(row.id, self.jose.user_id, "2025-11-30T23:57:02", "2025-12-01T00:11:42", "Mes cerrado")
