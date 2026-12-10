# Automate Church

Odoo 18 backend theme for parish databases. It extends OCA Web Responsive: ivory and gold drawer, burgundy navbar, and gilded app icons.

`18.0` is the release branch. There is no `main` branch. `odoo-saas-addons` pins this repository as the submodule `18.0/automatechurch`.

Modules:

- `church_theme`: backend theme. It depends on `web_responsive`.
- `church_library`: Parish Library. Books with numbered copies (each copy has its own serial number and QR label), borrowing by phone, a library kiosk for a tablet by the shelf, waiting lists, the "My books" page in the parishioner's account, and a catalog on the parish website. Settings live in Settings > Library. It needs only Website and Invoicing (for optional late fees), not Inventory. Library card numbers are kept in the standard Barcode field of each contact.
