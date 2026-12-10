/**
 * Panel driver: 64x16 RGB LED tile, bit-banged from a hardware timer interrupt.
 *
 * Each channel (R, G, B) has 5 values, 0-4. They are produced by showing each
 * of the 4 banks in 4 time slices ("levels") of increasing length; a channel
 * value of v lights the pixel in the first v slices.
 */
#pragma once

#include <Arduino.h>

#define PANEL_WIDTH   64
#define PANEL_HEIGHT  16
#define PANEL_PIXELS  (PANEL_WIDTH * PANEL_HEIGHT)
#define CHANNEL_MAX   4   // Channel values are 0..CHANNEL_MAX

// Pixels are stored packed, one byte each: r*25 + g*5 + b (the L5 wire format)
inline uint8_t packPixel(uint8_t r, uint8_t g, uint8_t b) {
    if (r > CHANNEL_MAX) r = CHANNEL_MAX;
    if (g > CHANNEL_MAX) g = CHANNEL_MAX;
    if (b > CHANNEL_MAX) b = CHANNEL_MAX;
    return r * 25 + g * 5 + b;
}

// Drawing buffer. Write to it, then call panelShow() to display it.
extern uint8_t panelPixels[PANEL_HEIGHT][PANEL_WIDTH];

void panelBegin();
void panelClear();
void panelSetPixel(int x, int y, uint8_t r, uint8_t g, uint8_t b);

// Convert panelPixels into the hidden buffer. With swap=false the result is
// held back until panelSwap() (used by sync mode).
void panelShow(bool swap = true);
void panelSwap();

// 0 turns the panel off, 255 is full brightness.
void panelSetBrightness(uint8_t value);

// Stop/restart the refresh interrupt (panel goes dark while stopped).
void panelStop();
void panelStart();
