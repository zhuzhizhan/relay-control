# 串口继电器命令行控制工具设计

日期：2026-12-21
状态：已确认设计，待实现

## 1. 背景与目标

根据 `串口继电器指令表.xlsx` 实现一个 Python 3 命令行工具，通过串口控制单路/多路继电器开关。工具需要覆盖表格中的全部开关操作，并实现表格“拟拓展功能”中提出的串口参数自适应能力。

成功标准：

- 在 Linux 下可用 `relayctl` 命令完成开、关、取反、状态查询。
- 默认使用 9600 8N1；当设备使用其他常见串口参数时，能自动探测并完成控制。
- 协议帧编解码、反馈校验、错误处理和自适应探测均有不依赖真实硬件的自动化测试。

## 2. 范围

### 2.1 包含

- 协议帧构造、校验和计算、响应解析。
- 子命令：`on`、`off`、`toggle`、`status`。
- 反馈与不反馈操作模式。
- 默认开启的串口参数自适应探测，以及 `--no-adaptive` 关闭方式。
- 串口打开失败、超时、无效帧、状态不匹配等错误的明确提示和非零退出码。
- 使用 Python 标准库 `unittest` 的单元测试与假串口集成测试。

### 2.2 不包含

- 原始十六进制帧发送子命令。
- 配置文件、常驻进程、定时任务、批量控制多个地址。
- 自动发现串口设备路径；端口通过参数指定，默认 `/dev/ttyUSB0`。
- 修改继电器模块内部参数或固件功能。

## 3. 协议依据

单帧固定 4 字节：`A0 ADDR OP CHECKSUM`。

- `A0`：起始标志，固定为 `0xA0`。
- `ADDR`：继电器地址，`0x01` 到 `0xFE`，对应第 1 到 254 路。
- `OP`（请求）/状态值（响应）：1 字节。
- `CHECKSUM`：前三个字节之和的低 8 位，即 `(0xA0 + ADDR + OP) % 0x100`。

请求操作码：

| 操作码 | 含义 | 是否反馈 |
|---|---|---|
| `0x00` | 关 | 不反馈 |
| `0x01` | 开 | 不反馈 |
| `0x02` | 关 | 反馈 |
| `0x03` | 开 | 反馈 |
| `0x04` | 取反 | 反馈 |
| `0x05` | 查询状态 | 反馈 |

反馈帧格式与请求相同：`A0 ADDR STATE CHECKSUM`。其中 `STATE` 为 `0x00` 表示关，`0x01` 表示开。响应必须同时满足：帧头为 `A0`、地址与请求一致、校验和正确、状态值为 `00` 或 `01`。

文档中的校验基准示例：

- 开第 1 路（不反馈）：`A0 01 01 A2`
- 关第 1 路（不反馈）：`A0 01 00 A1`
- 开第 2 路（反馈）：`A0 02 03 A5`，成功响应：`A0 02 01 A3`
- 取反第 1 路：`A0 01 04 A5`
- 查询第 1 路：`A0 01 05 A6`

## 4. 架构

采用小型 Python 包，协议、串口传输和命令行界面分离，串口传输允许注入假后端以便测试。

```text
pyproject.toml
relay_control/
  __init__.py
  __main__.py
  protocol.py
  transport.py
  cli.py
  errors.py
tests/
  test_protocol.py
  test_transport.py
  test_cli.py
```

### 4.1 `protocol.py`

- 常量：`HEADER = 0xA0`；操作码枚举/常量 `OFF_NO_FEEDBACK=0x00`、`ON_NO_FEEDBACK=0x01`、`OFF_FEEDBACK=0x02`、`ON_FEEDBACK=0x03`、`TOGGLE=0x04`、`QUERY=0x05`。
- `checksum(first_three_bytes)`：返回三字节之和的低 8 位。
- `build_request(address, operation)`：校验地址 `1..254` 和操作码，返回 4 字节请求帧。
- `parse_response(frame, expected_address)`：校验长度、帧头、地址、校验和及状态值，返回 `0` 或 `1`；不合法时抛出 `ProtocolError`。
- 该模块不依赖 pyserial。

### 4.2 `transport.py`

- `SerialConfig` 数据类：`baudrate`、`bytesize`、`parity`、`stopbits`，提供如 `9600 8N1` 的描述。
- `SerialBackend` 协议/接口：支持写入、带超时读取、清空输入缓冲、刷新输出。真实实现基于 `pyserial.Serial`；测试可替换为假实现。
- `RelayTransport`：负责打开端口、切换配置、探测可用参数、发送请求并等待有效响应。端口只打开一次，探测期间修改现有端口参数，避免反复开合端口触发 DTR/RTS 变化。
- 真实串口使用 pyserial，关闭流控（`rtscts=False`、`dsrdtr=False`、`xonxoff=False`），使用传入的端口路径和超时。

### 4.3 `cli.py` 与 `__main__.py`

- 使用 `argparse` 实现子命令和参数校验。
- `pyproject.toml` 注册控制台命令 `relayctl = "relay_control.cli:main"`。
- 同时支持 `python3 -m relay_control`。
- `main(argv=None, backend_factory=...)` 支持测试注入假串口后端。

## 5. 命令行接口

```text
relayctl on ADDR [-p PORT] [--no-feedback] [--no-adaptive] [--timeout SEC]
relayctl off ADDR [-p PORT] [--no-feedback] [--no-adaptive] [--timeout SEC]
relayctl toggle ADDR [-p PORT] [--no-adaptive] [--timeout SEC]
relayctl status ADDR [-p PORT] [--no-adaptive] [--timeout SEC]
```

通用参数：

- `ADDR`：位置参数，整数 `1..254`；超出范围由 argparse 报错并退出码 `2`。
- `-p, --port`：串口路径，默认 `/dev/ttyUSB0`。
- `--timeout`：单次读取/探测等待秒数，默认 `0.2`，必须大于 0。
- `--no-adaptive`：跳过参数扫描，直接以 `9600 8N1` 执行。
- `--no-feedback`：仅 `on`/`off` 可用，分别使用 `0x01`/`0x00`。

操作映射：

| 命令 | 默认操作码 | 加 `--no-feedback` | 需要等待反馈 |
|---|---|---|---|
| `on` | `0x03` | `0x01` | 默认是；加选项后否 |
| `off` | `0x02` | `0x00` | 默认是；加选项后否 |
| `toggle` | `0x04` | 不支持 | 是 |
| `status` | `0x05` | 不支持 | 是 |

输出与退出码：

- `on`/`off` 带反馈成功：校验状态与目标一致后，stdout 输出 `on` 或 `off`。
- `toggle`/`status` 成功：stdout 输出模块返回的 `on` 或 `off`。
- `on`/`off --no-feedback` 成功：帧写入并刷新串口后，stdout 输出 `sent`。
- 运行时错误输出到 stderr，格式以 `relayctl: error: ` 开头。
- 退出码：`0` 成功；`1` 串口访问、探测、超时、协议或状态不匹配错误；`2` 命令行参数错误。

## 6. 串口自适应与收发流程

### 6.1 候选配置

候选顺序确定且可测试：

1. 首先尝试 `9600 8N1`。
2. 随后按固定顺序遍历其余组合：
   - 波特率：`9600, 4800, 19200, 38400, 57600, 115200`
   - 数据位：`8, 7`
   - 校验：`N, E, O`（无、偶、奇）
   - 停止位：`1, 2`
3. 跳过已经尝试过的 `9600 8N1`。

每个候选配置只等待一次 `--timeout`。共 72 个候选（含首选的 `9600 8N1`），默认最坏情况 72 次 × 0.2 秒 = 14.4 秒，用户可通过减小 `--timeout` 缩短扫描时间。

### 6.2 探测流程

探测只发送查询帧（操作码 `0x05`），不会改变继电器状态：

1. 打开一次串口。
2. 对每个候选配置：应用配置，清空输入缓冲；发送该地址的查询帧；在超时时间内读取并验证反馈。
3. 收到满足地址、校验和、状态值要求的帧即认为该配置有效，停止扫描。
4. 所有候选都失败则抛出“未发现可响应设备”错误，错误信息包含端口和已尝试配置数量。
5. 找到有效配置后，使用该配置发送用户请求的实际操作帧，并按其是否需要反馈处理响应。

`toggle` 等有副作用的操作绝不会在参数扫描阶段发送，因此不会因扫描被重复执行。`--no-adaptive` 时不发送探测帧，直接以 `9600 8N1` 发送实际操作帧。

### 6.3 响应读取

- 写入后按字节读取，寻找帧头 `0xA0`；找到后读取后续 3 字节组成候选帧。
- 校验失败的候选帧、地址不匹配的帧应被丢弃，并继续在剩余超时时间内寻找有效帧；全部超时后抛出 `ResponseTimeoutError`。
- 帧头、校验和、地址正确但状态值不是 `0x00/0x01` 时，作为协议错误处理。
- 对于带反馈的 `on`/`off`，若模块返回状态与目标不一致，抛出 `StateMismatchError`，退出码为 `1`。
- 对于不反馈操作，写入后刷新输出缓冲即返回，不等待响应。

## 7. 错误处理

定义统一的 `RelayError` 基类及子类：

- `ProtocolError`：非法地址/操作码、错误帧格式、非法状态值。
- `SerialAccessError`：端口不存在、无权限或串口配置失败。
- `ResponseTimeoutError`：等待有效反馈超时。
- `NoDeviceFoundError`：自适应探测遍历全部候选配置后无响应。
- `StateMismatchError`：反馈状态与期望状态不一致。

CLI 仅捕获 `RelayError` 并转换为 stderr 信息和退出码 `1`；argparse 负责参数错误并退出码 `2`。所有串口资源通过上下文管理确保关闭。

## 8. 测试策略

测试运行环境无真实继电器，因此以协议单元测试和假串口后端测试为主：

- `test_protocol.py`：文档示例帧的构造/校验、地址边界、非法操作码、错误帧头、错误校验和、错误地址、非法状态值。
- `test_transport.py`：用假串口模拟仅在特定非默认配置下响应的设备，验证自适应发现；验证默认配置优先；验证扫描仅发送查询帧；验证无反馈命令先探测查询再发送动作；验证 `--no-adaptive`；验证超时、错帧/错地址被忽略、反馈状态不匹配。
- `test_cli.py`：验证各子命令映射到正确操作码和输出、`sent` 输出、退出码 `0/1/2`、stderr 错误信息。

统一测试命令：

```bash
python3 -m unittest discover -s tests -v
```

真实硬件不在自动化测试范围内。实现完成后需在实机上手工验证：

```bash
relayctl status 1 -p /dev/ttyUSB0
relayctl on 1 -p /dev/ttyUSB0
relayctl off 1 -p /dev/ttyUSB0 --no-feedback
relayctl toggle 1 -p /dev/ttyUSB0
```

并可用串口工具或设备端设置把继电器改为非 9600 8N1 参数，确认自适应探测生效。

## 9. 依赖与打包

- Python `>=3.9`。
- 运行时依赖：`pyserial>=3.5`（当前环境已安装 3.5）。
- 构建后端：setuptools（PEP 621 `pyproject.toml`）。
- 不引入 pytest；测试仅使用标准库 `unittest`。
