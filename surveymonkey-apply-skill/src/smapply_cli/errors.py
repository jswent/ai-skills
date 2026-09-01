"""Structured errors safe to print as JSON."""


class CliError(Exception):
    def __init__(self, message, *, code="cli_error", details=None, exit_code=1):
        super().__init__(message)
        self.exit_code = exit_code
        self.payload = {"ok": False, "error": {"code": code, "message": message}}
        if details:
            self.payload["error"]["details"] = details


class ApiError(CliError):
    def __init__(self, message, *, status=None, details=None, retryable=False):
        merged = dict(details or {})
        if status is not None:
            merged["status"] = status
        merged["retryable"] = bool(retryable)
        super().__init__(message, code="api_error", details=merged)
