from odoo import fields, models


class LibraryLend(models.TransientModel):
    _name = "library.lend"
    _description = "Lend a Library Book"

    partner_id = fields.Many2one("res.partner", "Borrower", required=True)
    copy_id = fields.Many2one(
        "library.copy", "Copy", required=True,
        domain="[('state', '!=', 'borrowed')]")

    def action_lend(self):
        self.ensure_one()
        self.env["library.loan"]._borrow(self.partner_id, self.copy_id, channel="office")
        return {"type": "ir.actions.act_window_close"}
