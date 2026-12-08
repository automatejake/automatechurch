import hmac

from odoo import _, http
from odoo.exceptions import UserError
from odoo.http import request


class LibraryKiosk(http.Controller):

    def _company(self, token):
        if not token or len(token) < 20:
            raise request.not_found()
        company = request.env["res.company"].sudo().search([("library_kiosk_token", "=", token)], limit=1)
        if not company or not hmac.compare_digest(company.library_kiosk_token, token):
            raise request.not_found()
        return company

    @http.route("/library/kiosk/<string:token>", type="http", auth="public", sitemap=False)
    def kiosk(self, token, **kw):
        company = self._company(token)
        return request.render("church_library.kiosk_page", {"company": company, "token": token})

    def _person(self, partner, company):
        out = partner.library_out_count
        limit = company.library_max_books or 0
        return {
            "name": (partner.name or "").split()[0] if partner.name else "",
            "remaining": max(limit - out, 0) if limit else None,
        }

    @http.route("/library/kiosk/<string:token>/scan", type="json", auth="public")
    def kiosk_scan(self, token, code=None, card=None, **kw):
        company = self._company(token)
        Partner = request.env["res.partner"].sudo()
        Copy = request.env["library.copy"].sudo()
        scanned_person = Partner._library_find_card(code)
        if scanned_person:
            return dict(self._person(scanned_person, company), kind="card", card=scanned_person.barcode)
        copy = Copy._find_by_scan(code)
        if not copy or copy.company_id != company:
            return {"kind": "error", "message": _("We could not read that. Please try again.")}
        person = Partner._library_find_card(card) if card else Partner
        if not person:
            if copy.current_loan_id:
                copy.current_loan_id.action_return()
                return {"kind": "returned", "title": copy.book_id.name, "serial": copy.name}
            return {"kind": "error",
                    "message": _("This copy is already on the shelf. To borrow it, scan your library card first.")}
        if copy.current_loan_id and copy.current_loan_id.partner_id == person:
            copy.current_loan_id.action_return()
            return dict(self._person(person, company), kind="returned", title=copy.book_id.name, serial=copy.name)
        try:
            loan = request.env["library.loan"].sudo()._borrow(person, copy, channel="kiosk")
        except UserError as e:
            return {"kind": "error", "message": e.args[0]}
        return dict(self._person(person, company), kind="borrowed", title=copy.book_id.name,
                    serial=copy.name, due=loan.date_due.strftime("%b %-d"))

    @http.route("/library/kiosk/<string:token>/signup", type="json", auth="public")
    def kiosk_signup(self, token, name=None, email=None, **kw):
        company = self._company(token)
        try:
            signup = request.env["library.signup"].sudo()._start(name, email, company)
        except UserError as e:
            return {"ok": False, "message": e.args[0]}
        local, _sep, domain = signup.email.partition("@")
        return {"ok": True, "email": signup.email, "masked": "%s%s@%s" % (local[:1], "•" * 4, domain)}

    @http.route("/library/kiosk/<string:token>/verify", type="json", auth="public")
    def kiosk_verify(self, token, email=None, code=None, **kw):
        company = self._company(token)
        signup = request.env["library.signup"].sudo().search(
            [("email", "=", (email or "").strip().lower()), ("company_id", "=", company.id)], limit=1)
        if not signup:
            return {"ok": False, "message": _("That code has expired. Please start again.")}
        try:
            partner = signup._verify(code)
        except UserError as e:
            return {"ok": False, "message": e.args[0]}
        return {"ok": True, "name": (partner.name or "").split()[0],
                "card_url": "/library/kiosk/%s/card/%s/%s" % (token, partner.id, partner._library_card_signature())}

    @http.route("/library/kiosk/<string:token>/card/<int:partner_id>/<string:sig>", type="http",
                auth="public", sitemap=False)
    def kiosk_card(self, token, partner_id, sig, **kw):
        company = self._company(token)
        partner = request.env["res.partner"].sudo().browse(partner_id).exists()
        if not partner or not hmac.compare_digest(partner._library_card_signature(), sig or ""):
            raise request.not_found()
        partner._library_ensure_card()
        return request.render("church_library.kiosk_card_page", {"partner": partner, "company": company})
