import functools

from django.db import connections


def close_db(func):
    """Close this thread's DB connections once the endpoint finishes.

    Django closes connections on request signals, which FastAPI never sends.
    Without this, every worker thread would keep its own connection open forever.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        finally:
            connections.close_all()

    return wrapper
