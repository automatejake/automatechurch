from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class LibraryLoan(models.Model):
    _name = "library.loan"
    _description = "Library Loan"
    _inherit = ["mail.thread"]
    _order = "date_returned desc nulls first, date_due, id desc"
    _rec_name = "copy_id"

    copy_id = fields.Many2one("library.copy", required=True, ondelete="restrict", index=True)
    book_id = fields.Many2one(related="copy_id.book_id", store=True, index=True)
    company_id = fields.Many2one(related="copy_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one("res.partner", "Borrower", required=True, index=True, tracking=True)
    date_start = fields.Date("Borrowed On", required=True, default=fields.Date.context_today)
    date_due = fields.Date("Due Back", required=True, tracking=True)
    date_returned = fields.Date("Returned On", tracking=True, copy=False)
    channel = fields.Selection(
        [("office", "Office"), ("kiosk", "Kiosk"), ("phone", "Phone")],
        string="Borrowed At", default="office", required=True)
    state = fields.Selection(
        [("out", "Borrowed"), ("returned", "Returned")],
        compute="_compute_state", store=True, index=True)
    is_late = fields.Boolean("Late", compute="_compute_is_late", search="_search_is_late")
    days_late = fields.Integer(compute="_compute_is_late")
    reminder_sent = fields.Boolean(copy=False)
    overdue_sent = fields.Boolean(copy=False)
    fee_invoice_id = fields.Many2one("account.move", "Late Fee", copy=False, readonly=True)

    @api.depends("date_returned")
    def _compute_state(self):
        for loan in self:
            loan.state = "returned" if loan.date_returned else "out"

    @api.depends("date_due", "date_returned")
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for loan in self:
            end = loan.date_returned or today
            days = (end - loan.date_due).days if loan.date_due else 0
            loan.days_late = max(days, 0)
            loan.is_late = not loan.date_returned and days > 0

    def _search_is_late(self, operator, value):
        today = fields.Date.context_today(self)
        late = [("date_returned", "=", False), ("date_due", "<", today)]
        if (operator == "=") == bool(value):
            return late
        return ["|", ("date_returned", "!=", False), ("date_due", ">=", today)]

    @api.constrains("copy_id", "date_returned")
    def _check_one_open_loan(self):
        for loan in self.filtered(lambda l: not l.date_returned):
            if self.search_count([("copy_id", "=", loan.copy_id.id), ("date_returned", "=", False)]) > 1:
                raise ValidationError(_("%s is already borrowed.", loan.copy_id.display_name))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("date_due") and vals.get("copy_id"):
                book = self.env["library.copy"].browse(vals["copy_id"]).book_id
                start = fields.Date.to_date(vals.get("date_start")) or fields.Date.context_today(self)
                vals["date_due"] = start + timedelta(days=book.effective_loan_days)
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Borrowing
    # ------------------------------------------------------------------
    @api.model
    def _check_can_borrow(self, partner, book=None):
        """Raise a plain-words error when ``partner`` may not borrow now."""
        if not partner:
            raise UserError(_("Please sign in or scan your library card first."))
        company = (book.company_id if book else self.env.company)
        out = self.sudo().search([("partner_id", "=", partner.id), ("date_returned", "=", False)])
        late = out.filtered("is_late")
        if late:
            raise UserError(_(
                "Please return %s first. It was due back %s.",
                late[0].book_id.name, late[0].date_due.strftime("%B %-d")))
        limit = company.library_max_books or 0
        if limit and len(out) >= limit:
            raise UserError(_(
                "You already have %(count)s books out, the most one person may borrow at a time.",
                count=len(out)))
        if book and out.filtered(lambda l: l.book_id == book):
            raise UserError(_("You already have a copy of %s.", book.name))
        return True

    @api.model
    def _borrow(self, partner, copy, channel="office"):
        """Lend ``copy`` to ``partner``. Returns the new loan."""
        copy = copy.sudo()
        if copy.current_loan_id:
            if copy.current_loan_id.partner_id == partner:
                raise UserError(_("You already have this copy."))
            raise UserError(_("This copy is already borrowed. Please hand it to the office."))
        if copy.state == "held" and copy.holder_id != partner:
            raise UserError(_("This copy is set aside for someone on the waiting list."))
        self._check_can_borrow(partner, book=copy.book_id)
        loan = self.sudo().create({"copy_id": copy.id, "partner_id": partner.id, "channel": channel})
        requests = self.env["library.request"].sudo().search([
            ("book_id", "=", copy.book_id.id), ("partner_id", "=", partner.id),
            ("state", "in", ("waiting", "ready"))])
        requests.write({"state": "done"})
        # A copy that was set aside for this person but they took another copy goes back to the line.
        for request in requests.filtered(lambda r: r.copy_id and r.copy_id != copy):
            request.copy_id.book_id._offer_copy(request.copy_id)
        partner.sudo()._library_ensure_card()
        return loan

    # ------------------------------------------------------------------
    # Returning
    # ------------------------------------------------------------------
    def action_return(self):
        today = fields.Date.context_today(self)
        for loan in self.sudo():
            if loan.date_returned:
                continue
            loan.date_returned = today
            loan._create_late_fee()
            loan.book_id._offer_copy(loan.copy_id)
        return True

    def _late_fee_amount(self):
        self.ensure_one()
        company = self.company_id
        if company.library_late_policy != "fee" or not self.days_late:
            return 0.0
        amount = self.days_late * company.library_fee_per_day
        if company.library_fee_max:
            amount = min(amount, company.library_fee_max)
        return company.currency_id.round(amount)

    def _create_late_fee(self):
        self.ensure_one()
        amount = self._late_fee_amount()
        if not amount or self.fee_invoice_id:
            return False
        product = self.env.ref("church_library.product_library_late_fee")
        invoice = self.env["account.move"].sudo().with_company(self.company_id).create({
            "move_type": "out_invoice",
            "partner_id": self.partner_id.id,
            "invoice_origin": self.copy_id.name,
            "invoice_line_ids": [(0, 0, {
                "product_id": product.id,
                "name": _("Late return: %(book)s (%(days)s days)", book=self.book_id.name, days=self.days_late),
                "quantity": 1,
                "price_unit": amount,
                "tax_ids": [(6, 0, [])],
            })],
        })
        invoice.action_post()
        self.fee_invoice_id = invoice
        return invoice

    # ------------------------------------------------------------------
    # Daily check
    # ------------------------------------------------------------------
    @api.model
    def _cron_library_daily(self):
        today = fields.Date.context_today(self)
        soon = self.search([
            ("date_returned", "=", False), ("reminder_sent", "=", False),
            ("date_due", "<=", today + timedelta(days=2)), ("date_due", ">=", today)])
        template = self.env.ref("church_library.mail_template_due_soon")
        for loan in soon:
            template.send_mail(loan.id)
        soon.reminder_sent = True

        late = self.search([
            ("date_returned", "=", False), ("overdue_sent", "=", False), ("date_due", "<", today)])
        template = self.env.ref("church_library.mail_template_overdue")
        for loan in late:
            template.send_mail(loan.id)
        late.overdue_sent = True

        self.env["library.request"]._cron_expire_holds()
        self.env["library.signup"]._cron_clean()
