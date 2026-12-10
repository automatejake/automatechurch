from odoo.tests.common import TransactionCase, new_test_user


class LibraryCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({
            "library_loan_days": 21,
            "library_max_books": 2,
            "library_late_policy": "block",
            "library_hold_enabled": True,
            "library_hold_days": 3,
            "email": "office@example.com",
        })
        cls.book = cls.env["library.book"].create({
            "name": "The Orthodox Church", "author": "Timothy Ware", "is_published": True})
        cls.copy1 = cls.env["library.copy"].create({"book_id": cls.book.id})
        cls.book2 = cls.env["library.book"].create({
            "name": "Beginning to Pray", "author": "Anthony Bloom", "loan_days": 14, "is_published": True})
        cls.copy2 = cls.env["library.copy"].create({"book_id": cls.book2.id})
        cls.book3 = cls.env["library.book"].create({"name": "Great Lent", "is_published": True})
        cls.copy3 = cls.env["library.copy"].create({"book_id": cls.book3.id})
        cls.maria = cls.env["res.partner"].create({"name": "Maria Kovach", "email": "maria@example.com"})
        cls.daniel = cls.env["res.partner"].create({"name": "Daniel Popescu", "email": "daniel@example.com"})
        cls.elena = cls.env["res.partner"].create({"name": "Elena Stan", "email": "elena@example.com"})
        cls.Loan = cls.env["library.loan"]
