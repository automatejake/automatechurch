from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import LibraryCase


@tagged("post_install", "-at_install")
class TestLibrary(LibraryCase):

    def test_copies_get_their_own_serial(self):
        extra = self.env["library.copy"].create({"book_id": self.book.id})
        self.assertTrue(self.copy1.name.startswith("BK-"))
        self.assertNotEqual(self.copy1.name, extra.name)
        self.assertEqual(self.book.copy_count, 2)

    def test_loan_length_default_and_per_book(self):
        today = fields.Date.context_today(self.Loan)
        loan = self.Loan._borrow(self.maria, self.copy1)
        self.assertEqual(loan.date_due, today + timedelta(days=21))
        loan2 = self.Loan._borrow(self.maria, self.copy2)
        self.assertEqual(loan2.date_due, today + timedelta(days=14))
        self.assertEqual(self.copy1.state, "borrowed")
        self.assertEqual(self.copy1.holder_id, self.maria)
        self.assertTrue(self.maria.barcode, "borrowing gives a library card number")

    def test_books_per_person(self):
        self.Loan._borrow(self.maria, self.copy1)
        self.Loan._borrow(self.maria, self.copy2)
        with self.assertRaisesRegex(UserError, "the most one person may borrow"):
            self.Loan._borrow(self.maria, self.copy3)

    def test_late_book_pauses_borrowing(self):
        loan = self.Loan._borrow(self.maria, self.copy1)
        loan.date_due = fields.Date.context_today(loan) - timedelta(days=1)
        self.assertTrue(loan.is_late)
        self.assertIn(loan, self.Loan.search([("is_late", "=", True)]))
        with self.assertRaisesRegex(UserError, "Please return"):
            self.Loan._borrow(self.maria, self.copy2)
        loan.action_return()
        self.assertFalse(loan.fee_invoice_id, "no fee when the policy only pauses borrowing")
        self.Loan._borrow(self.maria, self.copy2)

    def test_late_fee_is_capped(self):
        self.company.write({"library_late_policy": "fee", "library_fee_per_day": 0.25, "library_fee_max": 1.0})
        loan = self.Loan._borrow(self.maria, self.copy1)
        loan.date_due = fields.Date.context_today(loan) - timedelta(days=10)
        loan.action_return()
        self.assertTrue(loan.fee_invoice_id)
        self.assertEqual(loan.fee_invoice_id.amount_total, 1.0)
        self.assertEqual(loan.fee_invoice_id.partner_id, self.maria)
        self.assertEqual(loan.fee_invoice_id.state, "posted")

    def test_returned_book_is_held_for_first_in_line(self):
        loan = self.Loan._borrow(self.maria, self.copy1)
        req_daniel = self.book._join_waiting_list(self.daniel)
        req_elena = self.book._join_waiting_list(self.elena)
        self.assertEqual((req_daniel.position, req_elena.position), (1, 2))
        mails_before = self.env["mail.mail"].search_count([])
        loan.action_return()
        self.assertEqual(req_daniel.state, "ready")
        self.assertEqual(req_daniel.copy_id, self.copy1)
        self.assertEqual(self.copy1.state, "held")
        self.assertEqual(self.copy1.holder_id, self.daniel)
        self.assertEqual(req_daniel.ready_until, fields.Date.context_today(loan) + timedelta(days=3))
        self.assertGreater(self.env["mail.mail"].search_count([]), mails_before, "turn email queued")
        with self.assertRaisesRegex(UserError, "set aside for someone"):
            self.Loan._borrow(self.elena, self.copy1)
        self.Loan._borrow(self.daniel, self.copy1, channel="kiosk")
        self.assertEqual(req_daniel.state, "done")
        self.assertEqual(req_elena.state, "waiting")
        self.assertEqual(req_elena.position, 1)

    def test_hold_lapses_to_next_person(self):
        loan = self.Loan._borrow(self.maria, self.copy1)
        req_daniel = self.book._join_waiting_list(self.daniel)
        req_elena = self.book._join_waiting_list(self.elena)
        loan.action_return()
        req_daniel.ready_until = fields.Date.context_today(loan) - timedelta(days=1)
        self.Loan._cron_library_daily()
        self.assertEqual(req_daniel.state, "expired")
        self.assertEqual(req_elena.state, "ready")
        self.assertEqual(self.copy1.holder_id, self.elena)

    def test_leaving_the_line_passes_the_copy_on(self):
        loan = self.Loan._borrow(self.maria, self.copy1)
        req_daniel = self.book._join_waiting_list(self.daniel)
        req_elena = self.book._join_waiting_list(self.elena)
        loan.action_return()
        req_daniel.action_cancel()
        self.assertEqual(req_daniel.state, "cancelled")
        self.assertEqual(req_elena.state, "ready")

    def test_without_holds_book_goes_back_on_shelf(self):
        self.company.library_hold_enabled = False
        loan = self.Loan._borrow(self.maria, self.copy1)
        req = self.book._join_waiting_list(self.daniel)
        loan.action_return()
        self.assertEqual(req.state, "waiting")
        self.assertEqual(self.copy1.state, "available")
        mail = self.env["mail.mail"].search([("subject", "ilike", "Back on the shelf")], limit=1)
        self.assertTrue(mail)
        self.Loan._borrow(self.daniel, self.copy1)
        self.assertEqual(req.state, "done")

    def test_website_borrow_sets_copy_aside(self):
        req = self.book._set_aside(self.maria)
        self.assertEqual(req.state, "ready")
        self.assertEqual(self.copy1.state, "held")
        with self.assertRaisesRegex(UserError, "Every copy is out"):
            self.book._set_aside(self.daniel)
        self.book._join_waiting_list(self.daniel)
        self.Loan._borrow(self.maria, self.copy1, channel="phone")
        self.assertEqual(req.state, "done")

    def test_due_soon_and_late_reminders_once(self):
        loan = self.Loan._borrow(self.maria, self.copy1)
        loan.date_due = fields.Date.context_today(loan) + timedelta(days=1)
        self.Loan._cron_library_daily()
        self.assertTrue(loan.reminder_sent)
        loan.date_due = fields.Date.context_today(loan) - timedelta(days=1)
        self.Loan._cron_library_daily()
        self.assertTrue(loan.overdue_sent)
        count = self.env["mail.mail"].search_count([("subject", "ilike", "Please return")])
        self.Loan._cron_library_daily()
        self.assertEqual(self.env["mail.mail"].search_count([("subject", "ilike", "Please return")]), count)

    def _start(self, name, email):
        with patch("odoo.addons.church_library.models.library_signup.secrets.randbelow", return_value=4321):
            return self.env["library.signup"]._start(name, email, self.company), "004321"

    def test_card_signup_new_person(self):
        signup, code = self._start("Sophia Ilie", "Sophia@Example.com")
        self.assertEqual(signup.email, "sophia@example.com")
        self.assertNotIn(code, signup.code_hash)
        with self.assertRaisesRegex(UserError, "not right"):
            signup._verify("000000")
        partner = signup._verify(code)
        self.assertEqual(partner.name, "Sophia Ilie")
        self.assertTrue(partner.barcode.startswith("LC-"))
        self.assertTrue(partner.user_ids, "they get a parish website account")
        self.assertTrue(partner.user_ids[0]._is_portal())
        self.assertFalse(signup.exists())

    def test_card_signup_existing_account_still_needs_code(self):
        user = self.env["res.users"].create({
            "name": "Maria K", "login": "mk@example.com", "email": "mk@example.com",
            "groups_id": [(6, 0, [self.env.ref("base.group_portal").id])]})
        signup, code = self._start("Maria", "mk@example.com")
        partner = signup._verify(code)
        self.assertEqual(partner, user.partner_id)
        self.assertEqual(len(user.partner_id.user_ids), 1)

    def test_code_stops_after_too_many_tries(self):
        signup, code = self._start("Sophia", "s2@example.com")
        wrong = "999999"
        for _i in range(5):
            self.assertFalse(signup._check_code(wrong))
        with self.assertRaisesRegex(UserError, "expired"):
            signup._verify(code)

    def test_kiosk_scan_finds_copy_from_qr_link(self):
        url = self.copy1._qr_url()
        self.assertEqual(self.env["library.copy"]._find_by_scan(url), self.copy1)
        self.assertEqual(self.env["library.copy"]._find_by_scan(self.copy1.name.lower()), self.copy1)
