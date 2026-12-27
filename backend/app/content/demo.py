import re

ANSWERS = [
 (r"second.?highest|rank|salary", """I'll assume one table: `employees(name, department, salary)`.

```sql
SELECT department, name, salary
FROM (
  SELECT department, name, salary,
         DENSE_RANK() OVER (
           PARTITION BY department
           ORDER BY salary DESC
         ) AS position
  FROM employees
) ranked
WHERE position = 2;
```

How the database reads it:

1. `PARTITION BY department` makes a separate ranking for each department.
2. `DENSE_RANK` gives equal salaries the same position, and leaves no gap after a tie.
3. The outer query keeps position 2 only.

**Watch the ties.** With `ROW_NUMBER`, two people who share the top salary would take positions 1 and 2, and you would get the wrong answer.

Try this next: change the query so that departments with only one salary level still appear, with an empty name."""),
 (r"having|where", """`WHERE` filters rows **before** they are grouped. `HAVING` filters groups **after**.

```sql
SELECT city, COUNT(*) AS orders
FROM orders
WHERE status = 'delivered'     -- rows
GROUP BY city
HAVING COUNT(*) > 100;         -- groups
```

Use `WHERE` whenever you can. It leaves the database fewer rows to group."""),
 (r"copy|list chang", """The cause: `b = a` does not make a copy. Both names point to the same list.

```python
a = [1, 2, 3]
b = a          # same list, second name
b.append(4)
print(a)       # [1, 2, 3, 4]
```

The smallest fix is a real copy:

```python
b = a.copy()
```

**One edge case.** `copy()` is shallow. If the list holds other lists, those inner lists are still shared. Use `copy.deepcopy(a)` for that.

To find this yourself next time, check `a is b`. If it prints `True`, you have one list with two names."""),
 (r"decorator", """A decorator is a function that wraps another function to add something around it.

```python
import time
from functools import wraps

def timed(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        print(f"{func.__name__} took {time.perf_counter() - start:.3f}s")
        return result
    return wrapper

@timed
def total(n: int) -> int:
    return sum(range(n))
```

`@timed` is a short way to write `total = timed(total)`. Without `@wraps`, the function would lose its own name."""),
 (r"token", """**In one sentence:** a token is a small piece of text, often part of a word, that a model reads and writes one at a time.

**An everyday comparison.** Think of a rangoli built from coloured dots. You see a peacock. The person making it places one dot after another. A model writes in the same way, one token after another.

**How it works.** A tokenizer splits text using a fixed list learned from data. Common English words are often a single token. Rarer words, and many words in Indian scripts, split into several.

**Why it matters:**

| What you notice | Reason |
|---|---|
| Long chats forget the start | The model can hold a limited number of tokens |
| Hindi text can cost more | It may split into more tokens than English |
| Letter counting goes wrong | The model sees tokens, not letters |

Quick check: would *unbelievable* be one token or several, and why?"""),
 (r"embedding", """**In one sentence:** an embedding is a list of numbers that places a piece of text on a map of meaning.

**An everyday comparison.** In a kirana store, atta sits near rice, and soap sits near shampoo. Nobody labels the distance, but things used together are close. Embeddings do this for text.

**Where the comparison breaks.** A shop has two or three directions. An embedding has hundreds, and no single one has a simple name.

Quick check: which pair should be closer, *bank loan* and *EMI*, or *bank loan* and *river bank*?"""),
 (r"email|prompt|review", """Here is how that prompt scores.

| Point | Score | Why |
|---|---|---|
| Goal | 2 / 5 | An email, but to achieve what? |
| Context | 1 / 5 | No client, project or history |
| Constraints | 1 / 5 | No length or tone |
| Examples | 1 / 5 | None |
| Output format | 2 / 5 | "Email" only |

**A stronger version**

> Write an email to Priya, our client at a retail company. Tell her the dashboard will arrive on Friday instead of Wednesday because her sales data came late. Keep it under 120 words, polite and direct. End by asking her to confirm the new date. Include a subject line.

The two changes that matter most: it names the **one thing the email must achieve**, and it gives the **facts** the model would otherwise invent.

Your turn: rewrite "Summarise this report" in the same way."""),
 (r"interview", """Good. We'll go one question at a time, and I'll give feedback after each answer.

**Question 1.** A sales table has an order ID, customer ID, order date and amount. How would you find customers who bought in January but not in February?

Talk through your approach first, then write the query."""),
]

DEFAULT = """This is a scripted reply. The app is running with its demo engine, so no AI model read your message.

To get real answers, start Ollama, pull a model and set `INFERENCE_ENGINE=ollama`. The setup guide has the three commands.

Until then, try one of the suggested questions on a new chat. Each has a full sample answer."""


def demo_answer(messages: list[dict]) -> str:
    question = messages[-1]["content"]
    if "<document" in question:
        blocks = re.findall(r'<document n="(\d+)"[^>]*>\n(.*?)\n</document>', question, re.S)
        bodies = [(n, " ".join(line for line in text.splitlines() if line.strip() and not line.startswith("#"))) for n, text in blocks[:3]]
        lines = [f"- {re.split(r'(?<=[.!?])\s', body.strip())[0][:260]} [{n}]" for n, body in bodies]
        return "The closest passages in your documents say:\n\n" + "\n".join(lines) + \
               "\n\nThe demo engine quotes passages and does not interpret them. Connect a model to get a written answer."
    for pattern, answer in ANSWERS:
        if re.search(pattern, question, re.I):
            return answer
    return DEFAULT
