class RelayError(Exception):
    """Base class for relay control errors."""


class ProtocolError(RelayError):
    pass


class SerialAccessError(RelayError):
    pass


class ResponseTimeoutError(RelayError):
    pass


class NoDeviceFoundError(RelayError):
    pass


class StateMismatchError(RelayError):
    pass
