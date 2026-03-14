/**
 * ESP32 LED Sign Driver
 * 64x16 RGB panel, 5 brightness levels, UDP control
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

// WiFi credentials
const char WIFI_SSID[] = "";
const char WIFI_PASS[] = "";

const uint16_t UDP_PORT = 5000;

// Panel configuration
#define PANEL_WIDTH  64
#define PANEL_HEIGHT 16
#define NUM_BANKS    4
#define NUM_LEVELS   4

// Pin definitions
#if CONFIG_IDF_TARGET_ESP32C3
    #define PIN_D1   8
    #define PIN_D2   1
    #define PIN_CLK  4
    #define PIN_LAT  7
    #define PIN_OE   2
    #define PIN_A0   3
    #define PIN_A1   6
#else
    #define PIN_D1   25
    #define PIN_D2   26
    #define PIN_CLK  23
    #define PIN_LAT  22
    #define PIN_OE   21
    #define PIN_A0   19
    #define PIN_A1   18
#endif

// Double-buffered frame data
uint8_t frameR[2][PANEL_HEIGHT][PANEL_WIDTH];
uint8_t frameG[2][PANEL_HEIGHT][PANEL_WIDTH];
uint8_t frameB[2][PANEL_HEIGHT][PANEL_WIDTH];
uint8_t serialDataD1[2][NUM_LEVELS][NUM_BANKS][48];
uint8_t serialDataD2[2][NUM_LEVELS][NUM_BANKS][48];

volatile uint8_t displayBuffer = 0;
uint8_t writeBuffer = 1;

// Network
WiFiUDP udp;
uint8_t packetBuffer[1100];

// Sync mode
bool syncMode = false;
bool frameReady = false;

// Display state
volatile uint8_t currentBank = 0;
volatile uint8_t currentLevel = 0;
volatile uint8_t brightness = 255;
volatile uint16_t levelTimings[NUM_LEVELS] = {120, 150, 220, 500};
hw_timer_t *refreshTimer = NULL;
portMUX_TYPE timerMux = portMUX_INITIALIZER_UNLOCKED;

// Idle timeout
unsigned long lastFrameTime = 0;
bool showingIP = true;

// Fast GPIO
#if CONFIG_IDF_TARGET_ESP32C3
    #include "soc/gpio_reg.h"
    #define GPIO_SET(pin)   GPIO.out_w1ts.val = (1 << pin)
    #define GPIO_CLR(pin)   GPIO.out_w1tc.val = (1 << pin)
#else
    #define GPIO_SET(pin)   digitalWrite(pin, HIGH)
    #define GPIO_CLR(pin)   digitalWrite(pin, LOW)
#endif

void swapBuffers() {
    portENTER_CRITICAL(&timerMux);
    displayBuffer = writeBuffer;
    writeBuffer = 1 - writeBuffer;
    portEXIT_CRITICAL(&timerMux);
}

void convertFrameToSerial() {
    uint8_t buf = writeBuffer;

    for (int level = 0; level < NUM_LEVELS; level++) {
        uint8_t threshold = level + 1;

        for (int bank = 0; bank < NUM_BANKS; bank++) {
            memset(serialDataD1[buf][level][bank], 0, 48);
            memset(serialDataD2[buf][level][bank], 0, 48);

            int rowD1_a = bank, rowD1_b = bank + 4;
            int rowD2_a = bank + 8, rowD2_b = bank + 12;

            for (int group = 0; group < 8; group++) {
                int startX = group * 8;
                int bitOffset = group * 48;

                for (int i = 0; i < 8; i++) {
                    int byteIdx, bitPos;

                    // Blue A
                    byteIdx = (bitOffset + i) / 8;
                    bitPos = 7 - ((bitOffset + i) % 8);
                    if (frameB[buf][rowD1_a][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameB[buf][rowD2_a][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);

                    // Blue B
                    byteIdx = (bitOffset + 8 + i) / 8;
                    bitPos = 7 - ((bitOffset + 8 + i) % 8);
                    if (frameB[buf][rowD1_b][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameB[buf][rowD2_b][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);

                    // Green A
                    byteIdx = (bitOffset + 16 + i) / 8;
                    bitPos = 7 - ((bitOffset + 16 + i) % 8);
                    if (frameG[buf][rowD1_a][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameG[buf][rowD2_a][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);

                    // Green B
                    byteIdx = (bitOffset + 24 + i) / 8;
                    bitPos = 7 - ((bitOffset + 24 + i) % 8);
                    if (frameG[buf][rowD1_b][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameG[buf][rowD2_b][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);

                    // Red A
                    byteIdx = (bitOffset + 32 + i) / 8;
                    bitPos = 7 - ((bitOffset + 32 + i) % 8);
                    if (frameR[buf][rowD1_a][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameR[buf][rowD2_a][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);

                    // Red B
                    byteIdx = (bitOffset + 40 + i) / 8;
                    bitPos = 7 - ((bitOffset + 40 + i) % 8);
                    if (frameR[buf][rowD1_b][startX + i] >= threshold)
                        serialDataD1[buf][level][bank][byteIdx] |= (1 << bitPos);
                    if (frameR[buf][rowD2_b][startX + i] >= threshold)
                        serialDataD2[buf][level][bank][byteIdx] |= (1 << bitPos);
                }
            }
        }
    }
}

void IRAM_ATTR updateDisplay() {
    portENTER_CRITICAL_ISR(&timerMux);

    GPIO_SET(PIN_OE);

    uint8_t buf = displayBuffer;
    uint8_t bank = currentBank;
    uint8_t level = currentLevel;

    uint32_t displayTime = (levelTimings[level] * brightness) >> 8;
    if (displayTime < 30) displayTime = 30;

#if ESP_ARDUINO_VERSION_MAJOR >= 3
    timerAlarm(refreshTimer, displayTime, true, 0);
#else
    timerAlarmWrite(refreshTimer, displayTime, true);
#endif

    uint8_t *d1 = serialDataD1[buf][level][bank];
    uint8_t *d2 = serialDataD2[buf][level][bank];

    for (uint8_t byteIdx = 0; byteIdx < 48; byteIdx++) {
        uint8_t d1Byte = d1[byteIdx];
        uint8_t d2Byte = d2[byteIdx];

        #define SHIFT_BIT(b) \
            if (d1Byte & (1 << b)) GPIO_SET(PIN_D1); else GPIO_CLR(PIN_D1); \
            if (d2Byte & (1 << b)) GPIO_SET(PIN_D2); else GPIO_CLR(PIN_D2); \
            GPIO_CLR(PIN_CLK); \
            GPIO_SET(PIN_CLK);

        SHIFT_BIT(7); SHIFT_BIT(6); SHIFT_BIT(5); SHIFT_BIT(4);
        SHIFT_BIT(3); SHIFT_BIT(2); SHIFT_BIT(1); SHIFT_BIT(0);
        #undef SHIFT_BIT
    }

    if (bank & 0x01) GPIO_SET(PIN_A0); else GPIO_CLR(PIN_A0);
    if (bank & 0x02) GPIO_SET(PIN_A1); else GPIO_CLR(PIN_A1);

    GPIO_SET(PIN_LAT);
    GPIO_CLR(PIN_LAT);
    GPIO_CLR(PIN_OE);

    if (++level >= NUM_LEVELS) {
        level = 0;
        if (++bank >= NUM_BANKS) bank = 0;
    }
    currentLevel = level;
    currentBank = bank;

    portEXIT_CRITICAL_ISR(&timerMux);
}

void IRAM_ATTR onRefreshTimer() { updateDisplay(); }

void setPixel(int x, int y, uint8_t r, uint8_t g, uint8_t b) {
    if (x >= 0 && x < PANEL_WIDTH && y >= 0 && y < PANEL_HEIGHT) {
        uint8_t buf = writeBuffer;
        frameR[buf][y][x] = r > 4 ? 4 : r;
        frameG[buf][y][x] = g > 4 ? 4 : g;
        frameB[buf][y][x] = b > 4 ? 4 : b;
    }
}

void clearDisplay() {
    uint8_t buf = writeBuffer;
    memset(frameR[buf], 0, sizeof(frameR[0]));
    memset(frameG[buf], 0, sizeof(frameG[0]));
    memset(frameB[buf], 0, sizeof(frameB[0]));
    convertFrameToSerial();
    swapBuffers();
}

// Unpack L5 frame (1 byte per pixel: r*25 + g*5 + b)
void unpackFrame(uint8_t* data, int len) {
    if (len < 1028) return;

    uint8_t buf = writeBuffer;
    uint8_t* pixelData = &data[4];

    for (int y = 0; y < PANEL_HEIGHT; y++) {
        for (int x = 0; x < PANEL_WIDTH; x++) {
            uint8_t packed = *pixelData++;
            frameR[buf][y][x] = packed / 25;
            frameG[buf][y][x] = (packed % 25) / 5;
            frameB[buf][y][x] = packed % 5;
        }
    }

    convertFrameToSerial();
    if (syncMode) {
        frameReady = true;
    } else {
        swapBuffers();
    }
}

void handlePacket(uint8_t* data, int len) {
    if (len < 2) return;

    if (data[0] == 'L') {
        switch (data[1]) {
            case 'B': // Brightness
                if (len >= 3) brightness = data[2];
                break;
            case 'Y': // Sync
                if (frameReady) { swapBuffers(); frameReady = false; }
                break;
            case 'M': // Mode
                if (len >= 3) syncMode = data[2] != 0;
                break;
            case '5': // Frame
                unpackFrame(data, len);
                lastFrameTime = millis();
                showingIP = false;
                break;
        }
    }
}

// Simple 3x5 font for IP display
const uint8_t font3x5[] PROGMEM = {
    0x1F,0x11,0x1F, 0x00,0x1F,0x00, 0x1D,0x15,0x17, 0x15,0x15,0x1F,
    0x07,0x04,0x1F, 0x17,0x15,0x1D, 0x1F,0x15,0x1D, 0x01,0x01,0x1F,
    0x1F,0x15,0x1F, 0x17,0x15,0x1F, 0x00,0x0A,0x00
};

void drawIPAddress(const char* ip) {
    uint8_t buf = writeBuffer;
    memset(frameR[buf], 0, sizeof(frameR[0]));
    memset(frameG[buf], 0, sizeof(frameG[0]));
    memset(frameB[buf], 0, sizeof(frameB[0]));

    int x = 2;
    for (int i = 0; ip[i]; i++) {
        int idx = (ip[i] == '.') ? 30 : (ip[i] >= '0' && ip[i] <= '9') ? (ip[i] - '0') * 3 : -1;
        if (idx >= 0) {
            for (int col = 0; col < 3; col++) {
                uint8_t line = pgm_read_byte(&font3x5[idx + col]);
                for (int row = 0; row < 5; row++) {
                    if (line & (1 << row)) setPixel(x + col, 6 + row, 0, 4, 0);
                }
            }
        }
        x += 4;
    }
    convertFrameToSerial();
    swapBuffers();
}

void setup() {
    Serial.begin(115200);

    // Connect WiFi
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    while (WiFi.status() != WL_CONNECTED && millis() < 30000) delay(100);

    if (WiFi.status() == WL_CONNECTED) {
        Serial.print("IP: ");
        Serial.println(WiFi.localIP());
    }

    // Init pins
    pinMode(PIN_D1, OUTPUT);
    pinMode(PIN_D2, OUTPUT);
    pinMode(PIN_CLK, OUTPUT);
    pinMode(PIN_LAT, OUTPUT);
    pinMode(PIN_OE, OUTPUT);
    pinMode(PIN_A0, OUTPUT);
    pinMode(PIN_A1, OUTPUT);
    digitalWrite(PIN_OE, HIGH);

    clearDisplay();

    // Start refresh timer
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    refreshTimer = timerBegin(1000000);
    timerAttachInterrupt(refreshTimer, &onRefreshTimer);
    timerAlarm(refreshTimer, levelTimings[0], true, 0);
#else
    refreshTimer = timerBegin(0, 80, true);
    timerAttachInterrupt(refreshTimer, &onRefreshTimer, true);
    timerAlarmWrite(refreshTimer, levelTimings[0], true);
    timerAlarmEnable(refreshTimer);
#endif

    if (WiFi.status() == WL_CONNECTED) {
        udp.begin(UDP_PORT);
        drawIPAddress(WiFi.localIP().toString().c_str());
        lastFrameTime = millis();
    }
}

void loop() {
    // Handle UDP
    int packetSize = udp.parsePacket();
    if (packetSize > 0) {
        int len = udp.read(packetBuffer, sizeof(packetBuffer));
        if (len > 0) handlePacket(packetBuffer, len);
    }

    // Show IP after 10s idle
    if (!showingIP && millis() - lastFrameTime > 10000) {
        drawIPAddress(WiFi.localIP().toString().c_str());
        showingIP = true;
    }
}
