from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    library_loan_days = fields.Integer(related="company_id.library_loan_days", readonly=False)
    library_max_books = fields.Integer(related="company_id.library_max_books", readonly=False)
    library_late_policy = fields.Selection(related="company_id.library_late_policy", readonly=False)
    library_fee_per_day = fields.Monetary(related="company_id.library_fee_per_day", readonly=False)
    library_fee_max = fields.Monetary(related="company_id.library_fee_max", readonly=False)
    library_phone_borrow = fields.Boolean(related="company_id.library_phone_borrow", readonly=False)
    library_hold_enabled = fields.Boolean(related="company_id.library_hold_enabled", readonly=False)
    library_hold_days = fields.Integer(related="company_id.library_hold_days", readonly=False)
    library_show_queue_names = fields.Boolean(
        related="company_id.library_show_queue_names", readonly=False)
    library_kiosk_url = fields.Char(compute="_compute_library_kiosk_url")

    @api.depends("company_id")
    def _compute_library_kiosk_url(self):
        for settings in self:
            company = settings.company_id.sudo()
            base = company.get_base_url()
            settings.library_kiosk_url = "%s/library/kiosk/%s" % (
                base, company.library_kiosk_token or "")

    def action_library_open_kiosk(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "url": self.library_kiosk_url, "target": "new"}

    def action_library_new_kiosk_link(self):
        self.ensure_one()
        self.company_id._library_new_kiosk_token()
        return {"type": "ir.actions.client", "tag": "reload"}
