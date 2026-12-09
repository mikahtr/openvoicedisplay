"""Text answer helpers shared by the display agent and local answers."""


def font_size(text: str) -> str:
    """Text answer size by word count."""
    return ["10vw", "8vw", "6vw", "4vw"][min(len(text.split()) // 6, 3)]
