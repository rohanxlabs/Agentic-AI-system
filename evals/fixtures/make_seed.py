"""Generate the deterministic SQLite and KB fixtures used by M4 tools."""

import random
import sqlite3
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KB_DIR = ROOT / "kb"
DATABASE = ROOT / "seed.sqlite"
SEED = 7


def build_seed(output_path: str | Path = DATABASE) -> None:
    """Write a fixed 390-row SQLite database and eleven short KB documents."""
    database = Path(output_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    kb_dir = (
        KB_DIR if database.resolve() == DATABASE.resolve() else database.parent / "kb"
    )
    rng = random.Random(SEED)
    if database.exists():
        database.unlink()
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript(
            """
            CREATE TABLE employees (
                employee_id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                department TEXT NOT NULL, region TEXT NOT NULL, salary REAL NOT NULL
            );
            CREATE TABLE products (
                product_id TEXT PRIMARY KEY, name TEXT NOT NULL,
                category TEXT NOT NULL, unit_price REAL NOT NULL
            );
            CREATE TABLE orders (
                order_id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL,
                region TEXT NOT NULL, order_date TEXT NOT NULL,
                FOREIGN KEY(employee_id) REFERENCES employees(employee_id)
            );
            CREATE TABLE order_items (
                item_id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL,
                product_id TEXT NOT NULL, quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(order_id),
                FOREIGN KEY(product_id) REFERENCES products(product_id)
            );
            """
        )
        regions = ["Pune", "Mumbai", "Delhi", "Bengaluru", "Chennai"]
        employees = [
            (
                i,
                f"Employee {i:02d}",
                ["Sales", "Operations", "Support"][i % 3],
                regions[i % 5],
                40000 + i * 1250,
            )
            for i in range(1, 41)
        ]
        products = [
            (
                f"P-{i:02d}",
                f"Product {i:02d}",
                ["Hardware", "Office", "Software"][i % 3],
                round(25 + i * 7.5, 2),
            )
            for i in range(1, 31)
        ]
        orders = [
            (
                i,
                rng.randint(1, 40),
                regions[(i * 3) % len(regions)],
                f"2025-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}",
            )
            for i in range(1, 121)
        ]
        product_prices = {product[0]: product[3] for product in products}
        items = []
        item_id = 1
        for order_id, *_ in orders:
            for _ in range(1 + (order_id % 3)):
                product_id = f"P-{rng.randint(1, 30):02d}"
                items.append(
                    (
                        item_id,
                        order_id,
                        product_id,
                        rng.randint(1, 8),
                        product_prices[product_id],
                    )
                )
                item_id += 1
        db.executemany("INSERT INTO employees VALUES (?, ?, ?, ?, ?)", employees)
        db.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", products)
        db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", orders)
        db.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", items)

    kb_dir.mkdir(parents=True, exist_ok=True)
    documents = {
        "returns-policy.md": "Customers may return unused items within 30 days of delivery. Include the order number and original packaging. Refunds go to the original payment method.",
        "shipping-policy.md": "Standard shipping usually takes 3 to 5 business days. Express shipping takes 1 to 2 business days. Tracking is sent after dispatch.",
        "warranty-policy.md": "Hardware products include a one-year limited warranty for manufacturing defects. Accidental damage and normal wear are excluded.",
        "payment-methods.md": "The store accepts major credit cards, debit cards, and supported digital wallets. Payment is captured when an order ships.",
        "account-help.md": "Customers can reset a forgotten password from the sign-in page using their verified email address.",
        "product-care.md": "Keep electronic products dry, use the supplied power adapter, and follow the product manual for cleaning and storage.",
        "refund-timing.md": "Approved refunds are submitted within five business days. Banks may take additional time to show the credit.",
        "order-changes.md": "An order can be changed before it enters packing. Contact support with the order number as soon as possible. A separate delivery listing estimates standard shipping at 8 to 10 business days.",
        "support-hours.md": "Customer support is available Monday through Friday, 9:00 to 17:00 India Standard Time, excluding public holidays.",
        "privacy-summary.md": "Account details are used to provide store services, process orders, and respond to support requests. Do not send payment card numbers to support.",
    }
    for name, content in documents.items():
        (kb_dir / name).write_text(content + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build_seed()
    print(f"Wrote {DATABASE} and {len(list(KB_DIR.glob('*.md')))} KB documents")
