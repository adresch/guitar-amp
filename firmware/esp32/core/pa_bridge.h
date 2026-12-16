/*
 * ESP32 side of docs/protocol.md: relays frames between BLE (phone) and UART (Daisy)
 * and answers the ESP32-local messages (0xE0-0xEF). Portable C99, no allocation, no
 * ESP-IDF dependency: the platform supplies hooks. Not thread-safe: call it from one
 * task at a time (main.c wraps it in a mutex).
 */
#ifndef PA_BRIDGE_H
#define PA_BRIDGE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "pa_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum { PA_SIDE_BLE = 0, PA_SIDE_UART = 1 } pa_side_t;
#define PA_SIDES_BOTH 3u

#define PA_BLE_MAX_PACKET 512u        /* largest notification we build (MTU 515) */
#define PA_OTA_ACK_EVERY  8u   /* ESP_FW_CHUNK: ACK the chunk ending each window of 8, and the last */
#define PA_PAIRING_SECONDS 60u

typedef struct {
    void *ctx;
    /* transports */
    bool (*ble_notify)(void *ctx, const uint8_t *pkt, size_t len);   /* one notification; false = failed */
    void (*uart_write)(void *ctx, const uint8_t *data, size_t len);
    bool (*ble_connected)(void *ctx);
    /* Bluetooth state */
    void (*get_name)(void *ctx, char name[24]);
    bool (*set_name)(void *ctx, const char name[24]);                /* applied after reboot */
    void (*forget_all)(void *ctx);
    void (*open_pairing)(void *ctx, uint32_t seconds);               /* 0 = close */
    bool (*pairing_open)(void *ctx);                                 /* BT_INFO byte 30 */
    uint8_t (*a2dp_state)(void *ctx);                                /* 0 off, 1 connected, 2 streaming */
    uint8_t (*a2dp_codec)(void *ctx);                                /* 0 none, 1 SBC */
    int8_t (*rssi)(void *ctx);
    /* firmware update (ESP-IDF OTA in main.c) */
    bool (*ota_begin)(void *ctx, uint32_t size);
    bool (*ota_write)(void *ctx, const uint8_t *data, size_t len);
    bool (*ota_finish)(void *ctx, const uint8_t sha256[32]);        /* verify, select partition */
    void (*ota_abort)(void *ctx);
    void (*reboot_later)(void *ctx, uint32_t ms);
} pa_bridge_hooks_t;

typedef struct {
    pa_bridge_hooks_t h;
    uint8_t fw[3];
    uint16_t mtu;

    /* BLE receive (fragment reassembly) */
    uint8_t ble_frame[PA_MAX_FRAME];
    size_t ble_len;
    uint8_t ble_next_ctr;
    bool ble_active, ble_overflow;
    /* BLE transmit */
    uint8_t tx_ctr;
    uint8_t pkt[PA_BLE_MAX_PACKET];

    /* UART receive (COBS stream) */
    uint8_t uart_acc[PA_COBS_MAX(PA_MAX_FRAME)];
    size_t uart_len;
    bool uart_overflow;
    uint8_t uart_frame[PA_MAX_FRAME];
    uint8_t enc[PA_COBS_MAX(PA_MAX_FRAME)];
    uint8_t out[PA_MAX_FRAME];

    /* OTA */
    bool ota_active;
    uint32_t ota_size, ota_next, ota_chunk;   /* ota_chunk: size of the first chunk, 0 before it */
    uint8_t ota_sha[32];
    uint8_t ota_last_pct;

    /* counters, for debugging */
    uint32_t frames_to_daisy, frames_to_phone, dropped;
} pa_bridge_t;

void pa_bridge_init(pa_bridge_t *b, const pa_bridge_hooks_t *hooks, const uint8_t fw[3]);
void pa_bridge_set_mtu(pa_bridge_t *b, uint16_t att_mtu);
void pa_bridge_ble_reset(pa_bridge_t *b);                 /* on BLE connect / disconnect */
void pa_bridge_ble_rx(pa_bridge_t *b, const uint8_t *pkt, size_t len);
void pa_bridge_uart_rx(pa_bridge_t *b, const uint8_t *data, size_t len);
void pa_bridge_send_bt_info(pa_bridge_t *b, unsigned sides);   /* event, seq 0 */

/* Builds a frame and sends it to one side (used for local replies and events). */
void pa_bridge_send(pa_bridge_t *b, pa_side_t side, uint8_t type, uint8_t seq, const void *payload, uint16_t len);

#ifdef __cplusplus
}
#endif
#endif
