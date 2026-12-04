"""PLT-TOOL-014: trace timeline (no server, no LLM)."""

from scripts import trace_chat

TRACE = {"query": "Book <b>dental</b>", "seconds": 10.0, "events": [
    {"t": 2.0, "type": "AGENT", "chain": "hearth_assistant", "text": "Invoking", "structure": None},
    {"t": 9.0, "type": "AGENT", "chain": "hearth_assistant > booking_partner_call", "text": "",
     "structure": {"tool_end": True}},
    {"t": 10.0, "type": "AI", "chain": "hearth_assistant", "text": "Done", "structure": None},
]}


def test_plt_tool_014_gaps_charged_to_the_chain_that_ends_them():
    rows = trace_chat.summarise(TRACE)
    assert [r["gap"] for r in rows] == [2.0, 7.0, 1.0]
    assert rows[1]["chain"].endswith("booking_partner_call")


def test_plt_tool_014_chain_from_origin():
    message = {"origin": [{"tool": "hearth_assistant"}, {"tool": "appointments_agent"}]}
    assert trace_chat.chain(message) == "hearth_assistant > appointments_agent"
    assert trace_chat.chain({}) == "?"


def test_plt_tool_014_html_escapes_and_ranks_chains():
    page = trace_chat.render_html(TRACE)
    assert "<b>dental</b>" not in page and "&lt;b&gt;dental&lt;/b&gt;" in page
    assert page.index("booking_partner_call</td><td class=num>7.0") < page.index("hearth_assistant</td><td class=num>3.0")
