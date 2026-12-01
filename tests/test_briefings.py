"""Transfer summaries are matched to calls by number, else by timing, and expire."""

from crossline.briefings import BriefingStore, briefing_from_webhook


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_matches_by_caller_number_first():
    store = BriefingStore()
    store.put("for someone else", "+911")
    store.put("for this caller", "+912")
    assert store.take("+912") == "for this caller"


def test_falls_back_to_the_latest_fresh_summary():
    store = BriefingStore()
    store.put("older")
    store.put("newer")
    assert store.take("+99") == "newer"
    assert store.take("+99") == "older"
    assert store.take("+99") is None


def test_old_summaries_expire():
    clock = Clock()
    store = BriefingStore(max_age_s=120, clock=clock)
    store.put("stale")
    clock.now = 121
    assert store.take() is None


def test_builds_text_from_reason_and_summary():
    text, caller = briefing_from_webhook(
        {"reason": "order not delivered", "summary": "Caller ordered 10 days ago."}
    )
    assert text == "Reason: order not delivered. Caller ordered 10 days ago."
    assert caller is None
    assert briefing_from_webhook({}) == (None, None)


def test_reads_bolnas_real_webhook_shape():
    # Shape seen on a real Bolna transfer: the whole execution record, Telugu text.
    body = {
        "reason": "కస్టమర్ అసంతృప్తి వ్యక్తం చేశారు.",
        "summary": "ముజీబ్ గారు తన ఆర్డర్ ఆలస్యంగా రావడం గురించి ఫిర్యాదు చేశారు.",
        "user_number": "+916302138327",
        "transfer_to": "+14722389244",
        "telephony_data": {"provider": "vobiz"},
    }
    text, caller = briefing_from_webhook(body)
    assert caller == "+916302138327"
    assert ".." not in text and text.startswith("Reason: కస్టమర్")
