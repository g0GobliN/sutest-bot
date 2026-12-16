"""Demonstration fixture for the review output preview."""


def parse_optional_number(text):
    """Return an integer, or None when the value is not numeric.

    Preview fixture so the watcher reviews this pull request again with the
    compact table layout with colored severity and summary footer and plain
    passing-review text.
    """
    try:
        return int(text)
    except ValueError:
        return None
