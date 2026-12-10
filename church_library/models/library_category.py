from odoo import fields, models


class LibraryCategory(models.Model):
    _name = "library.category"
    _description = "Library Category"
    _order = "sequence, name"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    book_count = fields.Integer(compute="_compute_book_count")

    def _compute_book_count(self):
        data = dict(self.env["library.book"]._read_group(
            [("category_id", "in", self.ids)], ["category_id"], ["__count"]))
        for category in self:
            category.book_count = data.get(category, 0)
