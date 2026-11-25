#include <Wire.h>
#include <SPI.h>
#include "config.h"

SPISettings max31856SPI(1000000, MSBFIRST, SPI_MODE1);
unsigned long lastSampleTime = 0;

// ============================================================================
// ADE7953 I2C HELPER FUNCTIONS
// ============================================================================
bool adeWrite8(uint16_t regAddr, uint8_t val) {
  Wire.beginTransmission(ADE7953_I2C_ADDR);
  Wire.write((uint8_t)(regAddr >> 8));
  Wire.write((uint8_t)(regAddr & 0xFF));
  Wire.write(val);
  return (Wire.endTransmission() == 0);
}

bool adeWrite16(uint16_t regAddr, uint16_t val) {
  Wire.beginTransmission(ADE7953_I2C_ADDR);
  Wire.write((uint8_t)(regAddr >> 8));
  Wire.write((uint8_t)(regAddr & 0xFF));
  Wire.write((uint8_t)(val >> 8));
  Wire.write((uint8_t)(val & 0xFF));
  return (Wire.endTransmission() == 0);
}

bool adeRead8(uint16_t regAddr, uint8_t &val) {
  Wire.beginTransmission(ADE7953_I2C_ADDR);
  Wire.write((uint8_t)(regAddr >> 8));
  Wire.write((uint8_t)(regAddr & 0xFF));
  if (Wire.endTransmission(false) != 0) return false;

  if (Wire.requestFrom((uint8_t)ADE7953_I2C_ADDR, (uint8_t)1) < 1) return false;
  val = Wire.read();
  return true;
}

bool adeRead24(uint16_t regAddr, uint32_t &val) {
  Wire.beginTransmission(ADE7953_I2C_ADDR);
  Wire.write((uint8_t)(regAddr >> 8));
  Wire.write((uint8_t)(regAddr & 0xFF));
  if (Wire.endTransmission(false) != 0) return false;

  if (Wire.requestFrom((uint8_t)ADE7953_I2C_ADDR, (uint8_t)3) < 3) return false;
  val  = ((uint32_t)Wire.read()) << 16;
  val |= ((uint32_t)Wire.read()) << 8;
  val |= ((uint32_t)Wire.read());
  return true;
}

bool initADE7953() {
#if defined(PIN_ADE_RESET) && (PIN_ADE_RESET >= 0)
  pinMode(PIN_ADE_RESET, OUTPUT);
  digitalWrite(PIN_ADE_RESET, LOW);
  delay(20);
  digitalWrite(PIN_ADE_RESET, HIGH);
#endif
  delay(100);

  uint8_t ver = 0;
  if (!adeRead8(ADE_REG_VERSION, ver)) {
    return false;
  }

  adeWrite8(ADE_REG_UNLOCK, 0xAD);
  adeWrite16(ADE_REG_OPTIMUM, 0x0030);
  adeWrite8(ADE_REG_PGA_IA, 0x05);
  adeWrite16(ADE_REG_CONFIG, 0x0004);

  return true;
}

// ============================================================================
// MAX31856 SPI HELPER FUNCTIONS
// ============================================================================
void maxWrite8(uint8_t regAddr, uint8_t val) {
  SPI.beginTransaction(max31856SPI);
  digitalWrite(PIN_MAX31856_CS, LOW);
  SPI.transfer(regAddr);
  SPI.transfer(val);
  digitalWrite(PIN_MAX31856_CS, HIGH);
  SPI.endTransaction();
}

uint8_t maxRead8(uint8_t regAddr) {
  SPI.beginTransaction(max31856SPI);
  digitalWrite(PIN_MAX31856_CS, LOW);
  SPI.transfer(regAddr);
  uint8_t val = SPI.transfer(0x00);
  digitalWrite(PIN_MAX31856_CS, HIGH);
  SPI.endTransaction();
  return val;
}

void initMAX31856() {
  pinMode(PIN_MAX31856_CS, OUTPUT);
  digitalWrite(PIN_MAX31856_CS, HIGH);
  delay(50);

  maxWrite8(MAX_REG_CR1_W, 0x23);
  maxWrite8(MAX_REG_MASK_W, 0x00);
  maxWrite8(MAX_REG_CR0_W, 0x90);
  delay(200);
}

void readMAX31856(float &tcTempC, float &cjTempC, uint8_t &faultReg) {
  SPI.beginTransaction(max31856SPI);
  digitalWrite(PIN_MAX31856_CS, LOW);
  SPI.transfer(MAX_REG_CJTH_R);

  uint8_t cjMSB = SPI.transfer(0x00);
  uint8_t cjLSB = SPI.transfer(0x00);
  uint8_t tcB2  = SPI.transfer(0x00);
  uint8_t tcB1  = SPI.transfer(0x00);
  uint8_t tcB0  = SPI.transfer(0x00);
  faultReg      = SPI.transfer(0x00);

  digitalWrite(PIN_MAX31856_CS, HIGH);
  SPI.endTransaction();

  int16_t rawCJ = ((int16_t)cjMSB << 8) | cjLSB;
  rawCJ >>= 2;
  cjTempC = rawCJ * 0.015625f;

  int32_t rawTC = ((int32_t)tcB2 << 16) | ((int32_t)tcB1 << 8) | tcB0;
  if (rawTC & 0x800000) {
    rawTC |= 0xFF000000;
  }
  rawTC >>= 5;
  tcTempC = rawTC * 0.0078125f;
}

// ============================================================================
// MAIN SETUP & LOOP
// ============================================================================
void setup() {
  Serial.begin(SERIAL_BAUD);
  // Brief wait for USB CDC serial on Pico 2 without blocking standalone power-up
  unsigned long serialWaitStart = millis();
  while (!Serial && (millis() - serialWaitStart < 2000)) { ; }

  // Configure explicit RP2350 I2C0 and SPI0 pins
  Wire.setSDA(PIN_I2C_SDA);
  Wire.setSCL(PIN_I2C_SCL);
  Wire.begin();
  Wire.setClock(100000);

  SPI.setRX(PIN_SPI_MISO);
  SPI.setCS(PIN_MAX31856_CS);
  SPI.setSCK(PIN_SPI_SCK);
  SPI.setTX(PIN_SPI_MOSI);
  SPI.begin();

  bool adeOK = initADE7953();
  initMAX31856();

  Serial.print("# INIT_STATUS: ADE7953=");
  Serial.print(adeOK ? "OK" : "ERR");
  Serial.println(", MAX31856=OK");

  Serial.println("Timestamp_ms,Raw_IRMSA,Current_A,Est_Power_VA,TC_Temp_C,CJ_Temp_C,Fault_Flags");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSampleTime >= SAMPLE_INTERVAL_MS) {
    lastSampleTime = now;

    uint8_t faultFlags = FAULT_NONE;

    uint64_t sumRaw = 0;
    uint8_t validSamples = 0;
    for (int i = 0; i < 8; i++) {
      uint32_t sample = 0;
      if (adeRead24(ADE_REG_IRMSA, sample)) {
        sumRaw += sample;
        validSamples++;
      }
      delay(20);
    }

    uint32_t avgRaw = 0;
    float currentAmps = 0.0f;
    float estPowerVA  = 0.0f;

    if (validSamples > 0) {
      avgRaw = (uint32_t)(sumRaw / validSamples);
      float netLSB = (avgRaw > ZERO_CURRENT_LSB) ? (avgRaw - ZERO_CURRENT_LSB) : 0.0f;
      currentAmps = netLSB * AMPS_PER_LSB;
      estPowerVA  = currentAmps * NOMINAL_LINE_V;
    } else {
      faultFlags |= FAULT_ADE_I2C;
    }

    float tcTempC = 0.0f;
    float cjTempC = 0.0f;
    uint8_t maxSR = 0;
    readMAX31856(tcTempC, cjTempC, maxSR);

    if (maxSR != 0x00) {
      faultFlags |= FAULT_TC_ERROR;
    }

    Serial.print(now);
    Serial.print(",");
    Serial.print(avgRaw);
    Serial.print(",");
    Serial.print(currentAmps, 3);
    Serial.print(",");
    Serial.print(estPowerVA, 1);
    Serial.print(",");
    Serial.print(tcTempC, 2);
    Serial.print(",");
    Serial.print(cjTempC, 2);
    Serial.print(",");
    Serial.println(faultFlags);
  }
}
