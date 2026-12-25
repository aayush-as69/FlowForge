"""Integration error types, shared by the adapters and the live clients so neither imports the other.

``transient`` says whether the same call may succeed if it is simply made again (a timeout, a rate limit, a 5xx). The
tool layer retries automatically only when the error is transient *and* the tool is safe to repeat."""


class IntegrationError(Exception):
    code = "INTEGRATION_UNAVAILABLE"
    transient = False


class IntegrationTimeout(IntegrationError):
    code = "INTEGRATION_TIMEOUT"
    transient = True


class IntegrationUnavailable(IntegrationError):
    code = "INTEGRATION_UNAVAILABLE"


class IntegrationRateLimited(IntegrationUnavailable):
    """The provider asked us to slow down. ``retry_after`` is the wait it asked for, in seconds, when it gave one."""

    transient = True

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class IntegrationServerError(IntegrationUnavailable):
    """The provider failed on its side (HTTP 5xx). Worth one more try for a call that is safe to repeat."""

    transient = True
