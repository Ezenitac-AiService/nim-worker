# 성적 처리 명세

구현 파일은 `src/parser.py`, `src/report.py` 두 개다.

## src/parser.py
- `parse(text) -> list[Student]`: CSV 형식 문자열을 읽는다.
  - 첫 줄은 머리글 `name,kor,eng,math`이며 건너뛴다. 빈 줄은 무시한다. 각 칸의 앞뒤 공백은 지운다.
  - `Student`는 `name`, `kor`, `eng`, `math`(모두 int) 속성을 가진 불변 데이터 클래스(`dataclass(frozen=True)`).
  - 칸 수가 4가 아니거나, 점수가 정수가 아니거나, 0~100 범위를 벗어나면 `ParseError`를 낸다. 메시지에 **원본 줄 번호**(머리글이 1번)를 `line 3` 형식으로 넣는다.
  - `ParseError`는 `ValueError`를 상속한다.

## src/report.py
- `average(student) -> float`: 세 과목 평균을 소수 첫째 자리에서 반올림(`round(x, 1)`).
- `grade(avg) -> str`: 90 이상 A, 80 이상 B, 70 이상 C, 60 이상 D, 그 밖에는 F.
- `rank(students) -> list[tuple[str, int]]`: 평균이 높은 순서의 (이름, 등수) 목록. 평균이 같으면 같은 등수이고 다음 등수는 건너뛴다(1, 1, 3). 같은 등수끼리는 이름 오름차순.
- `summary(students) -> dict`: `{"count": 학생 수, "class_average": 학생 평균들의 평균(round 1자리), "top": 1등 이름 목록(이름순)}`. 학생이 없으면 `{"count": 0, "class_average": 0.0, "top": []}`.
