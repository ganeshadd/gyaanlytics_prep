class AppError(Exception):
    """An error whose message is written for the person using the app."""

    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def not_found(what="That page"):
    return AppError(404, "not_found", f"{what} was not found. It may have been deleted.")


def forbidden(message="You don't have access to this."):
    return AppError(403, "forbidden", message)
