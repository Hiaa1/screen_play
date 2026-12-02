#include <stdint.h>
#include "tl_common.h"
#include "app.h"
#include "main.h"
#include "drivers.h"
#include "stack/ble/ble.h"
#include "vendor/common/blt_common.h"

#include "ble.h"
#include "battery.h"
#include "epd.h"
#include "epd_spi.h"
#include "time.h"

extern RAM uint8_t my_batVal[1];

RAM uint8_t battery_level = 100;
RAM uint16_t battery_mv = 3000;
RAM int16_t temperature = 250;
RAM uint8_t pending_test_pattern = 0;
RAM uint8_t pending_test_mode = 0; /* Golden Test C calibrated profile */

static _attribute_ram_code_ void refresh_battery_adv(void)
{
    battery_mv = get_battery_mv();
    battery_level = get_battery_level(battery_mv);
    my_batVal[0] = battery_level;
    set_adv_data(temperature, battery_level, battery_mv);
}

_attribute_ram_code_ void user_init_normal(void)
{
    random_generator_init();
    init_time();
    init_ble();

    pending_test_mode = 0;
    pending_test_pattern = 0; /* Preserve displayed calendar across power cycles */
    refresh_battery_adv();
}

_attribute_ram_code_ void user_init_deepRetn(void)
{
    blc_ll_initBasicMCU();
    rf_set_power_level_index(RF_POWER_P3p01dBm);
    blc_ll_recoverDeepRetention();
}

_attribute_ram_code_ void main_loop(void)
{
    blt_sdk_main_loop();
    handler_time();
    epd_state_handler();

    if (pending_test_pattern && get_time() >= 1)
    {
        pending_test_pattern = 0;
        epd_show_boot_test_pattern(pending_test_mode);
    }

    /*
     * Safe power management:
     *   - Stay awake whenever BLE is connected, streaming image bytes, or EPD is refreshing
     *     (so EPD_RESET stays solidly HIGH throughout the entire ~20s refresh).
     *   - Enter low-power DEEPSLEEP_RETENTION_ADV when idle (panel is already in 0x07 0xA5 sleep).
     */
    if (epd_is_busy_or_streaming() || ble_get_connected() || pending_test_pattern)
    {
        bls_pm_setSuspendMask(SUSPEND_DISABLE);
    }
    else
    {
        bls_pm_setSuspendMask(SUSPEND_ADV | DEEPSLEEP_RETENTION_ADV);
    }

    if (time_reached_period(Timer_CH_1, 30))
    {
        if (!epd_is_busy_or_streaming())
        {
            refresh_battery_adv();
        }
    }
}
