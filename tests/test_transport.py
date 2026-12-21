import unittest

from relay_control.errors import (
    NoDeviceFoundError,
    ProtocolError,
    ResponseTimeoutError,
    SerialAccessError,
    StateMismatchError,
)
from relay_control.protocol import (
    OFF_FEEDBACK,
    OFF_NO_FEEDBACK,
    ON_FEEDBACK,
    ON_NO_FEEDBACK,
    QUERY,
    TOGGLE,
    build_request,
)
from relay_control.transport import (
    DEFAULT_CONFIG,
    RelayTransport,
    SerialConfig,
    candidate_configs,
)


def response(address: int, state: int) -> bytes:
    body = bytes((0xA0, address, state))
    return body + bytes((sum(body) & 0xFF,))


class FakeBackend:
    def __init__(self, device, port, config, timeout):
        self.device = device
        self.port = port
        self.config = config
        self.timeout = timeout
        self.written = []
        self.configs = [config]
        self.closed = False
        self._rx = bytearray()

    def configure(self, config):
        self.config = config
        self.configs.append(config)

    def reset_input_buffer(self):
        self._rx.clear()

    def write(self, data):
        data = bytes(data)
        self.written.append(data)
        reply = self.device.handle(self.config, data)
        if reply:
            self._rx.extend(reply)
        return len(data)

    def read(self, size=1):
        if not self._rx:
            return b""
        chunk = bytes(self._rx[:size])
        del self._rx[:size]
        return chunk

    def flush(self):
        pass

    def close(self):
        self.closed = True


class FakeRelay:
    def __init__(
        self,
        responsive_config=DEFAULT_CONFIG,
        state=0,
        address=1,
        respond=True,
        forced_state=None,
        prefix=b"",
    ):
        self.responsive_config = responsive_config
        self.state = state
        self.address = address
        self.respond = respond
        self.forced_state = forced_state
        self.prefix = prefix
        self.backends = []
        self.operations = []

    def factory(self, port, config, timeout):
        backend = FakeBackend(self, port, config, timeout)
        self.backends.append(backend)
        return backend

    def handle(self, config, frame):
        if not self.respond:
            return b""
        if self.responsive_config is not None and config != self.responsive_config:
            return b""
        if len(frame) != 4 or frame[0] != 0xA0:
            return b""
        address, operation = frame[1], frame[2]
        if address != self.address or ((0xA0 + address + operation) & 0xFF) != frame[3]:
            return b""
        self.operations.append((config, operation))
        if operation in (OFF_FEEDBACK, OFF_NO_FEEDBACK):
            self.state = 0
        elif operation in (ON_FEEDBACK, ON_NO_FEEDBACK):
            self.state = 1
        elif operation == TOGGLE:
            self.state ^= 1
        if operation in (OFF_FEEDBACK, ON_FEEDBACK, TOGGLE, QUERY):
            reply_state = self.state if self.forced_state is None else self.forced_state
            return self.prefix + response(address, reply_state)
        return b""


class CandidateConfigTests(unittest.TestCase):
    def test_candidates_prioritize_default_and_are_unique(self):
        configs = candidate_configs()
        self.assertEqual(configs[0], DEFAULT_CONFIG)
        self.assertEqual(len(configs), 72)
        self.assertEqual(len(set(configs)), 72)
        self.assertIn(SerialConfig(19200, 8, "E", 1), configs)
        self.assertIn(SerialConfig(115200, 7, "O", 2), configs)


class RelayTransportTests(unittest.TestCase):
    def test_fixed_config_query_returns_state(self):
        device = FakeRelay(state=1)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            state = transport.execute(1, QUERY, adaptive=False)
        self.assertEqual(state, 1)
        self.assertEqual(device.backends[0].written, [build_request(1, QUERY)])
        self.assertEqual(device.backends[0].configs[-1], DEFAULT_CONFIG)

    def test_no_adaptive_uses_constructor_config(self):
        custom = SerialConfig(19200, 8, "E", 1)
        device = FakeRelay(responsive_config=custom, state=0)
        transport = RelayTransport(
            "/dev/fake",
            timeout=0.005,
            config=custom,
            backend_factory=device.factory,
        )
        with transport:
            state = transport.execute(1, ON_FEEDBACK, adaptive=False)
        self.assertEqual(state, 1)
        self.assertEqual(device.backends[0].written, [build_request(1, ON_FEEDBACK)])
        self.assertEqual(device.backends[0].config, custom)

    def test_adaptive_discovers_non_default_config(self):
        target = SerialConfig(19200, 8, "E", 1)
        device = FakeRelay(responsive_config=target, address=2, state=0)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            state = transport.execute(2, ON_FEEDBACK, adaptive=True)
        self.assertEqual(state, 1)
        self.assertEqual(len(device.backends), 1)
        backend = device.backends[0]
        self.assertEqual(backend.configs[-1], target)
        self.assertTrue(
            all(frame == build_request(2, QUERY) for frame in backend.written[:-1])
        )
        self.assertEqual(backend.written[-1], build_request(2, ON_FEEDBACK))

    def test_no_feedback_probes_with_query_then_sends_action(self):
        device = FakeRelay(state=0)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            result = transport.execute(1, ON_NO_FEEDBACK, adaptive=True)
        self.assertIsNone(result)
        self.assertEqual(device.state, 1)
        self.assertEqual(
            device.backends[0].written,
            [build_request(1, QUERY), build_request(1, ON_NO_FEEDBACK)],
        )
        self.assertEqual(
            device.operations,
            [(DEFAULT_CONFIG, QUERY), (DEFAULT_CONFIG, ON_NO_FEEDBACK)],
        )

    def test_no_adaptive_skips_probe(self):
        device = FakeRelay(state=0)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            state = transport.execute(1, TOGGLE, adaptive=False)
        self.assertEqual(state, 1)
        self.assertEqual(device.operations, [(DEFAULT_CONFIG, TOGGLE)])
        self.assertEqual(device.backends[0].written, [build_request(1, TOGGLE)])

    def test_state_mismatch_raises(self):
        device = FakeRelay(state=0, forced_state=0)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            with self.assertRaises(StateMismatchError):
                transport.execute(1, ON_FEEDBACK, adaptive=False)

    def test_timeout_when_device_silent(self):
        device = FakeRelay(respond=False)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            with self.assertRaises(ResponseTimeoutError):
                transport.execute(1, QUERY, adaptive=False)

    def test_adaptive_scan_failure_raises_no_device_found(self):
        device = FakeRelay(respond=False)
        transport = RelayTransport(
            "/dev/fake", timeout=0.001, backend_factory=device.factory
        )
        with transport:
            with self.assertRaises(NoDeviceFoundError):
                transport.execute(1, QUERY, adaptive=True)

    def test_invalid_frames_are_ignored_until_valid_response(self):
        prefix = (
            b"\x55\xAA"
            + response(2, 1)
            + bytes((0xA0, 0x01, 0x01, 0x00))
        )
        device = FakeRelay(state=1, prefix=prefix)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            state = transport.execute(1, QUERY, adaptive=False)
        self.assertEqual(state, 1)

    def test_invalid_state_raises_protocol_error(self):
        device = FakeRelay(state=1, forced_state=2)
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            with self.assertRaises(ProtocolError):
                transport.execute(1, QUERY, adaptive=False)

    def test_open_failure_raises_serial_access_error(self):
        def failing_factory(port, config, timeout):
            raise SerialAccessError("port unavailable")

        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=failing_factory
        )
        with self.assertRaises(SerialAccessError):
            transport.open()

    def test_context_manager_closes_backend(self):
        device = FakeRelay()
        transport = RelayTransport(
            "/dev/fake", timeout=0.005, backend_factory=device.factory
        )
        with transport:
            pass
        self.assertTrue(device.backends[0].closed)


if __name__ == "__main__":
    unittest.main()
