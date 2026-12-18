from datetime import date, timedelta

import pytest

from src.library import Library

D = date(2026, 1, 1)


def make(copies=1):
    lib = Library()
    lib.add_book("isbn-1", "파이썬 입문", copies)
    return lib


def test_add_and_available_accumulates():
    lib = make(2)
    lib.add_book("isbn-1", "파이썬 입문", 1)
    assert lib.available("isbn-1") == 3


def test_add_invalid_copies_raises():
    with pytest.raises(ValueError):
        Library().add_book("x", "t", 0)


def test_available_unknown_isbn_raises():
    with pytest.raises(KeyError):
        Library().available("none")


def test_borrow_returns_due_date_and_decreases_stock():
    lib = make(2)
    assert lib.borrow("isbn-1", "kim", D) == D + timedelta(days=14)
    assert lib.available("isbn-1") == 1


def test_borrow_out_of_stock_raises():
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    with pytest.raises(RuntimeError):
        lib.borrow("isbn-1", "lee", D)


def test_member_limit_three_books():
    lib = Library()
    for i in range(4):
        lib.add_book(f"b{i}", f"t{i}")
    for i in range(3):
        lib.borrow(f"b{i}", "kim", D)
    with pytest.raises(RuntimeError):
        lib.borrow("b3", "kim", D)


def test_same_member_same_book_twice_raises():
    lib = make(2)
    lib.borrow("isbn-1", "kim", D)
    with pytest.raises(RuntimeError):
        lib.borrow("isbn-1", "kim", D)


def test_return_on_time_no_fee_and_restock():
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    assert lib.return_book("isbn-1", "kim", D + timedelta(days=14)) == 0
    assert lib.available("isbn-1") == 1
    assert lib.fee("kim") == 0


def test_late_fee_500_per_day():
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    assert lib.return_book("isbn-1", "kim", D + timedelta(days=17)) == 1500
    assert lib.fee("kim") == 1500


def test_late_fee_capped_at_10000():
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    assert lib.return_book("isbn-1", "kim", D + timedelta(days=100)) == 10000


def test_unpaid_fee_blocks_borrow_until_paid():
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    lib.return_book("isbn-1", "kim", D + timedelta(days=15))
    with pytest.raises(RuntimeError):
        lib.borrow("isbn-1", "kim", D + timedelta(days=15))
    lib.pay("kim", 500)
    assert lib.fee("kim") == 0
    lib.borrow("isbn-1", "kim", D + timedelta(days=15))


def test_return_not_borrowed_raises():
    lib = make(1)
    with pytest.raises(RuntimeError):
        lib.return_book("isbn-1", "kim", D)


@pytest.mark.parametrize("amount", [0, -1, 501])
def test_pay_invalid_amount_raises(amount):
    lib = make(1)
    lib.borrow("isbn-1", "kim", D)
    lib.return_book("isbn-1", "kim", D + timedelta(days=15))
    with pytest.raises(ValueError):
        lib.pay("kim", amount)
