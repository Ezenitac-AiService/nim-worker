class Cart:
    def __init__(self):
        self._items = {}

    def add_item(self, name, unit_price, qty=1):
        if type(unit_price) is not int or unit_price < 0:
            raise ValueError("unit_price must be a non-negative integer")
        if type(qty) is not int or qty < 1:
            raise ValueError("qty must be a positive integer")

        if name in self._items:
            self._items[name][1] += qty
        else:
            self._items[name] = [unit_price, qty]

    def subtotal(self):
        return sum(unit_price * qty for unit_price, qty in self._items.values())

    def total(self, coupon=None):
        subtotal = self.subtotal()
        amount = subtotal * 9 // 10 if subtotal >= 50000 else subtotal

        if coupon is not None:
            if coupon != "WELCOME":
                raise ValueError("unknown coupon")
            amount = max(0, amount - 5000)

        return amount
