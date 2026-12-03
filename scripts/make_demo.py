"""Create a realistic mixed-data demo folder and analyze it.

Usage: uv run python scripts/make_demo.py <output folder>

Writes <output>/demo-data/ (CSV with a gap month and an outlier, a two-sheet
workbook, a Markdown memo with contact details, a Parquet file, a corrupt file)
and then runs ``dataown analyze`` on it with the report in <output>/.
"""

from __future__ import annotations

import datetime as dt
import random
import sys
from pathlib import Path

from dataown.application.analyze import analyze_sources


def build(root: Path) -> Path:
    data = root / "demo-data"
    (data / "finance").mkdir(parents=True, exist_ok=True)
    rnd = random.Random(7)
    regions = ["north"] * 5 + ["south"] * 3 + ["east"] * 2 + ["west"]
    rows = ["order_id,placed,region,amount,units,customer_email"]
    day = dt.date(2025, 1, 1)
    oid = 1000
    while day < dt.date(2026, 7, 1):
        if day.month == 9 and day.year == 2025:  # a pipeline gap
            day += dt.timedelta(days=1)
            continue
        for _ in range(rnd.randint(2, 6)):
            units = rnd.randint(1, 9)
            amount = round(units * rnd.uniform(18, 26), 2)
            rows.append(
                f"{oid},{day.isoformat()},{rnd.choice(regions)},{amount},{units},c{oid}@example.com"
            )
            oid += 1
        day += dt.timedelta(days=1)
    rows.append(f"{oid},2026-06-30,north,48250.00,3,big@example.com")  # an outlier
    (data / "orders.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["department", "q1", "q2", "q3", "q4"])
    for dep in ["Sales", "Ops", "R&D", "Support", "Marketing"]:
        base = rnd.randint(80, 200)
        ws.append([dep, base, base + rnd.randint(-10, 20), base + rnd.randint(0, 30), None])
    ws2 = wb.create_sheet("Headcount")
    ws2.append(["team", "people"])
    for team, n in [("Sales", 12), ("Ops", 7), ("R&D", 19), ("Support", 9)]:
        ws2.append([team, n])
    wb.save(data / "finance" / "budget_2026.xlsx")

    (data / "board-memo.md").write_text(
        "# Board memo\n\nRevenue grew 14% year on year, led by the north region.\n\n"
        "## Risks\n\nSeptember 2025 order data is missing because of an export failure.\n"
        "A single order of 48,250 needs review before the quarter closes.\n\n"
        "## Contacts\n\nQuestions to finance.lead@example.com or +44 20 7946 0958.\n",
        encoding="utf-8",
    )
    import duckdb

    con = duckdb.connect()
    con.execute(
        "COPY (SELECT range AS sku, 'item-' || range AS name, (range % 7) * 1.5 AS weight "
        f"FROM range(500)) TO '{(data / 'catalog.parquet').as_posix()}' (FORMAT parquet)"
    )
    (data / "export-broken.parquet").write_bytes(b"PAR1 truncated")
    return data


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo").resolve()
    data = build(out)
    result = analyze_sources(data, output_root=out, progress=print)
    print(result.run_dir / "report.html")
