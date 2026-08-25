# FILE: scripts/generate_data.py
# LIBRARY: no
# CONFIG: OUTPUT_PATH, NUM_TICKETS configurable via constants
# __main__: yes — run directly to generate data
# CALLER: developer / onboarding

import csv
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

OUTPUT_PATH = Path("data/raw/tickets.csv")
NUM_TICKETS = 500
RANDOM_SEED = 42

CATEGORIES = {
    "billing_issue": [
        "I was charged twice this month",
        "My invoice shows the wrong amount",
        "I need a refund for last month",
        "Why was my card charged after cancellation",
        "I cannot find my payment receipt",
        "The billing date changed without notice",
        "I was billed for a plan I did not select",
        "My subscription renewed without my approval",
        "The discount code was not applied to my invoice",
        "I cancelled my plan but still got charged",
        "There is an unknown charge on my statement",
        "I need an official invoice for tax purposes",
        "My payment method was declined but I was still charged",
        "I switched plans but was charged the old rate",
        "Can I get a prorated refund for unused days",
        "My annual billing was processed twice",
    ],
    "technical_bug": [
        "The app crashes when I upload a file",
        "Login page keeps redirecting in a loop",
        "Data export is producing empty files",
        "Dashboard takes more than 5 minutes to load",
        "API returning 500 error on all endpoints",
        "Notifications are not being delivered",
        "The search function returns no results",
        "Images are not displaying in the interface",
        "My saved settings keep resetting after logout",
        "The integration with Slack stopped working",
        "CSV import fails with no error message shown",
        "The mobile app freezes on the home screen",
        "Emails sent from the platform never arrive",
        "Charts on the analytics page are not rendering",
        "The browser extension stopped working after update",
        "Webhook events are not being received",
    ],
    "feature_request": [
        "Can you add dark mode to the dashboard",
        "I would like bulk export functionality",
        "Please add two-factor authentication",
        "Can we get a mobile app version",
        "Would love keyboard shortcuts for navigation",
        "Need the ability to export reports as PDF",
        "Please allow custom branding on client-facing pages",
        "I want to schedule automated weekly reports",
        "Add the ability to filter by date range on all views",
        "We need role-based access control for our team",
        "Please support Zapier or Make integration",
        "I would like an activity log to track team changes",
        "Add a comment feature to tasks and records",
        "We need a sandbox environment for testing",
        "Please support multiple languages in the UI",
        "Allow us to set custom notification rules per user",
    ],
    "account_access": [
        "I cannot log in to my account",
        "Forgot my password and reset email not arriving",
        "My account was locked after too many attempts",
        "Need to transfer account ownership to a colleague",
        "Two factor authentication is blocking my access",
        "I no longer have access to my old email address",
        "My SSO login stopped working after a company change",
        "I need to merge two accounts under one email",
        "A former employee still has admin access",
        "I was removed from the workspace by mistake",
        "Cannot accept the team invitation link",
        "My session keeps expiring every few minutes",
        "I need to change the email address on my account",
        "Google login is no longer linking to my account",
        "My account shows as suspended but I am still paying",
        "I lost access after my company changed its domain",
    ],
    "general_inquiry": [
        "What is included in the enterprise plan",
        "How do I invite team members",
        "Is there a free trial available",
        "What are your data retention policies",
        "Do you support SSO integration",
        "Where can I find the API documentation",
        "What is the difference between the pro and starter plans",
        "How do I delete my account permanently",
        "Is my data stored in the EU or US",
        "Can I use the platform for multiple clients",
        "What happens to my data if I downgrade my plan",
        "Do you offer nonprofit or student discounts",
        "How do I contact the sales team for a demo",
        "What is your uptime SLA for enterprise customers",
        "Can I self-host this platform on my own servers",
        "How long does onboarding typically take",
    ],
}

PRIORITIES = ["low", "medium", "high", "critical"]
PRIORITY_WEIGHTS = [0.4, 0.35, 0.2, 0.05]
CUSTOMER_TIERS = ["free", "starter", "pro", "enterprise"]
TIER_WEIGHTS = [0.5, 0.25, 0.15, 0.10]

NOISE_SUBJECTS = ["", "help", "???", "   ", "urgent!!!"]
NOISE_BODIES = ["", " ", "asdfghjkl", "x" * 5]


def generate_ticket(ticket_id: str, created_at: datetime, inject_noise: bool) -> dict:
    if inject_noise and random.random() < 0.06:
        return {
            "ticket_id": ticket_id,
            "created_at": created_at.isoformat(),
            "subject": random.choice(NOISE_SUBJECTS),
            "body": random.choice(NOISE_BODIES),
            "priority": random.choice(["low", "medium", "high", "critical", "UNKNOWN", ""]),
            "customer_tier": random.choice(["free", "starter", "pro", "enterprise", ""]),
            "category_label": "unknown",
        }

    category = random.choice(list(CATEGORIES.keys()))
    base_body = random.choice(CATEGORIES[category])
    suffixes = [
        "",
        " Please help as soon as possible.",
        " This is affecting my whole team.",
        " I have been waiting for a week.",
        " This started happening yesterday.",
    ]
    body = base_body + random.choice(suffixes)

    subject_words = base_body.split()[:6]
    subject = " ".join(subject_words).capitalize()

    return {
        "ticket_id": ticket_id,
        "created_at": created_at.isoformat(),
        "subject": subject,
        "body": body,
        "priority": random.choices(PRIORITIES, weights=PRIORITY_WEIGHTS)[0],
        "customer_tier": random.choices(CUSTOMER_TIERS, weights=TIER_WEIGHTS)[0],
        "category_label": category,
    }


def generate_dataset(num_tickets: int, output_path: Path, seed: int) -> None:
    random.seed(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    base_time = datetime.now() - timedelta(days=30)
    tickets = []

    for i in range(num_tickets):
        ticket_id = f"TKT-{str(uuid.uuid4())[:8].upper()}"
        created_at = base_time + timedelta(
            minutes=random.randint(0, 43200)
        )
        tickets.append(generate_ticket(ticket_id, created_at, inject_noise=True))

    tickets.sort(key=lambda x: x["created_at"])

    fieldnames = ["ticket_id", "created_at", "subject", "body", "priority", "customer_tier", "category_label"]
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(tickets)

    noise_count = sum(1 for t in tickets if t["category_label"] == "unknown")
    print(f"Generated {num_tickets} tickets -> {output_path}")
    print(f"Clean tickets : {num_tickets - noise_count}")
    print(f"Noisy tickets : {noise_count}")
    print(f"Categories    : {', '.join(CATEGORIES.keys())}")


if __name__ == "__main__":
    generate_dataset(NUM_TICKETS, OUTPUT_PATH, RANDOM_SEED)