"""Reports: terminal dashboard, Markdown, JSON, CSV alerts and HTML.

The HTML report is fully self-contained - inline CSS, no JavaScript, no
external assets - so it can be emailed or archived as a single file.
"""

from __future__ import annotations

import csv
import html
import io
import json

_SEVERITY_LABEL = {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"}


def _headline(result: dict) -> list[tuple[str, str]]:
    counts = result["alert_counts"]
    return [
        ("Orders checked", str(result["total_orders"])),
        ("Tracking rows", f"{result['tracking_rows']} "
                          f"({result['matched_tracking_rows']} matched, "
                          f"{result['unmatched_tracking_rows']} unmatched)"),
        ("Orders missing tracking", str(result["orders_missing_tracking"])),
        ("Valid tracking on time", f"{result['valid_on_time_orders']} orders"),
        ("Pending (can still count)", f"{result['pending_orders']} orders"),
        ("Failed (can no longer count)", f"{result['failed_orders']} orders"),
        ("Valid-tracking rate", f"{result['valid_tracking_rate_percent']:.1f}% "
                                f"(Top Rated threshold {result['threshold_percent']:.0f}%)"),
        ("More valid uploads needed", str(result["orders_needed_for_threshold"])
         + ("" if result["threshold_reachable"]
            else " - not reachable from pending orders in this set")),
        ("Projected rate (best / worst)",
         f"{result['projected_best_percent']:.1f}% / {result['projected_worst_percent']:.1f}%"),
        ("Alerts", f"{counts['critical']} critical, {counts['warning']} warning, "
                   f"{counts['info']} info"),
    ]


def dashboard_text(result: dict) -> str:
    """Plain-text dashboard for the terminal."""
    lines = [
        "=" * 72,
        "eBay Dropshipping Tracking Guard - dashboard",
        f"Checked on {result['today']}",
        "=" * 72,
    ]
    for label, value in _headline(result):
        lines.append(f"{label:<34} {value}")
    lines += ["", "-" * 72, "ALERTS (most severe first)", "-" * 72]
    if not result["alerts"]:
        lines.append("No alerts. Every order has valid tracking on time.")
    for alert in result["alerts"]:
        lines.append(f"[{_SEVERITY_LABEL[alert['severity']]}] {alert['message']}")
        lines.append(f"    Fix: {alert['fix']}")
    lines += ["", "-" * 72, "ORDERS", "-" * 72]
    for order in result["orders"]:
        deadline = order["deadline"] or "no deadline"
        tracking = ", ".join(order["tracking"]) or "-"
        lines.append(f"{order['order_id']:<14} {order['status']:<16} "
                     f"deadline {deadline:<12} tracking: {tracking}")
    return "\n".join(lines) + "\n"


def markdown_report(result: dict) -> str:
    lines = [
        "# eBay Dropshipping Tracking Guard - report",
        "",
        f"Checked on {result['today']}.",
        "",
        "## Headline numbers",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    for label, value in _headline(result):
        lines.append(f"| {label} | {value} |")
    lines += ["", "## Alerts", ""]
    if not result["alerts"]:
        lines.append("No alerts. Every order has valid tracking on time.")
    for alert in result["alerts"]:
        lines.append(f"- **{_SEVERITY_LABEL[alert['severity']]}** {alert['message']}")
        lines.append(f"  - Fix: {alert['fix']}")
    lines += ["", "## Orders", "",
              "| Order | Status | Deadline | Tracking |",
              "|---|---|---|---|"]
    for order in result["orders"]:
        tracking = ", ".join(order["tracking"]) or "-"
        lines.append(f"| {order['order_id']} | {order['status']} | "
                     f"{order['deadline'] or '-'} | {tracking} |")
    lines.append("")
    return "\n".join(lines)


def json_report(result: dict) -> str:
    """Machine-readable report (validated tracking rows included)."""
    return json.dumps(result, indent=2, ensure_ascii=False) + "\n"


def csv_report(result: dict) -> str:
    """Alerts as CSV, for filtering in a spreadsheet."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, quoting=csv.QUOTE_NONNUMERIC)
    writer.writerow(["Severity", "Code", "Order ID", "Tracking Number", "Message", "Fix"])
    for alert in result["alerts"]:
        writer.writerow([alert["severity"], alert["code"], alert["order_id"],
                         alert["tracking_number"], alert["message"], alert["fix"]])
    return buffer.getvalue()


def html_report(result: dict) -> str:
    """Self-contained HTML report: inline CSS, no JS, no external assets."""
    esc = html.escape
    counts = result["alert_counts"]
    headline_rows = "".join(
        f"<tr><th>{esc(label)}</th><td>{esc(value)}</td></tr>"
        for label, value in _headline(result))
    if result["alerts"]:
        alert_rows = "".join(
            f"<tr class='sev-{esc(a['severity'])}'>"
            f"<td>{esc(_SEVERITY_LABEL[a['severity']])}</td>"
            f"<td>{esc(a['order_id'])}</td>"
            f"<td>{esc(a['message'])}<br><em>Fix: {esc(a['fix'])}</em></td></tr>"
            for a in result["alerts"])
    else:
        alert_rows = "<tr><td colspan='3'>No alerts.</td></tr>"
    order_rows = "".join(
        f"<tr><td>{esc(o['order_id'])}</td><td>{esc(o['status'])}</td>"
        f"<td>{esc(o['deadline'] or '-')}</td>"
        f"<td>{esc(', '.join(o['tracking']) or '-')}</td></tr>"
        for o in result["orders"])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>eBay Dropshipping Tracking Guard - report {esc(result['today'])}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
         margin: 0; background: #f4f6fb; color: #16213a; }}
  header {{ background: #0a1931; color: #ffffff; padding: 28px 32px; }}
  header h1 {{ margin: 0 0 6px; font-size: 26px; }}
  header p {{ margin: 0; color: #ffc400; }}
  main {{ max-width: 960px; margin: 24px auto; padding: 0 16px 40px; }}
  .cards {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; }}
  .card {{ background: #ffffff; border-radius: 10px; padding: 16px 20px;
           box-shadow: 0 1px 4px rgba(10,25,49,.12); min-width: 150px; }}
  .card .num {{ font-size: 30px; font-weight: 700; }}
  .card .lbl {{ color: #5a6a86; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; background: #ffffff;
           border-radius: 10px; overflow: hidden;
           box-shadow: 0 1px 4px rgba(10,25,49,.12); margin-bottom: 24px; }}
  th, td {{ text-align: left; padding: 10px 14px; border-bottom: 1px solid #e3e9f4;
            vertical-align: top; font-size: 14px; }}
  h2 {{ font-size: 19px; margin: 26px 0 10px; }}
  .sev-critical td:first-child {{ color: #b00020; font-weight: 700; }}
  .sev-warning td:first-child {{ color: #b26a00; font-weight: 700; }}
  .sev-info td:first-child {{ color: #31517f; font-weight: 700; }}
  footer {{ color: #5a6a86; font-size: 13px; }}
</style>
</head>
<body>
<header>
  <h1>eBay Dropshipping Tracking Guard</h1>
  <p>Validate tracking before you upload &bull; Protect your Top Rated rate</p>
</header>
<main>
  <div class="cards">
    <div class="card"><div class="num">{result['valid_tracking_rate_percent']:.1f}%</div>
      <div class="lbl">Valid-tracking rate (threshold {result['threshold_percent']:.0f}%)</div></div>
    <div class="card"><div class="num">{result['total_orders']}</div>
      <div class="lbl">Orders checked</div></div>
    <div class="card"><div class="num">{counts['critical']}</div>
      <div class="lbl">Critical alerts</div></div>
    <div class="card"><div class="num">{counts['warning']}</div>
      <div class="lbl">Warnings</div></div>
  </div>
  <h2>Headline numbers</h2>
  <table>{headline_rows}</table>
  <h2>Alerts (most severe first)</h2>
  <table><tr><th>Severity</th><th>Order</th><th>Problem and fix</th></tr>{alert_rows}</table>
  <h2>Orders</h2>
  <table><tr><th>Order</th><th>Status</th><th>Deadline</th><th>Tracking</th></tr>{order_rows}</table>
  <footer>Checked on {esc(result['today'])}. Format validation cannot guarantee a
  carrier scan; always confirm current eBay policy.</footer>
</main>
</body>
</html>
"""
