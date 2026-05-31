"""RFC 7807 Problem Details for HTTP APIs error response.

Per D-18: all error responses use the Problem Details JSON format.
"""

from pydantic import BaseModel


class ProblemDetail(BaseModel):
    """RFC 7807 Problem Details object.

    Used for all error responses (404, 413, 422, 429, 500, etc.).
    """

    type: str
    title: str
    status: int
    detail: str
    instance: str | None = None
