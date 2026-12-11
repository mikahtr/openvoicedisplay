from custom_components.openvoicedisplay.listeners import Listeners


def test_notify_calls_every_listener_with_the_arguments() -> None:
    listeners: Listeners[[str]] = Listeners()
    seen: list[tuple[str, str]] = []
    listeners.add(lambda value: seen.append(("a", value)))
    listeners.add(lambda value: seen.append(("b", value)))
    listeners.notify("x")
    assert seen == [("a", "x"), ("b", "x")]


def test_unsubscribe_removes_only_that_listener_and_is_repeatable() -> None:
    listeners: Listeners[[]] = Listeners()
    calls: list[str] = []
    remove = listeners.add(lambda: calls.append("a"))
    listeners.add(lambda: calls.append("b"))
    remove()
    remove()
    listeners.notify()
    assert calls == ["b"]


def test_a_listener_may_unsubscribe_while_being_notified() -> None:
    listeners: Listeners[[]] = Listeners()
    calls: list[str] = []

    def once() -> None:
        calls.append("once")
        remove()

    remove = listeners.add(once)
    listeners.add(lambda: calls.append("other"))
    listeners.notify()
    listeners.notify()
    assert calls == ["once", "other", "other"]
