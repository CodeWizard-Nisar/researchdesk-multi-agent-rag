"""HR, customer and IT policies: 16 documents."""

from datetime import date
from textwrap import dedent

from .company import (
    COMPANY,
    REFUND_V1_EFFECTIVE,
    REFUND_V1_RESTOCKING_FEE_PCT,
    REFUND_V1_WINDOW_DAYS,
    REFUND_V2_EFFECTIVE,
    SUPPORT_EMAIL,
    TIERS,
    TIERS_BY_NAME,
)
from .documents import Doc


def _md(text: str, **blocks: str) -> str:
    """Dedent a body, then swap [[NAME]] placeholder lines for multi-line blocks such as tables."""
    out = dedent(text).strip() + "\n"
    for name, block in blocks.items():
        out = out.replace(f"[[{name}]]", block)
    return out


def _tier_table(columns: list[tuple[str, str]]) -> str:
    """A markdown table with one row per support tier. columns: (header, Tier attribute)."""
    head = "| Tier | " + " | ".join(h for h, _ in columns) + " |"
    rule = "|---" * (len(columns) + 1) + "|"
    rows = []
    for t in TIERS:
        cells = []
        for _, attr in columns:
            value = getattr(t, attr)
            cells.append(", ".join(value) if isinstance(value, tuple) else str(value))
        rows.append(f"| {t.name} | " + " | ".join(cells) + " |")
    return "\n".join([head, rule, *rows])


def hr_policies() -> list[Doc]:
    return [
        Doc(
            id="hr-leave-policy",
            title="Leave Policy",
            department="hr",
            doc_type="policy",
            effective_date=date(2026, 1, 1),
            version="3.1",
            confidentiality="internal",
            body=_md(f"""
                This policy covers paid and unpaid leave for all permanent {COMPANY} employees. Contractors follow the terms of their contract.

                ## Annual leave

                Full-time employees get 22 working days of paid annual leave a year, plus public holidays. Part-time employees get the same entitlement pro rata. Leave builds up monthly from the first day of employment.

                Up to 5 unused days can be carried into the next year. Carried-over days must be used by 31 March or they are lost. Managers may approve a longer carry-over only when leave was cancelled because of business needs, and the approval must be recorded in the HR system.

                ## Requesting leave

                Request leave in the HR system at least two weeks ahead for absences of three days or more, and at least two working days ahead for shorter absences. Your manager should answer within three working days. A request that is not answered within five working days is escalated to the department head automatically.

                During the product launch freeze (two weeks before and one week after a major launch) leave for the launch team needs department head approval.

                ## Sick leave

                Employees get 10 days of paid sick leave a year. Tell your manager before 10:00 on the first day of absence. A doctor's note is needed for absences longer than three consecutive working days. Unused sick leave does not carry over.

                ## Parental and family leave

                Primary carers get 20 weeks of paid parental leave and secondary carers get 6 weeks, available within the first year after a birth or adoption. Employees can also take up to 5 days of paid compassionate leave for the death of a close family member, and 3 days of paid family care leave a year.

                ## Unpaid leave

                Unpaid leave of up to 3 months can be requested after one year of service. It needs approval from both the manager and HR, and benefits continue during the leave.
            """),
        ),
        Doc(
            id="hr-remote-work-policy",
            title="Remote and Hybrid Work Policy",
            department="hr",
            doc_type="policy",
            effective_date=date(2025, 9, 1),
            version="2.0",
            confidentiality="internal",
            body=_md("""
                Most roles at Halvora are hybrid. This policy explains who can work remotely, how often, and what the company provides.

                ## Who it applies to

                Office-based teams work from the office at least two days a week, with Tuesday as the shared team day. Warehouse, repair centre and lab roles are on site. Fully remote contracts are agreed at hiring and recorded in the employment contract.

                ## Working from abroad

                Employees may work from another country for up to 20 working days a year, after approval from HR. Longer stays need a tax and immigration review and are usually declined. Customer data must never be accessed from a country that is not on the approved list kept by IT.

                ## Equipment and allowance

                Remote and hybrid employees receive a laptop, a monitor and a headset. A one-off home office allowance of $300 is paid after the probation period, and a monthly internet allowance of $30 is paid with salary. Receipts are not needed for the internet allowance.

                ## Availability

                Core hours are 10:00 to 15:00 in your local time zone. Keep your calendar up to date and answer chat messages from your team within two hours during core hours.
            """),
        ),
        Doc(
            id="hr-expense-policy",
            title="Expense Policy",
            department="hr",
            doc_type="policy",
            effective_date=date(2026, 2, 1),
            version="2.2",
            confidentiality="internal",
            body=_md("""
                Halvora pays back reasonable costs that employees have while doing their work. This policy says what can be claimed and how.

                ## What you can claim

                You can claim business travel, client meals, training approved by your manager, and small equipment under $100. Alcohol is only covered at client meals, up to $25 per person. Personal items, fines and upgrades to first class are never covered.

                ## Limits

                Meals while travelling are covered up to $60 a day. Client meals are covered up to $80 per person, including tax and tip. Any single expense above $500 needs approval from your manager before you spend it.

                ## How to claim

                Submit claims in the expense tool within 30 days, with an itemised receipt for anything above $25. Claims are approved by your manager and paid with the next salary run. Claims submitted more than 90 days late are not paid.

                ## Company cards

                Employees who travel more than six times a year can ask for a company card. Card statements must be reconciled in the expense tool by the 5th of each month.
            """),
        ),
        Doc(
            id="hr-travel-policy",
            title="Business Travel Policy",
            department="hr",
            doc_type="policy",
            effective_date=date(2025, 11, 15),
            version="1.4",
            confidentiality="internal",
            body=_md("""
                This policy covers booking and paying for business travel. The expense policy covers claims after the trip.

                ## Booking

                Book all flights and hotels through the company travel portal at least 14 days ahead where you can. Bookings made outside the portal are only paid back if they cost less than the portal price.

                ## Flights

                Economy class is standard. Premium economy is allowed for flights longer than 6 hours. Business class needs approval from a vice president and is only allowed for flights longer than 10 hours.

                ## Hotels

                Hotels are covered up to $180 a night, or $250 a night in high-cost cities listed in the portal. Shared rooms are never required.

                ## Safety

                Register every international trip in the portal so the travel safety team can reach you. If you are affected by an emergency, call the 24-hour travel assistance line printed on your company card.
            """),
        ),
        Doc(
            id="hr-code-of-conduct",
            title="Code of Conduct",
            department="hr",
            doc_type="policy",
            effective_date=date(2025, 1, 15),
            version="1.0",
            confidentiality="public",
            body=_md("""
                Halvora's code of conduct applies to every employee, contractor and board member. It describes how we treat each other, our customers and our partners.

                ## Respect at work

                We do not tolerate harassment, discrimination or bullying of any kind. Disagreements are handled privately and with respect. Managers are responsible for stopping inappropriate behaviour as soon as they see it.

                ## Customer trust

                Customer data is used only to provide and support our products. Employees access customer records only when a support case or a legal duty needs it, and every access is logged. Selling or sharing customer data for advertising is forbidden.

                ## Gifts and conflicts of interest

                Gifts from suppliers or partners worth more than $50 must be declined or reported to HR. Employees must declare any financial interest in a supplier, competitor or customer.

                ## Speaking up

                Report concerns to your manager, HR, or the anonymous ethics line. Halvora protects anyone who reports a concern in good faith from retaliation.
            """),
        ),
        Doc(
            id="hr-onboarding-guide",
            title="New Employee Onboarding Guide",
            department="hr",
            doc_type="guide",
            effective_date=date(2026, 4, 1),
            version="1.2",
            confidentiality="internal",
            body=_md("""
                Welcome to Halvora. This guide walks you through your first 30 days.

                ## Before day one

                IT sends your laptop to your home address a week before you start. Your company account is activated at 08:00 on your first day; sign in with the temporary password sent to your personal email and set up multi-factor authentication straight away.

                ## Week one

                You meet your manager and your onboarding buddy on day one. Complete the security awareness course and the code of conduct course in the learning portal by the end of the first week. Support roles also shadow live chats for three days.

                ## Days 8 to 30

                Agree your 30-60-90 day goals with your manager by day 10. Support agents take their first customer cases from day 10, with a senior agent reviewing every reply for two weeks.

                ## Probation

                Probation lasts three months. Your manager holds a check-in at the end of each month and a final review before probation ends.
            """),
        ),
        Doc(
            id="hr-performance-reviews",
            title="Performance Review Process",
            department="hr",
            doc_type="policy",
            effective_date=date(2025, 6, 1),
            version="1.1",
            confidentiality="internal",
            body=_md("""
                Halvora reviews performance twice a year, in June and December.

                ## Review cycle

                Each review has a self-assessment, feedback from two peers chosen with your manager, and a manager assessment. The cycle opens on the first working day of the month and closes after three weeks.

                ## Ratings

                Managers rate each employee as "exceeds", "meets" or "developing". A calibration meeting in each department checks that ratings are fair across teams before they are shared.

                ## Development plans

                Employees rated "developing" agree a written development plan with their manager, with a check-in every month for three months. Every employee can request up to $1,000 a year for training linked to their goals.
            """),
        ),
        Doc(
            id="hr-holiday-calendar-2026",
            title="Company Holiday Calendar 2026",
            department="hr",
            doc_type="guide",
            effective_date=date(2026, 1, 1),
            version="2026",
            confidentiality="internal",
            body=_md("""
                Halvora offices close on local public holidays. In addition, the whole company takes the following shared days off in 2026.

                ## Shared company days

                - Friday 3 April: spring wellbeing day
                - Friday 28 August: summer wellbeing day
                - Thursday 24 December to Friday 1 January: year-end shutdown

                ## Support coverage

                Customer support runs a reduced rota on shared company days and during the year-end shutdown. Pro and Enterprise SLA commitments still apply; Basic tier response times may be up to two working days longer. Agents on the rota get a day off in lieu for each day worked.
            """),
        ),
    ]


def customer_policies() -> list[Doc]:
    v2_rows = _tier_table(
        [("Refund window (days)", "refund_window_days"), ("Restocking fee for opened items (%)", "restocking_fee_pct")]
    )
    pro = TIERS_BY_NAME["Pro"]
    sla_rows = _tier_table(
        [
            ("First response (hours)", "first_response_hours"),
            ("Resolution target (hours)", "resolution_target_hours"),
            ("Channels", "channels"),
        ]
    )
    return [
        Doc(
            id="refund-policy-v1",
            title="Refund and Returns Policy",
            department="customer_support",
            doc_type="policy",
            effective_date=REFUND_V1_EFFECTIVE,
            version="1.0",
            confidentiality="public",
            family="refund-policy",
            body=_md(f"""
                This policy explains how customers can return {COMPANY} products bought from halvora.example or our official marketplace stores.

                ## Refund window

                Customers can return any product within {REFUND_V1_WINDOW_DAYS} days of delivery for a full refund to the original payment method. The window is the same for every customer.

                ## Condition of returned items

                Unopened items are refunded in full. Opened items in working condition are refunded minus a {REFUND_V1_RESTOCKING_FEE_PCT}% restocking fee. Items damaged by the customer are not refunded but may be repaired under the warranty policy.

                ## How to start a return

                Customers start a return in the Halvora app or by emailing {SUPPORT_EMAIL} with the order number. We email a prepaid return label within one working day. Refunds are issued within 10 working days of the item arriving at our returns centre.

                ## Exceptions

                Gift cards, Pro subscriptions after the first 7 days, and items bought from other retailers are not covered by this policy.
            """),
        ),
        Doc(
            id="refund-policy-v2",
            title="Refund and Returns Policy",
            department="customer_support",
            doc_type="policy",
            effective_date=REFUND_V2_EFFECTIVE,
            version="2.0",
            confidentiality="public",
            family="refund-policy",
            body=_md(
                f"""
                This policy replaces version 1.0 for all orders delivered on or after {REFUND_V2_EFFECTIVE:%d %B %Y}. Orders delivered before that date keep the terms of version 1.0.

                ## Refund window by support tier

                The refund window now depends on the customer's support tier at the time of delivery. The window starts on the delivery date.

                [[REFUND_TABLE]]

                For example, a {pro.name} customer can return a product up to {pro.refund_window_days} days after delivery and gets a full refund even if the item was opened.

                ## Condition of returned items

                Unopened items are always refunded in full. Opened items in working condition are refunded minus the restocking fee in the table above. Items damaged by the customer are not refunded but may be repaired under the warranty policy.

                ## How to start a return

                Customers start a return in the Halvora app or by emailing {SUPPORT_EMAIL} with the order number. We email a prepaid return label within one working day. Refunds are issued within 5 working days of the item arriving at our returns centre, down from 10 days in version 1.0.

                ## Exceptions

                Gift cards, Pro subscriptions after the first 7 days, and items bought from other retailers are not covered. Enterprise customers with a signed contract follow the return terms in their contract if those are more generous.
            """,
                REFUND_TABLE=v2_rows,
            ),
        ),
        Doc(
            id="warranty-policy",
            title="Limited Warranty",
            department="legal",
            doc_type="policy",
            effective_date=date(2026, 1, 15),
            version="2.1",
            confidentiality="public",
            body=_md(f"""
                {COMPANY} products come with a limited warranty against defects in materials and workmanship under normal use.

                ## Warranty period

                The warranty period is listed on each product's specification sheet and is 12 or 24 months from the delivery date. Pro subscribers get an extra 12 months on every product registered to their account. Batteries in robot vacuums are covered for 6 months.

                ## What is covered

                Hardware faults that appear under normal use, including failed buttons, sensors, motors, and charging problems not caused by third-party chargers. We repair the product, replace it with a new or refurbished unit of the same model, or refund the purchase price if neither is possible.

                ## What is not covered

                Accidental damage, water damage beyond the product's weather rating, normal wear of consumable parts such as filters, brushes and dust bags, and products modified or opened by anyone other than an authorised repair centre.

                ## Making a claim

                Customers make a claim in the Halvora app or at {SUPPORT_EMAIL} with the order number and a short description or video of the fault. Support may ask the customer to try troubleshooting steps first.
            """),
        ),
        Doc(
            id="shipping-and-delivery-policy",
            title="Shipping and Delivery Policy",
            department="customer_support",
            doc_type="policy",
            effective_date=date(2026, 3, 1),
            version="1.3",
            confidentiality="public",
            body=_md("""
                This policy covers how Halvora ships orders and what happens when a delivery goes wrong.

                ## Delivery times

                Standard delivery takes 3 to 5 working days and is free on orders over $50. Express delivery takes 1 to 2 working days and costs $12. Orders placed before 14:00 on a working day leave the warehouse the same day.

                ## Tracking

                Customers receive a tracking link by email when the order ships. The order status in the Halvora app moves from "processing" to "shipped" to "delivered".

                ## Late or lost parcels

                If a parcel has not arrived 5 working days after the latest estimated date, support opens a carrier investigation. If the carrier confirms the parcel is lost, or the investigation takes longer than 7 working days, we send a replacement or a full refund, whichever the customer prefers.

                ## Damaged deliveries

                Customers should report visible damage within 48 hours of delivery with photos of the box and the product. We send a replacement without asking for the damaged item back.
            """),
        ),
        Doc(
            id="privacy-and-data-retention",
            title="Privacy and Data Retention Policy",
            department="legal",
            doc_type="policy",
            effective_date=date(2026, 5, 1),
            version="2.0",
            confidentiality="public",
            body=_md("""
                This policy explains what data Halvora devices and apps collect, how long we keep it and how customers can delete it.

                ## What we collect

                Account details, order history, device settings and diagnostic logs. Sentry cameras and doorbells store video only when recording is enabled by the customer. Voice requests to the Aura speaker are processed and deleted after 30 days unless the customer opts in to keep them.

                ## Retention

                Video clips in the cloud are kept for 30 days on the Pro plan, then deleted. Diagnostic logs are kept for 90 days. Order records are kept for 7 years to meet tax law.

                ## Deleting data

                Customers can delete individual clips at any time in the app. A full account deletion request is completed within 30 days and confirmed by email. Order records needed for tax law are kept but separated from the deleted account.

                ## Sharing

                We never sell personal data. We share data only with service providers that process it on our behalf, under contract, and with authorities when the law requires it.
            """),
        ),
        Doc(
            id="price-match-policy",
            title="Price Match Promise",
            department="customer_support",
            doc_type="policy",
            effective_date=date(2025, 11, 1),
            version="1.0",
            confidentiality="public",
            body=_md("""
                If a customer finds a lower price for the same new Halvora product, we match it.

                ## Eligible prices

                The lower price must be from an authorised Halvora retailer, for the same model and colour, in stock, and available to the public. Marketplace sellers that are not authorised, refurbished items, bundles and member-only prices are not eligible.

                ## Within 14 days of purchase

                Customers who find a lower price within 14 days of their purchase get the difference back to the original payment method. Each order can be price matched once.

                ## Our own sales

                If Halvora lowers its own price within 14 days of a customer's purchase, the customer gets the difference back automatically within 5 working days.
            """),
        ),
        Doc(
            id="support-tiers-overview",
            title="Support Tiers and Service Levels",
            department="customer_support",
            doc_type="guide",
            effective_date=REFUND_V2_EFFECTIVE,
            version="2.0",
            confidentiality="public",
            body=_md(
                f"""
                {COMPANY} offers three support tiers. A customer's tier decides how fast we answer, which channels they can use, and their refund window under the current refund policy.

                ## Tiers

                - **Basic:** {TIERS_BY_NAME["Basic"].description}
                - **Pro:** {TIERS_BY_NAME["Pro"].description}
                - **Enterprise:** {TIERS_BY_NAME["Enterprise"].description}

                ## Standard service levels

                [[SLA_TABLE]]

                Enterprise contracts may set faster targets than this table. The SLA service in the support console always shows the targets that apply to a specific customer, and it wins over this table.

                ## Out of hours

                Pro phone support is open 08:00 to 20:00 every day. Enterprise customers have a 24-hour line for outages that affect more than 10 devices.
            """,
                SLA_TABLE=sla_rows,
            ),
        ),
    ]


def it_policies() -> list[Doc]:
    return [
        Doc(
            id="it-security-policy",
            title="Information Security Policy",
            department="it",
            doc_type="policy",
            effective_date=date(2026, 2, 15),
            version="1.5",
            confidentiality="internal",
            body=_md("""
                This policy sets the minimum security rules for everyone who uses Halvora systems.

                ## Accounts and passwords

                Multi-factor authentication is required on every company account. Passwords must be at least 14 characters and stored in the company password manager. Never share an account, including with IT staff.

                ## Devices

                Company laptops must have disk encryption, automatic updates and the endpoint protection agent turned on. Lost or stolen devices must be reported to IT within one hour so they can be wiped remotely.

                ## Customer data

                Customer data stays in approved systems: the support console, the CRM and the data warehouse. Do not copy customer data into spreadsheets, personal email or AI tools that are not on IT's approved list.

                ## Reporting incidents

                Report suspected phishing, malware or data leaks to the security team straight away through the "Report a security issue" form. You will not be blamed for reporting a mistake quickly.
            """),
        ),
    ]


def all_policies() -> list[Doc]:
    return [*hr_policies(), *customer_policies(), *it_policies()]
