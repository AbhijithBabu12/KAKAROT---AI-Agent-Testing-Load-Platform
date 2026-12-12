from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.request_context import (
    generate_request_id,
    set_request_id,
    reset_request_id,
)


class RequestIDMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):

        request_id = generate_request_id()

        # Store request ID in the current async context.
        token = set_request_id(request_id)

        try:
            response = await call_next(request)

            # Make request ID available to the client.
            response.headers["X-Request-ID"] = request_id

            return response

        finally:
            # Restore the previous context.
            reset_request_id(token)