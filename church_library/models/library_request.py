from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class LibraryRequest(models.Model):
    _name = "library.request"
    _description = "Book Request"
    _order = "create_date, id"
    _rec_name = "book_id"

    book_id = fields.Many2one("library.book", required=True, ondelete="cascade", index=True)
    partner_id = fields.Many2one("res.partner", "Person", required=True, index=True)
    company_id = fields.Many2one(related="book_id.company_id", store=True)
    state = fields.Selection(
        [("waiting", "Waiting"), ("ready", "Set aside"), ("done", "Borrowed"),
         ("expired", "Not picked up"), ("cancelled", "Left the line")],
        string="Status", default="waiting", required=True, index=True)
    copy_id = fields.Many2one("library.copy", "Copy Set Aside", readonly=True)
    ready_until = fields.Date("Set Aside Until", readonly=True)
    position = fields.Integer("Place in Line", compute="_compute_position")

    @api.depends("state", "book_id.request_ids.state")
    def _compute_position(self):
        for request in self:
            if request.state != "waiting" or not request.book_id:
                request.position = 0
                continue
            line = request.book_id._queue()
            request.position = (line.ids.index(request.id) + 1) if request.id in line.ids else 0

    def _short_name(self):
        """First name and last initial, for the public waiting list."""
        self.ensure_one()
        parts = (self.partner_id.name or "").split()
        if len(parts) < 2:
            return parts[0] if parts else ""
        return "%s %s." % (parts[0], parts[-1][0])

    def _make_ready(self, copy, notify=True):
        self.ensure_one()
        days = self.book_id.company_id.library_hold_days or 3
        self.sudo().write({
            "state": "ready",
            "copy_id": copy.id,
            "ready_until": fields.Date.context_today(self) + timedelta(days=days),
        })
        if notify:
            self.env.ref("church_library.mail_template_ready").sudo().send_mail(self.id)

    def action_cancel(self):
        for request in self.sudo():
            copy = request.copy_id if request.state == "ready" else False
            request.write({"state": "cancelled", "copy_id": False, "ready_until": False})
            if copy:
                request.book_id._offer_copy(copy)
        return True

    def action_set_aside_now(self):
        """Office button: set an available copy aside for this person."""
        for request in self.filtered(lambda r: r.state == "waiting"):
            copy = request.book_id.copy_ids.filtered(lambda c: c.active and c.state == "available")[:1]
            if not copy:
                raise UserError(_("No copy of %s is on the shelf.", request.book_id.name))
            request._make_ready(copy)
        return True

    @api.model
    def _cron_expire_holds(self):
        today = fields.Date.context_today(self)
        for request in self.search([("state", "=", "ready"), ("ready_until", "<", today)]):
            copy = request.copy_id
            request.write({"state": "expired", "copy_id": False})
            if copy:
                request.book_id._offer_copy(copy)


class LibraryBookQueue(models.Model):
    _inherit = "library.book"

    def _offer_copy(self, copy):
        """A copy has come back (or a hold lapsed): hand it to the line."""
        self.ensure_one()
        copy = copy.sudo()
        if not copy.active or copy.current_loan_id or copy.state == "held":
            return False
        first = self._queue()[:1]
        if not first:
            return False
        if self.company_id.library_hold_enabled:
            first._make_ready(copy)
        else:
            self.env.ref("church_library.mail_template_back_on_shelf").sudo().send_mail(first.id)
        return first
