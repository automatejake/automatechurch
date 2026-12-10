from odoo import http
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal


class LibraryPortal(CustomerPortal):

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if "library_count" in counters:
            partner = request.env.user.partner_id
            values["library_count"] = request.env["library.loan"].sudo().search_count(
                [("partner_id", "=", partner.id), ("date_returned", "=", False)])
        return values

    @http.route("/my/books", type="http", auth="user", website=True)
    def portal_my_books(self, history=None, message=None, error=None, **kw):
        partner = request.env.user.partner_id
        Loan = request.env["library.loan"].sudo()
        current = Loan.search([("partner_id", "=", partner.id), ("date_returned", "=", False)],
                              order="date_due")
        past_domain = [("partner_id", "=", partner.id), ("date_returned", "!=", False)]
        past_count = Loan.search_count(past_domain)
        past = Loan.search(past_domain, order="date_returned desc, id desc",
                           limit=None if history == "all" else 10)
        requests = request.env["library.request"].sudo().search(
            [("partner_id", "=", partner.id), ("state", "in", ("ready", "waiting"))],
            order="state desc, create_date")
        company = request.website.company_id
        values = self._prepare_portal_layout_values()
        values.update({
            "page_name": "library",
            "partner": partner,
            "current_loans": current,
            "past_loans": past,
            "past_count": past_count,
            "library_requests": requests,
            "max_books": company.library_max_books,
            "message": message,
            "error": error,
        })
        return request.render("church_library.portal_my_books", values)

    @http.route("/my/books/leave/<int:request_id>", type="http", auth="user", methods=["POST"], website=True)
    def portal_leave_line(self, request_id, **kw):
        line = request.env["library.request"].sudo().browse(request_id).exists()
        if line and line.partner_id == request.env.user.partner_id and line.state in ("waiting", "ready"):
            line.action_cancel()
        return request.redirect("/my/books")
