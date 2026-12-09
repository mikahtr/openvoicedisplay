"""Proactivity core: expected helpfulness per (kind, context bucket) decides speak / show / skip."""

from custom_components.openvoicedisplay import proactive as p

KIND = "alarm_question"
FEATURES = {"start": "early", "category": "place", "alarm": "none"}
SPEAK, SKIP = 0.8, 0.1  # priors a module rule would give


def fresh() -> dict:
    return {"counts": {}, "never": []}


def record(d: dict, outcome: str, n: int = 1, features: dict | None = None) -> None:
    for _ in range(n):
        p.record(d, KIND, features or FEATURES, outcome)


def test_prior_reproduces_todays_decision() -> None:
    d = fresh()
    assert p.decide(d, KIND, FEATURES, SPEAK) == "speak"
    assert p.decide(d, KIND, FEATURES, SKIP) == "skip"


def test_declines_shift_speak_to_show_to_skip() -> None:
    d = fresh()
    seen = []
    for _ in range(8):
        record(d, "declined")
        seen.append(p.decide(d, KIND, FEATURES, SPEAK))
    assert seen[0] == "speak"
    assert "show" in seen
    assert seen[-1] == "skip"
    assert seen == sorted(seen, key=["speak", "show", "skip"].index)


def test_acted_shifts_back_up() -> None:
    d = fresh()
    record(d, "declined", 8)
    assert p.decide(d, KIND, FEATURES, SPEAK) == "skip"
    record(d, "acted", 4)
    assert p.decide(d, KIND, FEATURES, SPEAK) == "show"
    record(d, "acted", 12)
    assert p.decide(d, KIND, FEATURES, SPEAK) == "speak"


def test_ignored_and_acted_unasked_count_as_not_needed() -> None:
    for outcome in ("ignored", "acted_unasked"):
        d = fresh()
        record(d, outcome, 8)
        assert p.decide(d, KIND, FEATURES, SPEAK) == "skip"


def test_few_samples_back_off_to_coarser_bucket() -> None:
    d = fresh()
    record(d, "declined", 10)  # the coarse bucket learns "not needed"
    other = {"start": "early", "category": "place", "alarm": "set"}
    assert p.decide(d, KIND, other, SPEAK) == "skip"  # unseen full bucket follows the coarse one
    record(d, "acted", 12, other)  # its own evidence wins over the coarse bucket
    assert p.decide(d, KIND, other, SPEAK) == "speak"


def test_other_kind_unaffected() -> None:
    d = fresh()
    record(d, "declined", 10)
    assert p.decide(d, "reminder", FEATURES, SPEAK) == "speak"


async def test_learning_survives_a_reload(hass, hass_storage) -> None:
    store = p.make_store(hass)
    await store.load()
    async with store.locked() as d:
        record(d, "declined", 8)
        d["never"].append("reminder")
    assert hass_storage[p.STORE_KEY]["version"] == p.STORE_VERSION

    again = p.make_store(hass)
    await again.load()
    assert p.decide(again.data, KIND, FEATURES, SPEAK) == "skip"
    assert p.decide(again.data, "reminder", FEATURES, SPEAK) == "skip"
    assert p.make_store(hass).data == p.DEFAULT and fresh() == p.DEFAULT
