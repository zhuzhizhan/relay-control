import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

from relay_control.cli import main
from relay_control.errors import SerialAccessError
from relay_control.protocol import (
    OFF_FEEDBACK,
    OFF_NO_FEEDBACK,
    ON_FEEDBACK,
    QUERY,
    TOGGLE,
)
from relay_control.transport import DEFAULT_CONFIG

from tests.test_transport import FakeRelay


def invoke(args, backend_factory=None):
    stdout = io.StringIO()
    stderr = io.StringIO()
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(args, backend_factory=backend_factory)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def test_on_feedback_default(self):
        device = FakeRelay(state=0)
        code, stdout, stderr = invoke(["on", "1"], device.factory)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "on\n")
        self.assertEqual(stderr, "")
        self.assertEqual(device.state, 1)
        self.assertEqual(device.operations[-1], (DEFAULT_CONFIG, ON_FEEDBACK))

    def test_off_with_no_feedback(self):
        device = FakeRelay(state=1)
        code, stdout, stderr = invoke(["off", "1", "--no-feedback"], device.factory)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "sent\n")
        self.assertEqual(stderr, "")
        self.assertEqual(device.state, 0)
        self.assertEqual(
            device.backends[0].written,
            [
                bytes.fromhex("A0 01 05 A6"),
                bytes.fromhex("A0 01 00 A1"),
            ],
        )
        self.assertEqual(device.operations[-1][1], OFF_NO_FEEDBACK)

    def test_toggle_prints_returned_state(self):
        device = FakeRelay(state=0)
        code, stdout, stderr = invoke(["toggle", "1"], device.factory)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "on\n")
        self.assertEqual(stderr, "")
        self.assertEqual(device.state, 1)
        self.assertEqual(device.operations[-1][1], TOGGLE)

    def test_status_reports_current_state(self):
        device = FakeRelay(state=1)
        code, stdout, stderr = invoke(["status", "1"], device.factory)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "on\n")
        self.assertEqual(stderr, "")
        self.assertEqual(device.operations[-1][1], QUERY)

    def test_no_adaptive_skips_probe(self):
        device = FakeRelay(address=2, state=0)
        code, stdout, stderr = invoke(
            ["on", "2", "--no-adaptive"], device.factory
        )
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "on\n")
        self.assertEqual(stderr, "")
        self.assertEqual(device.operations, [(DEFAULT_CONFIG, ON_FEEDBACK)])
        self.assertEqual(device.backends[0].written, [bytes.fromhex("A0 02 03 A5")])

    def test_invalid_address_exit_code_2(self):
        code, stdout, stderr = invoke(["on", "0"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("地址必须在 1 到 254 之间", stderr)

    def test_out_of_range_address_exit_code_2(self):
        code, stdout, stderr = invoke(["on", "255"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("地址必须在 1 到 254 之间", stderr)

    def test_invalid_timeout_exit_code_2(self):
        code, stdout, stderr = invoke(["status", "1", "--timeout", "0"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("超时必须大于 0", stderr)

    def test_timeout_error_exit_code_1(self):
        device = FakeRelay(respond=False)
        code, stdout, stderr = invoke(
            ["status", "1", "--no-adaptive", "--timeout", "0.005"],
            device.factory,
        )
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr.startswith("relayctl: error: "))

    def test_no_device_found_exit_code_1(self):
        device = FakeRelay(respond=False)
        code, stdout, stderr = invoke(
            ["status", "1", "--timeout", "0.001"], device.factory
        )
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertTrue(stderr.startswith("relayctl: error: "))
        self.assertIn("no relay response", stderr)

    def test_serial_access_error_exit_code_1(self):
        def failing_factory(port, config, timeout):
            raise SerialAccessError("port unavailable")

        code, stdout, stderr = invoke(["status", "1"], failing_factory)
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "relayctl: error: port unavailable\n")

    def test_state_mismatch_exit_code_1(self):
        device = FakeRelay(state=0, forced_state=0)
        code, stdout, stderr = invoke(
            ["on", "1", "--no-adaptive"], device.factory
        )
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("relayctl: error: ", stderr)
        self.assertIn("expected on", stderr)

    def test_no_feedback_rejected_for_toggle(self):
        code, stdout, stderr = invoke(["toggle", "1", "--no-feedback"])
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("unrecognized arguments", stderr)


if __name__ == "__main__":
    unittest.main()
