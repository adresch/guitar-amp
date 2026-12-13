// Debug log over the Daisy's micro-USB (USB CDC serial) and a crash recorder.
//
// Why not libDaisy's Logger: after two packets reach the PC it switches to blocking mode
// (Logger::TransmitSync spins until the PC reads), so closing the terminal freezes the main loop.
// This one never blocks: lines go into a ring buffer, the main loop sends what the PC takes,
// and lines are dropped (counted) when the PC isn't reading.
//
// Protocol frames share the port with the text: a frame is sent as 0x00, its COBS encoding, 0x00
// (the COBS encoding ends with that second 0x00). Text never contains 0x00, so both directions can
// tell them apart: tools/amp_usb.py talks the docs/protocol.md protocol this way.
//
// Crash recorder: libDaisy's default fault handlers execute "bkpt 255", which without a debugger
// locks the core up for good (USB dead, no reset). These handlers save the faulting PC/LR and the
// fault status registers to backup SRAM, then reset. The next boot reports them (UsbLog::Crash...).
// Decode an address with:  arm-none-eabi-addr2line -Cfpe build/pocket_amp.elf 0x24001234
#pragma once
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include "daisy_seed.h"

namespace usblog {

// ------------------------------------------------------------------ crash record (backup SRAM)
struct CrashRecord {
    uint32_t magic;          // kCrashMagic when valid
    uint32_t kind;           // 3 HardFault, 4 MemManage, 5 BusFault, 6 UsageFault
    uint32_t pc, lr, cfsr, hfsr, mmfar, bfar, psr;
    uint32_t count;          // crashes since this record was last cleared
};
constexpr uint32_t kCrashMagic = 0xC0FFEE42u;
// Fixed address 2 KB into the 4 KB backup SRAM, not a linker section: libDaisy's BootInfo (read by
// the Daisy bootloader) lives at the start of .backup_sram and must not move or be overwritten.
// libDaisy's System::Init enables backup-SRAM access (PWR DBP + BKPRAM clock).
inline volatile CrashRecord& crash = *reinterpret_cast<volatile CrashRecord*>(0x38800800u);

// ------------------------------------------------------------------ non-blocking USB log
// Both rings live in SDRAM (the DTCM is full). Nothing touches them before hw.Init has set the
// SDRAM up: USB starts in Log::Init, and Printf runs from main after that. Only main.cpp
// includes this header.
constexpr size_t kLogRxRing = 8192;   // a FILE_CHUNK window (8 x ~270 B) with room to spare
constexpr size_t kLogTxRing = 4096;
static volatile uint8_t DSY_SDRAM_BSS logRxRing[kLogRxRing];
static char DSY_SDRAM_BSS logTxRing[kLogTxRing];

class Log {
public:
    void Init(daisy::UsbHandle* usb)
    {
        usb_ = usb;
        usb_->Init(daisy::UsbHandle::FS_INTERNAL);
        usb_->SetReceiveCallback(OnRx, daisy::UsbHandle::FS_INTERNAL);
    }

    // Received protocol frame bytes (COBS, each frame ending with its 0x00) go here.
    using FrameSink = void (*)(void* ctx, const uint8_t* data, size_t len);
    void SetFrameSink(FrameSink fn, void* ctx) { sink_ = fn; sinkCtx_ = ctx; }

    // Commands typed into the serial port (one per line). OnRx runs in the USB interrupt and
    // only queues bytes; the main loop takes complete lines here (and passes frames to the sink).
    bool PopLine(char* out, size_t n)
    {
        while (rxTail_ != rxHead_) {
            char c = char(rxRing_[rxTail_]);
            rxTail_ = (rxTail_ + 1) % kRxRing;
            if (c == 0) {   // frame start or end
                if (inFrame_ && sink_) { uint8_t z = 0; sink_(sinkCtx_, &z, 1); }
                inFrame_ = !inFrame_;
                continue;
            }
            if (inFrame_) {
                uint8_t b = uint8_t(c);
                if (sink_) sink_(sinkCtx_, &b, 1);
                continue;
            }
            if (c == '\r' || c == '\n') {
                if (lineLen_ == 0) continue;
                size_t k = lineLen_ < n - 1 ? lineLen_ : n - 1;
                memcpy(out, line_, k);
                out[k] = 0;
                lineLen_ = 0;
                return true;
            }
            if (lineLen_ < sizeof line_) line_[lineLen_++] = c;
        }
        return false;
    }

    void Printf(const char* fmt, ...) __attribute__((format(printf, 2, 3)))
    {
        char line[160];
        va_list ap;
        va_start(ap, fmt);
        int n = vsnprintf(line, sizeof line - 2, fmt, ap);
        va_end(ap);
        if (n < 0) return;
        if (n > int(sizeof line) - 3) n = int(sizeof line) - 3;
        line[n++] = '\r';
        line[n++] = '\n';
        if (Free() < size_t(n)) { dropped_++; return; }
        for (int i = 0; i < n; i++) { ring_[head_] = line[i]; head_ = (head_ + 1) % kRing; }
    }

    // Main loop: hand the next chunk to the USB stack once the previous one has gone out.
    // Two packet buffers take turns: the USB stack keeps sending from the one it accepted
    // (TransmitInternal returns busy until that is done), and only the other one is refilled.
    void Flush()
    {
        if (!usb_) return;
        if (!pending_)
            while (pending_ < sizeof tx_[0] && tail_ != head_) { tx_[cur_][pending_++] = ring_[tail_]; tail_ = (tail_ + 1) % kRing; }
        if (pending_ && usb_->TransmitInternal(tx_[cur_], pending_) == daisy::UsbHandle::Result::OK) {
            pending_ = 0;
            cur_ ^= 1;
        }
    }

    // A protocol frame (already COBS-encoded, ending with 0x00): queued whole or dropped whole.
    void WriteFrame(const uint8_t* cobs, size_t len)
    {
        if (Free() < len + 1) { dropped_++; return; }
        ring_[head_] = 0; head_ = (head_ + 1) % kRing;
        for (size_t i = 0; i < len; i++) { ring_[head_] = char(cobs[i]); head_ = (head_ + 1) % kRing; }
    }

    uint32_t Dropped() const { return dropped_; }

private:
    static void OnRx(uint8_t* buf, uint32_t* len)
    {
        for (uint32_t i = 0; i < *len; i++) {
            size_t next = (rxHead_ + 1) % kRxRing;
            if (next == rxTail_) return;   // full: drop
            rxRing_[rxHead_] = buf[i];
            rxHead_ = next;
        }
    }
    static constexpr size_t kRxRing = kLogRxRing;
    static constexpr volatile uint8_t* rxRing_ = logRxRing;
    static inline volatile size_t rxHead_ = 0, rxTail_ = 0;
    char line_[32];
    bool inFrame_ = false;
    FrameSink sink_ = nullptr;
    void* sinkCtx_ = nullptr;
    size_t lineLen_ = 0;

    static constexpr size_t kRing = kLogTxRing;
    size_t Free() const { return (tail_ + kRing - head_ - 1) % kRing; }

    daisy::UsbHandle* usb_ = nullptr;
    static constexpr char* ring_ = logTxRing;
    size_t head_ = 0, tail_ = 0;
    uint8_t tx_[2][64];       // full-speed CDC packets, see Flush()
    int cur_ = 0;             // the buffer being filled / offered; the other may be in flight
    size_t pending_ = 0;      // bytes in tx_[cur_] not yet accepted by the USB stack
    uint32_t dropped_ = 0;
};

} // namespace usblog
