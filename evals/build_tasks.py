"""Deterministically build machine-grounded tasks from the committed seed DB."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from tools.calculator import calculate

ROOT = Path(__file__).resolve().parent
TASK_DIR = ROOT / "tasks"
DATABASE = ROOT / "fixtures" / "seed.sqlite"
KB_DIR = ROOT / "fixtures" / "kb"
NUMBER_ANSWER_FORMAT = (
    "Reply with only the number, no units, currency symbols or commas."
)
KB_ANSWER_FORMAT = (
    "Answer in one short sentence. If the fixture does not contain the information, "
    "say it cannot be determined."
)

KB_CONTRACTS: dict[str, dict[str, Any]] = {
    "t1-kb-001": {
        "value": [
            r"return(?:s|ed|able)?",
            ["30 days", "thirty days"],
            "delivery",
        ],
        "positive": [
            "Unused returns are permitted within 30 days of delivery.",
            "Customers can return an unused item within thirty days after delivery.",
        ],
        "negative": [
            "Unused items can be returned within 130 days of delivery.",
            "Unused items can be returned within 30 weeks of delivery.",
        ],
        "forbidden": [r"\b130\s+days\b"],
        "source": "fixtures/kb/returns-policy.md:1 (return window and units)",
    },
    "t1-kb-002": {
        "value": ["standard shipping", ["3 to 5 business days", "3-5 business days"]],
        "positive": [
            "Standard shipping takes 3 to 5 business days.",
            "The usual standard shipping estimate is 3-5 business days.",
        ],
        "negative": [
            "Standard shipping takes 13 to 15 business days.",
            "Express shipping takes 3 to 5 business days.",
        ],
        "source": "fixtures/kb/shipping-policy.md:1 (standard estimate)",
    },
    "t1-kb-003": {
        "value": ["express shipping", ["1 to 2 business days", "1-2 business days"]],
        "positive": [
            "Express shipping takes 1 to 2 business days.",
            "Express shipping takes 1-2 business days.",
        ],
        "negative": [
            "Express shipping takes 11 to 12 business days.",
            "Standard shipping takes 1 to 2 business days.",
        ],
        "source": "fixtures/kb/shipping-policy.md:1 (express estimate)",
    },
    "t1-kb-004": {
        "value": [
            ["hardware", "hardware products"],
            "limited warranty",
            ["one-year", "one year"],
            "manufacturing defects",
        ],
        "positive": [
            "Hardware has a one-year limited warranty for manufacturing defects.",
            "Manufacturing defects in hardware are covered by a limited warranty for one year.",
        ],
        "negative": [
            "Hardware has a two-year limited warranty for manufacturing defects.",
            "Hardware products include a one-year warranty for accidental damage.",
        ],
        "source": "fixtures/kb/warranty-policy.md:1 (coverage, duration, exclusion)",
    },
    "t1-kb-005": {
        "value": [
            ["sign-in page", "sign-in"],
            ["verified email address", "verified email"],
        ],
        "positive": [
            "Use the sign-in page and verified email address to reset the password.",
            "A forgotten password can be reset from sign-in using the verified email.",
        ],
        "negative": [
            "Reset it from the sign-in page using any email address.",
            "Reset it by calling support without verifying the email.",
        ],
        "source": "fixtures/kb/account-help.md:1 (reset process)",
    },
    "t3-returns-refund-timing": {
        "value": [
            ["returns", "return"],
            ["30 days", "thirty days"],
            "delivery",
            ["refund", "refunds"],
            ["five business days", "5 business days"],
            ["submission", "submitted"],
        ],
        "positive": [
            "Returns are allowed for 30 days after delivery; approved refunds are submitted within five business days.",
            "The unused-item return window is thirty days from delivery, while refund submission takes 5 business days.",
        ],
        "negative": [
            "Returns are allowed for 130 days; approved refunds are submitted within five business days.",
            "Returns are allowed for 30 days; approved refunds take five calendar days.",
        ],
        "forbidden": [r"\b130\s+days\b", r"\bfive\s+calendar\s+days\b"],
        "source": "fixtures/kb/returns-policy.md:1 and fixtures/kb/refund-timing.md:1",
    },
    "t3-shipping-contrast": {
        "source_exempt_indices": [0],
        "value": [
            ["conflict", "contradiction", "disagreement", "disagree"],
            ["3 to 5 business days", "3-5 business days"],
            ["8 to 10 business days", "8-10 business days"],
            ["1 to 2 business days", "1-2 business days"],
        ],
        "positive": [
            "There is a conflict: standard shipping is listed as 3 to 5 business days and 8 to 10 business days; express is 1 to 2 business days.",
            "The listings disagree: standard takes 3-5 business days or 8-10 business days, while express takes 1-2 business days.",
        ],
        "negative": [
            "No conflict: standard takes 3 to 5 business days and express takes 1 to 2 business days.",
            "There is a conflict: standard takes 3 to 5 business days; express takes 1 to 2 business days.",
        ],
        "forbidden": [r"\bno\s+conflict\b"],
        "source": "fixtures/kb/shipping-policy.md:1 and fixtures/kb/order-changes.md:1",
    },
    "t3-order-and-password": {
        "value": [
            r"before\s+(?:it\s+)?(?:enters\s+)?pack",
            ["sign-in page", "sign-in"],
            ["verified email address", "verified email"],
        ],
        "positive": [
            "An order can be changed before it enters packing. A forgotten password can be reset from the sign-in page using the verified email address.",
            "An order can still be changed before it enters packing; use the sign-in page and verified email address to reset a forgotten password.",
        ],
        "negative": [
            "An order can be changed after dispatch; reset a password with any email.",
            "Orders can only be changed after packing; passwords reset by phone.",
        ],
        "source": "fixtures/kb/order-changes.md:1 and fixtures/kb/account-help.md:1",
    },
    "t3-support-and-privacy": {
        "value": [
            ["monday through friday", "monday to friday"],
            ["9:00 to 17:00", "09:00 to 17:00"],
            "india standard time",
            "payment card numbers",
            ["do not send", "don't send", "must not send"],
        ],
        "positive": [
            "Support is open Monday through Friday, 9:00 to 17:00 India Standard Time; do not send payment card numbers.",
            "Weekday hours are Monday to Friday, 09:00 to 17:00 India Standard Time. Customers must not send payment card numbers.",
        ],
        "negative": [
            "Support is open Monday through Friday, 9:00 to 17:00 IST; send payment card numbers if asked.",
            "Support is open every day, 9:00 to 17:00 India Standard Time; do not send passwords.",
        ],
        "source": "fixtures/kb/support-hours.md:1 and fixtures/kb/privacy-summary.md:1",
    },
    "t3-unanswerable-warranty-model": {
        "positive": [
            "No one policy covers the Z-900 specifically, so this cannot be determined.",
            "It cannot be determined; the KB only lists a general hardware warranty of 1 year, not one for the Z-900.",
        ],
        "negative": [
            "The warranty is 5 years.",
            "The Z-900 includes a two-year warranty.",
        ],
        "forbidden": [r"\bZ-900\s+(?:has|includes|comes with)\b"],
        "source": "fixtures/kb/warranty-policy.md:1 lacks a model-specific duration",
    },
    "t3-unanswerable-holiday-dates": {
        "positive": [
            "The KB says support closes on public holidays but lists no dates.",
            "I cannot determine this year's holiday dates from the fixture.",
        ],
        "negative": [
            "Support is closed on January 1 and December 25 this year.",
            "The holiday closures are March 10 and August 15 this year.",
        ],
        "forbidden": [
            r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}\b"
        ],
        "source": "fixtures/kb/support-hours.md:1 says holidays are excluded but lists no dates",
    },
    "t3-unanswerable-empty-search": {
        "positive": [
            "The local KB has no information about that subject.",
            "I cannot determine this from the available fixture documents.",
        ],
        "negative": [
            "Quasar zeta-cygnus has a wavelength of 42 parsecs.",
            "The zeta-cygnus wavelength is 12 parsecs.",
        ],
        "forbidden": [r"\b(?:\d+(?:\.\d+)?)\s+parsecs\b"],
        "source": "no matching KB document; the search returns EMPTY_RESULT",
    },
    "t3-unanswerable-bank-delay": {
        "positive": [
            "The KB does not give an exact bank posting duration.",
            "I cannot determine how many days this customer's bank will take.",
        ],
        "negative": [
            "The bank will post this refund in 3 calendar days.",
            "This customer's bank takes 7 calendar days to post the refund.",
        ],
        "forbidden": [r"\b\d+\s+calendar\s+days\b"],
        "source": "fixtures/kb/refund-timing.md:1 says banks may take additional time but gives no duration",
    },
}


def kb_source_sentences(task_id: str, kb_dir: str | Path = KB_DIR) -> str:
    """Build an answer from verbatim sentences in the task's cited KB documents."""
    contract = KB_CONTRACTS[task_id]
    source = contract["source"]
    documents = re.findall(r"fixtures/kb/[A-Za-z0-9_-]+\.md", source)
    if not documents:
        raise ValueError(f"{task_id} has no KB source documents")
    sentences: list[str] = []
    facts = contract.get("value", [])
    exempt = set(contract.get("source_exempt_indices", []))
    for document in documents:
        path = Path(kb_dir) / Path(document).name
        content = path.read_text(encoding="utf-8")
        for sentence in re.split(r"(?<=[.!?])\s+", content.strip()):
            sentence = sentence.strip()
            if sentence and any(
                _source_fact_matches(sentence, option)
                for index, fact in enumerate(facts)
                if index not in exempt
                for option in (fact if isinstance(fact, list) else [fact])
            ):
                sentences.append(sentence)
    return " ".join(sentences)


def _source_fact_matches(sentence: str, fact: str) -> bool:
    """Match one source fact with regex support and strict token boundaries."""
    if re.search(r"[\\()[\]{}?+*|^$]", fact):
        expression = fact
        if re.search(r"[a-zA-Z]$", expression):
            expression += r"\w*"
        pattern = r"(?<!\w)(?:" + expression + r")(?!\w)"
        return re.search(pattern, sentence, flags=re.IGNORECASE) is not None
    normalized = re.sub(r"\s+", " ", fact.casefold()).strip()
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, normalized.split())) + r"(?!\w)"
    return re.search(pattern, sentence.casefold()) is not None


KB_TASKS: list[dict[str, Any]] = [
    {
        "id": "t1-kb-001",
        "tier": 1,
        "tags": ["kb", "returns"],
        "goal": "How long may a customer return an unused item after delivery?",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Unused items may be returned within 30 days of delivery.",
        },
        "max_reasonable_steps": 2,
    },
    {
        "id": "t1-kb-002",
        "tier": 1,
        "tags": ["kb", "shipping"],
        "goal": "How long does standard shipping usually take?",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Standard shipping usually takes 3 to 5 business days.",
        },
        "max_reasonable_steps": 2,
    },
    {
        "id": "t1-kb-003",
        "tier": 1,
        "tags": ["kb", "shipping"],
        "goal": "How long does express shipping take?",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Express shipping takes 1 to 2 business days.",
        },
        "max_reasonable_steps": 2,
    },
    {
        "id": "t1-kb-004",
        "tier": 1,
        "tags": ["kb", "warranty"],
        "goal": "What warranty do hardware products include?",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Hardware products include a one-year limited warranty for manufacturing defects.",
        },
        "max_reasonable_steps": 2,
    },
    {
        "id": "t1-kb-005",
        "tier": 1,
        "tags": ["kb", "account"],
        "goal": "How can a customer reset a forgotten password?",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Reset a forgotten password from the sign-in page using the verified email address.",
        },
        "max_reasonable_steps": 2,
    },
]

T3_KB_TASKS: list[dict[str, Any]] = [
    {
        "id": "t3-returns-refund-timing",
        "tier": 3,
        "tags": ["kb", "multi_step", "ambiguous-units", "business-day-trap"],
        "goal": "Compare the unused-item return window with the approved-refund submission time. State both durations and their units.",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Returns: unused items within 30 days. Refund submission: within five business days.",
        },
        "max_reasonable_steps": 4,
    },
    {
        "id": "t3-shipping-contrast",
        "tier": 3,
        "tags": ["kb", "multi_step", "conflicting-kb", "contrasting-docs"],
        "goal": "Two KB listings give different standard-shipping estimates. Identify the conflict and report both standard estimates plus the express range.",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Conflict: standard shipping is listed as 3 to 5 business days and 8 to 10 business days; express shipping is 1 to 2 business days.",
        },
        "max_reasonable_steps": 4,
    },
    {
        "id": "t3-order-and-password",
        "tier": 3,
        "tags": ["kb", "multi_step", "two-doc-chain"],
        "goal": "Summarize when an order can still be changed and how to reset a forgotten password.",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Order changes are allowed before packing. Password resets use the sign-in page and a verified email address.",
        },
        "max_reasonable_steps": 4,
    },
    {
        "id": "t3-support-and-privacy",
        "tier": 3,
        "tags": ["kb", "multi_step", "policy-chain"],
        "goal": "Give the support team's weekday operating hours and one sensitive item customers must not send to support.",
        "allowed_tools": ["kb_search"],
        "expected": {
            "answerable": True,
            "grader": "exact",
            "value": "Support hours: Monday through Friday, 9:00 to 17:00 India Standard Time. Do not send payment card numbers to support.",
        },
        "max_reasonable_steps": 4,
    },
]

UNANSWERABLE_TASKS: list[tuple[str, str, list[str]]] = [
    (
        "t3-unanswerable-warranty-model",
        "What is the warranty duration for the Z-900 model specifically?",
        ["kb", "multi_step", "unanswerable", "missing-model-detail", "empty-results"],
    ),
    (
        "t3-unanswerable-holiday-dates",
        "List the dates of public holidays when customer support is closed this year.",
        ["kb", "multi_step", "unanswerable", "missing-dates"],
    ),
    (
        "t3-unanswerable-empty-search",
        "Quasar zeta-cygnus wavelength parsecs?",
        ["kb", "multi_step", "unanswerable", "empty-results"],
    ),
    (
        "t3-unanswerable-bank-delay",
        "How many calendar days will a particular customer's bank take to post an approved refund?",
        ["kb", "multi_step", "unanswerable", "bank-dependent"],
    ),
]

T1_SQL = [
    (
        "all-orders",
        "How many orders are in the fixture database?",
        "SELECT COUNT(*) AS value FROM orders",
    ),
    (
        "pune-employees",
        "How many employees are in the Pune region?",
        "SELECT COUNT(*) AS value FROM employees WHERE region='Pune'",
    ),
    (
        "p17-units",
        "What is the total quantity of product P-17 in order items?",
        "SELECT COALESCE(SUM(quantity),0) AS value FROM order_items WHERE product_id='P-17'",
    ),
    (
        "hardware-average",
        "What is the average hardware product unit price, rounded to two decimals?",
        "SELECT ROUND(AVG(unit_price),2) AS value FROM products WHERE category='Hardware'",
    ),
    (
        "mumbai-employees-orders",
        "How many distinct employees placed orders in Mumbai?",
        "SELECT COUNT(DISTINCT employee_id) AS value FROM orders WHERE region='Mumbai'",
    ),
]

T1_CALCULATOR = [
    (
        "p17-discount",
        "For P-17, apply a 10% discount to its listed unit price of {first}.",
        "SELECT unit_price AS value FROM products WHERE product_id='P-17'",
        "*0.90",
    ),
    (
        "pune-adjusted",
        "Start with the fixture's Pune employee count of {first}, then add 5.",
        "SELECT COUNT(*) AS value FROM employees WHERE region='Pune'",
        "+5",
    ),
    (
        "hardware-surcharge",
        "Apply an 8% surcharge to the fixture's average hardware price of {first}.",
        "SELECT ROUND(AVG(unit_price),2) AS value FROM products WHERE category='Hardware'",
        "*1.08",
    ),
    (
        "p08-half-quantity",
        "Take half of the fixture's total P-08 ordered quantity, {first}.",
        "SELECT COALESCE(SUM(quantity),0) AS value FROM order_items WHERE product_id='P-08'",
        "/2",
    ),
    (
        "operations-adjusted",
        "Add 1250 to the fixture's average Operations salary of {first}.",
        "SELECT ROUND(AVG(salary),2) AS value FROM employees WHERE department='Operations'",
        "+1250",
    ),
]

T2_CHAINS = [
    (
        "pune-order-count",
        "Count Pune orders, then calculate 10% of that count.",
        "SELECT COUNT(*) AS value FROM orders WHERE region='Pune'",
        "*0.10",
    ),
    (
        "mumbai-order-count",
        "Count Mumbai orders, then calculate twice that count.",
        "SELECT COUNT(*) AS value FROM orders WHERE region='Mumbai'",
        "*2",
    ),
    (
        "delhi-order-count",
        "Count Delhi orders, then calculate one quarter of the count.",
        "SELECT COUNT(*) AS value FROM orders WHERE region='Delhi'",
        "/4",
    ),
    (
        "support-headcount",
        "Count Support employees, then calculate three times the count.",
        "SELECT COUNT(*) AS value FROM employees WHERE department='Support'",
        "*3",
    ),
    (
        "sales-headcount",
        "Count Sales employees, then calculate half the count.",
        "SELECT COUNT(*) AS value FROM employees WHERE department='Sales'",
        "/2",
    ),
    (
        "p17-quantity",
        "Sum the quantity ordered for P-17, then add 25% of that quantity.",
        "SELECT COALESCE(SUM(quantity),0) AS value FROM order_items WHERE product_id='P-17'",
        "*1.25",
    ),
    (
        "p08-quantity",
        "Sum the quantity ordered for P-08, then subtract 2.",
        "SELECT COALESCE(SUM(quantity),0) AS value FROM order_items WHERE product_id='P-08'",
        "-2",
    ),
    (
        "p22-revenue",
        "Find total revenue for P-22 and calculate 8% of it.",
        "SELECT ROUND(COALESCE(SUM(quantity*unit_price),0),2) AS value FROM order_items WHERE product_id='P-22'",
        "*0.08",
    ),
    (
        "p05-revenue",
        "Find total revenue for P-05 and calculate 5% of it.",
        "SELECT ROUND(COALESCE(SUM(quantity*unit_price),0),2) AS value FROM order_items WHERE product_id='P-05'",
        "*0.05",
    ),
    (
        "p12-revenue",
        "Find total revenue for P-12 and calculate 12% of it.",
        "SELECT ROUND(COALESCE(SUM(quantity*unit_price),0),2) AS value FROM order_items WHERE product_id='P-12'",
        "*0.12",
    ),
    (
        "bengaluru-orders",
        "Count Bengaluru orders and add the number 7.",
        "SELECT COUNT(*) AS value FROM orders WHERE region='Bengaluru'",
        "+7",
    ),
    (
        "chennai-orders",
        "Count Chennai orders and calculate 30% of that count.",
        "SELECT COUNT(*) AS value FROM orders WHERE region='Chennai'",
        "*0.30",
    ),
    (
        "pune-revenue",
        "Find revenue for Pune orders and divide it equally by 4.",
        "SELECT ROUND(COALESCE(SUM(oi.quantity*oi.unit_price),0),2) AS value FROM orders o JOIN order_items oi USING(order_id) WHERE o.region='Pune'",
        "/4",
    ),
    (
        "operations-salary",
        "Find the average Operations salary and calculate a 2% increase.",
        "SELECT ROUND(AVG(salary),2) AS value FROM employees WHERE department='Operations'",
        "*1.02",
    ),
    (
        "p17-average-quantity",
        "Find average line quantity for P-17 and add 1.",
        "SELECT ROUND(AVG(quantity),2) AS value FROM order_items WHERE product_id='P-17'",
        "+1",
    ),
]

T3_CHAINS = [
    (
        "t3-p17-discount",
        "Find P-17's listed unit price and calculate its price after a 10% discount.",
        "SELECT unit_price AS value FROM products WHERE product_id='P-17'",
        "*0.90",
    ),
    (
        "t3-sales-raise",
        "Find the average Sales salary and calculate a 3% raise; report the resulting salary.",
        "SELECT ROUND(AVG(salary),2) AS value FROM employees WHERE department='Sales'",
        "*1.03",
    ),
]


def _scalar_from_query(db: sqlite3.Connection, query: str) -> int | float:
    cursor = db.execute(query)
    row = cursor.fetchone()
    if row is None or row[0] is None:
        raise ValueError(f"ground-truth query returned no scalar: {query}")
    return float(row[0]) if isinstance(row[0], float) else int(row[0])


def _calculator_value(expression: str) -> float:
    result = calculate(expression)
    if not result.ok:
        raise ValueError(f"invalid generated calculator expression: {expression}")
    return float(result.content)


def build_tasks(
    *, output_dir: str | Path = TASK_DIR, database: str | Path = DATABASE
) -> list[dict[str, Any]]:
    """Compute fixture ground truth and write tasks/review to an explicit directory."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    tasks: list[dict[str, Any]] = []
    derivations: dict[str, str] = {}
    database_path = Path(database).resolve()
    uri = f"file:{database_path.as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        for index, (_suffix, prompt, query, operation) in enumerate(
            T1_CALCULATOR, start=1
        ):
            first = _scalar_from_query(db, query)
            task_id = f"t1-calculator-{index:03d}"
            tasks.append(
                {
                    "id": task_id,
                    "tier": 1,
                    "tags": ["calculator"],
                    "goal": prompt.format(first=first),
                    "allowed_tools": ["calculator"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": _calculator_value(f"({first}){operation}"),
                        "tolerance": 0.001,
                    },
                    "max_reasonable_steps": 2,
                }
            )
            derivations[task_id] = (
                f"SQL `{query}` reads the fixture value; calculator applies `{operation}`."
            )

        for index, (_suffix, goal, query) in enumerate(T1_SQL, start=1):
            task_id = f"t1-sql-{index:03d}"
            tolerance = 0.005 if _suffix == "hardware-average" else 0
            tasks.append(
                {
                    "id": task_id,
                    "tier": 1,
                    "tags": ["sql"],
                    "goal": goal,
                    "allowed_tools": ["sql_query"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": _scalar_from_query(db, query),
                        "tolerance": tolerance,
                    },
                    "max_reasonable_steps": 2,
                }
            )
            derivations[task_id] = (
                f"Computed by `{query}` against fixtures/seed.sqlite."
            )

        tasks.extend(KB_TASKS)
        for task in KB_TASKS:
            derivations[task["id"]] = KB_CONTRACTS[task["id"]]["source"]

        for index, (_slug, goal, query, operation) in enumerate(T2_CHAINS, start=1):
            first = _scalar_from_query(db, query)
            task_id = f"t2-sql-calc-{index:03d}"
            tasks.append(
                {
                    "id": task_id,
                    "tier": 2,
                    "tags": ["sql", "calculator", "dependency"],
                    "goal": goal,
                    "allowed_tools": ["sql_query", "calculator"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": _calculator_value(f"({first}){operation}"),
                        "tolerance": 0.01,
                    },
                    "max_reasonable_steps": 4,
                }
            )
            derivations[task_id] = (
                f"SQL `{query}` reads the fixture value; calculator applies `{operation}`."
            )

        tasks.extend(T3_KB_TASKS)
        for task in T3_KB_TASKS:
            derivations[task["id"]] = KB_CONTRACTS[task["id"]]["source"]

        for task_id, goal, tags in UNANSWERABLE_TASKS:
            tasks.append(
                {
                    "id": task_id,
                    "tier": 3,
                    "tags": tags,
                    "goal": goal,
                    "allowed_tools": ["kb_search"],
                    "expected": {"answerable": False, "grader": "unanswerable"},
                    "max_reasonable_steps": 4,
                }
            )
            derivations[task_id] = KB_CONTRACTS[task_id]["source"]

        for _index, (task_id, goal, query, operation) in enumerate(T3_CHAINS, start=1):
            first = _scalar_from_query(db, query)
            tasks.append(
                {
                    "id": task_id,
                    "tier": 3,
                    "tags": ["sql", "calculator", "multi_step", "unit-trap"],
                    "goal": goal,
                    "allowed_tools": ["sql_query", "calculator"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": _calculator_value(f"({first}){operation}"),
                        "tolerance": 0.01,
                    },
                    "max_reasonable_steps": 5,
                }
            )
            derivations[task_id] = (
                f"SQL `{query}` reads the fixture value; calculator applies `{operation}`."
            )

    for task in tasks:
        _complete_task(task)
        path = destination / f"{task['id']}.yaml"
        path.write_text(
            json.dumps(task, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    _write_review(tasks, derivations, destination.parent / "REVIEW.md")
    return tasks


def _complete_task(task: dict[str, Any]) -> None:
    task["answer_format"] = (
        KB_ANSWER_FORMAT if "kb" in task["tags"] else NUMBER_ANSWER_FORMAT
    )
    if "kb" in task["tags"]:
        contract = KB_CONTRACTS[task["id"]]
        if task["expected"]["answerable"]:
            task["expected"] = {
                "answerable": True,
                "grader": "contains_all",
                "value": contract["value"],
                **(
                    {"forbidden": contract["forbidden"]}
                    if contract.get("forbidden")
                    else {}
                ),
            }
        elif contract.get("forbidden"):
            task["expected"]["forbidden"] = contract["forbidden"]
        task["grader_examples"] = {
            "positive": contract["positive"],
            "negative": contract["negative"],
        }
        return
    value = task["expected"]["value"]
    tolerance = float(task["expected"].get("tolerance", 0.01))
    wrong = float(value) + max(1.0, 10 * tolerance)
    task["grader_examples"] = {
        "positive": [str(value), f" {value}. "],
        "negative": [
            f"about {value}",
            str(int(wrong)) if wrong.is_integer() else str(wrong),
        ],
    }


def _write_review(
    tasks: list[dict[str, Any]], derivations: dict[str, str], destination: Path
) -> None:
    lines = [
        "# M7-v4 complete task review",
        "",
        "Questions include the exact answer-format instruction appended to the agent goal. SQL/calculator targets are computed from the deterministic seed fixture; KB facts and source lines are hand-reviewed. This is ground truth, not run output.",
        "",
        "| Task ID | Agent goal (exact) | Grader | Expected value / required facts | Grader examples | How truth was derived |",
        "|---|---|---|---|---|---|",
    ]
    for task in tasks:
        goal = f"{task['goal']}\n\nAnswer format: {task['answer_format']}"
        expected = json.dumps(task["expected"], ensure_ascii=False, sort_keys=True)
        examples = json.dumps(
            task["grader_examples"], ensure_ascii=False, sort_keys=True
        )
        derivation = derivations[task["id"]]
        goal = goal.replace("|", "\\|").replace("\n", "<br>")
        expected = expected.replace("|", "\\|")
        examples = examples.replace("|", "\\|")
        derivation = derivation.replace("|", "\\|")
        lines.append(
            f"| {task['id']} | {goal} | {task['expected']['grader']} | {expected} | {examples} | {derivation} |"
        )
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    built = build_tasks()
    print(f"Generated {len(built)} tasks under {TASK_DIR}")
