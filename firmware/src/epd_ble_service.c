#include "epd_ble_service.h"

#include <stdint.h>
#include "tl_common.h"
#include "stack/ble/ble.h"

#include "epd.h"
#include "epd_spi.h"
#include "epd_bwr_750_ssd1677.h"
#include "ble.h"

extern RAM uint8_t pending_test_pattern;
extern RAM uint8_t pending_test_mode;
extern RAM uint8_t my_EPD_BLE_Data[8];

static RAM uint16_t stream_bw_bytes = 0;
static RAM uint16_t stream_red_bytes = 0;
static RAM uint8_t stream_last_err = 0;

static _attribute_ram_code_ void update_ble_status(void)
{
    my_EPD_BLE_Data[0] = epd_stream_active;
    my_EPD_BLE_Data[1] = epd_update_state;
    my_EPD_BLE_Data[2] = (uint8_t)(stream_bw_bytes & 0xFF);
    my_EPD_BLE_Data[3] = (uint8_t)((stream_bw_bytes >> 8) & 0xFF);
    my_EPD_BLE_Data[4] = (uint8_t)(stream_red_bytes & 0xFF);
    my_EPD_BLE_Data[5] = (uint8_t)((stream_red_bytes >> 8) & 0xFF);
    my_EPD_BLE_Data[6] = stream_last_err;
    my_EPD_BLE_Data[7] = 0x02; /* Protocol v2: PackBits RLE streaming */
}

static _attribute_ram_code_ void stream_emit_byte(uint8_t b)
{
    if (epd_stream_active == 1)
    {
        if (stream_bw_bytes < EPD_750_PLANE_BYTES)
        {
            EPD_TransferByte(b);
            stream_bw_bytes++;
        }
    }
    else if (epd_stream_active == 2)
    {
        if (stream_red_bytes < EPD_750_PLANE_BYTES)
        {
            EPD_TransferByte(b);
            stream_red_bytes++;
        }
    }
}

_attribute_ram_code_ int epd_ble_handle_write(void *p)
{
    rf_packet_att_write_t *req = (rf_packet_att_write_t *)p;
    uint8_t *payload = &req->value;
    unsigned int payload_len = req->l2capLen - 3;

    if (payload_len < 1)
    {
        return 0;
    }

    uint8_t cmd = payload[0];

    /* --- Streaming image protocol (v2) --- */
    if (cmd == 0x30)
    {
        /* BEGIN_FRAME: [0x30] or [0x30, init_mode] */
        if (epd_update_state)
        {
            stream_last_err = 3; /* Busy refreshing */
            update_ble_status();
            return 0;
        }
        uint8_t mode = (payload_len >= 2) ? payload[1] : 0;
        stream_bw_bytes = 0;
        stream_red_bytes = 0;
        stream_last_err = 0;
        epd_stream_begin(mode);
        update_ble_status();
        return 0;
    }
    else if (cmd == 0x31)
    {
        /* WRITE_RLE: [0x31, packbits_rle_bytes...] */
        if (epd_stream_active != 1 && epd_stream_active != 2)
        {
            stream_last_err = 1; /* Not streaming */
            update_ble_status();
            return 0;
        }
        unsigned int i = 1;
        while (i < payload_len)
        {
            uint8_t hdr = payload[i++];
            if (hdr <= 127)
            {
                unsigned int count = (unsigned int)hdr + 1;
                if (i + count > payload_len)
                {
                    stream_last_err = 2; /* Truncated literal run */
                    break;
                }
                while (count--)
                {
                    stream_emit_byte(payload[i++]);
                }
            }
            else
            {
                unsigned int count = 257U - (unsigned int)hdr;
                if (i >= payload_len)
                {
                    stream_last_err = 2; /* Truncated repeat run */
                    break;
                }
                uint8_t val = payload[i++];
                while (count--)
                {
                    stream_emit_byte(val);
                }
            }
        }
        update_ble_status();
        return 0;
    }
    else if (cmd == 0x35)
    {
        /* WRITE_RAW: [0x35, raw_bytes...] */
        if (epd_stream_active != 1 && epd_stream_active != 2)
        {
            stream_last_err = 1;
            update_ble_status();
            return 0;
        }
        for (unsigned int i = 1; i < payload_len; i++)
        {
            stream_emit_byte(payload[i]);
        }
        update_ble_status();
        return 0;
    }
    else if (cmd == 0x32)
    {
        /* SWITCH_RED: finish BW (0x10), open RED (0x13) */
        if (epd_stream_active != 1)
        {
            stream_last_err = 1;
            update_ble_status();
            return 0;
        }
        /* Pad any short BW plane with white (0xFF) so panel RAM stays aligned */
        while (stream_bw_bytes < EPD_750_PLANE_BYTES)
        {
            EPD_TransferByte(0xFF);
            stream_bw_bytes++;
        }
        epd_stream_switch_red();
        update_ble_status();
        return 0;
    }
    else if (cmd == 0x33)
    {
        /* COMMIT_REFRESH: finish RED (0x13) and trigger 0x12 async refresh */
        if (epd_stream_active == 0)
        {
            stream_last_err = 1;
            update_ble_status();
            return 0;
        }
        if (epd_stream_active == 2)
        {
            /* Pad any short RED plane with no-red (0x00) */
            while (stream_red_bytes < EPD_750_PLANE_BYTES)
            {
                EPD_TransferByte(0x00);
                stream_red_bytes++;
            }
        }
        epd_stream_commit();
        update_ble_status();
        return 0;
    }
    else if (cmd == 0x34)
    {
        /* ABORT: cleanly end stream and put panel to sleep */
        epd_stream_abort();
        stream_last_err = 0;
        update_ble_status();
        return 0;
    }

    /* --- Diagnostic / tuning commands --- */
    if (cmd >= 0x10 && cmd <= 0x14)
    {
        pending_test_mode = cmd - 0x10;
        pending_test_pattern = 1;
    }
    else if (cmd == 0x20 && payload_len >= 9)
    {
        epd_custom_cfg.use_pwr = payload[1];
        epd_custom_cfg.pwr0    = payload[2];
        epd_custom_cfg.pwr1    = payload[3];
        epd_custom_cfg.vdh     = payload[4];
        epd_custom_cfg.vdl     = payload[5];
        epd_custom_cfg.vdhr    = payload[6];
        epd_custom_cfg.vcom    = payload[7];
        epd_custom_cfg.tcon    = payload[8];
        pending_test_mode = 5;
        pending_test_pattern = 1;
    }
    else if (cmd == 0x01)
    {
        pending_test_mode = 0;
        pending_test_pattern = 1;
    }
    update_ble_status();
    return 0;
}
