#include <stdint.h>
#include "tl_common.h"
#include "drivers.h"
#include "stack/ble/ble.h"
#include "vendor/common/user_config.h"
#include "drivers/8258/gpio_8258.h"
#include "app_config.h"
#include "main.h"
#include "app.h"
#include "ble.h"
#include "epd.h"
#include "flash.h"
#include "ota.h"

_attribute_ram_code_ __attribute__((optimize("-Os"))) void irq_handler(void)
{
    irq_blt_sdk_handler();
}

_attribute_ram_code_ int main(void)
{
    blc_pm_select_internal_32k_crystal();
    cpu_wakeup_init();
    int deepRetWakeUp = pm_is_MCU_deepRetentionWakeup();
    rf_drv_init(RF_MODE_BLE_1M);
    gpio_init(!deepRetWakeUp);

#if (CLOCK_SYS_CLOCK_HZ == 16000000)
    clock_init(SYS_CLK_16M_Crystal);
#elif (CLOCK_SYS_CLOCK_HZ == 24000000)
    clock_init(SYS_CLK_24M_Crystal);
#endif
    /*
     * Skip blc_app_loadCustomizedParameters() during bring-up so any factory
     * data BLOZI stored at 0x77000 cannot detune the 24MHz RF crystal cap.
     */

    if (deepRetWakeUp)
    {
        user_init_deepRetn();
    }
    else
    {
        user_init_normal();
    }

    irq_enable();
    while (1)
    {
        main_loop();
    }
}
