"""Demonstration fixture for the review output preview."""


def parse_optional_number(text):
    """Return an integer, or None when the value is not numeric.

    Preview fixture so the watcher reviews this pull request again.
    """
    try:
        return int(text)
    except ValueError:
        pass
