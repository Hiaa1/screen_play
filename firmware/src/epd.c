#include <stdint.h>
#include "tl_common.h"
#include "main.h"
#include "epd.h"
#include "epd_spi.h"
#include "epd_bwr_750_ssd1677.h"
#include "drivers.h"

RAM uint8_t epd_update_state = 0;
RAM uint8_t epd_stream_active = 0; /* 0 = idle, 1 = streaming BW (0x10), 2 = streaming RED (0x13) */
RAM uint32_t epd_refresh_start_tick = 0;

void set_EPD_model(uint8_t model_nr)
{
    (void)model_nr;
}

_attribute_ram_code_ uint8_t EPD_read_temp(void)
{
    return 25;
}

extern RAM uint8_t my_EPD_BLE_Data[8];

_attribute_ram_code_ void epd_set_sleep(void)
{
    EPD_750_PowerOffAndSleep();
    epd_update_state = 0;
    my_EPD_BLE_Data[0] = epd_stream_active;
    my_EPD_BLE_Data[1] = 0;
}

_attribute_ram_code_ uint8_t epd_state_handler(void)
{
    if (epd_update_state == 1)
    {
        uint32_t elapsed = clock_time() - epd_refresh_start_tick;
        /* Wait at least 5s before checking BUSY idle (HIGH on UC8179), 40s safety timeout */
        if (elapsed >= (5UL * CLOCK_16M_SYS_TIMER_CLK_1S))
        {
            if (!EPD_IS_BUSY() || elapsed >= (40UL * CLOCK_16M_SYS_TIMER_CLK_1S))
            {
                epd_set_sleep();
            }
        }
    }
    return epd_update_state;
}

_attribute_ram_code_ void epd_show_boot_test_pattern(uint8_t mode)
{
    if (epd_update_state || epd_stream_active)
        return;
    EPD_750_DrawTestPatternAsync(mode);
    epd_refresh_start_tick = clock_time();
    epd_update_state = 1;
}

_attribute_ram_code_ void epd_stream_begin(uint8_t mode)
{
    if (epd_stream_active)
    {
        EPD_750_EndStream();
    }
    EPD_750_Init(mode);
    EPD_750_BeginBW();
    epd_stream_active = 1;
}

_attribute_ram_code_ void epd_stream_switch_red(void)
{
    if (epd_stream_active == 1)
    {
        EPD_750_EndStream();
    }
    EPD_750_BeginRed();
    epd_stream_active = 2;
}

_attribute_ram_code_ void epd_stream_commit(void)
{
    if (epd_stream_active)
    {
        EPD_750_EndStream();
        epd_stream_active = 0;
    }
    EPD_750_TriggerRefresh();
    epd_refresh_start_tick = clock_time();
    epd_update_state = 1;
}

_attribute_ram_code_ void epd_stream_abort(void)
{
    if (epd_stream_active)
    {
        EPD_750_EndStream();
        epd_stream_active = 0;
    }
    if (!epd_update_state)
    {
        EPD_750_PowerOffAndSleep();
    }
}

_attribute_ram_code_ uint8_t epd_is_busy_or_streaming(void)
{
    return (epd_update_state != 0 || epd_stream_active != 0) ? 1 : 0;
}
