#pragma once
#include <stdint.h>

/* 7.5" 3-color BWR UC8179 / GD7965 (GDEW075Z08 / GDEY075Z08 / FPC-C001 20.08.20) */
#define EPD_750_WIDTH       800
#define EPD_750_HEIGHT      480
#define EPD_750_ROW_BYTES   (EPD_750_WIDTH / 8)                  /* 100 bytes */
#define EPD_750_PLANE_BYTES (EPD_750_ROW_BYTES * EPD_750_HEIGHT) /* 48000 bytes */

/*
 * Init preset modes for testing booster/OTP compatibility on 2.2-ohm RESE board:
 *   0 = Strong booster (0x06=0x37,0x37,0x3F,0x17) + 5-byte 0x01 incl. VDHR=0x3F
 *   1 = Pure OTP defaults (do NOT override 0x01 or 0x06; use factory calibrated booster)
 *   2 = GDEY075Z08 (0x50=0x13,0x07 + strong booster)
 *   3 = Clear screen pure white (pure OTP)
 */
typedef struct {
    uint8_t use_pwr;  /* 1 = send 0x01 + 0x06, 0 = pure OTP */
    uint8_t pwr0;     /* 0x01 byte 0 (e.g. 0x07) */
    uint8_t pwr1;     /* 0x01 byte 1 VGHL_LV (e.g. 0x00=+-20V, 0x07, 0x17) */
    uint8_t vdh;      /* 0x01 byte 2 (e.g. 0x3F) */
    uint8_t vdl;      /* 0x01 byte 3 (e.g. 0x3F) */
    uint8_t vdhr;     /* 0x01 byte 4 (0xFF = omit 5th byte; else e.g. 0x03..0x3F) */
    uint8_t vcom;     /* 0x82 VCM_DC (0xFF = omit/OTP; else e.g. 0x0E..0x32) */
    uint8_t tcon;     /* 0x60 TCON (e.g. 0x22) */
} epd_tune_cfg_t;

extern epd_tune_cfg_t epd_custom_cfg;

void EPD_750_Init(uint8_t mode);
void EPD_750_BeginBW(void);
void EPD_750_BeginRed(void);
void EPD_750_EndStream(void);
void EPD_750_TriggerRefresh(void);
void EPD_750_PowerOffAndSleep(void);
void EPD_750_DeepSleep(void);
void EPD_750_DrawTestPatternAsync(uint8_t mode);
