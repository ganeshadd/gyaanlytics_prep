"""Marking without a language model. The same answer always gets the same mark."""
import re
import sqlite3
import time


def run_sql(setup: str, query: str) -> list[tuple]:
    """Runs a learner's query on a throwaway in-memory database that can only be read."""
    if len(query) > 4000:
        raise ValueError("That query is too long.")
    con = sqlite3.connect(":memory:")
    try:
        con.executescript(setup)
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 200_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
        deadline = time.monotonic() + 1.0
        con.set_progress_handler(lambda: int(time.monotonic() > deadline), 5000)
        return con.execute(query.strip().rstrip(";")).fetchmany(200)
    except (sqlite3.Error, sqlite3.Warning) as e:
        text = str(e)
        if "interrupted" in text:
            text = "the query took too long"
        elif "not authorized" in text or "prohibited" in text:
            text = "only SELECT queries are allowed here"
        raise ValueError(f"The database said: {text}.")
    finally:
        con.close()


def _rows(rows, ordered):
    clean = [tuple(float(v) if isinstance(v, (int, float)) else v for v in r) for r in rows]
    return clean if ordered else sorted(clean, key=repr)


def grade(q: dict, answer) -> dict:
    """{points: 0..1, note, expected}"""
    kind = q["type"]
    blank = answer is None or (isinstance(answer, str) and not answer.strip())
    if kind in ("choice", "truefalse"):
        return {"points": 1.0 if not blank and str(answer) == str(q["answer"]) else 0.0, "expected": q["options"][q["answer"]], "note": ""}
    if kind == "code":
        same = not blank and re.sub(r"\s+", "", str(answer)).lower() == re.sub(r"\s+", "", q["answer"]).lower()
        return {"points": 1.0 if same else 0.0, "expected": q["answer"], "note": ""}
    if kind == "sql":
        if blank:
            return {"points": 0.0, "expected": q["solution"], "note": ""}
        try:
            got = run_sql(q["setup"], str(answer))
        except ValueError as e:
            return {"points": 0.0, "expected": q["solution"], "note": str(e)}
        want = run_sql(q["setup"], q["solution"])
        if _rows(got, q.get("ordered")) == _rows(want, q.get("ordered")):
            return {"points": 1.0, "expected": q["solution"], "note": "Your query returned the right rows."}
        note = "Your query ran and returned the right number of rows, but not the right values." if len(got) == len(want) else f"Your query ran, but the number of rows is {len(got)} instead of {len(want)}."
        return {"points": 0.0, "expected": q["solution"], "note": note}
    words = set(re.findall(r"[a-z']+", str(answer or "").lower()))
    text = " ".join(re.findall(r"[a-z']+", str(answer or "").lower()))
    hit = sum(any((" " in idea and idea in text) or idea in words for idea in ideas) for ideas in q["ideas"])
    points = hit / len(q["ideas"])
    return {"points": points, "expected": q["model"], "note": "Estimated by looking for key ideas. Compare your answer with the model answer." if not blank else ""}
