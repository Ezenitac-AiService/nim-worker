def average(student):
    return round((student.kor + student.eng + student.math) / 3, 1)


def grade(avg):
    for cut, letter in ((90, "A"), (80, "B"), (70, "C"), (60, "D")):
        if avg >= cut:
            return letter
    return "F"


def rank(students):
    ordered = sorted(students, key=lambda s: (-average(s), s.name))
    result, prev, pos = [], None, 0
    for i, s in enumerate(ordered, start=1):
        avg = average(s)
        if avg != prev:
            pos, prev = i, avg
        result.append((s.name, pos))
    return result


def summary(students):
    if not students:
        return {"count": 0, "class_average": 0.0, "top": []}
    avgs = [average(s) for s in students]
    best = max(avgs)
    return {"count": len(students), "class_average": round(sum(avgs) / len(avgs), 1),
            "top": sorted(s.name for s, a in zip(students, avgs) if a == best)}
