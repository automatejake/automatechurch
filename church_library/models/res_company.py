import secrets

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    library_loan_days = fields.Integer("Loan Length (days)", default=21)
    library_max_books = fields.Integer("Books per Person", default=3)
    library_late_policy = fields.Selection(
        [("block", "Pause borrowing until it comes back"),
         ("fee", "Pause borrowing and charge a small fee")],
        string="Late Returns", default="block", required=True)
    library_fee_per_day = fields.Monetary("Late Fee per Day", default=0.25)
    library_fee_max = fields.Monetary("Late Fee Limit", default=5.0)
    library_phone_borrow = fields.Boolean("Borrow by Phone", default=True)
    library_hold_enabled = fields.Boolean("Hold Returned Books", default=True)
    library_hold_days = fields.Integer("Hold Days", default=3)
    library_show_queue_names = fields.Boolean("Show Who Is Waiting", default=True)
    library_kiosk_token = fields.Char(
        "Kiosk Key", copy=False, groups="base.group_system",
        default=lambda self: secrets.token_urlsafe(24))

    def _library_new_kiosk_token(self):
        for company in self:
            company.sudo().library_kiosk_token = secrets.token_urlsafe(24)
