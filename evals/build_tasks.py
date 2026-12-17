"""Deterministically build machine-grounded tasks from the committed seed DB."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from tools.calculator import calculate

ROOT = Path(__file__).resolve().parent
TASK_DIR = ROOT / "tasks"
DATABASE = ROOT / "fixtures" / "seed.sqlite"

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


def build_tasks() -> list[dict[str, Any]]:
    """Compute SQL/calculator targets and serialize all forty task files."""
    TASK_DIR.mkdir(parents=True, exist_ok=True)
    tasks: list[dict[str, Any]] = []
    with sqlite3.connect(f"file:{DATABASE.as_posix()}?mode=ro", uri=True) as db:
        for index, (_suffix, prompt, query, operation) in enumerate(
            T1_CALCULATOR, start=1
        ):
            first = _scalar_from_query(db, query)
            goal = prompt.format(first=first)
            answer = _calculator_value(f"({first}){operation}")
            tasks.append(
                {
                    "id": f"t1-calculator-{index:03d}",
                    "tier": 1,
                    "tags": ["calculator"],
                    "goal": goal,
                    "allowed_tools": ["calculator"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": answer,
                        "tolerance": 0.001,
                    },
                    "max_reasonable_steps": 2,
                }
            )
        for index, (_suffix, goal, query) in enumerate(T1_SQL, start=1):
            cursor = db.execute(query)
            columns = [item[0] for item in cursor.description or []]
            rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
            tasks.append(
                {
                    "id": f"t1-sql-{index:03d}",
                    "tier": 1,
                    "tags": ["sql"],
                    "goal": goal,
                    "allowed_tools": ["sql_query"],
                    "expected": {
                        "answerable": True,
                        "grader": "sql_result_equals",
                        "value": {"columns": columns, "rows": rows},
                    },
                    "max_reasonable_steps": 2,
                }
            )
        tasks.extend(KB_TASKS)
        for index, (_slug, goal, query, operation) in enumerate(T2_CHAINS, start=1):
            first = _scalar_from_query(db, query)
            answer = _calculator_value(f"({first}){operation}")
            tasks.append(
                {
                    "id": f"t2-sql-calc-{index:03d}",
                    "tier": 2,
                    "tags": ["sql", "calculator", "dependency"],
                    "goal": goal,
                    "allowed_tools": ["sql_query", "calculator"],
                    "expected": {
                        "answerable": True,
                        "grader": "number_close",
                        "value": answer,
                        "tolerance": 0.01,
                    },
                    "max_reasonable_steps": 4,
                }
            )
        tasks.extend(T3_KB_TASKS)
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
        for _index, (task_id, goal, query, operation) in enumerate(T3_CHAINS, start=1):
            first = _scalar_from_query(db, query)
            answer = _calculator_value(f"({first}){operation}")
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
                        "value": answer,
                        "tolerance": 0.01,
                    },
                    "max_reasonable_steps": 5,
                }
            )
    for task in tasks:
        path = TASK_DIR / f"{task['id']}.yaml"
        path.write_text(
            json.dumps(task, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return tasks


if __name__ == "__main__":
    built = build_tasks()
    print(f"Generated {len(built)} tasks under {TASK_DIR}")
