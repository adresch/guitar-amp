// UART framing (docs/protocol.md §1.2): COBS-encoded frames separated by 0x00.
#pragma once
#include "../../common/pa_protocol.h"
#include "protocol_server.h"

namespace pa {

class CobsLink {
public:
    using WriteFn = void (*)(void* ctx, const uint8_t* data, size_t len);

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
                if (fl) server_->OnFrame(transport_, frame_, fl);
            }
            n_ = 0;
            overflow_ = false;
        }
    }
    int Transport() const { return transport_; }

private:
    static void SendFrame(void* ctx, const uint8_t* frame, size_t len)
    {
        CobsLink* self = static_cast<CobsLink*>(ctx);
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
    uint8_t frame_[PA_MAX_FRAME];
    uint8_t tx_[PA_COBS_MAX(PA_MAX_FRAME)];
};

} // namespace pa
