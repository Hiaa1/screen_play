#include <stdint.h>
#include "tl_common.h"
#include "main.h"
#include "epd_spi.h"
#include "epd_bwr_750_ssd1677.h"
#include "drivers.h"

/*
 * UC8179 / GD7965 driver for 7.5" 800x480 3-color (BWR) e-paper panel
 * (GDEW075Z08 / GDEY075Z08 / FPC-C001 20.08.20 on Endor Telink0750 with 2.2-ohm RESE).
 *   - BUSY pin (PC6): active LOW (0 = busy, 1 = idle)
 *   - 0x10 BW RAM:  bit 1 = white, bit 0 = black
 *   - 0x13 RED RAM: bit 1 = red,   bit 0 = no red
 */

RAM epd_tune_cfg_t epd_custom_cfg = { 0, 0x07, 0x00, 0x3F, 0x3F, 0x03, 0xFF, 0x22 };

_attribute_ram_code_ void EPD_750_Init(uint8_t mode)
{
    EPD_init();
    EPD_POWER_ON();

    /* Hardware reset */
    gpio_write(EPD_RESET, 1);
    WaitMs(20);
    gpio_write(EPD_RESET, 0);
    WaitMs(20);
    gpio_write(EPD_RESET, 1);
    WaitMs(50);
    EPD_WaitBusy(2000);

    if (mode == 5)
    {
        /* Custom live-tuned parameters sent via BLE 0x20 */
        if (epd_custom_cfg.use_pwr)
        {
            EPD_WriteCmd(0x01);
            EPD_WriteData(epd_custom_cfg.pwr0);
            EPD_WriteData(epd_custom_cfg.pwr1);
            EPD_WriteData(epd_custom_cfg.vdh);
            EPD_WriteData(epd_custom_cfg.vdl);
            if (epd_custom_cfg.vdhr != 0xFF)
                EPD_WriteData(epd_custom_cfg.vdhr);

            EPD_WriteCmd(0x06);
            EPD_WriteData(0x17);
            EPD_WriteData(0x17);
            EPD_WriteData(0x28);
            EPD_WriteData(0x17);
        }
    }
    else if (mode == 0 || mode == 2)
    {
        /*
         * Golden calibrated profile (Test C) for Endor Telink0750 (2.2-ohm RESE):
         *   VGH=+20V / VGL=-20V (0x00), VDH=+10V / VDL=-10V (0x26), VDHR=+2.4V (0x00)
         *   Reduces boost load on 2.2-ohm RESE and minimizes red->black column crosstalk.
         */
        EPD_WriteCmd(0x01);
        EPD_WriteData(0x07);
        EPD_WriteData(0x00);
        EPD_WriteData(0x26);
        EPD_WriteData(0x26);
        EPD_WriteData(0x00);

        EPD_WriteCmd(0x06);
        EPD_WriteData(0x17);
        EPD_WriteData(0x17);
        EPD_WriteData(0x28);
        EPD_WriteData(0x17);
    }
    else if (mode == 4)
    {
        /* Standard Waveshare / GxEPD2 UC8179 power + booster */
        EPD_WriteCmd(0x01);
        EPD_WriteData(0x07);
        EPD_WriteData(0x07);
        EPD_WriteData(0x3F);
        EPD_WriteData(0x3F);

        EPD_WriteCmd(0x06);
        EPD_WriteData(0x17);
        EPD_WriteData(0x17);
        EPD_WriteData(0x28);
        EPD_WriteData(0x17);
    }
    /* mode 1 & 3: intentionally skip 0x01 and 0x06 to use factory OTP booster settings */

    /* Panel setting: KWR 3-color mode, OTP LUT (0x0F) */
    EPD_WriteCmd(0x00);
    EPD_WriteData(0x0F);

    /* Resolution setting: 800 x 480 */
    EPD_WriteCmd(0x61);
    EPD_WriteData((EPD_750_WIDTH >> 8) & 0xFF);
    EPD_WriteData(EPD_750_WIDTH & 0xFF);
    EPD_WriteData((EPD_750_HEIGHT >> 8) & 0xFF);
    EPD_WriteData(EPD_750_HEIGHT & 0xFF);

    /* Dual SPI off */
    EPD_WriteCmd(0x15);
    EPD_WriteData(0x00);

    /* VCOM and data interval setting */
    EPD_WriteCmd(0x50);
    EPD_WriteData(mode == 2 ? 0x13 : 0x11);
    EPD_WriteData(0x07);

    /* TCON setting: wider non-overlap (0x66) in golden mode 0 to suppress crosstalk */
    EPD_WriteCmd(0x60);
    if (mode == 5)
        EPD_WriteData(epd_custom_cfg.tcon);
    else if (mode == 0 || mode == 2)
        EPD_WriteData(0x66);
    else
        EPD_WriteData(0x22);

    /* VCOM_DC setting: -0.1V (0x00) in golden mode 0, or custom in mode 5 */
    if (mode == 5 && epd_custom_cfg.vcom != 0xFF)
    {
        EPD_WriteCmd(0x82);
        EPD_WriteData(epd_custom_cfg.vcom);
    }
    else if (mode == 0 || mode == 2)
    {
        EPD_WriteCmd(0x82);
        EPD_WriteData(0x00);
    }

    /* Power ON AFTER panel/booster configuration */
    EPD_WriteCmd(0x04);
    WaitMs(100);
    EPD_WaitBusy(5000);

    /*
     * CRITICAL: Select internal temperature sensor (0x41 = 0x00) and trigger
     * temperature reading (0x40). Without 0x41=0x00, UC8179 reads 0.5C and
     * selects the freezing-temperature overdriven LUT, causing severe red->black crosstalk!
     */
    EPD_WriteCmd(0x41);
    EPD_WriteData(0x00);
    WaitMs(20);
    EPD_WriteCmd(0x40);
    WaitMs(100);
    EPD_WaitBusy(1000);
}

_attribute_ram_code_ void EPD_750_BeginBW(void)
{
    EPD_WriteCmd(0x10);
    EPD_StartData();
}

_attribute_ram_code_ void EPD_750_BeginRed(void)
{
    EPD_WriteCmd(0x13);
    EPD_StartData();
}

_attribute_ram_code_ void EPD_750_EndStream(void)
{
    EPD_EndData();
}

_attribute_ram_code_ void EPD_750_TriggerRefresh(void)
{
    EPD_WriteCmd(0x12);
    WaitMs(100);
}

_attribute_ram_code_ void EPD_750_PowerOffAndSleep(void)
{
    EPD_WriteCmd(0x02);
    EPD_WaitBusy(3000);
    EPD_WriteCmd(0x07);
    EPD_WriteData(0xA5);
    EPD_POWER_OFF();
}

_attribute_ram_code_ void EPD_750_DeepSleep(void)
{
    EPD_750_PowerOffAndSleep();
}

static _attribute_ram_code_ uint8_t test_pattern_bw_byte(uint16_t xb, uint16_t y)
{
    if (y < 16 || y >= (EPD_750_HEIGHT - 16))
        return 0x00; /* Top/Bottom black border */
    if (xb < 2 || xb >= (EPD_750_ROW_BYTES - 2))
        return 0xFF; /* Left/Right red border */

    if (y < 160)
    {
        if (xb >= 30 && xb < 70 && y >= 50 && y < 126)
            return 0x00;
        return 0xFF;
    }
    else if (y < 320)
    {
        if (xb >= 30 && xb < 70 && y >= 200 && y < 280)
            return 0xFF;
        return 0x00;
    }
    else
    {
        uint8_t stripe = ((xb - 2) / 12) % 3;
        if (stripe == 2)
            return 0x00;
        return 0xFF;
    }
}

static _attribute_ram_code_ uint8_t test_pattern_red_byte(uint16_t xb, uint16_t y)
{
    if (y < 16 || y >= (EPD_750_HEIGHT - 16))
        return 0x00;
    if (xb < 2 || xb >= (EPD_750_ROW_BYTES - 2))
        return 0xFF; /* Left/Right red border */

    if (y >= 320)
    {
        uint8_t stripe = ((xb - 2) / 12) % 3;
        if (stripe == 0)
            return 0xFF; /* Red stripe */
    }
    return 0x00;
}

_attribute_ram_code_ void EPD_750_DrawTestPatternAsync(uint8_t mode)
{
    uint16_t y, xb;

    EPD_750_Init(mode);

    /* Stream BW plane (48,000 bytes) */
    EPD_750_BeginBW();
    for (y = 0; y < EPD_750_HEIGHT; y++)
    {
        for (xb = 0; xb < EPD_750_ROW_BYTES; xb++)
        {
            uint8_t b = (mode == 3) ? 0xFF : test_pattern_bw_byte(xb, y);
            EPD_TransferByte(b);
        }
    }
    EPD_750_EndStream();

    /* Stream RED plane (48,000 bytes) */
    EPD_750_BeginRed();
    for (y = 0; y < EPD_750_HEIGHT; y++)
    {
        for (xb = 0; xb < EPD_750_ROW_BYTES; xb++)
        {
            uint8_t r = (mode == 3) ? 0x00 : test_pattern_red_byte(xb, y);
            EPD_TransferByte(r);
        }
    }
    EPD_750_EndStream();

    EPD_750_TriggerRefresh();
}
