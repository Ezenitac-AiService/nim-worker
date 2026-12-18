import pytest

from src.cart import Cart


def test_empty_cart_total_is_zero():
    assert Cart().total() == 0


def test_subtotal_sums_price_times_qty():
    cart = Cart()
    cart.add_item("pen", 1500, 2)
    cart.add_item("note", 3000)
    assert cart.subtotal() == 6000


def test_same_item_accumulates_qty():
    cart = Cart()
    cart.add_item("pen", 1500, 1)
    cart.add_item("pen", 1500, 2)
    assert cart.subtotal() == 4500


@pytest.mark.parametrize("price, qty", [(-1, 1), (1000, 0)])
def test_invalid_input_raises(price, qty):
    with pytest.raises(ValueError):
        Cart().add_item("x", price, qty)


def test_ten_percent_off_from_50000_rounds_down():
    cart = Cart()
    cart.add_item("bag", 50005)
    assert cart.total() == 45004


def test_no_discount_below_50000():
    cart = Cart()
    cart.add_item("bag", 49999)
    assert cart.total() == 49999


def test_welcome_coupon_after_discount_and_floor_zero():
    cart = Cart()
    cart.add_item("bag", 60000)
    assert cart.total(coupon="WELCOME") == 49000
    small = Cart()
    small.add_item("gum", 1000)
    assert small.total(coupon="WELCOME") == 0


def test_unknown_coupon_raises():
    with pytest.raises(ValueError):
        Cart().total(coupon="BOGUS")
