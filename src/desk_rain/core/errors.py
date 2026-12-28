"""Domain exceptions.

Clients translate low-level failures (httpx errors, bad JSON) into these, so front ends only
need to catch ``DeskRainError`` and show its message.
"""


class DeskRainError(Exception):
    """Base class for every expected, user-reportable failure."""


class ServiceUnavailableError(DeskRainError):
    """A remote service could not be reached or returned an unusable response."""


class LocationError(DeskRainError):
    """The user's location could not be determined."""


class LocationNotFoundError(LocationError):
    """A place-name search matched nothing."""
