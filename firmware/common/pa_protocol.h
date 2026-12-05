/*
 * Pocket amp control protocol v1.0 — shared by the Daisy firmware, the ESP32
 * firmware and desktop test tools. The spec is docs/protocol.md; keep the two
 * in sync. Plain C99, header-only, no dependencies.
 */
#ifndef PA_PROTOCOL_H
#define PA_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define PA_PROTO_MAJOR 1
#define PA_PROTO_MINOR 0

#define PA_MAX_PAYLOAD    1024u
#define PA_FRAME_OVERHEAD 6u                               /* type, seq, len(2), crc(2) */
#define PA_MAX_FRAME      (PA_MAX_PAYLOAD + PA_FRAME_OVERHEAD)
#define PA_COBS_MAX(n)    ((n) + (n) / 254u + 2u)          /* encoded size incl. 0x00 delimiter */

#define PA_PRESET_COUNT   64u
#define PA_EDIT_BUFFER    255u
#define PA_SLOT_COUNT     8u
#define PA_MAX_PARAMS     10u
#define PA_CPU_BUDGET     900u                             /* tenths of a percent */
#define PA_PRESET_FORMAT  1u

/* BLE (Nordic UART service UUIDs) */
#define PA_BLE_SERVICE_UUID "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define PA_BLE_RX_UUID      "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
#define PA_BLE_TX_UUID      "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"
#define PA_BLE_FRAG_FIRST   0x80u
#define PA_BLE_FRAG_LAST    0x40u
#define PA_BLE_FRAG_CTR     0x3Fu

/* ---- Message types (docs/protocol.md §4) ---- */
typedef enum {
    PA_HELLO = 0x01, PA_HELLO_RESP = 0x02, PA_PING = 0x03,
    PA_GET_CATALOG = 0x10, PA_CATALOG_ENTRY = 0x11,
    PA_GET_PRESET_LIST = 0x20, PA_PRESET_LIST = 0x21, PA_GET_PRESET = 0x22, PA_PRESET_DATA = 0x23,
    PA_LOAD_PRESET = 0x24, PA_SAVE_PRESET = 0x25, PA_RENAME_PRESET = 0x26, PA_MOVE_PRESET = 0x27,
    PA_CLEAR_PRESET = 0x28,
    PA_SET_PARAM = 0x30, PA_SET_BLOCK = 0x31, PA_SET_BLOCK_ENABLED = 0x32, PA_MOVE_BLOCK = 0x33,
    PA_SET_PRESET_FIELD = 0x34, PA_PARAM_CHANGED = 0x35, PA_CHAIN_CHANGED = 0x36,
    PA_GET_GLOBALS = 0x40, PA_GLOBALS = 0x41, PA_SET_GLOBAL = 0x42,
    PA_TUNER = 0x50, PA_TUNER_DATA = 0x51,
    PA_STATUS = 0x60, PA_PRESET_CHANGED = 0x61, PA_LEVEL_METER = 0x62,
    PA_FILE_LIST = 0x70, PA_FILE_LIST_RESP = 0x71, PA_FILE_BEGIN = 0x72, PA_FILE_CHUNK = 0x73,
    PA_FILE_END = 0x74, PA_FILE_DELETE = 0x75, PA_FILE_ADDED = 0x76,
    PA_ACK = 0x7F,
    PA_FW_BEGIN = 0x80, PA_FW_CHUNK = 0x81, PA_FW_END = 0x82, PA_FW_PROGRESS = 0x83,
    PA_BT_GET_INFO = 0xE0, PA_BT_INFO = 0xE1, PA_BT_SET_NAME = 0xE2, PA_BT_FORGET_ALL = 0xE3,
    PA_ESP_FW_BEGIN = 0xE4, PA_ESP_FW_CHUNK = 0xE5, PA_ESP_FW_END = 0xE6, PA_ESP_FW_PROGRESS = 0xE7,
    PA_BT_PAIRING = 0xE8
} pa_msg_type_t;

/* No battery fitted (Proto 1): values reported in pa_status_msg_t. */
#define PA_BATTERY_NONE   255u
#define PA_MINUTES_NONE   0xFFFFu

/* Types the ESP32 handles itself (from either side) instead of forwarding. */
static inline int pa_is_esp_local(uint8_t type) { return (type & 0xF0u) == 0xE0u; }

typedef enum {
    PA_OK = 0, PA_ERR_BAD_FRAME = 1, PA_ERR_UNKNOWN_TYPE = 2, PA_ERR_BAD_ARG = 3, PA_ERR_BUSY = 4,
    PA_ERR_NOT_FOUND = 5, PA_ERR_CPU_LIMIT = 6, PA_ERR_STORAGE_FULL = 7, PA_ERR_STORAGE = 8,
    PA_ERR_CRC_MISMATCH = 9, PA_ERR_WRONG_STATE = 10, PA_ERR_VERSION_MISMATCH = 11
} pa_status_t;

/* Block categories = high byte of type_id */
typedef enum {
    PA_CAT_DYNAMICS = 0x01, PA_CAT_DRIVE = 0x02, PA_CAT_AMP = 0x03, PA_CAT_CAB = 0x04,
    PA_CAT_EQ = 0x05, PA_CAT_MOD = 0x06, PA_CAT_DELAY = 0x07, PA_CAT_REVERB = 0x08,
    PA_CAT_UTILITY = 0x09
} pa_category_t;
#define PA_TYPE_CATEGORY(type_id) ((uint8_t)((type_id) >> 8))

typedef enum {
    PA_UNIT_NONE = 0, PA_UNIT_DB = 1, PA_UNIT_MS = 2, PA_UNIT_HZ = 3, PA_UNIT_PCT = 4,
    PA_UNIT_NOTE = 5, PA_UNIT_ENUM = 6, PA_UNIT_FILE = 7, PA_UNIT_KNOB10 = 8
} pa_unit_t;

typedef enum {
    PA_G_INPUT_GAIN = 1, PA_G_BT_LEVEL = 2, PA_G_USB_LEVEL = 3, PA_G_MASTER = 4, PA_G_LINE_OUT = 5,
    PA_G_TUNER_REF = 6, PA_G_LED = 7, PA_G_AUTO_OFF = 8, PA_G_USB_MONITOR = 9, PA_G_METER_ON = 100
} pa_global_key_t;

/* ---- Wire structures (little-endian, packed) ---- */
#if defined(__GNUC__) || defined(__clang__)
#define PA_PACKED __attribute__((packed))

#else
#error "pa_protocol.h needs a compiler that supports packed structs"
#endif

/* Slots and presets are NOT packed: their natural layout has no padding (sizes checked
   below) and keeps the floats word-aligned, which the Cortex-M7 FPU requires. */
typedef struct {
    uint16_t type_id;               /* 0 = empty slot */
    uint8_t  enabled;
    uint8_t  reserved0;
    float    values[PA_MAX_PARAMS];
    uint8_t  reserved[16];
} pa_slot_t;                         /* 60 bytes */

typedef struct {
    uint8_t   format;               /* PA_PRESET_FORMAT */
    uint8_t   flags;                /* bit0 favorite */
    uint16_t  tempo_bpm_x10;
    char      name[24];
    float     level_db;
    uint8_t   reserved[8];
    pa_slot_t slots[PA_SLOT_COUNT];
} pa_preset_t;                       /* 520 bytes */

typedef struct PA_PACKED {
    uint8_t  proto_major, proto_minor;
    uint8_t  fw_daisy[3], fw_esp[3];
    uint8_t  hw_rev;
    char     serial[12];
    uint32_t catalog_hash;
    uint8_t  preset_count, slot_count;
} pa_hello_resp_t;

typedef struct PA_PACKED { uint8_t status; uint16_t detail; } pa_ack_t;
typedef struct PA_PACKED { uint8_t slot, param; float value; } pa_set_param_t;
typedef struct PA_PACKED { uint8_t slot, param; float value; uint8_t source; } pa_param_changed_t;
/* preset bytes sit at offset 3 (unaligned): memcpy them into a pa_preset_t before use */
typedef struct PA_PACKED { uint8_t index, dirty, missing_files; uint8_t preset[520]; } pa_preset_data_t;
typedef struct PA_PACKED { uint8_t note; int8_t octave, cents; float hz; } pa_tuner_data_t;

typedef struct PA_PACKED {
    uint8_t  battery_pct, charging;
    uint16_t minutes_left;
    uint8_t  hp_plugged, usb_audio, cpu_pct, a2dp;
    uint32_t storage_free_mb;
} pa_status_msg_t;

typedef struct PA_PACKED {
    char    key[16];
    char    name[16];
    uint8_t unit, curve, flags;
    float   min, max, def;
    uint8_t enum_count;             /* followed by enum_count x char[12] when unit == PA_UNIT_ENUM */
} pa_param_desc_t;

/* Compile-time checks: these sizes are part of the wire format. */
typedef char pa_check_slot[(sizeof(pa_slot_t) == 60) ? 1 : -1];
typedef char pa_check_preset[(sizeof(pa_preset_t) == 520) ? 1 : -1];
typedef char pa_check_status[(sizeof(pa_status_msg_t) == 12) ? 1 : -1];

/* ---- CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) ---- */
static inline uint16_t pa_crc16(const uint8_t *data, size_t len)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)((uint16_t)data[i] << 8);
        for (int b = 0; b < 8; b++)
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
    }
    return crc;
}

/* ---- Frame build / parse ---- */
/* Writes a frame into out (capacity cap). Returns frame length, or 0 on error. */
static inline size_t pa_frame_build(uint8_t *out, size_t cap, uint8_t type, uint8_t seq,
                                    const void *payload, uint16_t len)
{
    if (len > PA_MAX_PAYLOAD || cap < (size_t)len + PA_FRAME_OVERHEAD) return 0;
    out[0] = type; out[1] = seq;
    out[2] = (uint8_t)(len & 0xFFu); out[3] = (uint8_t)(len >> 8);
    for (uint16_t i = 0; i < len; i++) out[4 + i] = ((const uint8_t *)payload)[i];
    uint16_t crc = pa_crc16(out, (size_t)len + 4u);
    out[4 + len] = (uint8_t)(crc & 0xFFu); out[5 + len] = (uint8_t)(crc >> 8);
    return (size_t)len + PA_FRAME_OVERHEAD;
}

typedef struct { uint8_t type, seq; uint16_t len; const uint8_t *payload; } pa_frame_t;

/* Validates length and CRC. Returns PA_OK or PA_ERR_BAD_FRAME. */
static inline pa_status_t pa_frame_parse(const uint8_t *buf, size_t n, pa_frame_t *f)
{
    if (n < PA_FRAME_OVERHEAD) return PA_ERR_BAD_FRAME;
    uint16_t len = (uint16_t)(buf[2] | (buf[3] << 8));
    if (len > PA_MAX_PAYLOAD || n != (size_t)len + PA_FRAME_OVERHEAD) return PA_ERR_BAD_FRAME;
    uint16_t crc = (uint16_t)(buf[4 + len] | (buf[5 + len] << 8));
    if (crc != pa_crc16(buf, (size_t)len + 4u)) return PA_ERR_BAD_FRAME;
    f->type = buf[0]; f->seq = buf[1]; f->len = len; f->payload = buf + 4;
    return PA_OK;
}

/* ---- COBS (UART link). Encoded output includes the trailing 0x00 delimiter. ---- */
static inline size_t pa_cobs_encode(const uint8_t *in, size_t n, uint8_t *out, size_t cap)
{
    if (cap < PA_COBS_MAX(n)) return 0;
    size_t code_i = 0, o = 1;
    uint8_t code = 1;
    for (size_t i = 0; i < n; i++) {
        if (in[i] == 0) {
            out[code_i] = code; code_i = o++; code = 1;
        } else {
            out[o++] = in[i];
            if (++code == 0xFF) { out[code_i] = code; code_i = o++; code = 1; }
        }
    }
    out[code_i] = code;
    out[o++] = 0x00;
    return o;
}

/* Decodes one COBS block (without its 0x00 delimiter). Returns decoded length, or 0 on error. */
static inline size_t pa_cobs_decode(const uint8_t *in, size_t n, uint8_t *out, size_t cap)
{
    size_t i = 0, o = 0;
    while (i < n) {
        uint8_t code = in[i++];
        if (code == 0 || i + code - 1u > n) return 0;
        for (uint8_t k = 1; k < code; k++) {
            if (o >= cap || in[i] == 0) return 0;
            out[o++] = in[i++];
        }
        if (code != 0xFF && i < n) {
            if (o >= cap) return 0;
            out[o++] = 0;
        }
    }
    return o;
}

#ifdef __cplusplus
}
#endif
#endif /* PA_PROTOCOL_H */
