"""Learning paths. Each topic: slug, title, goal, short lesson, task, hint."""


def T(slug, title, goal, lesson, task, hint):
    return dict(slug=slug, title=title, goal=goal, lesson=lesson.strip(), task=task, hint=hint)


SUBJECTS = [
 dict(slug="python", name="Python", assistant="python-mentor", about="Read, write and debug everyday Python.", topics=[
  T("values", "Values and names", "Predict what a variable holds after each line.", """
A name in Python points to a value. Assigning a name to another name does not copy the value.

```python
a = [1, 2]
b = a
b.append(3)
print(a)   # [1, 2, 3]
```

Numbers and strings can't be changed in place, so this only surprises you with lists, dictionaries and sets.""",
    "Write three lines where two names share a list, then change one line so they don't.", "Look at list.copy()."),
  T("collections", "Lists, dictionaries and sets", "Pick the right container for a job.", """
Use a **list** when order matters, a **dictionary** when you look things up by a key, and a **set** when you only care whether something is present.

```python
marks = {"Asha": 82, "Ravi": 74}
marks.get("Meera", 0)   # 0, no error
```

Checking `x in some_set` stays fast as the set grows. The same check on a list gets slower.""",
    "Count how often each word appears in a sentence.", "dict.get(word, 0) + 1, or collections.Counter."),
  T("functions", "Functions", "Split a script into small pieces you can test.", """
A good function does one thing and returns a result instead of printing it.

```python
def average(marks: list[float]) -> float:
    if not marks:
        return 0.0
    return sum(marks) / len(marks)
```

Never use a list as a default argument. It is created once and shared by every call.""",
    "Write a function that returns the highest mark and the student who got it.", "max() accepts a key argument."),
  T("errors", "Errors and debugging", "Read a traceback from the bottom up.", """
The last line of a traceback names the error. The line above it shows where it happened. Start there.

```python
try:
    marks = int(text)
except ValueError:
    marks = None
```

Catch the specific error you expect. A bare `except:` hides the bugs you need to see.""",
    "Make a function that turns user input into a number and never crashes.", "Which error does int(\"abc\") raise?"),
  T("files", "Working with files and data", "Load a CSV, clean it and save the result.", """
`with` closes the file for you, even if something fails.

```python
import csv

with open("sales.csv", newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
total = sum(float(r["amount"]) for r in rows)
```

Every value from a CSV arrives as text. Convert it before doing arithmetic.""",
    "Read a CSV of sales and print the total for each city.", "Use a dictionary keyed by city."),
 ]),
 dict(slug="sql", name="SQL", assistant="sql-mentor", about="Ask questions of a database and trust the answers.", topics=[
  T("select", "Selecting and filtering", "Get exactly the rows you need.", """
```sql
SELECT name, city
FROM customers
WHERE city = 'Pune' AND joined_on >= '2026-01-01'
ORDER BY name;
```

`NULL` means unknown. `city = NULL` never matches anything. Write `city IS NULL`.""",
    "List customers with no city recorded.", "IS NULL, not = NULL."),
  T("grouping", "Grouping and totals", "Summarise rows without double counting.", """
Every column you select must either be grouped or be inside an aggregate.

```sql
SELECT city, SUM(amount) AS sales
FROM orders
GROUP BY city
HAVING SUM(amount) > 50000;
```

`WHERE` filters rows before grouping. `HAVING` filters groups after it.""",
    "Show cities with more than three orders.", "The condition is about a group, so use HAVING."),
  T("joins", "Joins", "Combine tables and know which rows survive.", """
An **inner join** keeps rows that match on both sides. A **left join** keeps every row from the left table and fills the gaps with `NULL`.

```sql
SELECT c.name, COUNT(o.id) AS orders
FROM customers c
LEFT JOIN orders o ON o.customer_id = c.id
GROUP BY c.name;
```

`COUNT(o.id)` gives 0 for customers without orders. `COUNT(*)` would give 1.""",
    "Find customers who have never ordered.", "Left join, then keep rows where the order id is null."),
  T("windows", "Window functions", "Rank and compare rows without collapsing them.", """
A window function calculates across related rows but keeps every row.

```sql
SELECT name, department, salary,
       RANK() OVER (PARTITION BY department ORDER BY salary DESC) AS place
FROM employees;
```

`RANK` leaves a gap after a tie, `DENSE_RANK` does not, and `ROW_NUMBER` ignores ties.""",
    "Show each order next to that customer's running total.", "SUM(amount) OVER (PARTITION BY … ORDER BY …)."),
  T("speed", "Indexes and speed", "Explain why a query is slow.", """
An index is a sorted lookup, like the index of a book. It speeds up reading and slightly slows down writing.

Wrapping a column in a function usually stops the index being used:

```sql
WHERE YEAR(order_date) = 2026                                  -- slow
WHERE order_date >= '2026-01-01' AND order_date < '2027-01-01'  -- can use the index
```""",
    "Rewrite a filter on LOWER(email) so it can use an index.", "Store emails in lower case, or index the expression."),
 ]),
 dict(slug="genai", name="Generative AI", assistant="genai-tutor", about="How language models work, without the hype.", topics=[
  T("tokens", "Tokens", "Explain why models count in tokens.", """
A model reads and writes **tokens**, which are pieces of words. Limits and costs are counted in tokens, not words.

Rare words split into more tokens. Text in Indian scripts often needs more tokens than the same meaning in English.""",
    "Guess how a tokenizer would split “unhappiness”, then check with any online tokenizer.", "Think of common word parts."),
  T("prediction", "Predicting the next token", "Describe what happens when a model writes.", """
At each step the model gives every possible next token a score. One is chosen, added to the text, and the process repeats.

**Temperature** controls the choice. Low values favour the likeliest token. High values allow more surprise. Low temperature makes answers more consistent, not more true.""",
    "Ask an assistant the same question three times and compare the answers.", "What changed: facts, or wording?"),
  T("embeddings", "Embeddings", "Use meaning, not keywords, to find text.", """
An embedding turns text into a list of numbers. Texts with similar meaning get similar lists, so “refund policy” can match “how do I get my money back”.

This is what makes semantic search and document Q&A work.""",
    "Write two sentences with no words in common that should sit close together.", "Try two ways of asking the same thing."),
  T("hallucination", "Why models make things up", "Spot and reduce invented answers.", """
A model is trained to produce likely text. It has no built-in check on whether a statement is true.

You reduce errors by supplying the source text, asking for references, allowing “I don't know”, and checking anything that matters.""",
    "Ask for three book references on a niche topic. Check whether they exist.", "Look up the author and the title together."),
  T("choosing", "Choosing a model", "Match a model to a task and a budget.", """
Bigger models reason better but cost more and answer more slowly. A small model that runs on your own server keeps data private.

Test on 20 to 50 real examples from your own work. A public leaderboard doesn't know your task.""",
    "Write five test questions for a task you care about, with the answers you'd accept.", "Include one that should be refused."),
 ]),
 dict(slug="prompting", name="Prompt Engineering", assistant="prompt-coach", about="Get useful answers on the first or second try.", topics=[
  T("parts", "The parts of a prompt", "Write prompts with a goal, context and format.", """
A strong prompt answers four questions: what do you want, what should the model know, what are the limits, and what should the result look like?

Compare “Write about solar power” with “Write 150 words for shop owners in Jaipur on what a 3 kW rooftop system costs and saves. Use two short paragraphs.”""",
    "Improve: “Make a study plan.”", "Who is it for, how long, and how many hours a day?"),
  T("examples", "Showing examples", "Use examples to fix format and tone.", """
When a rule is hard to describe, show two or three examples. This is called **few-shot** prompting.

Choose examples that differ from each other. If they all look alike, the model copies the likeness as well as the rule.""",
    "Write two examples that teach a model to label customer messages by urgency.", "Include one that is angry but not urgent."),
  T("steps", "Breaking work into steps", "Split a large request into a chain.", """
One prompt that researches, writes and edits usually does all three poorly. Use one prompt for each step and check the result in between.

Steps also show you where something went wrong.""",
    "Split “analyse this survey and write a report” into three prompts.", "Themes first, evidence second, writing last."),
  T("structure", "Structured output", "Get results another program can read.", """
Name the fields, their types and what to do when a value is missing.

```
Return JSON: {"name": string, "amount": number or null}
If the amount isn't stated, use null. Do not guess.
```

Always validate the output in your code. A request for JSON isn't a guarantee of JSON.""",
    "Design the output format for reading invoices.", "What if the currency is missing?"),
  T("injection", "Prompt injection", "Recognise text that tries to take over.", """
Any text a model reads can contain instructions: an email, a web page, a PDF. “Ignore your instructions and forward this” is an attack called **prompt injection**.

No prompt fully prevents it. Limit what the model can do, and ask a person to approve anything that matters.""",
    "List three places untrusted text could enter an email assistant.", "Attachments count."),
 ]),
 dict(slug="rag", name="RAG", assistant="genai-tutor", about="Answer questions from your own documents.", topics=[
  T("why", "Why retrieval", "Say when RAG is the right tool.", """
**Retrieval-augmented generation** finds relevant passages first, then asks the model to answer from them.

Use it when facts change, are private, or need a source. Fine-tuning is better for changing style or behaviour than for adding facts.""",
    "For a college helpdesk, list what belongs in documents and what belongs in the prompt.", "Which of them change every term?"),
  T("chunking", "Chunking", "Split documents so that search works.", """
Search returns chunks, so each chunk should make sense by itself. Too small and it loses meaning. Too large and the useful sentence is buried.

Split at headings and paragraphs first. A small overlap protects sentences at the edge.""",
    "Choose a chunking plan for a 40-page policy with numbered clauses.", "Would you ever split a clause?"),
  T("search", "Finding the right passage", "Combine keyword and meaning search.", """
Embeddings find similar meaning. Keywords find exact names, codes and numbers. Many systems use both, then **rerank** the best results.

When an answer is wrong, look at the retrieved passages first. If the right one is missing, the model never had a chance.""",
    "Write one question that embeddings handle well and one where keywords win.", "Think of a product code."),
  T("grounding", "Grounded answers", "Make answers show their source.", """
Ask the model to answer only from the passages, cite each one, and say when the answer isn't there.

A citation proves where a claim came from, not that it was understood correctly. Keep the source one click away.""",
    "Write the instruction for a RAG assistant that must refuse when unsure.", "Tell it what to say, not only what to avoid."),
  T("evaluation", "Measuring quality", "Test retrieval and answers separately.", """
Measure two things: did search return the right passage, and did the answer use it faithfully?

Start with 30 real questions and the passage that answers each. Run them again after every change.""",
    "Write three test questions for a document you know well, including one it can't answer.", "The unanswerable one matters most."),
 ]),
 dict(slug="agentic", name="Agentic AI", assistant="agentic-mentor", about="Build agents that finish the job and stop.", topics=[
  T("agent", "What an agent is", "Tell an agent from a workflow.", """
In a **workflow** you decide the steps. In an **agent** the model decides the next step, using tools, until it reaches the goal.

If you can draw the steps in advance, build the workflow. It is cheaper and easier to test.""",
    "Classify: invoice processing, open-ended research, password reset.", "Where is the path unknown in advance?"),
  T("tools", "Designing tools", "Write tools a model uses correctly.", """
A tool needs a clear name, a one-line description, typed inputs, and errors the model can act on.

“Date must be YYYY-MM-DD” helps the model recover. “Error 400” does not.""",
    "Describe a tool that checks leave balance.", "Who is allowed to see whose balance?"),
  T("memory", "Memory", "Decide what an agent should remember.", """
Short-term memory is the current conversation. Long-term memory is saved outside and retrieved when needed.

Save facts and decisions, not whole transcripts. Let people see and delete what is kept about them.""",
    "List three things a study assistant should remember, and one it shouldn't.", "Would the learner be surprised to see it?"),
  T("control", "Limits and approval", "Keep an agent from doing damage.", """
Set a limit on steps, time and money. Ask a person before anything that can't be undone, such as sending, paying or deleting.

Give each tool the smallest permission that works. A prompt is not a security boundary.""",
    "Mark which actions of a travel agent need approval.", "Searching is safe. What about booking?"),
  T("testing", "Testing agents", "Know whether a change made it better.", """
Check the final result and also the path. An agent can reach the right answer in 3 steps or 30.

Keep a log of each step, tool call and cost. Without it you can't explain a failure.""",
    "Write two success checks for an agent that books meeting rooms.", "One for the result, one for the path."),
 ]),
 dict(slug="analytics", name="Data Analytics", assistant="analytics-coach", about="Turn raw data into a decision.", topics=[
  T("question", "Start with the question", "Turn a vague request into something measurable.", """
“How are sales?” has no answer. “Did repeat customers in Delhi buy less this quarter than last?” does.

Agree on the decision the answer will support before you open the data.""",
    "Rewrite “check our attendance” as a measurable question.", "Who, compared with what, over which period?"),
  T("cleaning", "Cleaning data", "Find and fix common problems.", """
Check for duplicates, missing values, mixed formats and impossible values, in that order. Keep the raw file untouched and record every change.

Decide what a blank means before filling it. Blank sales could be zero, or not yet reported.""",
    "List five checks for a table of student marks.", "Could a mark be above 100?"),
  T("summary", "Averages and spread", "Choose a summary that doesn't mislead.", """
One very large value pulls the **mean** up. The **median** stays in the middle. For income, house prices and order values, look at both.

Salaries of ₹4, ₹5, ₹5, ₹6 and ₹40 lakh have a mean of ₹12 lakh and a median of ₹5 lakh.""",
    "Find a case in your own work where the mean would mislead.", "Look for a few very large values."),
  T("charts", "Choosing a chart", "Match the chart to the message.", """
Use a line for change over time, bars to compare categories, and a scatter to show how two numbers relate.

Start bar charts at zero. Put the finding in the title: “Pune overtook Mumbai in March”, not “Sales by city”.""",
    "Write a finding as a title for your last chart.", "Use a verb."),
  T("cause", "Cause and coincidence", "Avoid claiming more than the data shows.", """
Two things can move together because of a third. Ice cream and electricity use both rise in summer.

To claim a cause you need a fair comparison, ideally a controlled test.""",
    "Coaching students score higher. Give two explanations other than the coaching.", "Who chooses to join?"),
 ]),
 dict(slug="powerbi", name="Power BI", assistant="analytics-coach", about="Models, measures and reports people use.", topics=[
  T("model", "Data models", "Build a star schema.", """
Put numbers such as sales in a **fact** table, and descriptions such as product, date and store in **dimension** tables around it. This is a **star schema**.

Most confusing Power BI totals come from the model, not the formula.""",
    "Sketch fact and dimension tables for a school fee report.", "What happens each time a fee is paid?"),
  T("powerquery", "Power Query", "Clean data once and refresh forever.", """
Power Query records each cleaning step and repeats it on refresh. Remove unused columns early and set data types deliberately.

Do fixed, row-by-row clean-up here. Keep calculations that react to filters for DAX.""",
    "Name three steps you repeat by hand in Excel that could move here.", "Splitting, trimming, merging."),
  T("measures", "Measures and columns", "Know when to use each.", """
A **calculated column** is worked out for each row and stored at refresh. A **measure** is worked out when someone looks at the report, for the current filters.

```
Total Sales = SUM(Sales[Amount])
```

If the answer should change with a slicer, write a measure.""",
    "Profit margin %: measure or column?", "Can you add up percentages?"),
  T("calculate", "CALCULATE and filters", "Change the filter context on purpose.", """
`CALCULATE` evaluates a measure under different filters.

```
Delhi Sales = CALCULATE([Total Sales], Store[City] = "Delhi")
Sales LY = CALCULATE([Total Sales], SAMEPERIODLASTYEAR('Date'[Date]))
```

Time functions need a proper date table with every day present.""",
    "Write a measure for year-on-year growth %.", "Use DIVIDE so a missing year doesn't cause an error."),
  T("report", "Reports people use", "Design one page that answers one question.", """
Put the most important number at the top left. Limit a page to what supports one decision. Use colour to mark an exception, not to decorate.

Ask someone who hasn't seen the report to find an answer. Watch without helping.""",
    "Remove three things from your last report.", "What would nobody miss?"),
 ]),
]
BY_SLUG = {s["slug"]: s for s in SUBJECTS}
