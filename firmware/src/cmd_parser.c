#include <stdint.h>
#include "main.h"
#include "epd.h"
#include "tl_common.h"
#include "stack/ble/ble.h"
#include "vendor/common/blt_common.h"

#include "time.h"
#include "flash.h"

extern settings_struct settings;
extern RAM uint8_t pending_test_pattern;

void cmd_parser(void *p)
{
    rf_packet_att_data_t *req = (rf_packet_att_data_t *)p;
    uint8_t inData = req->dat[0];

    if (inData == 0xB1)
    {
        pending_test_pattern = 1;
    }
    else if (inData == 0xDD)
    {
        uint32_t new_time = ((uint32_t)req->dat[1] << 24) |
                            ((uint32_t)req->dat[2] << 16) |
                            ((uint32_t)req->dat[3] << 8) |
                            (uint32_t)req->dat[4];
        set_time(new_time);
    }
    else if (inData == 0xDE)
    {
        reset_settings_to_default();
        save_settings_to_flash();
    }
    else if (inData == 0xDF)
    {
        save_settings_to_flash();
    }
}
