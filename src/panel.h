/**
 * Panel driver: 64x16 RGB LED tile, refreshed from a hardware timer.
 *
 * Grey levels use binary-coded modulation: each of the 4 banks is shown in
 * BCM_BITS time slices ("planes") of length BCM_BASE_US, 2x, 4x, ... and a
 * channel value lights the pixel in the slices matching its set bits. With
 * the default 5 bits that is 32 levels per channel.
 */
#pragma once

#include <Arduino.h>

#define PANEL_WIDTH   64
#define PANEL_HEIGHT  16
#define PANEL_PIXELS  (PANEL_WIDTH * PANEL_HEIGHT)

// Channel values are always 0..31 (5 bits); the panel shows the top BCM_BITS.
#define CHANNEL_MAX   31

#ifndef BCM_BITS
#define BCM_BITS 5
#endif
#if BCM_BITS < 1 || BCM_BITS > 5
#error "BCM_BITS must be 1-5"
#endif

// Pixels are stored as RGB555: r << 10 | g << 5 | b (the L6 wire format)
inline uint16_t rgb555(uint8_t r, uint8_t g, uint8_t b) {
    if (r > CHANNEL_MAX) r = CHANNEL_MAX;
    if (g > CHANNEL_MAX) g = CHANNEL_MAX;
    if (b > CHANNEL_MAX) b = CHANNEL_MAX;
    return (r << 10) | (g << 5) | b;
}

// Drawing buffer. Write to it, then call panelShow() to display it.
extern uint16_t panelPixels[PANEL_HEIGHT][PANEL_WIDTH];

void panelBegin();
void panelClear();
void panelSetPixel(int x, int y, uint8_t r, uint8_t g, uint8_t b);

// Convert panelPixels into the hidden buffer. With swap=false the result is
// held back until panelSwap() (used by sync mode).
void panelShow(bool swap = true);
void panelSwap();

// 0 turns the panel off, 255 is full brightness.
void panelSetBrightness(uint8_t value);

// Stop/restart the refresh (panel goes dark while stopped).
void panelStop();
void panelStart();

// With -DPANEL_TIMING, print shift time and refresh rate to serial every 5 s.
// Does nothing otherwise. Call from loop().
void panelReportTiming();
