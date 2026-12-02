# 7.5" 三色墨水屏（BLOZI Endor Telink0750）刷机与新机接入指南

本指南适用于 **BLOZI Endor Telink0750（`2021-0816 change:D9`）** 7.5 寸三色电子价签。  
**同型号新机器直接刷入仓库内现成的 `firmware/ATC_Paper.bin` 即可，无需重新编译固件。**

---

## 1. 硬件规格与引脚

- **主控**：`TLSR8359F512ET32`（QFN32，512KB Flash，64KB RAM）
- **屏幕**：7.5 寸三色 `800×480`（`UC8179 / GD7965`，`FPC-C001 20.08.20`，黑/白/红）
- **EPD 6 线 SPI**：`BUSY=PC6` | `RESET=PC5` | `DC=PC4` | `CS=PB4` | `CLK=PB1` | `MOSI=PA1`
- **烧录焊盘 `P6`**（主板边排 2×3 焊盘）：
  - `P6-1`（左上方形焊盘）= **`GND`**
  - `P6-3`（第二排左）= **`SWS`**（`PA7`）
  - `P6-5`（第三排左）= **`3.3V`**（直通电池 `+` 与屏幕供电）

> **⚠️ 断电与电压警告**
> 1. 接线与烧录前**务必拔掉板子左侧的原装电池插头**（`PWR1` / `PWR3`）。
> 2. **只能接 3.3V，绝对不能接 5V**，否则会直接烧毁 TLSR8359 与墨水屏！

---

## 2. 一键刷入现成固件（推荐：新同款屏 15 秒搞定）

仓库里的 [firmware/ATC_Paper.bin](firmware/ATC_Paper.bin)（约 60KB）已经包含完整的 **UC8179 800×480 BLE v2 流式推图 + 181A 电量广播固件**。

> **关于多台同款机器的 MAC 区分**：  
> `ATC_Paper.bin` 只写入 `0x00000`–`0x0EA44`（约 60KB），**不会覆盖**每块主板出厂烧录在 `0x76000` 的独立蓝牙 MAC。因此你给第 2 台、第 3 台同款屏刷入**完全相同的 `.bin`** 后，它们天生拥有不同的硬件 MAC（`A4:C1:38:XX:XX:XX`）和 BLE 地址，不会互相干扰。

### 2.1 三线接法（仅需 `GND / 3.3V / TX`，无需电阻）

```text
USB-TTL 模块（确认拨到 3.3V 档）       价签主板 P6
  GND   ───────────────────────────▶  P6-1 (GND)
  3.3V  ───────────────────────────▶  P6-5 (3.3V，先虚搭，按提示断一下再搭上)
  TX    ───────────────────────────▶  P6-3 (SWS)
```

### 2.2 执行刷机命令

先确保当前 Python 装有 `pyserial`（`pip install pyserial`），查串口名：
- macOS：`ls /dev/cu.usbserial* /dev/cu.wchusbserial*`
- Linux：`/dev/ttyUSB0`（若权限不足执行 `sudo usermod -aG dialout $USER` 或临时加 `sudo`）

运行 3 线一键刷机脚本 [tools/tlsr_tx_flash.py](tools/tlsr_tx_flash.py)：

```bash
python3 tools/tlsr_tx_flash.py -p /dev/ttyUSB0 firmware/ATC_Paper.bin
```

看到终端打印：
```text
[activate] Sending SWS CPU-stop for 5.0s — power-cycle 3.3V NOW!
```
立即在 **5 秒窗口内**把 `P6-5` 的 **3.3V 杜邦线断开 0.5 秒再重新搭上**。随后脚本会自动解锁 Flash、擦除并写入 60KB 固件，约 10–15 秒后打印 `[done] Wrote ... Soft-resetting MCU...` 即完成。

---

## 3. 可选：先备份原厂 512KB 固件再刷（4 线双向接法）

如果你想保留原厂 512KB 价签固件以便日后还原，按下面接线（多一根 `RX` 和一颗 `470Ω–1kΩ` 电阻）：

```text
USB-TTL 模块                 价签主板 P6
  GND   ───────────────────▶  P6-1 (GND)
  3.3V  ───────────────────▶  P6-5 (3.3V)
  RX    ───────────────────▶  P6-3 (SWS)
  TX    ──[ 470Ω ~ 1kΩ ]───▶  P6-3 (SWS)
```

使用 [tools/TLSR825xComFlasher.py](tools/TLSR825xComFlasher.py)：

```bash
# 1) 备份原厂 512KB（提示激活时把 3.3V 断电再上电）
python3 tools/TLSR825xComFlasher.py -p /dev/ttyUSB0 -b 460800 -t 3000 rf 0 0x80000 stock_endor_0750_512k.bin

# 2) 解锁 Flash 写保护
python3 tools/TLSR825xComFlasher.py -p /dev/ttyUSB0 -b 460800 -t 3000 u

# 3) 写入固件
python3 tools/TLSR825xComFlasher.py -p /dev/ttyUSB0 -b 460800 -t 3000 wf 0 firmware/ATC_Paper.bin
```

### 备选：Chrome 浏览器免装工具写入（3 线）

1. 用 Chrome 打开 `https://atc1441.github.io/ATC_TLSR_Paper_UART_Flasher.html`
2. 选择串口，波特率 `460800`，`Atime` 选 `3 sec`
3. 点 **Unlock Flash**（3 秒内断电再接上 `3.3V`）
4. 选文件 `firmware/ATC_Paper.bin`，点 **Write to Flash**（3 秒内断电再接上 `3.3V`）

---

## 4. 新机通电与两步验收

刷写完成后，**拔掉 USB-TTL 全部连线**，插回原装电池：

### 第一步：扫描拿到这块屏的专属 MAC 和电量

```bash
.venv/bin/python host/epd_cli.py scan
```

预期输出类似：
```text
发现 1 块 7.5 寸墨水屏：
  1. B75_345678 | MAC=A4:C1:38:34:56:78 | addr=00000000-... | bat=85% (2966mV)
```
> 记下这块屏的 **MAC**（例如 `A4:C1:38:34:56:78`）。即使 macOS 缓存把名称短暂显示成旧名 `ESL`，`MAC=` 字段永远是该板子独一无二的硬件地址，跨电脑也不会变。

### 第二步：推送内置测试卡验收方向与三色

```bash
.venv/bin/python host/epd_cli.py demo --address A4:C1:38:34:56:78 --label DESK-2
```

- BLE 传输约 **4–6 秒**，随后墨水屏开始三色全刷（耗时约 **15–25 秒**）。
- 刷新完成后检查：
  1. 白底黑框 + 红色 `BLE v2` 徽章 + 当天日期清晰无花屏；
  2. 如果画面上下颠倒，之后推图统一加 `--rotate 180`（或在应用配置中设 `ASSISTANT_EINK_ROTATE=180`）。

---

## 5. （可选）从源码重新编译固件

仅在需要修改 C 驱动时才需要重编。仓库为保持轻巧未提交 180MB+ 交叉编译工具链，重编前先在 Linux x86_64（例如 Ubuntu 24.04）准备 Telink `tc32_linux` 工具链：

```bash
sudo apt-get update && sudo apt-get install -y make python3
# 若本机尚无 firmware/tc32_linux，从上游拷贝一次工具链：
git clone --depth=1 https://github.com/atc1441/ATC_TLSR_Paper.git /tmp/ATC_TLSR_Paper
cp -a /tmp/ATC_TLSR_Paper/Firmware/tc32_linux firmware/tc32_linux

cd firmware
./build.sh
```

编译产物会覆盖更新 `firmware/ATC_Paper.bin`。
