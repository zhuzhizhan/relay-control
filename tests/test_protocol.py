import unittest

from relay_control.errors import ProtocolError
from relay_control.protocol import (
    OFF_FEEDBACK,
    OFF_NO_FEEDBACK,
    ON_FEEDBACK,
    ON_NO_FEEDBACK,
    QUERY,
    TOGGLE,
    build_request,
    checksum,
    parse_response,
)


class ChecksumTests(unittest.TestCase):
    def test_checksum_low_eight_bits(self):
        self.assertEqual(checksum(bytes.fromhex("A0 01 01")), 0xA2)
        self.assertEqual(checksum(bytes.fromhex("FF FF FF")), 0xFD)

    def test_checksum_requires_three_bytes(self):
        with self.assertRaises(ProtocolError):
            checksum(b"\xA0\x01")
        with self.assertRaises(ProtocolError):
            checksum(b"\xA0\x01\x01\x01")


class BuildRequestTests(unittest.TestCase):
    def test_document_examples(self):
        self.assertEqual(build_request(1, ON_NO_FEEDBACK), bytes.fromhex("A0 01 01 A2"))
        self.assertEqual(build_request(1, OFF_NO_FEEDBACK), bytes.fromhex("A0 01 00 A1"))
        self.assertEqual(build_request(2, ON_FEEDBACK), bytes.fromhex("A0 02 03 A5"))
        self.assertEqual(build_request(1, OFF_FEEDBACK), bytes.fromhex("A0 01 02 A3"))
        self.assertEqual(build_request(1, TOGGLE), bytes.fromhex("A0 01 04 A5"))
        self.assertEqual(build_request(1, QUERY), bytes.fromhex("A0 01 05 A6"))

    def test_address_boundaries(self):
        self.assertEqual(build_request(1, QUERY)[1], 0x01)
        self.assertEqual(build_request(254, QUERY)[1], 0xFE)

    def test_invalid_addresses(self):
        for address in (0, 255, -1, 256):
            with self.subTest(address=address):
                with self.assertRaises(ProtocolError):
                    build_request(address, QUERY)

    def test_invalid_operation(self):
        for operation in (0x06, 0xFF, -1):
            with self.subTest(operation=operation):
                with self.assertRaises(ProtocolError):
                    build_request(1, operation)


class ParseResponseTests(unittest.TestCase):
    def test_parse_on_response(self):
        self.assertEqual(parse_response(bytes.fromhex("A0 02 01 A3"), 2), 1)

    def test_parse_off_response(self):
        self.assertEqual(parse_response(bytes.fromhex("A0 01 00 A1"), 1), 0)

    def test_rejects_wrong_length(self):
        for frame in (b"\xA0\x01\x01", b"\xA0\x01\x01\xA2\x00"):
            with self.subTest(frame=frame):
                with self.assertRaises(ProtocolError):
                    parse_response(frame, 1)

    def test_rejects_bad_header(self):
        with self.assertRaises(ProtocolError):
            parse_response(bytes.fromhex("A1 01 01 A3"), 1)

    def test_rejects_wrong_address(self):
        with self.assertRaises(ProtocolError):
            parse_response(bytes.fromhex("A0 01 00 A1"), 2)

    def test_rejects_bad_checksum(self):
        with self.assertRaises(ProtocolError):
            parse_response(bytes.fromhex("A0 01 01 A3"), 1)

    def test_rejects_invalid_state(self):
        with self.assertRaises(ProtocolError):
            parse_response(bytes.fromhex("A0 01 02 A3"), 1)

    def test_rejects_invalid_expected_address(self):
        with self.assertRaises(ProtocolError):
            parse_response(bytes.fromhex("A0 01 01 A2"), 0)


if __name__ == "__main__":
    unittest.main()
