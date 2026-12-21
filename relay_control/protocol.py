from __future__ import annotations

from .errors import ProtocolError

HEADER = 0xA0
MIN_ADDRESS = 0x01
MAX_ADDRESS = 0xFE

OFF_NO_FEEDBACK = 0x00
ON_NO_FEEDBACK = 0x01
OFF_FEEDBACK = 0x02
ON_FEEDBACK = 0x03
TOGGLE = 0x04
QUERY = 0x05

OPERATIONS = frozenset(
    {
        OFF_NO_FEEDBACK,
        ON_NO_FEEDBACK,
        OFF_FEEDBACK,
        ON_FEEDBACK,
        TOGGLE,
        QUERY,
    }
)
FEEDBACK_OPERATIONS = frozenset({OFF_FEEDBACK, ON_FEEDBACK, TOGGLE, QUERY})


def validate_address(address: int) -> None:
    if (
        not isinstance(address, int)
        or isinstance(address, bool)
        or not MIN_ADDRESS <= address <= MAX_ADDRESS
    ):
        raise ProtocolError(
            f"address must be between {MIN_ADDRESS} and {MAX_ADDRESS}: {address}"
        )


def checksum(first_three: bytes) -> int:
    data = bytes(first_three)
    if len(data) != 3:
        raise ProtocolError("checksum requires exactly 3 bytes")
    return sum(data) & 0xFF


def build_request(address: int, operation: int) -> bytes:
    validate_address(address)
    if operation not in OPERATIONS:
        raise ProtocolError(f"unsupported operation: {operation}")
    body = bytes((HEADER, address, operation))
    return body + bytes((checksum(body),))


def parse_response(frame: bytes, expected_address: int) -> int:
    validate_address(expected_address)
    data = bytes(frame)
    if len(data) != 4:
        raise ProtocolError("response must be exactly 4 bytes")
    if data[0] != HEADER:
        raise ProtocolError(f"invalid response header: 0x{data[0]:02X}")
    if data[1] != expected_address:
        raise ProtocolError(
            f"response address {data[1]} does not match expected address {expected_address}"
        )
    if checksum(data[:3]) != data[3]:
        raise ProtocolError("invalid response checksum")
    state = data[2]
    if state not in (0, 1):
        raise ProtocolError(f"invalid relay state: 0x{state:02X}")
    return state
