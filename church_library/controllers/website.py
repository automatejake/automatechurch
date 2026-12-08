import hmac
from datetime import timedelta
from urllib.parse import quote

from odoo import _, fields, http
from odoo.exceptions import UserError
from odoo.http import request


class LibraryWebsite(http.Controller):

    def _books(self):
        return request.env["library.book"].sudo().with_context(active_test=True)

    def _book_domain(self):
        return [("is_published", "=", True), ("company_id", "=", request.website.company_id.id)]

    @http.route(["/library"], type="http", auth="public", website=True, sitemap=True)
    def library_catalog(self, search="", category=None, available=None, **kw):
        domain = self._book_domain()
        if search:
            domain += ["|", ("name", "ilike", search), ("author", "ilike", search)]
        category_id = int(category) if category and str(category).isdigit() else None
        if category_id:
            domain += [("category_id", "=", category_id)]
        books = self._books().search(domain, order="name")
        if available:
            books = books.filtered(lambda b: b.available_count)
        categories = request.env["library.category"].sudo().search(
            [("id", "in", self._books().search(self._book_domain()).category_id.ids)])
        return request.render("church_library.library_catalog", {
            "books": books,
            "categories": categories,
            "search": search,
            "category_id": category_id,
            "available": bool(available),
            "company": request.website.company_id,
            "partner": self._partner(),
        })

    def _partner(self):
        return request.env.user.partner_id if not request.env.user._is_public() else request.env["res.partner"]

    def _get_book(self, book_id):
        book = self._books().browse(int(book_id)).exists()
        if not book or not book.is_published or book.company_id != request.website.company_id:
            raise request.not_found()
        return book

    @http.route(["/library/book/<string:book_ref>"], type="http", auth="public", website=True, sitemap=False)
    def library_book(self, book_ref, message=None, error=None, **kw):
        book_id = request.env["ir.http"]._unslug(book_ref)[1]
        if not book_id:
            raise request.not_found()
        book = self._get_book(book_id)
        partner = self._partner()
        mine = book._request_for(partner) if partner else request.env["library.request"]
        my_loan = request.env["library.loan"].sudo().search(
            [("book_id", "=", book.id), ("partner_id", "=", partner.id), ("date_returned", "=", False)],
            limit=1) if partner else request.env["library.loan"]
        return request.render("church_library.library_book_page", {
            "book": book,
            "queue": book._queue(),
            "held": book.request_ids.filtered(lambda r: r.state == "ready"),
            "my_request": mine,
            "my_loan": my_loan,
            "partner": partner,
            "company": book.company_id,
            "message": message,
            "error": error,
        })

    def _back(self, book, message=None, error=None):
        url = book.website_url
        if message:
            url += "?message=" + quote(message)
        elif error:
            url += "?error=" + quote(error)
        return request.redirect(url)

    @http.route(["/library/book/<int:book_id>/borrow"], type="http", auth="user", methods=["POST"], website=True)
    def library_borrow(self, book_id, **kw):
        book = self._get_book(book_id)
        try:
            req = book._set_aside(request.env.user.partner_id)
        except UserError as e:
            return self._back(book, error=e.args[0])
        return self._back(book, message=_(
            "Copy %(serial)s is set aside for you until %(date)s. Pick it up from the library shelf.",
            serial=req.copy_id.name, date=req.ready_until.strftime("%A, %B %-d")))

    @http.route(["/library/book/<int:book_id>/join"], type="http", auth="user", methods=["POST"], website=True)
    def library_join(self, book_id, **kw):
        book = self._get_book(book_id)
        try:
            book._join_waiting_list(request.env.user.partner_id)
        except UserError as e:
            return self._back(book, error=e.args[0])
        return self._back(book, message=_("You are on the waiting list. We will email you when it is your turn."))

    @http.route(["/library/book/<int:book_id>/leave"], type="http", auth="user", methods=["POST"], website=True)
    def library_leave(self, book_id, **kw):
        book = self._get_book(book_id)
        book._request_for(request.env.user.partner_id).action_cancel()
        return self._back(book, message=_("You have left the waiting list."))

    # ------------------------------------------------------------------
    # Phone: the QR code inside the cover
    # ------------------------------------------------------------------
    def _scanned_copy(self, serial, token):
        copy = request.env["library.copy"].sudo().search([("name", "=", serial)], limit=1)
        if not copy or not copy.qr_token or not hmac.compare_digest(copy.qr_token, token or ""):
            raise request.not_found()
        return copy

    def _render_copy(self, copy, message=None, error=None, done_loan=None):
        partner = self._partner()
        can_borrow_error = None
        if partner and not done_loan and copy.state != "borrowed":
            try:
                request.env["library.loan"]._check_can_borrow(partner, book=copy.book_id)
            except UserError as e:
                can_borrow_error = e.args[0]
        book = copy.book_id
        return request.render("church_library.library_copy_page", {
            "copy": copy,
            "book": book,
            "partner": partner,
            "phone_enabled": book.company_id.library_phone_borrow,
            "can_borrow_error": can_borrow_error,
            "due_date": fields.Date.context_today(book) + timedelta(days=book.effective_loan_days),
            "out_count": partner.library_out_count if partner else 0,
            "max_books": book.company_id.library_max_books,
            "login_url": "/web/login?redirect=" + quote(request.httprequest.path),
            "done_loan": done_loan,
            "message": message,
            "error": error,
        })

    @http.route(["/library/c/<string:serial>/<string:token>"], type="http", auth="public", website=True,
                sitemap=False, methods=["GET"])
    def library_copy(self, serial, token, **kw):
        return self._render_copy(self._scanned_copy(serial, token))

    @http.route(["/library/c/<string:serial>/<string:token>"], type="http", auth="user", website=True,
                sitemap=False, methods=["POST"])
    def library_copy_borrow(self, serial, token, **kw):
        copy = self._scanned_copy(serial, token)
        if not copy.book_id.company_id.library_phone_borrow:
            return self._render_copy(copy)
        try:
            loan = request.env["library.loan"]._borrow(request.env.user.partner_id, copy, channel="phone")
        except UserError as e:
            return self._render_copy(copy, error=e.args[0])
        return self._render_copy(copy, done_loan=loan)
