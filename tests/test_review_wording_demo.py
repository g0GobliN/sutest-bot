"""Demonstration fixture for the review output preview."""


def parse_optional_number(text):
    """Return an integer, or None when the value is not numeric."""
    try:
        return int(text)
    except ValueError:
        pass
