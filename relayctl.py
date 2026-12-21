#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, Tuple

import serial

__version__ = "0.1.0"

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

DEFAULT_PORT = "/dev/ttyUSB0"
DEFAULT_TIMEOUT = 0.2


class RelayError(Exception):
    pass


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


@dataclass(frozen=True)
class SerialConfig:
    baudrate: int = 9600
    bytesize: int = 8
    parity: str = "N"
    stopbits: int = 1

    def __str__(self) -> str:
        return f"{self.baudrate} {self.bytesize}{self.parity}{self.stopbits}"


DEFAULT_CONFIG = SerialConfig()

BAUD_RATES = (9600, 4800, 19200, 38400, 57600, 115200)
BYTE_SIZES = (8, 7)
PARITIES = ("N", "E", "O")
STOP_BITS = (1, 2)


def candidate_configs() -> Tuple[SerialConfig, ...]:
    configs = [DEFAULT_CONFIG]
    seen = {DEFAULT_CONFIG}
    for baudrate in BAUD_RATES:
        for bytesize in BYTE_SIZES:
            for parity in PARITIES:
                for stopbits in STOP_BITS:
                    config = SerialConfig(baudrate, bytesize, parity, stopbits)
                    if config not in seen:
                        seen.add(config)
                        configs.append(config)
    return tuple(configs)


class SerialBackend(Protocol):
    def configure(self, config: SerialConfig) -> None:
        ...

    def reset_input_buffer(self) -> None:
        ...

    def write(self, data: bytes) -> int:
        ...

    def read(self, size: int = 1) -> bytes:
        ...

    def flush(self) -> None:
        ...

    def close(self) -> None:
        ...


class PySerialBackend:
    def __init__(self, port: str, config: SerialConfig, timeout: float) -> None:
        try:
            self._serial = serial.Serial(
                port=port,
                baudrate=config.baudrate,
                bytesize=config.bytesize,
                parity=config.parity,
                stopbits=config.stopbits,
                timeout=timeout,
                write_timeout=timeout,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
                exclusive=True,
            )
        except (serial.SerialException, OSError, ValueError) as exc:
            raise SerialAccessError(f"cannot open serial port {port}: {exc}") from exc

    def configure(self, config: SerialConfig) -> None:
        try:
            self._serial.baudrate = config.baudrate
            self._serial.bytesize = config.bytesize
            self._serial.parity = config.parity
            self._serial.stopbits = config.stopbits
        except (serial.SerialException, OSError, ValueError) as exc:
            raise SerialAccessError(f"cannot configure serial port: {exc}") from exc

    def reset_input_buffer(self) -> None:
        try:
            self._serial.reset_input_buffer()
        except (serial.SerialException, OSError) as exc:
            raise SerialAccessError(
                f"cannot reset serial input buffer: {exc}"
            ) from exc

    def write(self, data: bytes) -> int:
        try:
            return self._serial.write(data)
        except (serial.SerialException, OSError) as exc:
            raise SerialAccessError(f"cannot write to serial port: {exc}") from exc

    def read(self, size: int = 1) -> bytes:
        try:
            return self._serial.read(size)
        except (serial.SerialException, OSError) as exc:
            raise SerialAccessError(f"cannot read from serial port: {exc}") from exc

    def flush(self) -> None:
        try:
            self._serial.flush()
        except (serial.SerialException, OSError) as exc:
            raise SerialAccessError(f"cannot flush serial port: {exc}") from exc

    def close(self) -> None:
        try:
            self._serial.close()
        except (serial.SerialException, OSError):
            pass


BackendFactory = Callable[[str, SerialConfig, float], SerialBackend]


class RelayTransport:
    def __init__(
        self,
        port: str,
        timeout: float = DEFAULT_TIMEOUT,
        config: Optional[SerialConfig] = None,
        backend_factory: Optional[BackendFactory] = None,
    ) -> None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive")
        self._port = port
        self._timeout = timeout
        self._initial_config = config if config is not None else DEFAULT_CONFIG
        self._config = self._initial_config
        self._backend_factory = backend_factory or PySerialBackend
        self._backend: Optional[SerialBackend] = None

    def open(self) -> None:
        if self._backend is not None:
            return
        self._backend = self._backend_factory(self._port, self._config, self._timeout)

    def close(self) -> None:
        if self._backend is not None:
            backend = self._backend
            try:
                backend.close()
            finally:
                self._backend = None

    def __enter__(self) -> "RelayTransport":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _require_backend(self) -> SerialBackend:
        if self._backend is None:
            raise RelayError("serial port is not open")
        return self._backend

    def _apply_config(self, config: SerialConfig) -> None:
        self._require_backend().configure(config)
        self._config = config

    def _send_and_wait(self, frame: bytes, address: int) -> int:
        backend = self._require_backend()
        backend.reset_input_buffer()
        backend.write(frame)
        return self._read_response(address)

    def _send_without_feedback(self, frame: bytes) -> None:
        backend = self._require_backend()
        backend.reset_input_buffer()
        backend.write(frame)
        backend.flush()

    def _read_response(self, address: int) -> int:
        backend = self._require_backend()
        deadline = time.monotonic() + self._timeout
        buffer = bytearray()
        while time.monotonic() < deadline:
            chunk = backend.read(1)
            if not chunk:
                continue
            buffer.extend(chunk)
            while buffer:
                if buffer[0] != HEADER:
                    del buffer[0]
                    continue
                if len(buffer) < 4:
                    break
                candidate = bytes(buffer[:4])
                if candidate[1] != address or checksum(candidate[:3]) != candidate[3]:
                    del buffer[0]
                    continue
                state = candidate[2]
                if state not in (0, 1):
                    raise ProtocolError(f"invalid relay state: 0x{state:02X}")
                return state
        raise ResponseTimeoutError(
            f"no valid response from relay {address} within {self._timeout} seconds"
        )

    def _discover_config(self, address: int) -> SerialConfig:
        configs = candidate_configs()
        probe = build_request(address, QUERY)
        for config in configs:
            self._apply_config(config)
            try:
                self._send_and_wait(probe, address)
                return config
            except ResponseTimeoutError:
                continue
        raise NoDeviceFoundError(
            f"no relay response on {self._port} after trying {len(configs)} serial configurations"
        )

    def execute(
        self, address: int, operation: int, adaptive: bool = True
    ) -> Optional[int]:
        self._require_backend()
        frame = build_request(address, operation)
        if adaptive:
            self._discover_config(address)
        else:
            self._apply_config(self._initial_config)
        if operation not in FEEDBACK_OPERATIONS:
            self._send_without_feedback(frame)
            return None
        state = self._send_and_wait(frame, address)
        expected = {OFF_FEEDBACK: 0, ON_FEEDBACK: 1}.get(operation)
        if expected is not None and state != expected:
            expected_text = "on" if expected else "off"
            actual_text = "on" if state else "off"
            raise StateMismatchError(
                f"relay {address} returned {actual_text}, expected {expected_text}"
            )
        return state


def address_type(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"地址必须是整数: {value}") from exc
    if not 1 <= number <= 254:
        raise argparse.ArgumentTypeError("地址必须在 1 到 254 之间")
    return number


def positive_timeout(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"超时必须是数字: {value}") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("超时必须大于 0")
    return number


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("address", type=address_type, help="继电器地址 (1-254)")
    parser.add_argument(
        "-p",
        "--port",
        default=DEFAULT_PORT,
        help=f"串口设备路径，默认 {DEFAULT_PORT}",
    )
    parser.add_argument(
        "--timeout",
        type=positive_timeout,
        default=DEFAULT_TIMEOUT,
        help=f"单次读取/探测超时秒数，默认 {DEFAULT_TIMEOUT}",
    )
    parser.add_argument(
        "--no-adaptive",
        action="store_true",
        help="禁用自适应串口参数探测，固定使用 9600 8N1",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="relayctl", description="串口继电器命令行控制工具"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    on_parser = subparsers.add_parser("on", help="打开继电器")
    _add_common_arguments(on_parser)
    on_parser.add_argument(
        "--no-feedback", action="store_true", help="不等待继电器反馈"
    )

    off_parser = subparsers.add_parser("off", help="关闭继电器")
    _add_common_arguments(off_parser)
    off_parser.add_argument(
        "--no-feedback", action="store_true", help="不等待继电器反馈"
    )

    toggle_parser = subparsers.add_parser("toggle", help="取反继电器状态")
    _add_common_arguments(toggle_parser)

    status_parser = subparsers.add_parser("status", help="查询继电器状态")
    _add_common_arguments(status_parser)

    return parser


def _operation_for(args: argparse.Namespace) -> int:
    if args.command == "on":
        return ON_NO_FEEDBACK if args.no_feedback else ON_FEEDBACK
    if args.command == "off":
        return OFF_NO_FEEDBACK if args.no_feedback else OFF_FEEDBACK
    if args.command == "toggle":
        return TOGGLE
    if args.command == "status":
        return QUERY
    raise AssertionError(f"unexpected command: {args.command}")


def main(
    argv: Optional[list] = None,
    backend_factory: Optional[BackendFactory] = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    operation = _operation_for(args)
    adaptive = not args.no_adaptive
    try:
        with RelayTransport(
            port=args.port,
            timeout=args.timeout,
            backend_factory=backend_factory,
        ) as transport:
            state = transport.execute(args.address, operation, adaptive=adaptive)
    except RelayError as exc:
        print(f"relayctl: error: {exc}", file=sys.stderr)
        return 1
    print("sent" if state is None else ("on" if state else "off"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
