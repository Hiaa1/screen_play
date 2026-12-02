# screen_play — 7.5" 三色墨水屏 BLE 驱动与写入接口

面向 **BLOZI Endor Telink0750（TLSR8359 + UC8179 800×480 黑/白/红）** 的精简硬件驱动仓库。

**定位边界**：本仓库只负责两件事——**刷入固件** 与 **提供通用的写入/读电量接口（CLI + Python API）**。任何上层界面排版（如个人助手看板、监控面板、机械臂状态屏）都放在各自应用仓库中，通过本仓库的接口写入屏幕。

---

## 目录结构

```text
screen_play/
  README.md                 本文件（环境安装、写入接口、协议说明）
  FLASH_GUIDE.md            硬件引脚、15 秒一键刷机、新同款屏接入验收
  requirements.txt          Python 依赖（bleak + pillow，及可选 lunardate）
  firmware/
    ATC_Paper.bin           预编译固件（UC8179 800x480 BLE v2，新机直接刷）
    build.sh                Linux x86_64 重编脚本
    src/                    TLSR8359 固件源码
  tools/
    tlsr_tx_flash.py        3 线一键刷机脚本（推荐）
    TLSR825xComFlasher.py   4 线读写脚本（支持备份原厂 512KB）
  host/
    epd_ble.py              核心 Python 写入与遥测 API（纯驱动，无业务逻辑）
    epd_cli.py              统一命令行入口（scan / battery / push / demo）
    push_image.py           兼容旧脚本的薄包装入口
  examples/
    render_calendar.py      最小独立日历排版示例（参考用）
  tests/
    test_epd_ble.py         离线单测（PackBits RLE / 三色量化 / 多机寻址）
```

---

## 快速开始（新电脑 / 新屏幕）

### 1. 安装主机端 Python 环境（macOS / Linux）

```bash
cd /path/to/screen_play
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 2. 新买同款屏幕刷固件（已刷过的跳过）

看 [FLASH_GUIDE.md](FLASH_GUIDE.md) 第 2 节：接 3 根线，执行一次 `tools/tlsr_tx_flash.py` 刷入现成的 `firmware/ATC_Paper.bin`（约 15 秒），插回电池即可。

### 3. 扫描设备 & 推送测试卡

```bash
# 查看附近所有 7.5 寸墨水屏的硬件 MAC、系统地址、实时电量
.venv/bin/python host/epd_cli.py scan

# 推送测试卡验收（单块屏可省 --address；多块屏必须指定 MAC 或地址）
.venv/bin/python host/epd_cli.py demo --address A4:C1:38:XX:XX:XX
```

---

## 多块同款屏幕如何区分（重要）

每块板子出厂都有独立的蓝牙硬件 MAC（`A4:C1:38:XX:XX:XX`），烧录 `ATC_Paper.bin` 不会覆盖它。

- **查询每块屏的标识**：运行 `.venv/bin/python host/epd_cli.py scan`（或加 `--json`）。
- **`--address` 支持 4 种写法**（不区分大小写）：
  1. 完整硬件 MAC：`A4:C1:38:11:22:33`（**最推荐**，跨 macOS/Linux 电脑不变）
  2. 无冒号 MAC 或后 6 位：`a4c138112233` / `112233`
  3. 蓝牙名：`B75_112233`
  4. macOS CoreBluetooth UUID：`00000000-1111-2222-3333-444444444444`
- **防误刷保护**：如果附近同时检测到 **≥ 2 块屏** 且调用时未传 `--address`，`epd_ble.py` 会**主动拒绝推送**并打印所有发现的屏幕列表，避免误刷到别人或另一块屏幕上。

---

## 写入接口文档

### 方式一：命令行接口（`host/epd_cli.py`，适合跨语言 / 子进程调用）

#### 1) `scan` — 扫描附近屏幕与电量

```bash
.venv/bin/python host/epd_cli.py scan [--timeout 6] [--json]
```

`--json` 输出示例：
```json
[
  {
    "name": "B75_112233",
    "address": "00000000-1111-2222-3333-444444444444",
    "mac": "A4:C1:38:11:22:33",
    "rssi": -58,
    "battery_pct": 85,
    "battery_mv": 2966
  }
]
```

#### 2) `battery` — 读取指定屏幕电量

```bash
.venv/bin/python host/epd_cli.py battery [--address <MAC|UUID>] [--timeout 6] [--json]
```

`--json` 输出示例：`{"battery_pct": 85, "battery_mv": 2966}`

#### 3) `push` — 推送任意图片（PNG / JPG / BMP）

```bash
.venv/bin/python host/epd_cli.py push /path/to/image.png \
  --address A4:C1:38:11:22:33 \
  --fit contain \
  --rotate 0 \
  --save-preview /tmp/preview.png
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `image` | 必填 | 输入图片路径（支持任意分辨率，自动缩放到 `800×480`） |
| `--address` | 空（仅单屏自动发现） | 目标屏幕 MAC / 后 6 位 / BLE 名 / OS UUID |
| `--fit` | `contain` | `contain`（白边等比居中）/ `cover`（裁剪铺满）/ `stretch`（拉伸） |
| `--rotate` | `0` | 逆时针旋转角度：`0` / `90` / `180` / `270` |
| `--dither` | 关闭 | 照片类图像开启 Floyd-Steinberg 三色抖动；文字/UI 保持关闭更锐利 |
| `--mode` | `0` | 面板初始化波形：`0`（默认校准参数，低串扰）/ `1`（纯 OTP） |
| `--safe` | 关闭 | 逐包等待 BLE 确认（更慢，默认每 8 包同步一次已足够稳定） |
| `--wait` | 关闭 | 保持蓝牙连接直到墨水屏刷新结束（约 15–25s）；默认触发刷新即返回 |
| `--save-preview` | 空 | 保存量化后的真实 3 色 `800×480` PNG 预览图 |
| `--dry-run` | 关闭 | 仅量化与保存预览，不连接蓝牙 |

#### 4) `demo` — 推送方向与三色验收测试卡

```bash
.venv/bin/python host/epd_cli.py demo [--address <MAC|UUID>] [--label DESK-1] [--rotate 0] [--dry-run --save-preview /tmp/demo.png]
```

---

### 方式二：Python API（`host/epd_ble.py`，适合 Python 上层直接集成）

```python
import asyncio
import sys
sys.path.insert(0, "/path/to/screen_play/host")

from epd_ble import push_image, push_planes, quantize_bwr, read_battery, scan_devices

async def main():
    # 1. 扫描所有屏幕
    devices = await scan_devices(timeout=6.0)
    for d in devices:
        print(d.mac, d.address, d.battery_pct, d.battery_mv)

    # 2. 读电量
    pct, mv = await read_battery(address="A4:C1:38:11:22:33")

    # 3. 直接推图片路径或 PIL.Image 对象
    res = await push_image(
        "/tmp/dashboard.png",          # 也支持传 PIL.Image.Image
        address="A4:C1:38:11:22:33",   # 单块屏可传 None
        dither=False,
        rotate=0,
        fast=True,
    )
    print(f"Pushed to {res.device.mac} in {res.transfer_seconds:.2f}s")

asyncio.run(main())
```

常用导出符号：
- `EPD_WIDTH = 800`、`EPD_HEIGHT = 480`、`PLANE_BYTES = 48000`
- `WHITE = (255, 255, 255)`、`BLACK = (0, 0, 0)`、`RED = (210, 30, 30)`
- `scan_devices(timeout=6.0) -> list[EpdDeviceInfo]`
- `read_battery(address=None, timeout=6.0) -> tuple[int | None, int | None]`
- `prepare_image(source, *, rotate=0, fit="contain") -> PIL.Image`
- `quantize_bwr(img, dither=False) -> tuple[bytes, bytes]`（返回两个 48,000B 平面）
- `planes_to_preview(bw_plane, red_plane) -> PIL.Image`
- `push_planes(bw_plane, red_plane, address=None, init_mode=0, fast=True, wait_done=False) -> PushResult`
- `push_image(source, *, address=None, ...) -> PushResult | None`

---

## 底层 BLE v2 协议简表（对齐 `firmware/src/epd_ble_service.c`）

若需用 C++/Rust/Go/iOS/Android 自行实现客户端，直接按以下规范读写 GATT 特征即可：

- **GATT 特征 UUID**：`4b646063-6264-f3a7-8941-e65356ea82fe`（Read / Write / Write Without Response）
- **画布尺寸**：`800 × 480`，MSB-first，按行主序；BW 与 RED 各 `48,000` 字节：
  - 白：`BW=1, RED=0` | 黑：`BW=0, RED=0` | 红：`BW=1, RED=1`
- **写入命令**：

| Opcode | Payload | 说明 |
| --- | --- | --- |
| `0x30` | `[0x30, init_mode]` | `BEGIN_FRAME`：复位计数、初始化屏幕并打开 BW RAM（`init_mode=0` 为默认） |
| `0x31` | `[0x31, rle_bytes...]` | `WRITE_RLE`：PackBits 流（`hdr<=127` 读 `hdr+1` 字节原样数据；`hdr>=128` 重复下 1 字节 `257-hdr` 次） |
| `0x35` | `[0x35, raw_bytes...]` | `WRITE_RAW`：未压缩原始字节流 |
| `0x32` | `[0x32]` | `SWITCH_RED`：结束 BW 平面（不足 48,000B 自动补 `0xFF` 白），切换到 RED RAM |
| `0x33` | `[0x33]` | `COMMIT_REFRESH`：结束 RED 平面（不足自动补 `0x00`），异步触发全刷并在完成后自动休眠 |
| `0x34` | `[0x34]` | `ABORT`：中止传输并让面板休眠 |

- **读取状态**（Read 同一特征返回 8 字节 `<BBHHBB`）：
  `[stream_active, update_state, bw_bytes(u16 LE), red_bytes(u16 LE), last_err, proto_ver=0x02]`
  提交 `0x33` 前应先读一次确认 `bw_bytes == 48000`、`red_bytes == 48000` 且 `last_err == 0`。
- **广播电量遥测**（Service Data UUID `0000181a-0000-1000-8000-00805f9b34fb`）：
  `[MAC(6B), Temp(2B), Humi(1B), BatPct(1B), BatMv(2B BE), Counter(1B)]`

---

## 离线测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## 视觉设计注意事项（UC8179 三色屏实测经验）

- **避免大面积纯黑底配红字**：UC8179 红粒子在纯黑底上暗淡难辨，白底黑字/红字或白底黑框徽章对比度最高。
- **避免顶到顶的大面积纯红实心条**：高密度纯红块可能引起轻微纵向串扰，优先用细红线、红框与点缀徽章。

## 致谢与许可

- 固件底层与刷机工具基于 [atc1441/ATC_TLSR_Paper](https://github.com/atc1441/ATC_TLSR_Paper) 与 pvvx 的 Telink SWS Flasher 适配改造。
- 许可协议：MIT（见 [LICENSE](LICENSE)）。
