#pragma once
#include <stdint.h>

extern uint8_t epd_update_state;
extern uint8_t epd_stream_active;

void set_EPD_model(uint8_t model_nr);
uint8_t EPD_read_temp(void);
void epd_show_boot_test_pattern(uint8_t mode);
uint8_t epd_state_handler(void);
void epd_set_sleep(void);

void epd_stream_begin(uint8_t mode);
void epd_stream_switch_red(void);
void epd_stream_commit(void);
void epd_stream_abort(void);
uint8_t epd_is_busy_or_streaming(void);
