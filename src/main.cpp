/**
 * ESP32 LED Sign Driver - Network Controlled
 * For London Hackspace LED Tiles V2 (MBI5034-based)
 * 64x16 RGB panel with 1/4 scan
 *
 * Receives frames over UDP from a central controller (e.g., Raspberry Pi)
 * Frame format: 4-byte header + 384 bytes packed pixel data (3 bits per pixel)
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

// Version compatibility
#ifndef ESP_ARDUINO_VERSION_MAJOR
    #define ESP_ARDUINO_VERSION_MAJOR 2
#endif

// ============== Configuration ==============

// WiFi credentials - CHANGE THESE
// Note: If password has special chars, try escaping or use a char array
const char WIFI_SSID[] = "";
const char WIFI_PASS[] = "";

// UDP port to listen on
const uint16_t UDP_PORT = 5000;

// Panel configuration
#define PANEL_WIDTH  64
#define PANEL_HEIGHT 16
#define NUM_BANKS    4

// Pin definitions
#if CONFIG_IDF_TARGET_ESP32C3
    #define PIN_D1   2
    #define PIN_D2   3
    #define PIN_CLK  4
    #define PIN_LAT  5
    #define PIN_OE   6
    #define PIN_A0   7
    #define PIN_A1   8
#else
    #define PIN_D1   25
    #define PIN_D2   26
    #define PIN_CLK  23
    #define PIN_LAT  22
    #define PIN_OE   21
    #define PIN_A0   19
    #define PIN_A1   18
#endif

// ============== Frame Buffer ==============

uint8_t frameR[PANEL_HEIGHT][PANEL_WIDTH];
uint8_t frameG[PANEL_HEIGHT][PANEL_WIDTH];
uint8_t frameB[PANEL_HEIGHT][PANEL_WIDTH];

// Serial data buffer for display refresh
uint8_t serialDataD1[NUM_BANKS][48];
uint8_t serialDataD2[NUM_BANKS][48];

// ============== Network ==============

WiFiUDP udp;
uint8_t packetBuffer[512];  // Max packet size
uint32_t lastFrameNum = 0;
uint32_t framesReceived = 0;

// ============== Display Refresh ==============

volatile uint8_t currentBank = 0;
volatile uint8_t brightness = 255;  // 0-255, controls OE duty cycle
hw_timer_t *refreshTimer = NULL;

#if ESP_ARDUINO_VERSION_MAJOR >= 3
    static portMUX_TYPE timerMux = portMUX_INITIALIZER_UNLOCKED;
#else
    portMUX_TYPE timerMux = portMUX_INITIALIZER_UNLOCKED;
#endif

// Fast GPIO
#define GPIO_SET(pin)   digitalWrite(pin, HIGH)
#define GPIO_CLR(pin)   digitalWrite(pin, LOW)
#define GPIO_WRITE(pin, val) digitalWrite(pin, val)

// ============== Frame Conversion ==============

void convertFrameToSerial() {
    for (int bank = 0; bank < NUM_BANKS; bank++) {
        memset(serialDataD1[bank], 0, 48);
        memset(serialDataD2[bank], 0, 48);

        int rowD1_a = bank;
        int rowD1_b = bank + 4;
        int rowD2_a = bank + 8;
        int rowD2_b = bank + 12;

        for (int group = 0; group < 8; group++) {
            int startX = group * 8;
            int bitOffset = group * 48;

            // Blue - Row A
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameB[rowD1_a][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameB[rowD2_a][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }

            // Blue - Row B
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + 8 + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameB[rowD1_b][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameB[rowD2_b][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }

            // Green - Row A
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + 16 + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameG[rowD1_a][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameG[rowD2_a][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }

            // Green - Row B
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + 24 + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameG[rowD1_b][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameG[rowD2_b][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }

            // Red - Row A
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + 32 + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameR[rowD1_a][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameR[rowD2_a][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }

            // Red - Row B
            for (int i = 0; i < 8; i++) {
                int bitIndex = bitOffset + 40 + i;
                int byteIdx = bitIndex / 8;
                int bitPos = 7 - (bitIndex % 8);
                if (frameR[rowD1_b][startX + i] & 1) serialDataD1[bank][byteIdx] |= (1 << bitPos);
                if (frameR[rowD2_b][startX + i] & 1) serialDataD2[bank][byteIdx] |= (1 << bitPos);
            }
        }
    }
}

// ============== Display Refresh ISR ==============

void IRAM_ATTR updateDisplay() {
    portENTER_CRITICAL_ISR(&timerMux);

    // Disable output while shifting data
    GPIO_SET(PIN_OE);

    uint8_t *d1 = serialDataD1[currentBank];
    uint8_t *d2 = serialDataD2[currentBank];

    for (int byteIdx = 0; byteIdx < 48; byteIdx++) {
        uint8_t d1Byte = d1[byteIdx];
        uint8_t d2Byte = d2[byteIdx];

        for (int bit = 7; bit >= 0; bit--) {
            GPIO_WRITE(PIN_D1, (d1Byte >> bit) & 1);
            GPIO_WRITE(PIN_D2, (d2Byte >> bit) & 1);
            GPIO_CLR(PIN_CLK);
            GPIO_SET(PIN_CLK);
        }
    }

    // Set address and latch
    GPIO_WRITE(PIN_A0, currentBank & 0x01);
    GPIO_WRITE(PIN_A1, currentBank & 0x02);

    GPIO_SET(PIN_LAT);
    GPIO_CLR(PIN_LAT);

    // Enable output with brightness control
    // brightness 255 = full on, 0 = off
    if (brightness > 0) {
        GPIO_CLR(PIN_OE);  // Enable LEDs

        // Delay proportional to brightness (max ~500us at full brightness)
        if (brightness < 255) {
            delayMicroseconds((brightness * 2));
            GPIO_SET(PIN_OE);  // Disable early for dimming
        }
        // At brightness=255, OE stays low until next refresh
    }

    currentBank = (currentBank + 1) % NUM_BANKS;

    portEXIT_CRITICAL_ISR(&timerMux);
}

void IRAM_ATTR onRefreshTimer() {
    updateDisplay();
}

// ============== Pixel Functions ==============

void setPixel(int x, int y, uint8_t r, uint8_t g, uint8_t b) {
    if (x < 0 || x >= PANEL_WIDTH || y < 0 || y >= PANEL_HEIGHT) return;
    frameR[y][x] = r;
    frameG[y][x] = g;
    frameB[y][x] = b;
}

void clearDisplay() {
    memset(frameR, 0, sizeof(frameR));
    memset(frameG, 0, sizeof(frameG));
    memset(frameB, 0, sizeof(frameB));
    convertFrameToSerial();
}

// ============== Network Frame Receiver ==============

// Forward declaration
void unpackFrame(uint8_t* data, int len);

/**
 * Packet formats:
 *
 * Frame packet (388 bytes):
 *   Bytes 0-1: Magic "LS"
 *   Bytes 2-3: Frame number (uint16_t, little endian)
 *   Bytes 4-387: Packed pixel data (384 bytes)
 *
 * Brightness packet (4 bytes):
 *   Bytes 0-1: Magic "LB"
 *   Byte 2: Brightness (0-255)
 *   Byte 3: Reserved
 *
 * Pixel packing: 3 bits per pixel (R=bit0, G=bit1, B=bit2)
 */
void handlePacket(uint8_t* data, int len) {
    if (len < 4) return;

    // Check magic bytes
    if (data[0] == 'L' && data[1] == 'B' && len >= 3) {
        // Brightness command
        brightness = data[2];
        Serial.print("Brightness set to ");
        Serial.println(brightness);
        return;
    }

    // Frame packet
    if (data[0] != 'L' || data[1] != 'S') return;
    if (len < 388) return;

    unpackFrame(data, len);
}

void unpackFrame(uint8_t* data, int len) {
    // Magic already checked by handlePacket

    // Frame number (for stats)
    uint16_t frameNum = data[2] | (data[3] << 8);
    lastFrameNum = frameNum;
    framesReceived++;

    // Unpack pixels
    uint8_t* pixelData = &data[4];
    int pixelIndex = 0;
    int byteIndex = 0;
    int bitOffset = 0;

    for (int y = 0; y < PANEL_HEIGHT; y++) {
        for (int x = 0; x < PANEL_WIDTH; x++) {
            // Extract 3 bits for this pixel
            uint8_t pixel = 0;

            // Get the 3 bits spanning potentially 2 bytes
            int bitsInFirstByte = 8 - bitOffset;
            if (bitsInFirstByte >= 3) {
                pixel = (pixelData[byteIndex] >> (bitsInFirstByte - 3)) & 0x07;
                bitOffset += 3;
                if (bitOffset >= 8) {
                    bitOffset = 0;
                    byteIndex++;
                }
            } else {
                // Spans two bytes
                pixel = (pixelData[byteIndex] & ((1 << bitsInFirstByte) - 1)) << (3 - bitsInFirstByte);
                byteIndex++;
                int bitsNeeded = 3 - bitsInFirstByte;
                pixel |= (pixelData[byteIndex] >> (8 - bitsNeeded)) & ((1 << bitsNeeded) - 1);
                bitOffset = bitsNeeded;
            }

            frameR[y][x] = (pixel >> 0) & 1;
            frameG[y][x] = (pixel >> 1) & 1;
            frameB[y][x] = (pixel >> 2) & 1;
        }
    }

    convertFrameToSerial();
}

void checkNetwork() {
    int packetSize = udp.parsePacket();
    if (packetSize > 0) {
        int len = udp.read(packetBuffer, sizeof(packetBuffer));
        if (len > 0) {
            handlePacket(packetBuffer, len);
        }
    }
}

// ============== WiFi ==============

void connectWiFi() {
    Serial.print("Connecting to WiFi");

    WiFi.begin(WIFI_SSID, WIFI_PASS);

    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 60) {
        delay(500);
        Serial.print(".");
        attempts++;
    }

    Serial.println();
    if (WiFi.status() == WL_CONNECTED) {
        Serial.println("Connected!");
        Serial.print("IP: ");
        Serial.println(WiFi.localIP());
    } else {
        Serial.println("Failed - running offline");
    }
}

// ============== Test Pattern ==============

void drawTestPattern() {
    for (int y = 0; y < PANEL_HEIGHT; y++) {
        for (int x = 0; x < PANEL_WIDTH; x++) {
            if (x < 16) {
                setPixel(x, y, 1, 0, 0);
            } else if (x < 32) {
                setPixel(x, y, 0, 1, 0);
            } else if (x < 48) {
                setPixel(x, y, 0, 0, 1);
            } else {
                setPixel(x, y, 1, 1, 1);
            }
        }
    }
    convertFrameToSerial();
}

// ============== Setup & Loop ==============

void setup() {
    Serial.begin(115200);
    delay(1000);

    Serial.println();
    Serial.println("==========================");
    Serial.println(" LED Sign - Network Mode");
    Serial.println("==========================");

#if CONFIG_IDF_TARGET_ESP32C3
    Serial.println("Board: ESP32-C3");
#else
    Serial.println("Board: ESP32");
#endif

    // Connect to WiFi FIRST (before any LED panel activity)
    connectWiFi();

    // Start UDP listener
    if (WiFi.status() == WL_CONNECTED) {
        udp.begin(UDP_PORT);
        Serial.print("Listening on UDP port ");
        Serial.println(UDP_PORT);
    }

    // Now configure LED panel pins
    Serial.print("Initializing panel... ");
    pinMode(PIN_D1, OUTPUT);
    pinMode(PIN_D2, OUTPUT);
    pinMode(PIN_CLK, OUTPUT);
    pinMode(PIN_LAT, OUTPUT);
    pinMode(PIN_OE, OUTPUT);
    pinMode(PIN_A0, OUTPUT);
    pinMode(PIN_A1, OUTPUT);

    digitalWrite(PIN_OE, HIGH);
    digitalWrite(PIN_LAT, LOW);
    digitalWrite(PIN_CLK, LOW);
    digitalWrite(PIN_A0, LOW);
    digitalWrite(PIN_A1, LOW);

    // Clear display
    clearDisplay();

    // Start refresh timer
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    refreshTimer = timerBegin(1000000);
    timerAttachInterrupt(refreshTimer, &onRefreshTimer);
    timerAlarm(refreshTimer, 2500, true, 0);
#else
    refreshTimer = timerBegin(0, 80, true);
    timerAttachInterrupt(refreshTimer, &onRefreshTimer, true);
    timerAlarmWrite(refreshTimer, 2500, true);
    timerAlarmEnable(refreshTimer);
#endif
    Serial.println("OK");

    Serial.println();
    Serial.println("Ready! Waiting for frames...");
    Serial.println("Commands: t=test, c=clear, s=stats, i=ip");
}

unsigned long lastStats = 0;

void loop() {
    // Check for incoming frames
    if (WiFi.status() == WL_CONNECTED) {
        checkNetwork();
    }

    // Handle serial commands
    while (Serial.available()) {
        char cmd = Serial.read();
        if (cmd == '\r' || cmd == '\n') continue;

        switch (cmd) {
            case 't': case 'T':
                drawTestPattern();
                Serial.println("Test pattern");
                break;
            case 'c': case 'C':
                clearDisplay();
                Serial.println("Cleared");
                break;
            case 's': case 'S':
                Serial.print("Frames: ");
                Serial.print(framesReceived);
                Serial.print(", Brightness: ");
                Serial.print(brightness);
                Serial.print(", WiFi: ");
                Serial.println(WiFi.status() == WL_CONNECTED ? "Connected" : "Disconnected");
                break;
            case 'i': case 'I':
                Serial.print("IP: ");
                Serial.println(WiFi.localIP());
                break;
            case '+': case '=':
                brightness = (brightness <= 230) ? brightness + 25 : 255;
                Serial.print("Brightness: ");
                Serial.println(brightness);
                break;
            case '-': case '_':
                brightness = (brightness >= 25) ? brightness - 25 : 0;
                Serial.print("Brightness: ");
                Serial.println(brightness);
                break;
            case '0':
                brightness = 0;
                Serial.println("Brightness: 0 (off)");
                break;
            case '1': brightness = 25;  Serial.println("Brightness: 25");  break;
            case '2': brightness = 50;  Serial.println("Brightness: 50");  break;
            case '3': brightness = 75;  Serial.println("Brightness: 75");  break;
            case '4': brightness = 100; Serial.println("Brightness: 100"); break;
            case '5': brightness = 125; Serial.println("Brightness: 125"); break;
            case '6': brightness = 150; Serial.println("Brightness: 150"); break;
            case '7': brightness = 175; Serial.println("Brightness: 175"); break;
            case '8': brightness = 200; Serial.println("Brightness: 200"); break;
            case '9': brightness = 255; Serial.println("Brightness: 255"); break;
        }
    }

    // Print stats periodically
    if (millis() - lastStats > 10000) {
        if (framesReceived > 0) {
            Serial.print("[Stats] Frames: ");
            Serial.println(framesReceived);
        }
        lastStats = millis();
    }
}
