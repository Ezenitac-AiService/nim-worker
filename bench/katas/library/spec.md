# 도서 대여 관리 명세

`src/library.py`의 `Library` 클래스. 날짜는 `datetime.date`를 쓴다.

- `add_book(isbn, title, copies=1)`: 책을 등록한다. 이미 있는 isbn이면 보유 권수에 더한다. copies가 1 미만이면 `ValueError`.
- `available(isbn)`: 대여 가능한 권수. 없는 isbn이면 `KeyError`.
- `borrow(isbn, member, today)`: 한 권을 빌려 주고 반납 예정일(today + 14일)을 돌려준다.
  - 남은 책이 없으면 `RuntimeError`.
  - 한 회원은 동시에 최대 3권까지 빌릴 수 있다. 넘으면 `RuntimeError`.
  - 미납 연체료가 있는 회원은 빌릴 수 없다(`RuntimeError`).
  - 같은 회원이 같은 isbn을 이미 빌린 상태면 `RuntimeError`.
- `return_book(isbn, member, today)`: 반납하고 이번 반납으로 생긴 연체료(정수, 원)를 돌려준다.
  - 연체료: 반납 예정일 다음 날부터 하루 500원, 한 권당 최대 10,000원.
  - 연체료는 회원의 미납액에 쌓인다.
  - 빌리지 않은 책을 반납하면 `RuntimeError`.
- `fee(member)`: 회원의 미납 연체료 합계(없으면 0).
- `pay(member, amount)`: 연체료를 낸다. amount가 0 이하이거나 미납액보다 크면 `ValueError`.
