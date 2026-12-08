import hashlib
import hmac

from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    library_loan_ids = fields.One2many("library.loan", "partner_id", "Library Loans")
    library_out_count = fields.Integer("Books Out", compute="_compute_library_counts")
    library_request_count = fields.Integer("Waiting For", compute="_compute_library_counts")

    def _compute_library_counts(self):
        Loan = self.env["library.loan"].sudo()
        Request = self.env["library.request"].sudo()
        out = dict(Loan._read_group(
            [("partner_id", "in", self.ids), ("date_returned", "=", False)], ["partner_id"], ["__count"]))
        waiting = dict(Request._read_group(
            [("partner_id", "in", self.ids), ("state", "in", ("waiting", "ready"))],
            ["partner_id"], ["__count"]))
        for partner in self:
            partner.library_out_count = out.get(partner, 0)
            partner.library_request_count = waiting.get(partner, 0)

    def _library_ensure_card(self):
        """The library card number lives in the standard Barcode field."""
        for partner in self.sudo():
            if not partner.barcode:
                partner.barcode = self.env["ir.sequence"].sudo().next_by_code("library.card")
        return True

    @api.model
    def _library_find_card(self, code):
        code = (code or "").strip()
        if not code:
            return self.browse()
        return self.sudo().search([("barcode", "=", code)], limit=1)

    def _library_grant_portal(self):
        """Give the person a parish website account, the same way the website's
        own "Sign up" does, and email them a link to choose a password."""
        self.ensure_one()
        company = self.company_id or self.env.company
        user = self.env["res.users"].sudo().with_company(company)._create_user_from_template({
            "login": self.email,
            "partner_id": self.id,
            "company_id": company.id,
            "company_ids": [(6, 0, company.ids)],
        })
        user.with_context(create_user=1).action_reset_password()
        return user

    def _library_card_signature(self):
        """Signs the kiosk's print link. It only works on the day it was made."""
        self.ensure_one()
        secret = self.env["ir.config_parameter"].sudo().get_param("database.secret")
        day = fields.Date.context_today(self).isoformat()
        return hmac.new(secret.encode(), ("library-card-%s-%s" % (self.id, day)).encode(),
                        hashlib.sha256).hexdigest()[:24]

    def action_library_print_card(self):
        self._library_ensure_card()
        return self.env.ref("church_library.action_report_library_card").report_action(self)

    def action_library_view_loans(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("church_library.action_library_loan")
        action["domain"] = [("partner_id", "=", self.id)]
        action["context"] = {"default_partner_id": self.id, "search_default_filter_out": 1}
        return action
