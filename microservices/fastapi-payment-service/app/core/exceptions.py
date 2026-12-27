from pydantic import BaseModel


class Problem(Exception):
    def __init__(self, status, message, code=None):
        self.status, self.message, self.code = status, message, code
        super().__init__(message)


class Error(BaseModel):
    detail: str
    nbc_code: int | None = None


DESCRIPTIONS = {
    401: "Missing or invalid API key",
    400: "Invalid webhook",
    404: "Unknown payment",
    409: "Conflict with the stored payment, order or transaction",
    422: "Invalid request",
    429: "Daily Bakong request limit reached",
    502: "NBC rejected the request or returned an invalid response",
    503: "NBC, its token or local storage is unavailable",
    504: "NBC timed out",
}


def errors(*codes):
    return {code: {"model": Error, "description": DESCRIPTIONS[code]} for code in codes}
