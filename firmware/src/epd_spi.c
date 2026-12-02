#include <stdint.h>
#include "tl_common.h"
#include "main.h"
#include "epd_spi.h"
#include "drivers.h"
#include "stack/ble/ble.h"

_attribute_ram_code_ void EPD_init(void)
{
    gpio_set_func(EPD_RESET, AS_GPIO);
    gpio_set_output_en(EPD_RESET, 1);
    gpio_set_input_en(EPD_RESET, 0);
    gpio_setup_up_down_resistor(EPD_RESET, PM_PIN_PULLUP_10K);
    gpio_write(EPD_RESET, 1);

    gpio_set_func(EPD_DC, AS_GPIO);
    gpio_set_output_en(EPD_DC, 1);
    gpio_set_input_en(EPD_DC, 0);
    gpio_write(EPD_DC, 0);

    gpio_set_func(EPD_BUSY, AS_GPIO);
    gpio_set_output_en(EPD_BUSY, 0);
    gpio_set_input_en(EPD_BUSY, 1);
    gpio_setup_up_down_resistor(EPD_BUSY, PM_PIN_UP_DOWN_FLOAT);

    gpio_set_func(EPD_CS, AS_GPIO);
    gpio_set_output_en(EPD_CS, 1);
    gpio_set_input_en(EPD_CS, 0);
    gpio_setup_up_down_resistor(EPD_CS, PM_PIN_PULLUP_10K);
    gpio_write(EPD_CS, 1);

    gpio_set_func(EPD_CLK, AS_GPIO);
    gpio_set_output_en(EPD_CLK, 1);
    gpio_set_input_en(EPD_CLK, 0);
    gpio_write(EPD_CLK, 0);

    gpio_set_func(EPD_MOSI, AS_GPIO);
    gpio_set_output_en(EPD_MOSI, 1);
    gpio_set_input_en(EPD_MOSI, 0);
    gpio_write(EPD_MOSI, 0);
}

_attribute_ram_code_ void EPD_SPI_Write(unsigned char value)
{
    unsigned char i;

    for (i = 0; i < 8; i++)
    {
        gpio_write(EPD_CLK, 0);
        if (value & 0x80)
        {
            gpio_write(EPD_MOSI, 1);
        }
        else
        {
            gpio_write(EPD_MOSI, 0);
        }
        value <<= 1;
        gpio_write(EPD_CLK, 1);
        asm("tnop");
        asm("tnop");
    }
    gpio_write(EPD_CLK, 0);
}

_attribute_ram_code_ uint8_t EPD_SPI_ReadByte(void)
{
    unsigned char i;
    uint8_t value = 0;

    gpio_set_output_en(EPD_MOSI, 0);
    gpio_set_input_en(EPD_MOSI, 1);
    WaitUs(2);
    for (i = 0; i < 8; i++)
    {
        gpio_write(EPD_CLK, 0);
        WaitUs(2);
        gpio_write(EPD_CLK, 1);
        WaitUs(1);
        value <<= 1;
        if (gpio_read(EPD_MOSI) != 0)
            value |= 1;
        WaitUs(1);
    }
    gpio_write(EPD_CLK, 0);
    gpio_set_input_en(EPD_MOSI, 0);
    gpio_set_output_en(EPD_MOSI, 1);
    return value;
}

_attribute_ram_code_ uint8_t EPD_ReadCmdByte(unsigned char cmd)
{
    uint8_t val;
    gpio_write(EPD_CS, 0);
    EPD_ENABLE_WRITE_CMD();
    EPD_SPI_Write(cmd);
    EPD_ENABLE_WRITE_DATA();
    val = EPD_SPI_ReadByte();
    gpio_write(EPD_CS, 1);
    return val;
}

_attribute_ram_code_ void EPD_WriteCmd(unsigned char cmd)
{
    gpio_write(EPD_CS, 0);
    EPD_ENABLE_WRITE_CMD();
    EPD_SPI_Write(cmd);
    gpio_write(EPD_CS, 1);
}

_attribute_ram_code_ void EPD_WriteData(unsigned char data)
{
    gpio_write(EPD_CS, 0);
    EPD_ENABLE_WRITE_DATA();
    EPD_SPI_Write(data);
    gpio_write(EPD_CS, 1);
}

_attribute_ram_code_ void EPD_StartData(void)
{
    gpio_write(EPD_CS, 0);
    EPD_ENABLE_WRITE_DATA();
}

_attribute_ram_code_ void EPD_TransferByte(unsigned char value)
{
    EPD_SPI_Write(value);
}

_attribute_ram_code_ void EPD_EndData(void)
{
    gpio_write(EPD_CS, 1);
}

_attribute_ram_code_ void EPD_WaitBusy(int max_ms)
{
    unsigned long timeout_start = clock_time();
    unsigned long timeout_ticks = (unsigned long)max_ms * CLOCK_16M_SYS_TIMER_CLK_1MS;
    WaitMs(2);
    while (EPD_IS_BUSY())
    {
        if (clock_time() - timeout_start >= timeout_ticks)
            return;
    }
}
