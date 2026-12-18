from dataclasses import dataclass


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Student:
    name: str
    kor: int
    eng: int
    math: int


def parse(text):
    students = []
    for no, line in enumerate(text.splitlines(), start=1):
        if no == 1 or not line.strip():
            continue
        cells = [c.strip() for c in line.split(",")]
        if len(cells) != 4:
            raise ParseError(f"line {no}: expected 4 fields")
        try:
            scores = [int(c) for c in cells[1:]]
        except ValueError:
            raise ParseError(f"line {no}: score is not an integer") from None
        if any(s < 0 or s > 100 for s in scores):
            raise ParseError(f"line {no}: score out of range")
        students.append(Student(cells[0], *scores))
    return students
