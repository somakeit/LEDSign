/**
 * ESP32 LED Sign Driver
 * 64x16 RGB panel, 5 values per channel (0-4), UDP control.
 *
 * Packets (all start with 'L'):
 *   L5 <frame# lo> <frame# hi> <1024 pixels>   Frame, pixel = r*25 + g*5 + b
 *   LB <brightness>                            0 = off, 255 = full
 *   LM <0|1>                                   Sync mode off/on
 *   LY                                         Sync: show the buffered frame
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <ArduinoOTA.h>
#include "panel.h"

// WiFi credentials (and optional OTA_PASSWORD) live in a git-ignored file
#if __has_include("secrets.h")
    #include "secrets.h"
#else
    #error "Copy src/secrets.example.h to src/secrets.h and fill in your WiFi details"
#endif

const uint16_t UDP_PORT = 5000;
const unsigned long WIFI_RETRY_MS   = 20000;  // Restart the connection attempt after this long offline
const unsigned long IDLE_TIMEOUT_MS = 10000;  // Show IP after this long without frames
const unsigned long SYNC_TIMEOUT_MS = 200;    // Show a buffered frame anyway if its sync packet is lost
const int MAX_PACKETS_PER_LOOP      = 8;      // Bound the work per loop so OTA and WiFi stay serviced
const int FRAME_REORDER_WINDOW      = 32;     // Frames up to this far behind the last one are dropped

const int FRAME_HEADER_LEN = 4;  // 'L', '5', frame number (2 bytes, little-endian)
const int FRAME_PACKET_LEN = FRAME_HEADER_LEN + PANEL_PIXELS;

// Network
WiFiUDP udp;
uint8_t packetBuffer[FRAME_PACKET_LEN + 64];
char hostname[24];
bool wifiConnected = false;
bool otaStarted = false;
bool otaInProgress = false;
unsigned long wifiAttemptTime = 0;

// Frames
bool syncMode = false;
bool newFrame = false;         // panelPixels holds a received frame not yet converted
bool frameReady = false;       // Sync mode: a converted frame is waiting for LY
unsigned long frameReadyTime = 0;
bool haveFrameNum = false;
uint16_t lastFrameNum = 0;

// Idle timeout
unsigned long lastFrameTime = 0;
bool showingIP = true;

// ---------------------------------------------------------------- Status screens

// Show the drawing buffer straight away, discarding any frame waiting for sync
void showStatusScreen() {
    newFrame = false;
    frameReady = false;
    panelShow(true);
}

// Simple 3x5 font for IP display: digits 0-9, then '.'
const uint8_t font3x5[] PROGMEM = {
    0x1F,0x11,0x1F, 0x00,0x1F,0x00, 0x1D,0x15,0x17, 0x15,0x15,0x1F,
    0x07,0x04,0x1F, 0x17,0x15,0x1D, 0x1F,0x15,0x1D, 0x01,0x01,0x1F,
    0x1F,0x15,0x1F, 0x17,0x15,0x1F, 0x00,0x0A,0x00
};

void drawIPAddress(const char* ip) {
    panelClear();
    int x = 2;
    for (int i = 0; ip[i]; i++) {
        int idx = (ip[i] == '.') ? 30 : (ip[i] >= '0' && ip[i] <= '9') ? (ip[i] - '0') * 3 : -1;
        if (idx >= 0) {
            for (int col = 0; col < 3; col++) {
                uint8_t line = pgm_read_byte(&font3x5[idx + col]);
                for (int row = 0; row < 5; row++) {
                    if (line & (1 << row)) panelSetPixel(x + col, 6 + row, 0, 4, 0);
                }
            }
        }
        x += 4;
    }
    showStatusScreen();
}

// Shown while WiFi is down: three dim red dots in the middle of the panel
void drawNoWiFi() {
    panelClear();
    for (int i = 0; i < 3; i++) panelSetPixel(28 + i * 4, 8, 2, 0, 0);
    showStatusScreen();
}

// ---------------------------------------------------------------- Protocol

// Convert the latest received frame, if any. Called once after draining the
// socket so a backlog of frames costs one conversion, not one each.
void commitFrame() {
    if (!newFrame) return;
    newFrame = false;
    if (syncMode) {
        panelShow(false);
        frameReady = true;
        frameReadyTime = millis();
    } else {
        panelShow(true);
    }
}

void showReadyFrame() {
    if (frameReady) {
        panelSwap();
        frameReady = false;
    }
}

void handleFrame(const uint8_t* data, int len) {
    if (len < FRAME_PACKET_LEN) return;

    // Drop duplicates and frames that arrive out of order. A big jump backwards
    // is taken as the sender restarting, and accepted.
    uint16_t num = data[2] | (data[3] << 8);
    if (haveFrameNum) {
        int16_t diff = (int16_t)(num - lastFrameNum);
        if (diff <= 0 && diff > -FRAME_REORDER_WINDOW) return;
    }
    lastFrameNum = num;
    haveFrameNum = true;

    // Out-of-range bytes are clamped to full brightness when converted
    memcpy(panelPixels, data + FRAME_HEADER_LEN, PANEL_PIXELS);
    newFrame = true;
    lastFrameTime = millis();
    showingIP = false;
}

void handlePacket(const uint8_t* data, int len) {
    if (len < 2 || data[0] != 'L') return;

    switch (data[1]) {
        case 'B': // Brightness
            if (len >= 3) panelSetBrightness(data[2]);
            break;
        case 'Y': // Sync: show the frame that arrived before this packet
            commitFrame();
            showReadyFrame();
            break;
        case 'M': // Mode
            if (len >= 3) {
                syncMode = data[2] != 0;
                if (!syncMode) showReadyFrame();
            }
            break;
        case '5': // Frame
            handleFrame(data, len);
            break;
    }
}

void receivePackets() {
    for (int i = 0; i < MAX_PACKETS_PER_LOOP; i++) {
        if (udp.parsePacket() <= 0) break;
        int len = udp.read(packetBuffer, sizeof(packetBuffer));
        if (len > 0) handlePacket(packetBuffer, len);
    }
    commitFrame();

    if (frameReady && millis() - frameReadyTime > SYNC_TIMEOUT_MS) showReadyFrame();
}

// ---------------------------------------------------------------- Network

void setupOTA() {
    ArduinoOTA.setHostname(hostname);
#ifdef OTA_PASSWORD
    ArduinoOTA.setPassword(OTA_PASSWORD);
#endif
    // Stop the display interrupt while flash is being written
    ArduinoOTA.onStart([]() {
        otaInProgress = true;
        panelStop();
        Serial.println("OTA start");
    });
    ArduinoOTA.onEnd([]() {
        Serial.println("OTA done, rebooting");
    });
    ArduinoOTA.onError([](ota_error_t error) {
        Serial.printf("OTA error %u\n", error);
        otaInProgress = false;
        panelStart();
    });
    ArduinoOTA.begin();
    otaStarted = true;
}

void startWiFi() {
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    wifiAttemptTime = millis();
}

void onWiFiConnected() {
    Serial.print("WiFi connected, IP: ");
    Serial.print(WiFi.localIP());
    Serial.print("  host: ");
    Serial.println(hostname);

    udp.stop();
    udp.begin(UDP_PORT);
    if (!otaStarted) setupOTA();

    drawIPAddress(WiFi.localIP().toString().c_str());
    showingIP = true;
    lastFrameTime = millis();
}

void onWiFiDisconnected() {
    Serial.println("WiFi lost, reconnecting");
    drawNoWiFi();
    showingIP = false;
    wifiAttemptTime = millis();
}

// ---------------------------------------------------------------- Main

void setup() {
    Serial.begin(115200);

    // Panel first, so it is blanked before anything else happens
    panelBegin();
    drawNoWiFi();

    // Start WiFi without blocking; loop() handles connect/disconnect
    WiFi.persistent(false);  // Don't rewrite credentials to flash on every boot
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);    // Power save adds latency and jitter to incoming frames
    uint8_t mac[6];
    WiFi.macAddress(mac);
    snprintf(hostname, sizeof(hostname), "ledsign-%02x%02x%02x", mac[3], mac[4], mac[5]);
    WiFi.setHostname(hostname);
    WiFi.setAutoReconnect(true);
    startWiFi();
}

void loop() {
    bool connected = WiFi.status() == WL_CONNECTED;
    if (connected != wifiConnected) {
        wifiConnected = connected;
        if (connected) onWiFiConnected(); else onWiFiDisconnected();
    }

    if (!connected) {
        // Auto-reconnect doesn't cover every failure (e.g. AP absent at boot),
        // so restart the attempt periodically.
        if (millis() - wifiAttemptTime > WIFI_RETRY_MS) startWiFi();
        return;
    }

    ArduinoOTA.handle();
    if (otaInProgress) return;

    receivePackets();

    // Show IP when idle
    if (!showingIP && millis() - lastFrameTime > IDLE_TIMEOUT_MS) {
        drawIPAddress(WiFi.localIP().toString().c_str());
        showingIP = true;
        haveFrameNum = false;  // Accept any frame number from the next sender
    }
}
