#pragma once
#include <stdint.h>
#include "app_config.h"
#include "app.h"
#include "battery.h"
#include "ble.h"
#include "cmd_parser.h"
#include "epd.h"
#include "flash.h"
#include "ota.h"
#include "uart.h"

/*
 * BLOZI Endor Telink0750 (2021-0816 change:D9)
 * MCU: TLSR8359F512ET32 (QFN32)
 * Panel: 7.5" 880x528 3-color BWR (FPC-C001, SSD1677)
 * Power: EPD VDDIO/VCI tied directly to 3.3V VDD (no power enable MOSFET)
 * Debug: P6-1=GND, P6-3=SWS(PA7), P6-5=3.3V (keep PA7 untouched as SWS!)
 */
#define EPD_BUSY    GPIO_PC6  /* FPC Pin 9  (U2 Pin 24) - Active HIGH on SSD1677 */
#define EPD_RESET   GPIO_PC5  /* FPC Pin 10 (U2 Pin 23) - Active LOW */
#define EPD_DC      GPIO_PC4  /* FPC Pin 11 (U2 Pin 22) - LOW=Cmd, HIGH=Data */
#define EPD_CS      GPIO_PB4  /* FPC Pin 12 (U2 Pin 14) - Active LOW */
#define EPD_CLK     GPIO_PB1  /* FPC Pin 13 (U2 Pin 6)  - Bit-banged SPI SCK */
#define EPD_MOSI    GPIO_PA1  /* FPC Pin 14 (U2 Pin 4)  - Bit-banged SPI MOSI */
