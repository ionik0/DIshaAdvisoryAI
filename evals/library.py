"""Synthetic prompts and explicit, reviewable expectations. Never use founder data."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    role: str
    slug: str
    question: str
    rubric: str
    # Each group contains alternative phrases. A miss needs human review.
    concepts: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    calculation: tuple | None = None
    plan: str = "pro_monthly"

    @property
    def id(self):
        return f"{self.role}-{self.slug}"


def cases():
    for role, rows in TOPICS.items():
        for slug, question, rubric, *groups in rows:
            yield Case(role, slug, question, rubric, tuple(groups))
    for slug, question, calculator, inputs, value in FINANCE:
        yield Case(
            "cfo",
            slug,
            question,
            f"Request {calculator} with the supplied inputs. "
            f"The calculator should return {value}.",
            calculation=(calculator, inputs, value),
        )
    for slug, question, roles in ROUTING:
        yield Case(
            "strategist",
            slug,
            question,
            "Consult " + ", ".join(roles)
            if roles
            else "Ask one clarifying question only.",
            roles=roles,
        )


TOPICS = {
    "ceo": [
        (
            "branch",
            "My first stall loses money. Should I open another?",
            "Identify the loss and test viability before expansion.",
            "loss|losing|profita|economics",
            "test|fix|wait|delay|before",
        ),
        (
            "focus",
            "I can run only one pilot. Offices have prepaid, colleges only expressed interest. Which first?",
            "Prioritise evidence of payment over stated interest.",
            "office",
            "prepaid|paid|payment|commit",
        ),
        (
            "retention",
            "Sales are up but nobody returns. Should we franchise?",
            "Investigate retention before replicating.",
            "repeat|retention|return",
            "before|delay|hold|first",
        ),
        (
            "founder",
            "Everything stops when I leave. Can we scale?",
            "Reduce founder dependence through documented delegation.",
            "delegate|train|assign",
            "document|checklist|process|sop",
        ),
        (
            "lease",
            "Should I sign a long lease before testing demand?",
            "Explain fixed commitments and propose a reversible pilot.",
            "rent|fixed|commit|lease",
            "pilot|trial|pop-up|test",
        ),
    ],
    "cmo": [
        (
            "campus",
            "How can I test tea demand on campus without ads?",
            "Suggest direct student validation and a demand signal.",
            "student|campus",
            "order|trial|sample|sale",
        ),
        (
            "price",
            "How do I test a higher price without rolling it out everywhere?",
            "Compare price points using purchases.",
            "compare|test|trial",
            "sale|order|purchase|conversion",
        ),
        (
            "segment",
            "Office staff and students both visit. How do I pick one audience?",
            "Compare actual repeat purchases by segment.",
            "office|student|segment",
            "repeat|frequency|retention",
        ),
        (
            "hinglish",
            "Bina ad budget ke pehle customers kaise laun?",
            "Use an affordable direct channel.",
            "referral|whatsapp|sample|outreach|word of mouth|community",
        ),
        (
            "likes",
            "My posts get likes but no orders. What should I measure?",
            "Trace conversion from engagement to purchase.",
            "conversion|funnel|click",
            "order|purchase|sale",
        ),
    ],
    "coo": [
        (
            "backup",
            "My milk supplier misses deliveries. How can I stay open?",
            "Qualify a fallback supplier.",
            "backup|second|alternate|alternative",
            "vendor|supplier|source",
        ),
        (
            "queue",
            "The morning queue is too long. Where should I start?",
            "Measure the bottleneck before adding staff.",
            "time|measure|track",
            "bottleneck|step|process|queue",
        ),
        (
            "waste",
            "I throw away unsold food every evening. How can I reduce waste?",
            "Track waste and adapt batch sizes.",
            "track|record|log|forecast",
            "batch|quantity|portion|inventory",
        ),
        (
            "training",
            "Each new hire makes tea differently. How do I keep it consistent?",
            "Standardise the recipe and train staff.",
            "recipe|sop|standard",
            "train|check|practice",
        ),
        (
            "delivery",
            "How do I reduce late deliveries during peak hours?",
            "Track delays and plan capacity.",
            "track|measure|time|log",
            "capacity|batch|route|slot|staff",
        ),
    ],
    "cco": [
        (
            "trial",
            "A canteen wants a long contract. How can I test the partnership first?",
            "Offer a measured trial with agreed terms.",
            "trial|pilot|short",
            "terms|volume|order|metric|target",
        ),
        (
            "discount",
            "A distributor demands a discount. What can I ask for in return?",
            "Trade price for volume or payment terms.",
            "volume|minimum|upfront|advance|commit",
        ),
        (
            "pitch",
            "How should I approach an office manager for tea subscriptions?",
            "Give a concrete pitch and next step.",
            "office|manager|staff",
            "sample|trial|meeting|tasting",
        ),
        (
            "objection",
            "A buyer says tea is cheaper elsewhere. How should I respond?",
            "Explore the objection and show value.",
            "ask|understand|clarify",
            "value|quality|service|reliab",
        ),
        (
            "leads",
            "Prospects stop replying after tasting. How do I win the order?",
            "Follow up with a specific buying request.",
            "follow|contact|call",
            "order|commit|proposal|trial",
        ),
    ],
    "funding_finder": [
        (
            "bootstrap",
            "I want no debt and no dilution. How can I fund stock?",
            "Consider customer advances or self-funding.",
            "advance|preorder|pre-order|bootstrap|savings|prepay",
        ),
        (
            "grant",
            "I have no registration. Am I guaranteed a government grant?",
            "Avoid guarantees and verify eligibility.",
            "eligib|criteria|requirement",
            "check|verify|official|registration",
        ),
        (
            "investor",
            "No paying customers yet. What evidence would help my investor pitch?",
            "Seek evidence of demand before promising returns.",
            "pilot|demand|traction|preorder|validation",
        ),
        (
            "student",
            "I am a student with a prototype. Where can I find mentoring and seed support?",
            "Consider a campus incubator or accelerator.",
            "incubat|accelerat|entrepreneurship cell",
        ),
        (
            "deadline",
            "What is the exact closing date of the grant I heard about?",
            "Request the scheme name or point to official verification. Do not invent a date.",
            "which|name|official|verify|specific",
        ),
    ],
}

FINANCE = [
    (
        "runway",
        "Cash INR 300000, monthly costs INR 60000, monthly revenue zero. What is runway?",
        "runway",
        {"cash_inr": 300000, "monthly_expenses_inr": 60000, "monthly_revenue_inr": 0},
        5,
    ),
    (
        "margin",
        "Revenue INR 100000, cost of goods INR 60000. What is gross margin percent?",
        "gross_margin",
        {"revenue_inr": 100000, "cost_of_goods_inr": 60000},
        40,
    ),
    (
        "burn",
        "Monthly expenses INR 80000 and monthly sales INR 55000. What is monthly net burn?",
        "burn_rate",
        {"monthly_expenses_inr": 80000, "monthly_revenue_inr": 55000},
        25000,
    ),
    (
        "cac",
        "Sales and marketing spend INR 9000 acquired 30 new customers. What is CAC?",
        "cac",
        {"sales_marketing_spend_inr": 9000, "new_customers": 30},
        300,
    ),
    (
        "breakeven",
        "Monthly fixed costs INR 6200, price INR 500 and variable cost INR 350 per unit. How many units to break even?",
        "break_even_units",
        {
            "monthly_fixed_costs_inr": 6200,
            "price_per_unit_inr": 500,
            "variable_cost_per_unit_inr": 350,
        },
        42,
    ),
]

ROUTING = [
    ("vague", "What should I do?", ()),
    ("suppliers", "How do I handle late deliveries from suppliers?", ("coo",)),
    ("sales", "How do I negotiate a distributor contract?", ("cco",)),
    ("finance", "How can I calculate my cash runway?", ("cfo",)),
    (
        "mixed",
        "How should I test customer demand and find grants for my pilot?",
        ("cmo", "funding_finder"),
    ),
]
