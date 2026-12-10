import json

from unittest.mock import patch

from odoo import http
from odoo.tests import HttpCase, tagged

from .common import LibraryCase


@tagged("post_install", "-at_install")
class TestLibraryHttp(HttpCase, LibraryCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.portal_user = cls.env["res.users"].create({
            "name": "Maria Kovach", "login": "maria_portal", "password": "maria_portal",
            "email": "maria.portal@example.com",
            "groups_id": [(6, 0, [cls.env.ref("base.group_portal").id])]})
        cls.token = cls.company.sudo().library_kiosk_token

    def _json(self, path, params):
        res = self.url_open(path, data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}),
                            headers={"Content-Type": "application/json"})
        self.assertEqual(res.status_code, 200)
        return res.json()["result"]

    def test_catalog_and_book_page(self):
        res = self.url_open("/library")
        self.assertEqual(res.status_code, 200)
        self.assertIn("The Orthodox Church", res.text)
        res = self.url_open(self.book.website_url)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Sign in to borrow", res.text)

    def test_kiosk_borrow_and_return(self):
        self.assertEqual(self.url_open("/library/kiosk/not-the-right-key-at-all-123").status_code, 404)
        self.assertEqual(self.url_open("/library/kiosk/%s" % self.token).status_code, 200)
        self.maria._library_ensure_card()
        base = "/library/kiosk/%s" % self.token
        res = self._json(base + "/scan", {"code": self.maria.barcode})
        self.assertEqual(res["kind"], "card")
        self.assertEqual(res["name"], "Maria")
        res = self._json(base + "/scan", {"code": self.copy1.name, "card": self.maria.barcode})
        self.assertEqual(res["kind"], "borrowed")
        self.assertEqual(self.copy1.holder_id, self.maria)
        res = self._json(base + "/scan", {"code": self.copy1._qr_url()})
        self.assertEqual(res["kind"], "returned")
        self.assertEqual(self.copy1.state, "available")

    def test_kiosk_signup_prints_card(self):
        base = "/library/kiosk/%s" % self.token
        with patch("odoo.addons.church_library.models.library_signup.secrets.randbelow", return_value=48120):
            res = self._json(base + "/signup", {"name": "Sophia Ilie", "email": "sophia@example.com"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["masked"], "s\u2022\u2022\u2022\u2022@example.com")
        res = self._json(base + "/verify", {"email": "sophia@example.com", "code": "048120"})
        self.assertTrue(res["ok"], res)
        page = self.url_open(res["card_url"])
        self.assertEqual(page.status_code, 200)
        self.assertIn("PARISH LIBRARY CARD", page.text)
        self.assertIn("Sophia Ilie", page.text)

    def test_phone_borrow_needs_sign_in_and_right_code(self):
        url = self.copy1._qr_url().split(self.copy1.get_base_url(), 1)[1]
        self.assertEqual(self.url_open(url + "x").status_code, 404)
        res = self.url_open(url)
        self.assertIn("Sign in to borrow", res.text)
        self.authenticate("maria_portal", "maria_portal")
        res = self.url_open(url)
        self.assertIn("Borrow this book", res.text)
        res = self.url_open(url, data={"csrf_token": http.Request.csrf_token(self)})
        self.assertIn("It is yours to read", res.text)
        self.assertEqual(self.copy1.holder_id, self.portal_user.partner_id)
        res = self.url_open("/my/books")
        self.assertEqual(res.status_code, 200)
        self.assertIn("The Orthodox Church", res.text)
