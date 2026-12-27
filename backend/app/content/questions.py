"""Question bank. Objective questions have fixed answer keys. SQL answers are checked by running them.
Short answers are matched against the ideas they should contain and are labelled as an estimate."""

# John has an order but no city, and Zoya has a city but no orders, so a wrong query can't pass by luck.
SHOP = """
CREATE TABLE customers(id INTEGER, name TEXT, city TEXT);
INSERT INTO customers VALUES (1,'Asha','Pune'),(2,'Ravi','Delhi'),(3,'Meera','Pune'),(4,'John',NULL),(5,'Zoya','Nagpur');
CREATE TABLE orders(id INTEGER, customer_id INTEGER, amount INTEGER);
INSERT INTO orders VALUES (1,1,500),(2,1,700),(3,2,300),(4,3,900),(5,3,100),(6,4,250);
"""
SHOP_NOTE = "Tables: customers(id, name, city) and orders(id, customer_id, amount)."


def mc(id, topic, text, options, answer, why):
    return dict(id=id, topic=topic, type="choice", text=text, options=options, answer=answer, why=why)


def tf(id, topic, text, answer, why):
    return dict(id=id, topic=topic, type="truefalse", text=text, options=["True", "False"], answer=0 if answer else 1, why=why)


def short(id, topic, text, ideas, model, why, type="short"):
    return dict(id=id, topic=topic, type=type, text=text, ideas=ideas, model=model, why=why)


def out(id, topic, text, answer, why):
    return dict(id=id, topic=topic, type="code", text=text, answer=answer, why=why)


def sql(id, topic, text, solution, why, ordered=False):
    return dict(id=id, topic=topic, type="sql", text=f"{text}\n\n{SHOP_NOTE}", setup=SHOP, solution=solution, ordered=ordered, why=why)


BANK = {
 "python": [
  out("py1", "values", "What does this print?\n\n```python\na = [1, 2]\nb = a\nb.append(3)\nprint(len(a))\n```", "3", "Both names point to the same list, so adding through b also changes a."),
  mc("py2", "collections", "You need to check thousands of times whether an ID has been seen. Which container suits best?", ["A list", "A set", "A tuple", "A string"], 1, "A set checks membership in roughly constant time. A list is searched item by item."),
  tf("py3", "functions", "Using an empty list as a default argument gives every call a fresh list.", False, "The default is created once, when the function is defined, and then shared."),
  out("py4", "collections", "What does this print?\n\n```python\nd = {\"a\": 1}\nprint(d.get(\"b\", 5))\n```", "5", "get returns its second argument when the key is missing."),
  mc("py5", "errors", "Which error does `int(\"twelve\")` raise?", ["TypeError", "KeyError", "ValueError", "SyntaxError"], 2, "The type, a string, is acceptable. Its value can't be converted."),
  short("py6", "files", "Why is `with open(...)` better than calling open() and close() yourself?", [["close", "closes", "closed", "closing"], ["error", "exception", "fail", "crash", "even if", "automatic"]], "It closes the file automatically, even if an error happens inside the block.", "A forgotten or skipped close can lose data or leave the file locked."),
  out("py7", "functions", "What does this print?\n\n```python\nprint([x * 2 for x in range(4) if x % 2])\n```", "[2, 6]", "Only 1 and 3 are odd. Doubled, they are 2 and 6."),
 ],
 "sql": [
  sql("sq1", "select", "Return the names of customers with no city recorded.", "SELECT name FROM customers WHERE city IS NULL", "NULL never equals anything, so use IS NULL."),
  mc("sq2", "grouping", "Which clause filters groups after totals are calculated?", ["WHERE", "HAVING", "ORDER BY", "DISTINCT"], 1, "WHERE works on rows before grouping. HAVING works on groups."),
  sql("sq3", "joins", "Return the name of every customer who has never placed an order.", "SELECT c.name FROM customers c LEFT JOIN orders o ON o.customer_id = c.id WHERE o.id IS NULL", "Keep all customers with a left join, then keep those with no matching order."),
  sql("sq4", "grouping", "Return each customer_id and the total amount of their orders.", "SELECT customer_id, SUM(amount) FROM orders GROUP BY customer_id", "Group by customer, then add up each group."),
  tf("sq5", "joins", "An inner join keeps rows from the left table that have no match.", False, "That is a left join. An inner join keeps only matching rows."),
  mc("sq6", "windows", "Two people tie for first. Which function gives the next person position 2?", ["RANK", "DENSE_RANK", "ROW_NUMBER", "NTILE"], 1, "RANK would give 3. DENSE_RANK leaves no gap."),
  sql("sq7", "joins", "Return each city and the total amount ordered from it. Leave out customers without a city.", "SELECT c.city, SUM(o.amount) FROM customers c JOIN orders o ON o.customer_id = c.id WHERE c.city IS NOT NULL GROUP BY c.city", "Join first, then group by city."),
 ],
 "genai": [
  mc("ga1", "tokens", "What are usage limits for language models usually counted in?", ["Words", "Sentences", "Tokens", "Minutes"], 2, "Models read and write tokens, which are often parts of words."),
  tf("ga2", "prediction", "Setting temperature to 0 makes a model's answers factually correct.", False, "It makes them more consistent. A wrong answer can be consistently wrong."),
  mc("ga3", "embeddings", "What does an embedding let you compare?", ["File sizes", "The meaning of texts", "Grammar mistakes", "Publication dates"], 1, "Texts with similar meaning get similar lists of numbers."),
  short("ga4", "hallucination", "Give two ways to reduce made-up answers from a language model.", [["source", "document", "context", "retrieval", "rag", "reference", "cite", "citation"], ["check", "verify", "don't know", "dont know", "not sure", "unsure", "refuse", "human", "review"]], "Give it the source text and ask for references. Let it say it doesn't know, and check important facts.", "Models predict likely text. They don't check truth by themselves."),
  mc("ga5", "choosing", "What is the most reliable way to choose a model for your task?", ["Pick the largest", "Pick the newest", "Test on real examples from your work", "Follow a public leaderboard"], 2, "Only your own examples show how a model does on your task."),
  mc("ga6", "tokens", "A long chat starts to ignore your first message. What is the likeliest reason?", ["The model is tired", "It no longer fits in the context window", "The temperature is too low", "The internet connection dropped"], 1, "A model can only read a limited number of tokens at once."),
 ],
 "prompting": [
  mc("pr1", "parts", "What does “Write about solar power” lack most?", ["Politeness", "Audience, purpose and length", "Capital letters", "A question mark"], 1, "The model has to guess who it is for and what it should achieve."),
  tf("pr2", "examples", "Few-shot examples work best when they are all nearly identical.", False, "Near-identical examples teach accidental features. Variety teaches the rule."),
  short("pr3", "injection", "What is prompt injection?", [["instruction", "instructions", "command", "commands"], ["text", "document", "email", "web", "input", "data", "content", "untrusted", "hidden"]], "Instructions hidden in text the model reads, such as a web page or email, that try to change what it does.", "Anything a model reads can contain instructions, so treat outside text as untrusted."),
  mc("pr4", "structure", "You asked for JSON. What should your program do next?", ["Trust it", "Validate it before using it", "Convert it to XML", "Ask again in capitals"], 1, "Output can be malformed or have missing fields, so check it in code."),
  mc("pr5", "steps", "One prompt researches, writes and edits, and the result is poor. What should you try first?", ["Use a higher temperature", "Split it into separate steps", "Repeat the prompt twice", "Remove the context"], 1, "Separate steps can be checked and fixed one at a time."),
  mc("pr6", "injection", "Which measure limits the damage of prompt injection most?", ["A longer system prompt", "Asking the model to be careful", "Limiting what the model can do without approval", "Using fewer emojis"], 2, "Prompts can be bypassed. Permissions enforced in code can't be talked around."),
 ],
 "rag": [
  mc("ra1", "why", "When is RAG a better choice than fine-tuning?", ["When the tone must change", "When facts change often", "When you have no documents", "When answers must be shorter"], 1, "You can update documents at any time without training again."),
  mc("ra2", "search", "A RAG answer is wrong. What should you check first?", ["The retrieved passages", "The font", "The temperature", "The model's release date"], 0, "If the right passage wasn't found, the model couldn't have used it."),
  tf("ra3", "chunking", "Larger chunks always give better answers.", False, "Large chunks bury the useful sentence and waste context."),
  short("ra4", "chunking", "Why do chunks often overlap a little?", [["sentence", "context", "meaning", "idea", "information", "edge", "boundary"], ["lost", "lose", "split", "cut", "broken", "break", "keep", "preserve"]], "So that a sentence or idea at the edge of a chunk isn't cut in half and lost.", "Overlap keeps ideas that cross a boundary whole in at least one chunk."),
  mc("ra5", "search", "Which query suits keyword search better than embeddings?", ["How do I get my money back?", "Something about time off", "Error code HX-4471", "Is the office friendly?"], 2, "Exact codes carry little meaning for an embedding, but match exactly as keywords."),
  tf("ra6", "grounding", "A citation proves that the model understood the source correctly.", False, "It shows where the claim came from. You still need to read it."),
 ],
 "agentic": [
  mc("ag1", "agent", "When is a fixed workflow better than an agent?", ["When the steps are known in advance", "When the goal is open-ended", "When tools are needed", "Never"], 0, "Known steps are cheaper, faster and easier to test as a workflow."),
  mc("ag2", "control", "Which action should need a person's approval?", ["Searching flights", "Comparing prices", "Paying for a ticket", "Reading the calendar"], 2, "Payments are hard to undo."),
  tf("ag3", "control", "Writing “never delete files” in the prompt is enough to keep files safe.", False, "A prompt is guidance. Remove the permission if it must never happen."),
  mc("ag4", "tools", "Which tool error helps an agent recover?", ["Error 400", "Failed", "Date must be YYYY-MM-DD", "null"], 2, "It says what to change."),
  short("ag5", "control", "Name two limits that stop an agent running forever.", [["step", "steps", "iteration", "iterations", "turn", "turns", "loop"], ["time", "timeout", "cost", "budget", "money", "token", "tokens", "credit"]], "A maximum number of steps, and a limit on time or cost.", "Without limits, a confused agent repeats itself and runs up cost."),
  mc("ag6", "testing", "Besides the final result, what should you evaluate?", ["The colour of the interface", "The path it took", "The prompt's length", "Nothing else"], 1, "The right answer in 30 steps may be too slow or too costly."),
 ],
 "analytics": [
  mc("da1", "summary", "Salaries (₹ lakh) are 4, 5, 5, 6 and 40. Which figure describes a typical salary best?", ["Mean, 12", "Median, 5", "Maximum, 40", "Range, 36"], 1, "One very large value pulls the mean far above what most people earn."),
  mc("da2", "charts", "Which chart suits monthly revenue over two years?", ["Pie", "Line", "Scatter", "Gauge"], 1, "A line shows change over time."),
  tf("da3", "cause", "If two measures rise together, one must cause the other.", False, "A third factor may drive both, or it may be chance."),
  mc("da4", "cleaning", "A sales cell is blank. What should you do first?", ["Replace it with 0", "Delete the row", "Find out what blank means", "Use the average"], 2, "Blank might mean zero, not reported or not applicable."),
  short("da5", "question", "Turn “How are sales?” into a measurable question.", [["month", "quarter", "year", "week", "period", "last", "since"], ["region", "city", "product", "customer", "customers", "store", "compared", "than", "versus", "vs"]], "For example: did sales to repeat customers in Delhi fall this quarter compared with last quarter?", "A good question names who or what, a period and a comparison."),
  mc("da6", "charts", "Where should a bar chart's value axis start?", ["At the smallest value", "At zero", "At the average", "Anywhere"], 1, "The length of a bar is the message. Cutting the axis exaggerates differences."),
 ],
 "powerbi": [
  mc("pb1", "measures", "Profit margin % should change with the slicers. What should you create?", ["A calculated column", "A measure", "A new table", "A bookmark"], 1, "Measures are calculated for the current filters."),
  mc("pb2", "model", "In a star schema, where does the sales amount belong?", ["Dimension table", "Fact table", "Date table", "Bridge table"], 1, "Facts hold the numbers. Dimensions describe them."),
  mc("pb3", "calculate", "What does CALCULATE do?", ["Refreshes the data", "Evaluates an expression with changed filters", "Creates a table", "Sorts a visual"], 1, "It changes the filter context, then evaluates."),
  tf("pb4", "calculate", "SAMEPERIODLASTYEAR works reliably without a proper date table.", False, "Time functions need a date table with every day present."),
  out("pb5", "measures", "Which DAX function divides safely when the bottom number may be zero? Type its name.", "DIVIDE", "DIVIDE returns blank, or a value you choose, instead of an error."),
  mc("pb6", "powerquery", "Where should you trim spaces from a text column before it loads?", ["In a measure", "In Power Query", "In the visual", "In a bookmark"], 1, "Power Query repeats the step at every refresh."),
 ],
}
BY_ID = {q["id"]: {**q, "subject": s} for s, qs in BANK.items() for q in qs}
