import hashlib
import hmac
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import email_normalize

CODE_MINUTES = 15
MAX_TRIES = 5


class LibrarySignup(models.Model):
    """A library card request made at the kiosk, waiting for its email code."""

    _name = "library.signup"
    _description = "Library Card Sign-up"
    _order = "id desc"

    name = fields.Char(required=True)
    email = fields.Char(required=True)
    code_hash = fields.Char(required=True)
    expires = fields.Datetime(required=True)
    tries = fields.Integer()
    company_id = fields.Many2one("res.company", required=True)

    @api.model
    def _hash(self, code):
        secret = self.env["ir.config_parameter"].sudo().get_param("database.secret")
        return hmac.new(secret.encode(), code.encode(), hashlib.sha256).hexdigest()

    @api.model
    def _start(self, name, email, company):
        email = email_normalize(email or "")
        name = (name or "").strip()
        if not email:
            raise UserError(_("Please enter a valid email address."))
        if not name:
            raise UserError(_("Please enter your name."))
        code = "%06d" % secrets.randbelow(1000000)
        self.sudo().search([("email", "=", email), ("company_id", "=", company.id)]).unlink()
        signup = self.sudo().create({
            "name": name,
            "email": email,
            "code_hash": self._hash(code),
            "expires": fields.Datetime.now() + timedelta(minutes=CODE_MINUTES),
            "company_id": company.id,
        })
        self.env.ref("church_library.mail_template_signup_code").sudo().with_context(
            library_code=code).send_mail(signup.id, force_send=True)
        return signup

    def _check_code(self, code):
        """True when the code matches. Wrong codes count toward the limit."""
        self.ensure_one()
        signup = self.sudo()
        if signup.expires < fields.Datetime.now() or signup.tries >= MAX_TRIES:
            return False
        if hmac.compare_digest(signup.code_hash, self._hash((code or "").strip())):
            return True
        signup.tries += 1
        return False

    def _verify(self, code):
        """Check the code. Returns the partner whose card should print."""
        self.ensure_one()
        signup = self.sudo()
        if not signup._check_code(code):
            if signup.expires < fields.Datetime.now() or signup.tries >= MAX_TRIES:
                raise UserError(_("That code has expired. Please start again."))
            raise UserError(_("That code is not right. Please check the email and try again."))
        partner = signup._find_or_create_partner()
        signup.unlink()
        return partner

    def _find_or_create_partner(self):
        self.ensure_one()
        Partner = self.env["res.partner"].sudo()
        user = self.env["res.users"].sudo().search([("login", "=ilike", self.email)], limit=1)
        partner = user.partner_id or Partner.search(
            [("email", "=ilike", self.email)], order="id", limit=1)
        if not partner:
            partner = Partner.create({"name": self.name, "email": self.email,
                                      "company_id": self.company_id.id})
        if not user:
            partner._library_grant_portal()
        partner._library_ensure_card()
        return partner

    @api.model
    def _cron_clean(self):
        self.sudo().search([("expires", "<", fields.Datetime.now())]).unlink()
