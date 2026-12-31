"""Support playbooks for agents: 8 internal documents."""

from datetime import date
from textwrap import dedent

from .company import REFUND_V2_EFFECTIVE, SUPPORT_EMAIL
from .documents import Doc


def _md(text: str) -> str:
    return dedent(text).strip() + "\n"


def _playbook(id: str, title: str, effective: date, version: str, body: str) -> Doc:
    return Doc(
        id=id,
        title=title,
        department="customer_support",
        doc_type="playbook",
        effective_date=effective,
        version=version,
        confidentiality="internal",
        body=_md(body),
    )


def playbooks() -> list[Doc]:
    return [
        _playbook(
            "playbook-refund-requests",
            "Playbook: Handling Refund Requests",
            date(2026, 7, 1),
            "2.0",
            f"""
            Use this playbook when a customer asks to return a product or get their money back.

            ## Check the facts first

            1. Find the order in the support console and note the **delivery date**, not the order date.
            2. Look up the customer's **support tier** with the customer service. The tier on the day of delivery is the one that counts.
            3. Orders delivered on or after {REFUND_V2_EFFECTIVE:%d %B %Y} follow refund policy 2.0. Older orders follow policy 1.0. Never quote the old 14-day rule to a Pro or Enterprise customer whose order falls under 2.0.

            ## Inside the window

            Approve the return in the console. The customer gets a prepaid label by email. Tell the customer whether a restocking fee applies, using the table in the current refund policy.

            ## Outside the window

            Explain the policy kindly and offer a warranty repair if the product is faulty. Team leads may approve one goodwill exception per customer per year, up to 7 days past the window. Record the reason in the case.

            ## Refund timing

            Tell the customer refunds are issued within 5 working days of the item reaching the returns centre, and that their bank may take a few more days.
            """,
        ),
        _playbook(
            "playbook-warranty-claims",
            "Playbook: Warranty Claims",
            date(2026, 1, 15),
            "1.3",
            """
            Use this playbook when a product stops working and the customer wants a repair or replacement.

            ## Confirm the warranty

            Check the delivery date and the product's warranty period on its specification sheet. Add 12 months if the device is registered to a Pro subscriber. Robot vacuum batteries are covered for 6 months only.

            ## Troubleshoot before replacing

            Ask for a short video of the fault. Walk the customer through a restart and a firmware check. Many "dead" devices are offline, not broken; see the device offline playbook.

            ## Approve the claim

            If troubleshooting fails, approve a replacement in the console. Send an advance replacement (we ship first, the customer returns the faulty unit within 14 days) to Pro and Enterprise customers. Basic customers send the faulty unit first.

            ## Not covered

            For accidental or water damage, offer the paid repair service at a 30% discount on the list price of the product.
            """,
        ),
        _playbook(
            "playbook-escalation",
            "Playbook: Escalating a Case",
            date(2025, 10, 1),
            "1.1",
            """
            Escalate a case when you cannot solve it within your authority or within the customer's SLA.

            ## When to escalate

            - The SLA resolution target will be missed in the next 4 hours.
            - The customer reports a safety issue such as overheating, smoke or a lock that will not open.
            - A refund or credit above $500 is needed.
            - The customer mentions legal action or the media.

            ## How to escalate

            Use **Escalate** in the console and choose the reason. Safety issues go straight to the product safety team and the customer gets a call within 1 hour, whatever their tier. Write a three-line summary: the problem, what you tried, what the customer wants.

            ## After escalating

            Stay the owner of the case. Tell the customer who is now involved and when they will hear back. Update the customer at least once a day until the case is closed.
            """,
        ),
        _playbook(
            "playbook-order-delays",
            "Playbook: Late and Missing Orders",
            date(2026, 3, 1),
            "1.2",
            """
            Use this playbook when an order has not arrived when the customer expected it.

            ## Check the order status

            Look up the order with the order service. The status is one of processing, shipped, delivered, delayed or cancelled. Read the carrier events, not only the status.

            ## Processing for more than 2 working days

            Check stock in the console. If the item is back-ordered, tell the customer the new date and offer to cancel with a full refund.

            ## Shipped but late

            If the parcel is less than 5 working days past the latest estimate, share the tracking link and set a reminder to check again. After 5 working days, open a carrier investigation as the shipping policy describes.

            ## Marked delivered but not received

            Ask the customer to check with neighbours and around the property. If it is still missing after 48 hours, send a replacement for orders under $300. Orders of $300 or more need a team lead's approval.
            """,
        ),
        _playbook(
            "playbook-device-offline",
            "Playbook: Device Offline or Not Responding",
            date(2026, 6, 1),
            "2.1",
            """
            Most "broken device" contacts are devices that lost their network connection. Work through these steps before you approve a warranty claim.

            ## Basic checks

            1. Is the device powered? Check the light on the device.
            2. Has the Wi-Fi network name or password changed recently? If so, the device needs to be set up again.
            3. Is the device more than two rooms away from the router or the Hub Pro?

            ## Restart in order

            Restart the router first, then the Hub Pro if the customer has one, then the device. Wait two minutes between each step.

            ## Firmware

            Check the firmware version in the app against the latest release notes. Devices more than two versions behind may fail to connect after a hub update.

            ## Factory reset

            Only as a last step: a reset removes the device's history and automations. Tell the customer before they do it.
            """,
        ),
        _playbook(
            "playbook-enterprise-accounts",
            "Playbook: Enterprise Accounts",
            date(2026, 7, 1),
            "1.0",
            f"""
            Enterprise customers are businesses with 25 or more devices under contract. They have their own account manager and faster SLA targets.

            ## Recognise an Enterprise case

            The console shows an **Enterprise** badge and the account manager's name. Always check the SLA service for the targets in the customer's contract; some contracts are faster than the standard table.

            ## Outages

            If more than 10 devices are affected, treat the case as an outage: page the on-call engineer, tell the account manager, and send the customer an update every hour until it is fixed.

            ## Returns and credits

            Enterprise contracts may have return terms that are more generous than the public refund policy. Check the contract summary in the CRM before answering. Credits above $1,000 need the account manager's approval.

            ## Contact

            Enterprise customers can also reach the team at {SUPPORT_EMAIL} with "Enterprise" in the subject line; those emails are routed to the priority queue.
            """,
        ),
        _playbook(
            "playbook-difficult-conversations",
            "Playbook: Difficult Conversations",
            date(2025, 8, 15),
            "1.0",
            """
            Some customers are angry, upset or frightened. This playbook helps you keep the conversation calm and useful.

            ## Listen first

            Let the customer finish. Repeat the problem back in your own words so they know you understood. Apologise for the experience, even when the company did nothing wrong.

            ## Be clear about what you can do

            Say what you will do and when. Avoid promising things outside your authority; escalate instead. Never blame another team or the customer.

            ## Abusive behaviour

            If a customer is abusive, give one calm warning. If it continues, end the chat or call politely and note it in the case. Team leads review every ended conversation within one working day.

            ## Look after yourself

            Take a five-minute break after a hard conversation. Talk to your team lead if a case stays on your mind.
            """,
        ),
        _playbook(
            "playbook-data-deletion-requests",
            "Playbook: Data Access and Deletion Requests",
            date(2026, 5, 1),
            "1.1",
            """
            Customers have the right to see and delete their personal data. This playbook follows the privacy and data retention policy.

            ## Verify the customer

            Only accept requests from the email address on the account, or from a signed-in session in the app. Never act on a request from another address, even if the customer gives order details.

            ## Access requests

            Create a data export in the console. The customer gets a download link by email within 7 days. The link works for 14 days.

            ## Deletion requests

            Explain that deletion removes the account, devices, video clips and automations, and cannot be undone. Order records are kept for 7 years for tax law. Start the deletion in the console; it completes within 30 days and the customer gets a confirmation email.

            ## Requests from authorities

            Send any request from the police or a court to the legal team. Do not confirm or deny that an account exists.
            """,
        ),
    ]
