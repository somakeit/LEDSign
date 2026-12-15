#include "panel.h"
#include "soc/soc.h"
#include "soc/gpio_reg.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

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

// Direct register writes; all pins above are < 32 on both chips.
#define GPIO_SET(pin)  REG_WRITE(GPIO_OUT_W1TS_REG, 1UL << (pin))
#define GPIO_CLR(pin)  REG_WRITE(GPIO_OUT_W1TC_REG, 1UL << (pin))

// Panel geometry. Rows are split into 4 banks (selected by A0/A1); each bank
// drives 4 rows: two on D1 (row bank, bank+4) and two on D2 (bank+8, bank+12).
#define NUM_BANKS       4
#define NUM_PLANES      BCM_BITS
#define SUBROWS         6   // B(A), B(B), G(A), G(B), R(A), R(B)
#define SHIFT_BYTES     (PANEL_WIDTH * SUBROWS / 8)   // 48 bytes per data line per bank

// On-time of plane 0 at full brightness; plane p is on for BCM_BASE_US << p.
// The default keeps the total on-time per bank at about 990 us, as before.
#ifndef BCM_BASE_US
#define BCM_BASE_US     (990 / ((1 << BCM_BITS) - 1))
#endif

// Below this an on-time is busy-waited inside the interrupt rather than timed,
// and the interrupt then waits this long before firing again.
#define MIN_TIMER_US    20

uint16_t panelPixels[PANEL_HEIGHT][PANEL_WIDTH];

// Bit-plane data, one byte per 8 pixels of one sub-row
typedef uint8_t PlaneBytes[NUM_PLANES][NUM_BANKS][SHIFT_BYTES];

// Double-buffered shift data: the ISR reads displayBuffer, conversion writes the other.
static PlaneBytes serialD1[2], serialD2[2];
static volatile uint8_t displayBuffer = 0;
static uint8_t writeBuffer = 1;
static bool swapPending = false;

static volatile uint8_t currentBank = 0;
static volatile uint8_t currentPlane = 0;
static volatile uint8_t brightness = 255;
static hw_timer_t *refreshTimer = NULL;

// Timing stats (build flag -DPANEL_TIMING)
static volatile uint32_t statShiftUs = 0, statShiftMaxUs = 0, statSteps = 0, statCycles = 0;

static void IRAM_ATTR armTimer(uint32_t us) {
    timerWrite(refreshTimer, 0);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
    timerAlarm(refreshTimer, us, true, 0);
#else
    timerAlarmWrite(refreshTimer, us, true);
#endif
}

static void IRAM_ATTR onRefreshTimer() {
    GPIO_SET(PIN_OE);  // End of the on-time; blank while shifting and latching

    uint8_t buf = displayBuffer;
    uint8_t bank = currentBank;
    uint8_t plane = currentPlane;

#ifdef PANEL_TIMING
    int64_t t0 = esp_timer_get_time();
#endif
    const uint8_t *d1 = serialD1[buf][plane][bank];
    const uint8_t *d2 = serialD2[buf][plane][bank];

    for (uint8_t byteIdx = 0; byteIdx < SHIFT_BYTES; byteIdx++) {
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
#ifdef PANEL_TIMING
    uint32_t took = (uint32_t)(esp_timer_get_time() - t0);
    statShiftUs += took;
    if (took > statShiftMaxUs) statShiftMaxUs = took;
    statSteps++;
    if (plane == 0 && bank == 0) statCycles++;
#endif

    // The timer is restarted after shifting, so the on-time is exact and
    // doesn't depend on how long the shift took. Brightness 0 gives 0 (dark).
    uint32_t onTime = ((BCM_BASE_US << plane) * (brightness + 1u)) >> 8;
    if (onTime >= MIN_TIMER_US) {
        GPIO_CLR(PIN_OE);  // OE is raised again at the start of the next interrupt
        armTimer(onTime);
    } else {
        // Too short to time with an interrupt: busy-wait, then give the CPU back
        if (onTime > 0) {
            GPIO_CLR(PIN_OE);
            esp_rom_delay_us(onTime);
            GPIO_SET(PIN_OE);
        }
        armTimer(MIN_TIMER_US);
    }

    if (++plane >= NUM_PLANES) {
        plane = 0;
        if (++bank >= NUM_BANKS) bank = 0;
    }
    currentPlane = plane;
    currentBank = bank;
}

// Build the bit planes for every bank from panelPixels.
static void buildPlanes(PlaneBytes &d1, PlaneBytes &d2) {
    memset(d1, 0, sizeof(PlaneBytes));
    memset(d2, 0, sizeof(PlaneBytes));

    for (int bank = 0; bank < NUM_BANKS; bank++) {
        // [half]: 0 = row A, 1 = row B
        const uint16_t *rowD1[2] = { panelPixels[bank],     panelPixels[bank + 4] };
        const uint16_t *rowD2[2] = { panelPixels[bank + 8], panelPixels[bank + 12] };

        for (int x = 0; x < PANEL_WIDTH; x++) {
            int group = x >> 3;
            uint8_t bit = 0x80 >> (x & 7);

            for (int half = 0; half < 2; half++) {
                uint16_t p1 = rowD1[half][x], p2 = rowD2[half][x];
                // Shift order within a group is B, G, R. Keep the top BCM_BITS of each channel.
                uint8_t c1[3] = { (uint8_t)((p1 & 31) >> (5 - BCM_BITS)), (uint8_t)(((p1 >> 5) & 31) >> (5 - BCM_BITS)),
                                  (uint8_t)(((p1 >> 10) & 31) >> (5 - BCM_BITS)) };
                uint8_t c2[3] = { (uint8_t)((p2 & 31) >> (5 - BCM_BITS)), (uint8_t)(((p2 >> 5) & 31) >> (5 - BCM_BITS)),
                                  (uint8_t)(((p2 >> 10) & 31) >> (5 - BCM_BITS)) };

                for (int ch = 0; ch < 3; ch++) {
                    int byteIdx = group * SUBROWS + ch * 2 + half;
                    for (int plane = 0; plane < NUM_PLANES; plane++) {
                        if (c1[ch] & (1 << plane)) d1[plane][bank][byteIdx] |= bit;
                        if (c2[ch] & (1 << plane)) d2[plane][bank][byteIdx] |= bit;
                    }
                }
            }
        }
    }
}

// ---------------------------------------------------------------- Public API

void panelBegin() {
    // OE high before the pin becomes an output, so the panel never shows garbage
    digitalWrite(PIN_OE, HIGH);
    pinMode(PIN_OE, OUTPUT);
    pinMode(PIN_D1, OUTPUT);
    pinMode(PIN_D2, OUTPUT);
    pinMode(PIN_CLK, OUTPUT);
    pinMode(PIN_LAT, OUTPUT);
    pinMode(PIN_A0, OUTPUT);
    pinMode(PIN_A1, OUTPUT);

    panelClear();
    panelShow();

#if ESP_ARDUINO_VERSION_MAJOR >= 3
    refreshTimer = timerBegin(1000000);
    timerAttachInterrupt(refreshTimer, &onRefreshTimer);
    timerAlarm(refreshTimer, BCM_BASE_US, true, 0);
#else
    refreshTimer = timerBegin(0, 80, true);  // 1 MHz
    timerAttachInterrupt(refreshTimer, &onRefreshTimer, true);
    timerAlarmWrite(refreshTimer, BCM_BASE_US, true);
    timerAlarmEnable(refreshTimer);
#endif
}

void panelClear() {
    memset(panelPixels, 0, sizeof(panelPixels));
}

void panelSetPixel(int x, int y, uint8_t r, uint8_t g, uint8_t b) {
    if (x >= 0 && x < PANEL_WIDTH && y >= 0 && y < PANEL_HEIGHT)
        panelPixels[y][x] = rgb555(r, g, b);
}

void panelShow(bool swap) {
    buildPlanes(serialD1[writeBuffer], serialD2[writeBuffer]);
    swapPending = true;
    if (swap) panelSwap();
}

void panelSwap() {
    if (!swapPending) return;
    // The ISR reads displayBuffer once per run, and runs on this core, so a
    // single byte write is enough: no lock needed.
    displayBuffer = writeBuffer;
    writeBuffer ^= 1;
    swapPending = false;
}

void panelSetBrightness(uint8_t value) {
    brightness = value;
}

void panelStop() {
    if (refreshTimer) timerStop(refreshTimer);
    GPIO_SET(PIN_OE);
}

void panelStart() {
    if (refreshTimer) {
        timerWrite(refreshTimer, 0);
        timerStart(refreshTimer);
    }
}

void panelReportTiming() {
#ifdef PANEL_TIMING
    static uint32_t lastMs = 0;
    uint32_t now = millis();
    if (now - lastMs < 5000) return;
    float secs = (now - lastMs) / 1000.0f;
    lastMs = now;

    uint32_t steps = statSteps, total = statShiftUs, maxUs = statShiftMaxUs, cycles = statCycles;
    statSteps = statShiftUs = statShiftMaxUs = statCycles = 0;
    Serial.printf("[panel] shift+latch avg %.1f us, max %u us; refresh %.0f Hz\n",
                  steps ? (float)total / steps : 0.0f, maxUs, cycles / secs);
#endif
}
