#pragma once
#include <stdint.h>

/* On Endor Telink0750, EPD VDDIO/VCI is wired directly to 3.3V VDD. */
#define EPD_POWER_ON()  do { } while (0)
#define EPD_POWER_OFF() do { } while (0)

#define EPD_ENABLE_WRITE_CMD()  gpio_write(EPD_DC, 0)
#define EPD_ENABLE_WRITE_DATA() gpio_write(EPD_DC, 1)

/* Raw BUSY pin level (PC6) */
#define EPD_BUSY_RAW() (gpio_read(EPD_BUSY) ? 1 : 0)
/* UC8179 active LOW BUSY */
#define EPD_IS_BUSY() (gpio_read(EPD_BUSY) == 0)

void EPD_init(void);
void EPD_SPI_Write(unsigned char value);
uint8_t EPD_SPI_ReadByte(void);
void EPD_WriteCmd(unsigned char cmd);
void EPD_WriteData(unsigned char data);
uint8_t EPD_ReadCmdByte(unsigned char cmd);
void EPD_StartData(void);
void EPD_TransferByte(unsigned char value);
void EPD_EndData(void);
void EPD_WaitBusy(int max_ms);
