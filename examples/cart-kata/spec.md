# 장바구니 금액 계산 명세

- `Cart.add_item(name, unit_price, qty=1)`: 상품을 담는다. 같은 이름을 다시 담으면 수량이 더해진다.
  - `unit_price`는 0 이상의 정수(원), `qty`는 1 이상의 정수. 어기면 `ValueError`.
- `Cart.subtotal()`: 단가 × 수량의 합.
- `Cart.total(coupon=None)`: 최종 결제 금액(정수, 원).
  - 소계가 50,000원 이상이면 10% 할인(원 단위 미만 버림).
  - 쿠폰 `"WELCOME"`은 할인 후 금액에서 5,000원을 뺀다. 결과는 0원 미만이 되지 않는다.
  - 모르는 쿠폰 코드는 `ValueError`.
