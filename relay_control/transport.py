from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Protocol

import serial

from .errors import (
    NoDeviceFoundError,
    ProtocolError,
    RelayError,
    ResponseTimeoutError,
    SerialAccessError,
    StateMismatchError,
)
from .protocol import (
    FEEDBACK_OPERATIONS,
    HEADER,
    OFF_FEEDBACK,
    ON_FEEDBACK,
    QUERY,
    build_request,
    checksum,
)

BAUD_RATES = (9600, 4800, 19200, 38400, 57600, 115200)
BYTE_SIZES = (8, 7)
PARITIES = ("N", "E", "O")
STOP_BITS = (1, 2)


@dataclass(frozen=True)
class SerialConfig:
    baudrate: int = 9600
    bytesize: int = 8
    parity: str = "N"
    stopbits: int = 1

    def __str__(self) -> str:
        return f"{self.baudrate} {self.bytesize}{self.parity}{self.stopbits}"


DEFAULT_CONFIG = SerialConfig()


def candidate_configs() -> tuple[SerialConfig, ...]:
    primary = DEFAULT_CONFIG
    configs = [primary]
    seen = {primary}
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
        timeout: float = 0.2,
        config: SerialConfig | None = None,
        backend_factory: BackendFactory | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self._port = port
        self._timeout = timeout
        self._initial_config = config or DEFAULT_CONFIG
        self._config = self._initial_config
        self._backend_factory = backend_factory or PySerialBackend
        self._backend: SerialBackend | None = None

    def open(self) -> None:
        if self._backend is not None:
            return
        self._backend = self._backend_factory(self._port, self._config, self._timeout)

    def close(self) -> None:
        if self._backend is not None:
            self._backend.close()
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
    ) -> int | None:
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
