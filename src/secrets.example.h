// Copy this file to src/secrets.h (git-ignored) and fill in your details.
#pragma once

#define WIFI_SSID "your-network"
#define WIFI_PASS "your-password"

// Optional: require a password for OTA uploads. If you set one, add
//   upload_flags = --auth=<the same password>
// to the OTA environments in platformio.ini.
// #define OTA_PASSWORD "change-me"

// Optional: only accept UDP packets signed with this key. Senders need the
// same key: the daemon's "panel_key" setting, or the LEDSIGN_KEY environment
// variable for the daemon and the python/ scripts.
// #define AUTH_KEY "change-me"
