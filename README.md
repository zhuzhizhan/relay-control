# 串口继电器控制工具操作说明

本项目根据 `串口继电器指令表.xlsx` 实现，用于通过串口控制继电器开关。

支持功能：

- 打开、关闭、取反继电器
- 查询继电器当前状态
- 带反馈与不反馈两种操作模式
- 默认使用 `9600 8N1`
- 默认开启自适应串口参数探测，自动匹配波特率、数据位、校验位、停止位
- 提供单文件脚本 `relayctl.py` 和 Python 包两种使用方式

## 继电器通道定义

当前项目板卡的继电器地址与功能对应关系如下：

| 继电器 | 地址 | 功能 |
|---|---:|---|
| 继电器 1 | `1` | 控制电源开关 |
| 继电器 2 | `2` | 控制系统 reset |
| 继电器 3 | `3` | 控制系统进入 maskrom |
| 继电器 4 | `4` | 控制系统进入 recovery |

示例：

```bash
# 控制电源开关
relayctl on 1 -p /dev/ttyUSB0
relayctl off 1 -p /dev/ttyUSB0

# 控制系统 reset
relayctl on 2 -p /dev/ttyUSB0
relayctl off 2 -p /dev/ttyUSB0

# 控制系统进入 maskrom
relayctl on 3 -p /dev/ttyUSB0

# 控制系统进入 recovery
relayctl on 4 -p /dev/ttyUSB0
```

继电器实际吸合/释放对应的电平与动作时序由板卡接线和系统设计决定，操作前请确认当前板卡定义。

## 目录结构

```text
relay-control/
├── relayctl.py                 # 独立单文件控制脚本（推荐直接使用）
├── relay_control/              # Python 包实现
│   ├── cli.py                  # 命令行入口
│   ├── protocol.py             # 协议帧编解码
│   ├── transport.py            # 串口读写与自适应探测
│   └── errors.py               # 异常类型
├── tests/                      # 自动化测试
├── docs/                       # 设计与实现计划文档
├── 串口继电器指令表.xlsx        # 协议依据
└── README.md
```

## 环境要求

- Python 3.9 及以上
- pyserial 3.5 及以上（当前系统已安装于 `/usr/lib/python3/dist-packages`）
- Linux 串口设备，例如 `/dev/ttyUSB0`、`/dev/ttyACM0`

## 快速开始

### 1. 单文件脚本方式（推荐）

进入项目目录：

```bash
cd /home/zzz/code/zzz/relay-control
```

查看帮助和版本：

```bash
python3 relayctl.py --help
python3 relayctl.py --version
```

如果当前用户没有串口访问权限，可使用 `sudo`：

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0
```

### 2. 配置串口权限（推荐，之后可不用 sudo）

将当前用户加入 `dialout` 组：

```bash
sudo usermod -aG dialout "$USER"
```

重新登录后生效，然后直接运行：

```bash
relayctl status 1 -p /dev/ttyUSB0
```

或者临时授权设备：

```bash
sudo chmod a+rw /dev/ttyUSB0
relayctl status 1 -p /dev/ttyUSB0
```

### 3. 已安装的 `relayctl` 命令

本项目已以用户级可编辑模式安装：

```bash
relayctl --help
relayctl --version
```

也可以使用模块方式运行：

```bash
cd /home/zzz/code/zzz/relay-control
python3 -m relay_control status 1 -p /dev/ttyUSB0
```

注意：`sudo` 默认不会加载用户级安装，若必须使用 `sudo` 执行已安装命令，可改用：

```bash
sudo env PYTHONPATH=/home/zzz/code/zzz/relay-control \
  python3 -m relay_control status 1 -p /dev/ttyUSB0
```

或直接使用无需安装的单文件脚本：

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0
```

## 命令格式

```text
relayctl.py on     ADDRESS [-p PORT] [--timeout SEC] [--no-adaptive] [--no-feedback]
relayctl.py off    ADDRESS [-p PORT] [--timeout SEC] [--no-adaptive] [--no-feedback]
relayctl.py toggle ADDRESS [-p PORT] [--timeout SEC] [--no-adaptive]
relayctl.py status ADDRESS [-p PORT] [--timeout SEC] [--no-adaptive]
```

已安装的 `relayctl` 命令格式相同，只需把 `relayctl.py` 替换为 `relayctl`。

### 子命令

| 子命令 | 功能 | 默认操作码 | `--no-feedback` | 反馈行为 |
|---|---|---:|---|---|
| `on` | 打开继电器 | `0x03` 开（反馈） | 支持，使用 `0x01` 开（不反馈） | 默认等待并校验状态为开 |
| `off` | 关闭继电器 | `0x02` 关（反馈） | 支持，使用 `0x00` 关（不反馈） | 默认等待并校验状态为关 |
| `toggle` | 取反继电器 | `0x04` 取反（反馈） | 不支持 | 等待返回取反后的状态 |
| `status` | 查询状态 | `0x05` 查询（反馈） | 不支持 | 等待并输出当前状态 |

### 参数

| 参数 | 必填 | 默认值 | 说明 |
|---|---|---|---|
| `ADDRESS` | 是 | 无 | 继电器地址，范围 `1..254` |
| `-p PORT`, `--port PORT` | 否 | `/dev/ttyUSB0` | 串口设备路径 |
| `--timeout SEC` | 否 | `0.2` | 单次读取/探测等待秒数，必须大于 0 |
| `--no-adaptive` | 否 | 关闭 | 禁用自适应探测，固定使用 `9600 8N1` |
| `--no-feedback` | 否 | 关闭 | 仅 `on`/`off` 可用，不等待反馈 |
| `-h`, `--help` | 否 | 无 | 显示帮助 |
| `--version` | 否 | 无 | 显示版本号 |

## 使用示例

```bash
# 查询 1 号继电器状态
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0

# 打开 1 号继电器（等待反馈）
sudo python3 relayctl.py on 1 -p /dev/ttyUSB0

# 关闭 1 号继电器（等待反馈）
sudo python3 relayctl.py off 1 -p /dev/ttyUSB0

# 关闭 1 号继电器（不等待反馈）
sudo python3 relayctl.py off 1 -p /dev/ttyUSB0 --no-feedback

# 取反 2 号继电器
sudo python3 relayctl.py toggle 2 -p /dev/ttyUSB0

# 禁用自适应探测，固定 9600 8N1
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0 --no-adaptive

# 设置单次探测超时为 0.5 秒
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0 --timeout 0.5

# 组合参数
sudo python3 relayctl.py on 3 -p /dev/ttyACM0 --timeout 0.5 --no-adaptive
```

如果已将用户加入 `dialout` 组并重新登录，可以去掉 `sudo`：

```bash
relayctl status 1 -p /dev/ttyUSB0
```

## 自适应串口说明

未指定 `--no-adaptive` 时默认执行自适应探测：

1. 首先使用 `9600 8N1` 发送查询帧探测。
2. 若无响应，则依次尝试以下 72 组组合：
   - 波特率：`9600`、`4800`、`19200`、`38400`、`57600`、`115200`
   - 数据位：`8`、`7`
   - 校验位：`N`（无校验）、`E`（偶校验）、`O`（奇校验）
   - 停止位：`1`、`2`
3. 找到能返回有效响应的配置后，使用该配置发送实际操作命令。
4. 探测阶段只发送查询指令（`0x05`），不会发送开、关、取反指令，避免误动作。
5. 默认超时为每次探测 `0.2` 秒，最坏情况下完整扫描约需十几秒。可减小 `--timeout` 或使用 `--no-adaptive` 加快返回。
6. `--no-adaptive` 时直接按 `9600 8N1` 执行，不发送探测帧。

## 输出与退出码

| 情况 | 标准输出 | 标准错误 | 退出码 |
|---|---|---|---:|
| `on`/`off` 带反馈成功 | `on` 或 `off` | 无 | `0` |
| `toggle` 成功 | 取反后的 `on` 或 `off` | 无 | `0` |
| `status` 成功 | 当前状态 `on` 或 `off` | 无 | `0` |
| `on`/`off --no-feedback` 成功 | `sent` | 无 | `0` |
| 串口打开/权限失败 | 无 | `relayctl: error: ...` | `1` |
| 等待响应超时 | 无 | `relayctl: error: ...` | `1` |
| 自适应扫描未发现设备 | 无 | `relayctl: error: ...` | `1` |
| 反馈状态与预期不一致 | 无 | `relayctl: error: ...` | `1` |
| 地址、超时等参数错误 | 无 | argparse 错误信息 | `2` |

## 协议说明

请求帧格式固定 4 字节：

```text
A0 ADDR OP CHECKSUM
```

- `A0`：起始标志
- `ADDR`：继电器地址，`0x01..0xFE`，对应 `1..254` 路
- `OP`：操作码
- `CHECKSUM`：`(A0 + ADDR + OP) & 0xFF`

操作码：

| 操作码 | 含义 | 是否反馈 |
|---|---|---|
| `0x00` | 关 | 不反馈 |
| `0x01` | 开 | 不反馈 |
| `0x02` | 关 | 反馈 |
| `0x03` | 开 | 反馈 |
| `0x04` | 取反 | 反馈 |
| `0x05` | 查询状态 | 反馈 |

反馈帧格式相同：`A0 ADDR STATE CHECKSUM`，其中 `STATE` 为 `0x00` 表示关，`0x01` 表示开。

地址 1 常用指令示例：

```text
on                 A0 01 03 A4
on  --no-feedback  A0 01 01 A2
off                A0 01 02 A3
off --no-feedback  A0 01 00 A1
toggle             A0 01 04 A5
status             A0 01 05 A6
```

## 常见问题排查

### 1. `Permission denied: '/dev/ttyUSB0'`

当前用户没有串口访问权限。执行：

```bash
sudo usermod -aG dialout "$USER"
```

重新登录后重试；或临时执行：

```bash
sudo chmod a+rw /dev/ttyUSB0
```

### 2. `sudo ~/.local/bin/relayctl ...` 报 `ModuleNotFoundError: relay_control`

root 环境不会加载用户级安装。改用：

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0
```

或：

```bash
sudo env PYTHONPATH=/home/zzz/code/zzz/relay-control \
  python3 -m relay_control status 1 -p /dev/ttyUSB0
```

### 3. `python cli.py ...` 报 `attempted relative import with no known parent package`

`cli.py` 是包内模块，不能直接作为脚本运行。请使用：

```bash
python3 -m relay_control status 1 -p /dev/ttyUSB0
```

或直接使用单文件脚本：

```bash
python3 relayctl.py status 1 -p /dev/ttyUSB0
```

### 4. 一直超时或提示 `no relay response`

确认：

- 串口路径正确，例如 `/dev/ttyUSB0`
- 继电器已上电并正确连接
- 地址是否正确（默认 1 到 254）
- 先用固定参数测试：

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0 --no-adaptive --timeout 0.5
```

如果固定 `9600 8N1` 无响应，再使用自适应模式并适当增大超时：

```bash
sudo python3 relayctl.py status 1 -p /dev/ttyUSB0 --timeout 0.5
```

### 5. 反馈状态与预期不一致

例如执行 `on` 时返回 `off`，工具会报错并以退出码 1 结束。检查继电器实际状态、接线和地址是否正确。

## 自动化测试

运行完整测试：

```bash
python3 -m unittest discover -s tests -v
```

当前测试共 40 项，覆盖协议帧、地址/操作校验、反馈与超时、自适应配置发现、无反馈操作、CLI 输出与退出码等。

## 说明

- 所有自动化测试均基于假串口后端，不依赖真实继电器。
- 当前环境中的真实硬件验证尚未完成；使用真实设备前请先按上述命令测试 `status` 和 `on/off`。
- 当前目录不是 git 仓库，项目不会自动执行提交。
