"""Integration error types, shared by the adapters and the live clients so neither imports the other."""


class IntegrationError(Exception):
    code = "INTEGRATION_UNAVAILABLE"


class IntegrationTimeout(IntegrationError):
    code = "INTEGRATION_TIMEOUT"


class IntegrationUnavailable(IntegrationError):
    code = "INTEGRATION_UNAVAILABLE"
