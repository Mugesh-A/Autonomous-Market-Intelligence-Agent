"""Create a fictional, dated market snapshot using only the standard library."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import KB

# Slug, title, topic, observation and two outward edges.
ROWS = [
    ("chip-lane", "Semiconductor supply lane", "semiconductors",
     "Kaohsiung assembly plants ship packaged chips to Rotterdam via Singapore. Port congestion threatens a weekly connection. Each missed sailing adds seven days.", "singapore", "air-bridge"),
    ("singapore", "Singapore berth queue", "port delays",
     "Transshipment dwell rose from two days to five. Two feeder arrivals missed the Wednesday Europe connection.", "feeder", "cape"),
    ("feeder", "Taiwan feeder advisory", "carrier alerts",
     "The Monday Kaohsiung feeder now arrives after the mainline cutoff. The carrier offered an earlier Friday loading window.", "chip-lane", "booking"),
    ("cape", "Red Sea service diversion", "Red Sea routes",
     "The carrier routed its Asia-Europe string around the Cape of Good Hope. The revised rotation adds nine sea days before Rotterdam.", "bunker", "rotterdam"),
    ("rotterdam", "Rotterdam discharge delay", "port delays",
     "Delayed arrivals bunched into a single weekend. Import pickups now require terminal slots booked 48 hours ahead.", "rail", "inventory"),
    ("rail", "Rhine rail allocation", "inland capacity",
     "Two extra rail departures serve inland electronics hubs, subject to confirmed discharge and a sealed container.", "rotterdam", "booking"),
    ("spot", "Asia-Europe rate sheet", "freight rates",
     "The illustrative spot quote rose from USD 2650 to USD 3100 per forty-foot container. The bunker adjustment is billed separately.", "bunker", "booking"),
    ("bunker", "Diversion fuel adjustment", "freight rates",
     "The carrier added USD 180 per container on Cape voyages for this booking cycle.", "spot", "cape"),
    ("booking", "Carrier allocation bulletin", "carrier alerts",
     "Protected allocations require a firm booking ten days before loading. Unconfirmed cargo rolls to the next available sailing.", "feeder", "spot"),
    ("air-bridge", "Priority wafer air bridge", "semiconductors",
     "The forwarder can move two urgent pallets per day via Taipei air freight. Reserve capacity for line-stop parts.", "inventory", "chip-lane"),
    ("inventory", "Assembly buffer review", "inventory",
     "The destination plant holds six days of critical controller inventory. A missed weekly sailing exceeds that buffer by one day.", "chip-lane", "rail"),
    ("red-sea", "Red Sea route watch", "Red Sea routes",
     "The weekly planning note assumes Cape routing until the carrier publishes a revised rotation. Recheck each booking confirmation.", "cape", "booking"),
]


def main():
    KB.mkdir(exist_ok=True)
    titles = {slug: title for slug, title, *_ in ROWS}
    for slug, title, topic, body, *edges in ROWS:
        if slug == "cape":
            edges.append("red-sea")
        links = "\n".join(f"- [{titles[e]}](demo-{e}.md)" for e in edges)
        doc = (f'---\nsource_url: "https://example.invalid/{slug}"\n'
               f'scraped_at: "2025-03-03T09:00:00Z"\ntopic: "{topic}"\n'
               f'synthetic: true\n---\n# {title}\n\n{body}\n\n## Related\n{links}\n')
        (KB / f"demo-{slug}.md").write_text(doc, encoding="utf-8")
    print(f"Generated {len(ROWS)} synthetic reports in {KB}")


if __name__ == "__main__":
    main()
