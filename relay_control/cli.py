from __future__ import annotations

import argparse
import math
import sys

from . import __version__
from .errors import RelayError
from .protocol import (
    OFF_FEEDBACK,
    OFF_NO_FEEDBACK,
    ON_FEEDBACK,
    ON_NO_FEEDBACK,
    QUERY,
    TOGGLE,
)
from .transport import BackendFactory, RelayTransport

DEFAULT_PORT = "/dev/ttyUSB0"
DEFAULT_TIMEOUT = 0.2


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
    argv: list[str] | None = None,
    backend_factory: BackendFactory | None = None,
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
