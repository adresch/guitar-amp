/* Bluetooth music: A2DP sink (Classic) -> I2S master -> Daisy SAI2.
 *
 * The I2S clock runs all the time (zeros when nothing plays) so the Daisy can lock onto it and measure
 * the rate. Pairing a new phone for music follows the same window as BLE: the amp is only discoverable
 * while the window is open, and an unknown phone's pairing request is refused when it is closed. Phones
 * that already paired can reconnect at any time, and at boot the amp calls the last one itself.
 */
#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Called (from a Bluetooth task) whenever bt_audio_state() / bt_audio_codec() change. */
typedef void (*bt_audio_changed_fn)(void);

/* Called (from a Bluetooth task) when a phone finishes Classic pairing successfully. */
typedef void (*bt_audio_paired_fn)(void);

/* After esp_bluedroid_enable(). name: the Classic device name (same as the BLE one). */
void bt_audio_init(const char *name, bt_audio_changed_fn on_change, bt_audio_paired_fn on_paired);

/* The pairing window opened or closed: discoverable or not. */
void bt_audio_set_pairing(bool open);

uint8_t bt_audio_state(void);   /* 0 off, 1 connected, 2 streaming (BT_INFO.a2dp) */
uint8_t bt_audio_codec(void);   /* 0 none, 1 SBC */

/* Remove every Classic bond ("forget all devices"). */
void bt_audio_forget_all(void);
