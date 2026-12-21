---
name: relay-control
description: Use when controlling or troubleshooting a serial relay in this project with relayctl, relayctl.py, or python3 -m relay_control, including status/on/off/toggle commands, /dev/ttyUSB0 permission errors, adaptive serial probing, or relay frame protocol questions.
---

# Serial Relay Control

## Overview

Control the serial relay described by `串口继电器指令表.xlsx`. The protocol is `A0 ADDR OP CHECKSUM`; addresses are `1..254`, default serial is `9600 8N1`, and the default port is `/dev/ttyUSB0`.

## Channel Mapping

Current board mapping:

| Relay address | Function |
|---:|---|
| `1` | 控制电源开关 (power switch) |
| `2` | 控制系统 reset (system reset) |
| `3` | 控制系统进入 maskrom (enter maskrom) |
| `4` | 控制系统进入 recovery (enter recovery) |

Use the relay address matching the intended signal. Confirm with the user before actuating `on`/`off`/`toggle` on these channels.

## Preferred Invocation

Run from `/home/zzz/code/zzz/relay-control` when using the standalone script.

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0
```

If the user is in the `dialout` group and has re-logged in:

```bash
relayctl status 1 -p /dev/ttyUSB0
```

If using `sudo` with the installed package, root cannot see the user-level install:

```bash
sudo env PYTHONPATH=/home/zzz/code/zzz/relay-control \
  python3 -m relay_control status 1 -p /dev/ttyUSB0
```

Do not run `cli.py` directly; it uses relative imports.

## Commands

```text
relayctl.py on     ADDR [-p PORT] [--timeout SEC] [--no-adaptive] [--no-feedback]
relayctl.py off    ADDR [-p PORT] [--timeout SEC] [--no-adaptive] [--no-feedback]
relayctl.py toggle ADDR [-p PORT] [--timeout SEC] [--no-adaptive]
relayctl.py status ADDR [-p PORT] [--timeout SEC] [--no-adaptive]
```

| Command | Default opcode | `--no-feedback` opcode |
|---|---|---|
| `on` | `0x03` | `0x01` |
| `off` | `0x02` | `0x00` |
| `toggle` | `0x04` | not supported |
| `status` | `0x05` | not supported |

Options:

- `-p, --port`: serial device, default `/dev/ttyUSB0`
- `--timeout`: per-attempt wait seconds, default `0.2`, must be finite and > 0
- `--no-adaptive`: skip probing and use `9600 8N1`
- `--no-feedback`: only for `on`/`off`; prints `sent`

## Behavior and Output

- Adaptive mode probes with query frames (`0x05`) only, then sends the real command. Candidates: 72 configs, `9600 8N1` first, then baud `9600/4800/19200/38400/57600/115200`, bytesize `8/7`, parity `N/E/O`, stopbits `1/2`.
- Feedback commands print `on` or `off`; no-feedback prints `sent`.
- Errors go to stderr as `relayctl: error: ...`.
- Exit codes: `0` success, `1` runtime/protocol/timeout/permission error, `2` argument error.
- Treat `status` as safe; confirm with the user before `on`, `off`, or `toggle` on real hardware.

## Common Failures

`Permission denied: '/dev/ttyUSB0'`:

```bash
sudo chmod a+rw /dev/ttyUSB0
relayctl status 1 -p /dev/ttyUSB0
```

Long-term fix: `sudo usermod -aG dialout "$USER"` then re-login.

Timeout or `no relay response`: verify port and address, then test fixed settings:

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0 --no-adaptive --timeout 0.5
```

`ModuleNotFoundError: relay_control` under `sudo`: use `relayctl.py` or set `PYTHONPATH` as shown above.

## Protocol Quick Reference

Checksum is `(A0 + ADDR + OP) & 0xFF`. Response is `A0 ADDR STATE CHECKSUM`, where state `0x00` is off and `0x01` is on.

Address 1 examples:

```text
on                 A0 01 03 A4
on  --no-feedback  A0 01 01 A2
off                A0 01 02 A3
off --no-feedback  A0 01 00 A1
toggle             A0 01 04 A5
status             A0 01 05 A6
```

## Verification

```bash
python3 -m unittest discover -s tests -v
```

Automated tests use a fake serial backend. Real hardware validation is separate and requires serial access.
