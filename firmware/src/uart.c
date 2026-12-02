#include <stdint.h>
#include "tl_common.h"
#include "drivers.h"
#include "uart.h"

/*
 * UART disabled on Endor Telink0750 because GPIO_PB1 (UART_TX) is EPD_CLK.
 * Keep no-op stubs so SDK/BLE printf calls never disturb EPD_CLK.
 */
void init_uart(void)
{
}

_attribute_ram_code_ void puts(const char *str)
{
    (void)str;
}

int putchar_custom(int c)
{
    (void)c;
    return 0;
}
