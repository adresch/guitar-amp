// UART framing (docs/protocol.md §1.2): COBS-encoded frames separated by 0x00.
#pragma once
#include "../../common/pa_protocol.h"
#include "protocol_server.h"

namespace pa {

class CobsLink {
public:
    using WriteFn = void (*)(void* ctx, const uint8_t* data, size_t len);
    // Optional: sees every decoded frame (rx = from the ESP32) and every frame sent, for logging.
    using TapFn = void (*)(void* ctx, bool rx, const uint8_t* frame, size_t len);

    void Init(ProtocolServer* server, WriteFn write, void* ctx)
    {
        server_ = server;
        write_ = write;
        ctx_ = ctx;
        transport_ = server->AddTransport(&CobsLink::SendFrame, this);
    }

    // Feed received bytes (main loop).
    void Receive(const uint8_t* data, size_t len)
    {
        for (size_t i = 0; i < len; i++) {
            uint8_t b = data[i];
            if (b != 0) {
                if (n_ < sizeof rx_) rx_[n_++] = b; else overflow_ = true;
                continue;
            }
            if (n_ && !overflow_) {
                size_t fl = pa_cobs_decode(rx_, n_, frame_, sizeof frame_);
                if (fl) {
                    if (tap_) tap_(tapCtx_, true, frame_, fl);
                    server_->OnFrame(transport_, frame_, fl);
                } else {
                    bad_++;
                }
            } else if (overflow_) {
                bad_++;
            }
            n_ = 0;
            overflow_ = false;
        }
    }
    int Transport() const { return transport_; }
    void SetTap(TapFn tap, void* ctx) { tap_ = tap; tapCtx_ = ctx; }
    uint32_t BadFrames() const { return bad_; }   // COBS decode failures and overlong frames

private:
    static void SendFrame(void* ctx, const uint8_t* frame, size_t len)
    {
        CobsLink* self = static_cast<CobsLink*>(ctx);
        if (self->tap_) self->tap_(self->tapCtx_, false, frame, len);
        size_t n = pa_cobs_encode(frame, len, self->tx_, sizeof self->tx_);
        if (n) self->write_(self->ctx_, self->tx_, n);
    }

    ProtocolServer* server_ = nullptr;
    WriteFn write_ = nullptr;
    void* ctx_ = nullptr;
    int transport_ = -1;
    uint8_t rx_[PA_COBS_MAX(PA_MAX_FRAME)];
    size_t n_ = 0;
    bool overflow_ = false;
    TapFn tap_ = nullptr;
    void* tapCtx_ = nullptr;
    uint32_t bad_ = 0;
    uint8_t frame_[PA_MAX_FRAME];
    uint8_t tx_[PA_COBS_MAX(PA_MAX_FRAME)];
};

} // namespace pa
