class GCreativeError(Exception):
    """Base error. The message is shown to the user and to MCP clients as is."""


class NotLoggedIn(GCreativeError):
    pass


class AuthExpired(GCreativeError):
    pass


class ProfileBusy(GCreativeError):
    pass


class RpcError(GCreativeError):
    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body


class NeedsBrowser(GCreativeError):
    """Raised when Google asks for proof of a real browser and the call must go through the bridge."""
