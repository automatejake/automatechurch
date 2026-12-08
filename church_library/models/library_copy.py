import secrets

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class LibraryCopy(models.Model):
    _name = "library.copy"
    _description = "Library Book Copy"
    _inherit = ["mail.thread"]
    _order = "book_id, name"
    _rec_names_search = ["name", "book_id"]

    name = fields.Char(
        "Serial Number", required=True, copy=False, readonly=True, default="/",
        help="Printed as a QR code on the label inside the cover.")
    book_id = fields.Many2one("library.book", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="book_id.company_id", store=True)
    active = fields.Boolean(default=True)
    note = fields.Char(help="Condition or anything the office should know about this copy.")
    qr_token = fields.Char(
        copy=False, readonly=True, groups="church_library.group_library_user",
        default=lambda self: secrets.token_urlsafe(9))
    loan_ids = fields.One2many("library.loan", "copy_id", "Loans")
    request_ids = fields.One2many("library.request", "copy_id", "Set Aside For")
    current_loan_id = fields.Many2one("library.loan", compute="_compute_state", store=True)
    ready_request_id = fields.Many2one("library.request", compute="_compute_state", store=True)
    state = fields.Selection(
        [("available", "On the shelf"), ("borrowed", "Borrowed"), ("held", "Set aside")],
        string="Status", compute="_compute_state", store=True, index=True)
    holder_id = fields.Many2one(
        "res.partner", "With", compute="_compute_state", store=True,
        help="Who has the copy, or who it is set aside for.")
    date_due = fields.Date("Due Back", related="current_loan_id.date_due")
    hold_until = fields.Date("Set Aside Until", related="ready_request_id.ready_until")

    _sql_constraints = [
        ("name_uniq", "unique(name)", "Each copy needs its own serial number."),
    ]

    @api.depends("loan_ids.date_returned", "request_ids.state")
    def _compute_state(self):
        for copy in self:
            loan = copy.loan_ids.filtered(lambda l: not l.date_returned)[:1]
            ready = copy.request_ids.filtered(lambda r: r.state == "ready")[:1]
            copy.current_loan_id = loan
            copy.ready_request_id = ready if not loan else False
            if loan:
                copy.state, copy.holder_id = "borrowed", loan.partner_id
            elif ready:
                copy.state, copy.holder_id = "held", ready.partner_id
            else:
                copy.state, copy.holder_id = "available", False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code("library.copy") or "/"
        return super().create(vals_list)

    @api.depends("name", "book_id")
    def _compute_display_name(self):
        for copy in self:
            copy.display_name = "%s (%s)" % (copy.book_id.name, copy.name) if copy.book_id else copy.name

    def _qr_url(self):
        self.ensure_one()
        copy = self.sudo()
        return "%s/library/c/%s/%s" % (copy.get_base_url(), copy.name, copy.qr_token)

    @api.model
    def _find_by_scan(self, code):
        """A kiosk scanner reads either the serial or the whole QR link."""
        code = (code or "").strip()
        if "/library/c/" in code:
            parts = code.split("/library/c/", 1)[1].split("/")
            code = parts[0]
        if not code:
            return self.browse()
        return self.sudo().search([("name", "=ilike", code)], limit=1)

    def action_print_label(self):
        return self.env.ref("church_library.action_report_copy_label").report_action(self)

    def action_return(self):
        for copy in self:
            if not copy.current_loan_id:
                raise UserError(_("%s is already on the shelf.", copy.display_name))
            copy.current_loan_id.action_return()
        return True
