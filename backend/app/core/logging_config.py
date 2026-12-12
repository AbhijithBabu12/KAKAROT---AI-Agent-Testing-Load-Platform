import logging

from app.core.request_context import get_request_id


class RequestIDFilter(logging.Filter):
    """Automatically attach the current request ID to each log."""

    def filter(self, record):
        record.request_id = get_request_id() or "-"
        return True


def setup_logging():
    """Configure centralized application logging."""

    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | "
        "request_id=%(request_id)s | "
        "%(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if not logger.handlers:
        handler = logging.StreamHandler()
        logger.addHandler(handler)

    for handler in logger.handlers:
        if not any(isinstance(f, RequestIDFilter) for f in handler.filters):
            handler.addFilter(RequestIDFilter())
        handler.setFormatter(formatter)