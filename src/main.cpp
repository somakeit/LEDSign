/**
 * ESP32 LED Sign Driver
 * 64x16 RGB panel, 32 values per channel (0-31), UDP control.
 *
 * Packets (all start with 'L'):
 *   L6 <frame# lo> <frame# hi> <part> <0> <512 pixels>
 *                                              Half a frame: part 0 = rows 0-7,
 *                                              part 1 = rows 8-15. Pixel = uint16
 *                                              LE RGB555 (r << 10 | g << 5 | b)
 *   L5 <frame# lo> <frame# hi> <1024 pixels>   Old 5-level frame, pixel = r*25 + g*5 + b
 *   LB <brightness>                            0 = off, 255 = full
 *   LM <0|1>                                   Sync mode off/on
 *   LY                                         Sync: show the buffered frame
 *
 * If AUTH_KEY is set in secrets.h, every packet must end with an 8-byte tag:
 * the first 8 bytes of HMAC-SHA256(AUTH_KEY, rest of the packet). Packets
 * without a valid tag are ignored.
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <ArduinoOTA.h>
#include "mbedtls/md.h"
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

const int L5_HEADER_LEN  = 4;   // 'L', '5', frame number (2 bytes, little-endian)
const int L5_PACKET_LEN  = L5_HEADER_LEN + PANEL_PIXELS;
const int L6_HEADER_LEN  = 6;   // 'L', '6', frame number (2 bytes, LE), part, reserved
const int L6_PARTS       = 2;
const int L6_PART_ROWS   = PANEL_HEIGHT / L6_PARTS;
const int L6_PACKET_LEN  = L6_HEADER_LEN + PANEL_WIDTH * L6_PART_ROWS * 2;
const int AUTH_TAG_LEN   = 8;
const int MAX_PACKET_LEN = L6_PACKET_LEN + AUTH_TAG_LEN;

// Network
WiFiUDP udp;
uint8_t packetBuffer[MAX_PACKET_LEN + 64];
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
uint16_t lastFrameNum = 0;     // Last complete frame
uint16_t assemblingNum = 0;    // L6 frame whose parts are arriving
uint8_t partsReceived = 0;     // Bit per L6 part of assemblingNum

// Idle timeout
unsigned long lastFrameTime = 0;
bool showingIP = true;

// ---------------------------------------------------------------- Status screens

// Show the drawing buffer straight away, discarding any frame waiting for sync
void showStatusScreen() {
    newFrame = false;
    partsReceived = 0;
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
                    if (line & (1 << row)) panelSetPixel(x + col, 6 + row, 0, CHANNEL_MAX, 0);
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
    for (int i = 0; i < 3; i++) panelSetPixel(28 + i * 4, 8, 8, 0, 0);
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

// Duplicates and frames that arrive out of order are dropped. A big jump
// backwards is taken as the sender restarting, and accepted.
bool isStaleFrame(uint16_t num) {
    if (!haveFrameNum) return false;
    int16_t diff = (int16_t)(num - lastFrameNum);
    return diff <= 0 && diff > -FRAME_REORDER_WINDOW;
}

void frameComplete(uint16_t num) {
    lastFrameNum = num;
    haveFrameNum = true;
    partsReceived = 0;
    newFrame = true;
    lastFrameTime = millis();
    showingIP = false;
}

// L5 levels 0-4 -> 5-bit values with about the same on-times as the old
// firmware's 120/270/490/990 us
const uint8_t L5_TO_5BIT[5] = {0, 4, 8, 15, 31};

void handleFrameL5(const uint8_t* data, int len) {
    if (len < L5_PACKET_LEN) return;
    uint16_t num = data[2] | (data[3] << 8);
    if (isStaleFrame(num)) return;

    commitFrame();  // Don't overwrite a complete frame that hasn't been converted
    const uint8_t* p = data + L5_HEADER_LEN;
    for (int y = 0; y < PANEL_HEIGHT; y++) {
        for (int x = 0; x < PANEL_WIDTH; x++) {
            uint8_t v = *p++;
            uint8_t r = v / 25;
            if (r > 4) r = 4;  // Out-of-range bytes show as full red
            panelPixels[y][x] = rgb555(L5_TO_5BIT[r], L5_TO_5BIT[(v % 25) / 5], L5_TO_5BIT[v % 5]);
        }
    }
    frameComplete(num);
}

void handleFrameL6(const uint8_t* data, int len) {
    if (len < L6_PACKET_LEN) return;
    uint16_t num = data[2] | (data[3] << 8);
    uint8_t part = data[4];
    if (part >= L6_PARTS || isStaleFrame(num)) return;

    if (partsReceived == 0 || num != assemblingNum) {
        // Start of a new frame. Any parts of an older one are abandoned.
        commitFrame();
        assemblingNum = num;
        partsReceived = 0;
    }

    const uint8_t* p = data + L6_HEADER_LEN;
    for (int y = part * L6_PART_ROWS; y < (part + 1) * L6_PART_ROWS; y++) {
        for (int x = 0; x < PANEL_WIDTH; x++, p += 2) {
            panelPixels[y][x] = (p[0] | (p[1] << 8)) & 0x7FFF;
        }
    }
    partsReceived |= 1 << part;
    if (partsReceived == (1 << L6_PARTS) - 1) frameComplete(num);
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
        case '6': // Half frame, 32 levels
            handleFrameL6(data, len);
            break;
        case '5': // Frame, 5 levels
            handleFrameL5(data, len);
            break;
    }
}

#ifdef AUTH_KEY
// Check and strip the packet's tag. Returns the length without it, or -1.
int verifyPacket(const uint8_t* data, int len) {
    if (len <= AUTH_TAG_LEN) return -1;
    int bodyLen = len - AUTH_TAG_LEN;
    uint8_t mac[32];
    if (mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                        (const uint8_t*)AUTH_KEY, strlen(AUTH_KEY),
                        data, bodyLen, mac) != 0) return -1;
    uint8_t diff = 0;  // Constant-time compare
    for (int i = 0; i < AUTH_TAG_LEN; i++) diff |= mac[i] ^ data[bodyLen + i];
    return diff == 0 ? bodyLen : -1;
}
#endif

void receivePackets() {
    for (int i = 0; i < MAX_PACKETS_PER_LOOP; i++) {
        if (udp.parsePacket() <= 0) break;
        int len = udp.read(packetBuffer, sizeof(packetBuffer));
#ifdef AUTH_KEY
        len = verifyPacket(packetBuffer, len);
#endif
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
    panelReportTiming();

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
