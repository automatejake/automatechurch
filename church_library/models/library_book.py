from odoo import _, api, fields, models
from odoo.exceptions import UserError


class LibraryBook(models.Model):
    _name = "library.book"
    _description = "Library Book"
    _inherit = ["mail.thread", "image.mixin", "website.published.mixin"]
    _order = "name"

    name = fields.Char("Title", required=True, tracking=True)
    author = fields.Char(tracking=True)
    isbn = fields.Char("ISBN")
    category_id = fields.Many2one("library.category", ondelete="set null")
    shelf = fields.Char(help="Where the book is kept, for example: Narthex, shelf B.")
    description = fields.Text()
    loan_days = fields.Integer(
        "Loan length",
        help="How long this book may be kept. Leave at 0 to use the library default.")
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    copy_ids = fields.One2many("library.copy", "book_id", "Copies")
    request_ids = fields.One2many(
        "library.request", "book_id", "Waiting List",
        domain=[("state", "in", ("waiting", "ready"))])
    copy_count = fields.Integer(compute="_compute_counts")
    available_count = fields.Integer(compute="_compute_counts")
    waiting_count = fields.Integer(compute="_compute_counts")
    loan_count = fields.Integer("Times Borrowed", compute="_compute_counts")
    next_due_date = fields.Date(compute="_compute_counts")
    effective_loan_days = fields.Integer(compute="_compute_effective_loan_days")

    @api.depends("copy_ids.state", "copy_ids.loan_ids", "request_ids.state")
    def _compute_counts(self):
        Loan = self.env["library.loan"].sudo()
        for book in self:
            copies = book.copy_ids.filtered("active")
            book.copy_count = len(copies)
            book.available_count = len(copies.filtered(lambda c: c.state == "available"))
            book.waiting_count = len(book.request_ids.filtered(lambda r: r.state == "waiting"))
            book.loan_count = Loan.search_count([("book_id", "=", book.id)]) if book.id else 0
            due = copies.mapped("current_loan_id.date_due")
            book.next_due_date = min(due) if due else False

    @api.depends("loan_days", "company_id.library_loan_days")
    def _compute_effective_loan_days(self):
        for book in self:
            book.effective_loan_days = book.loan_days or book.company_id.library_loan_days or 21

    def _compute_website_url(self):
        super()._compute_website_url()
        for book in self:
            if book.id:
                book.website_url = "/library/book/%s" % self.env["ir.http"]._slug(book)

    def action_add_copy(self):
        self.ensure_one()
        self.env["library.copy"].create({"book_id": self.id})
        return True

    def action_view_copies(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("church_library.action_library_copy")
        action["domain"] = [("book_id", "=", self.id)]
        action["context"] = {"default_book_id": self.id}
        return action

    def action_view_requests(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("church_library.action_library_request")
        action["domain"] = [("book_id", "=", self.id)]
        action["context"] = {"default_book_id": self.id}
        return action

    def action_view_loans(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("church_library.action_library_loan")
        action["domain"] = [("book_id", "=", self.id)]
        action["context"] = {}
        return action

    def action_print_labels(self):
        copies = self.copy_ids.filtered("active")
        if not copies:
            raise UserError(_("Add a copy first."))
        return self.env.ref("church_library.action_report_copy_label").report_action(copies)

    # ------------------------------------------------------------------
    # Waiting list
    # ------------------------------------------------------------------
    def _queue(self):
        """People still waiting, in order."""
        self.ensure_one()
        return self.env["library.request"].sudo().search(
            [("book_id", "=", self.id), ("state", "=", "waiting")], order="create_date, id")

    def _request_for(self, partner):
        self.ensure_one()
        return self.env["library.request"].sudo().search(
            [("book_id", "=", self.id), ("partner_id", "=", partner.id),
             ("state", "in", ("waiting", "ready"))], limit=1)

    def _join_waiting_list(self, partner):
        """Add ``partner`` to the line. Returns the request."""
        self.ensure_one()
        existing = self._request_for(partner)
        if existing:
            return existing
        if self.env["library.loan"].sudo().search_count(
                [("book_id", "=", self.id), ("partner_id", "=", partner.id), ("state", "!=", "returned")]):
            raise UserError(_("You already have this book."))
        return self.env["library.request"].sudo().create(
            {"book_id": self.id, "partner_id": partner.id})

    def _set_aside(self, partner):
        """Borrow from the website: set a copy on the shelf aside for pickup."""
        self.ensure_one()
        self.env["library.loan"]._check_can_borrow(partner, book=self)
        if self._request_for(partner).filtered(lambda r: r.state == "ready"):
            raise UserError(_("A copy is already set aside for you."))
        copy = self.copy_ids.filtered(lambda c: c.active and c.state == "available")[:1]
        if not copy:
            raise UserError(_("Every copy is out. You can join the waiting list."))
        request = self._join_waiting_list(partner)
        request._make_ready(copy, notify=False)
        return request
