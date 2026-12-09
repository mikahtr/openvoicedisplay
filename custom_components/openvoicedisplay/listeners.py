"""A list of callbacks that are told about changes."""

from collections.abc import Callable


class Listeners[**P]:
    def __init__(self) -> None:
        self._items: list[Callable[P, None]] = []

    def add(self, listener: Callable[P, None]) -> Callable[[], None]:
        """Register a callback; the returned function removes it."""
        self._items.append(listener)

        def remove() -> None:
            if listener in self._items:
                self._items.remove(listener)

        return remove

    def notify(self, *args: P.args, **kwargs: P.kwargs) -> None:
        for listener in list(self._items):
            listener(*args, **kwargs)
