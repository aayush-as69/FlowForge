from app.integrations.email_templates import compose, footer


def test_compose_orders_greeting_details_action_and_footer():
    body = compose(greeting="Hello Ananya,", intro="Your order is confirmed.",
                   details=[("PO number", "PO-2026-00001"), ("Total", "₹1,00,000"), ("Tracking", None)],
                   action="Nothing more is needed.", org_name="Meridian Industries")
    assert body.index("Hello Ananya,") < body.index("Your order is confirmed.") < body.index("PO number:") < body.index("Nothing more")
    assert "₹1,00,000" in body and "Tracking" not in body  # empty values are left out
    assert "Meridian Industries via FlowForge" in body and "please do not reply" in body
    assert body.endswith("\n")


def test_compose_puts_the_action_link_on_its_own_line():
    body = compose(intro="Reset.", action="Choose a new password:", action_url="https://app.example/reset?token=abc")
    assert "Choose a new password:\nhttps://app.example/reset?token=abc" in body


def test_footer_without_org_name():
    assert footer().startswith("--\nFlowForge\n")
