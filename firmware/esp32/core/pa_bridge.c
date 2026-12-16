#include "pa_bridge.h"
#include <string.h>

void pa_bridge_init(pa_bridge_t *b, const pa_bridge_hooks_t *hooks, const uint8_t fw[3])
{
    memset(b, 0, sizeof *b);
    b->h = *hooks;
    memcpy(b->fw, fw, 3);
    b->mtu = 23;
}

void pa_bridge_set_mtu(pa_bridge_t *b, uint16_t mtu)
{
    if (mtu < 23) mtu = 23;
    if (mtu > PA_BLE_MAX_PACKET + 3) mtu = PA_BLE_MAX_PACKET + 3;
    b->mtu = mtu;
}

void pa_bridge_ble_reset(pa_bridge_t *b)
{
    b->ble_len = 0;
    b->ble_active = false;
    b->ble_overflow = false;
    b->tx_ctr = 0;
    b->mtu = 23;
}

/* ------------------------------------------------------------------ sending */
static void send_frame_ble(pa_bridge_t *b, const uint8_t *frame, size_t len)
{
    if (!b->h.ble_connected || !b->h.ble_connected(b->h.ctx)) { b->dropped++; return; }
    const size_t chunk = (size_t)b->mtu - 3u - 1u;   /* ATT header, then our fragment header */
    size_t off = 0;
    bool first = true;
    do {
        size_t n = len - off < chunk ? len - off : chunk;
        uint8_t hdr = (uint8_t)(b->tx_ctr & PA_BLE_FRAG_CTR);
        if (first) hdr |= PA_BLE_FRAG_FIRST;
        if (off + n == len) hdr |= PA_BLE_FRAG_LAST;
        b->pkt[0] = hdr;
        memcpy(b->pkt + 1, frame + off, n);
        if (!b->h.ble_notify(b->h.ctx, b->pkt, n + 1)) { b->dropped++; return; }
        b->tx_ctr = (uint8_t)((b->tx_ctr + 1) & PA_BLE_FRAG_CTR);
        off += n;
        first = false;
    } while (off < len);
    b->frames_to_phone++;
}

static void send_frame_uart(pa_bridge_t *b, const uint8_t *frame, size_t len)
{
    size_t n = pa_cobs_encode(frame, len, b->enc, sizeof b->enc);
    if (!n) { b->dropped++; return; }
    b->h.uart_write(b->h.ctx, b->enc, n);
    b->frames_to_daisy++;
}

void pa_bridge_send(pa_bridge_t *b, pa_side_t side, uint8_t type, uint8_t seq, const void *payload, uint16_t len)
{
    size_t n = pa_frame_build(b->out, sizeof b->out, type, seq, payload, len);
    if (!n) return;
    if (side == PA_SIDE_BLE) send_frame_ble(b, b->out, n);
    else send_frame_uart(b, b->out, n);
}

static void ack(pa_bridge_t *b, pa_side_t side, uint8_t seq, pa_status_t st, uint16_t detail)
{
    pa_ack_t a = {(uint8_t)st, detail};
    if (seq) pa_bridge_send(b, side, PA_ACK, seq, &a, sizeof a);
}

/* BT_INFO payload (docs/protocol.md 4.10): name[24], a2dp, codec, rssi, fw[3], pairing */
static void bt_info_payload(pa_bridge_t *b, uint8_t p[31])
{
    memset(p, 0, 31);
    if (b->h.get_name) b->h.get_name(b->h.ctx, (char *)p);
    p[24] = b->h.a2dp_state ? b->h.a2dp_state(b->h.ctx) : 0;
    p[25] = b->h.a2dp_codec ? b->h.a2dp_codec(b->h.ctx) : 0;
    p[26] = (uint8_t)(b->h.rssi ? b->h.rssi(b->h.ctx) : 0);
    memcpy(p + 27, b->fw, 3);
    p[30] = b->h.pairing_open && b->h.pairing_open(b->h.ctx) ? 1 : 0;
}

void pa_bridge_send_bt_info(pa_bridge_t *b, unsigned sides)
{
    uint8_t p[31];
    bt_info_payload(b, p);
    if (sides & (1u << PA_SIDE_BLE)) pa_bridge_send(b, PA_SIDE_BLE, PA_BT_INFO, 0, p, sizeof p);
    if (sides & (1u << PA_SIDE_UART)) pa_bridge_send(b, PA_SIDE_UART, PA_BT_INFO, 0, p, sizeof p);
}

/* ------------------------------------------------------------------ ESP32-local messages */
static uint32_t rd32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }

static void ota_progress(pa_bridge_t *b, pa_side_t side, uint8_t stage, uint8_t pct)
{
    uint8_t p[3] = {2, stage, pct};
    pa_bridge_send(b, side, PA_ESP_FW_PROGRESS, 0, p, 3);
}

static void ota_fail(pa_bridge_t *b, pa_side_t side, uint8_t seq, pa_status_t st)
{
    if (b->ota_active && b->h.ota_abort) b->h.ota_abort(b->h.ctx);
    b->ota_active = false;
    ota_progress(b, side, 255, 0);
    ack(b, side, seq, st, 0);
}

static void handle_local(pa_bridge_t *b, pa_side_t side, const uint8_t *buf, size_t len)
{
    pa_frame_t f;
    if (pa_frame_parse(buf, len, &f) != PA_OK) { b->dropped++; return; }
    const uint8_t *p = f.payload;
    switch (f.type) {
    case PA_BT_GET_INFO: {   /* same 31 bytes as the BT_INFO event, pairing byte included */
        uint8_t info[31];
        bt_info_payload(b, info);
        pa_bridge_send(b, side, PA_BT_INFO, f.seq, info, sizeof info);
        return;
    }
    case PA_BT_SET_NAME: {
        if (f.len < 24) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        char name[24];
        memcpy(name, p, 24);
        name[23] = 0;
        if (!name[0]) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        ack(b, side, f.seq, b->h.set_name && b->h.set_name(b->h.ctx, name) ? PA_OK : PA_ERR_STORAGE, 0);
        return;
    }
    case PA_BT_FORGET_ALL:
        if (b->h.forget_all) b->h.forget_all(b->h.ctx);
        ack(b, side, f.seq, PA_OK, 0);
        return;
    case PA_BT_PAIRING:
        if (f.len < 1) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        if (b->h.open_pairing) b->h.open_pairing(b->h.ctx, p[0] ? PA_PAIRING_SECONDS : 0);
        ack(b, side, f.seq, PA_OK, 0);
        return;
    case PA_BT_INFO:   /* nobody should send us this; ignore */
        return;

    case PA_ESP_FW_BEGIN: {
        if (f.len < 36) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        uint32_t size = rd32(p);
        if (b->ota_active && b->h.ota_abort) b->h.ota_abort(b->h.ctx);
        b->ota_active = false;
        if (size == 0 || !b->h.ota_begin || !b->h.ota_begin(b->h.ctx, size)) {
            ota_fail(b, side, f.seq, PA_ERR_STORAGE);
            return;
        }
        b->ota_active = true;
        b->ota_size = size;
        b->ota_next = 0;
        b->ota_chunk = 0;
        b->ota_last_pct = 0;
        memcpy(b->ota_sha, p + 4, 32);
        ack(b, side, f.seq, PA_OK, (uint16_t)(PA_MAX_PAYLOAD - 4u));   /* detail = max chunk */
        ota_progress(b, side, 1, 0);
        return;
    }
    case PA_ESP_FW_CHUNK: {
        if (!b->ota_active) { ack(b, side, f.seq, PA_ERR_WRONG_STATE, 0); return; }
        if (f.len < 5) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        uint32_t off = rd32(p);
        size_t n = f.len - 4u;
        if (off + n > b->ota_size) { ack(b, side, f.seq, PA_ERR_BAD_ARG, 0); return; }
        if (b->ota_chunk == 0) b->ota_chunk = (uint32_t)n;
        /* ACKed by position, so a resent window gets the same ACK: the chunk that ends each
         * PA_OTA_ACK_EVERY window, and the image's last chunk. */
        const bool window_end = (off / b->ota_chunk) % PA_OTA_ACK_EVERY == PA_OTA_ACK_EVERY - 1u || off + n == b->ota_size;
        if (off + n <= b->ota_next) {                                /* a resent chunk already written */
            if (window_end) ack(b, side, f.seq, PA_OK, 0);
            return;
        }
        /* A chunk after a gap (one was lost on the way): refused, and the sender resends the
         * window. The update itself goes on. */
        if (off != b->ota_next) { ack(b, side, f.seq, PA_ERR_WRONG_STATE, 0); return; }
        if (!b->h.ota_write(b->h.ctx, p + 4, n)) { ota_fail(b, side, f.seq, PA_ERR_STORAGE); return; }
        b->ota_next += (uint32_t)n;
        if (window_end) ack(b, side, f.seq, PA_OK, 0);
        uint8_t pct = (uint8_t)((uint64_t)b->ota_next * 100u / b->ota_size);
        if (pct >= b->ota_last_pct + 10u) { b->ota_last_pct = pct; ota_progress(b, side, 1, pct); }
        return;
    }
    case PA_ESP_FW_END:
        if (!b->ota_active) { ack(b, side, f.seq, PA_ERR_WRONG_STATE, 0); return; }
        if (b->ota_next != b->ota_size) { ota_fail(b, side, f.seq, PA_ERR_BAD_ARG); return; }
        ota_progress(b, side, 2, 100);
        if (!b->h.ota_finish(b->h.ctx, b->ota_sha)) {
            b->ota_active = false;   /* ota_finish already cleaned up */
            ota_progress(b, side, 255, 0);
            ack(b, side, f.seq, PA_ERR_CRC_MISMATCH, 0);
            return;
        }
        b->ota_active = false;
        ack(b, side, f.seq, PA_OK, 0);
        ota_progress(b, side, 4, 100);
        if (b->h.reboot_later) b->h.reboot_later(b->h.ctx, 500);
        return;

    default:
        ack(b, side, f.seq, PA_ERR_UNKNOWN_TYPE, f.type);
        return;
    }
}

/* ------------------------------------------------------------------ routing */
static void frame_from_phone(pa_bridge_t *b, const uint8_t *frame, size_t len)
{
    if (len < PA_FRAME_OVERHEAD) { b->dropped++; return; }
    if (pa_is_esp_local(frame[0])) handle_local(b, PA_SIDE_BLE, frame, len);
    else send_frame_uart(b, frame, len);
}

static void frame_from_daisy(pa_bridge_t *b, const uint8_t *frame, size_t len)
{
    if (len < PA_FRAME_OVERHEAD) { b->dropped++; return; }
    if (pa_is_esp_local(frame[0])) handle_local(b, PA_SIDE_UART, frame, len);
    else send_frame_ble(b, frame, len);
}

void pa_bridge_ble_rx(pa_bridge_t *b, const uint8_t *pkt, size_t len)
{
    if (len < 2) { b->dropped++; return; }
    const uint8_t hdr = pkt[0];
    const uint8_t ctr = hdr & PA_BLE_FRAG_CTR;
    if (hdr & PA_BLE_FRAG_FIRST) {
        if (b->ble_active) b->dropped++;   /* previous frame never finished */
        b->ble_active = true;
        b->ble_len = 0;
        b->ble_overflow = false;
    } else if (!b->ble_active || ctr != b->ble_next_ctr) {
        if (b->ble_active) b->dropped++;
        b->ble_active = false;              /* lost fragment: drop until the next first fragment */
        return;
    }
    b->ble_next_ctr = (uint8_t)((ctr + 1) & PA_BLE_FRAG_CTR);
    size_t n = len - 1;
    if (b->ble_len + n > sizeof b->ble_frame) b->ble_overflow = true;
    else { memcpy(b->ble_frame + b->ble_len, pkt + 1, n); b->ble_len += n; }
    if (hdr & PA_BLE_FRAG_LAST) {
        b->ble_active = false;
        if (b->ble_overflow) { b->dropped++; return; }
        frame_from_phone(b, b->ble_frame, b->ble_len);
    }
}

void pa_bridge_uart_rx(pa_bridge_t *b, const uint8_t *data, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        uint8_t c = data[i];
        if (c != 0) {
            if (b->uart_len < sizeof b->uart_acc) b->uart_acc[b->uart_len++] = c;
            else b->uart_overflow = true;
            continue;
        }
        if (b->uart_len && !b->uart_overflow) {
            size_t n = pa_cobs_decode(b->uart_acc, b->uart_len, b->uart_frame, sizeof b->uart_frame);
            if (n) frame_from_daisy(b, b->uart_frame, n);
            else b->dropped++;
        } else if (b->uart_overflow) {
            b->dropped++;
        }
        b->uart_len = 0;
        b->uart_overflow = false;
    }
}
