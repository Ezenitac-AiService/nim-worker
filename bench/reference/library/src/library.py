from datetime import timedelta


class Library:
    def __init__(self):
        self._stock = {}
        self._loans = {}
        self._fees = {}

    def add_book(self, isbn, title, copies=1):
        if copies < 1:
            raise ValueError("copies")
        self._stock[isbn] = self._stock.get(isbn, 0) + copies

    def available(self, isbn):
        return self._stock[isbn]

    def borrow(self, isbn, member, today):
        loans = self._loans.setdefault(member, {})
        if self._stock.get(isbn, 0) < 1 or len(loans) >= 3 or self.fee(member) > 0 or isbn in loans:
            raise RuntimeError("cannot borrow")
        due = today + timedelta(days=14)
        loans[isbn] = due
        self._stock[isbn] -= 1
        return due

    def return_book(self, isbn, member, today):
        loans = self._loans.get(member, {})
        if isbn not in loans:
            raise RuntimeError("not borrowed")
        due = loans.pop(isbn)
        self._stock[isbn] += 1
        late = min(max((today - due).days, 0) * 500, 10000)
        self._fees[member] = self.fee(member) + late
        return late

    def fee(self, member):
        return self._fees.get(member, 0)

    def pay(self, member, amount):
        if amount <= 0 or amount > self.fee(member):
            raise ValueError("amount")
        self._fees[member] -= amount
