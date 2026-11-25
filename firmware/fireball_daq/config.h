#ifndef CONFIG_H
#define CONFIG_H

#include <Arduino.h>

// --- Serial Communication ---
#define SERIAL_BAUD          115200
#define SAMPLE_INTERVAL_MS   1000     // 1 Hz sampling (change to 5000 for 5s intervals)

// --- Hardware Pin Assignments (Raspberry Pi Pico 2 / RP2350 - 3.3V Native) ---
// ADE7953 Current Sensor (I2C0 direct 3.3V)
#define ADE7953_I2C_ADDR     0x38
#define PIN_I2C_SDA          4        // GP4 (Physical Pin 6)
#define PIN_I2C_SCL          5        // GP5 (Physical Pin 7)
#define PIN_ADE_RESET        6        // GP6 (Physical Pin 9)

// MAX31856 Thermocouple Amplifier (SPI0 direct 3.3V)
#define PIN_SPI_MISO         16       // GP16 (Physical Pin 21) -> MAX31856 SDO
#define PIN_MAX31856_CS      17       // GP17 (Physical Pin 22) -> MAX31856 CS
#define PIN_SPI_SCK          18       // GP18 (Physical Pin 24) -> MAX31856 SCK
#define PIN_SPI_MOSI         19       // GP19 (Physical Pin 25) -> MAX31856 SDI

// --- ADE7953 Registers ---
#define ADE_REG_PGA_IA       0x008    // 8-bit: Current Channel A PGA Gain
#define ADE_REG_CONFIG       0x102    // 16-bit: Configuration
#define ADE_REG_UNLOCK       0x0FE    // 8-bit: Unlock key register
#define ADE_REG_OPTIMUM      0x120    // 16-bit: Optimum timing register
#define ADE_REG_IRMSA        0x21A    // 24-bit: Channel A RMS Current
#define ADE_REG_VERSION      0x702    // 8-bit: Silicon version check

// --- MAX31856 Registers ---
#define MAX_REG_CR0_W        0x80     // Config 0 Write
#define MAX_REG_CR1_W        0x81     // Config 1 Write
#define MAX_REG_MASK_W       0x82     // Fault Mask Write
#define MAX_REG_CJTH_R       0x0A     // Cold-Junction Temp MSB Read
#define MAX_REG_LTCBH_R      0x0C     // Linearized TC Temp MSB Read
#define MAX_REG_SR_R         0x0F     // Fault Status Read

// --- Calibration & Scaling Constants ---
const float AMPS_PER_LSB     = 0.00000090f;
const float ZERO_CURRENT_LSB = 0.0f;      // Baseline IRMSA noise floor at 0A
const float NOMINAL_LINE_V   = 120.0f;    // Nominal 120VAC wall outlet for Est_Power_VA

// --- Fault Bitmask Definitions ---
#define FAULT_NONE           0
#define FAULT_TC_ERROR       1        // Bit 0: Thermocouple open circuit or out of range
#define FAULT_ADE_I2C        2        // Bit 1: ADE7953 I2C communication error

#endif
