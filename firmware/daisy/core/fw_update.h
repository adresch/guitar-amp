// Daisy firmware update from the app (docs/protocol.md §4.9).
//
// The Daisy bootloader (internal flash) copies the app from QSPI 0x40000 into SRAM at every boot, and
// the app then runs from SRAM. So the running firmware can rewrite that QSPI copy itself:
//
//   FW_BEGIN / FW_CHUNK   the new image goes to a staging area (QSPI 0x100000); each 4 KB sector is
//                         erased when the first chunk reaches it, so no call blocks for long
//   FW_END                checks the staged image: size, SHA-256, and that it looks like a Daisy app
//                         (stack pointer and reset vector in SRAM). Nothing live has changed yet.
//   Install()             copies the staged image over the app area, checks its SHA-256 there, and
//                         the caller reboots into it.
//
// If anything fails before Install, the old image is untouched. If Install fails (or power is lost
// during its few seconds), the old firmware keeps running from SRAM until the next reset, so the
// update can simply be sent again; after a reset with a broken image, the bootloader's USB DFU
// (`make program-dfu`) recovers it.
#pragma once
#include <cstddef>
#include <cstdint>
#include "../../common/pa_protocol.h"
#include "file_store.h"   // Flash

namespace pa {

class FwUpdate {
public:
    static constexpr uint32_t kAppOffset = 0x040000u;     // where the bootloader loads the app from
    static constexpr uint32_t kStageOffset = 0x100000u;   // staging copy (inside 0x000000-0x2FFFFF)
    static constexpr uint32_t kMaxSize = 480u * 1024u;    // the SRAM the bootloader loads into
    static constexpr uint32_t kSector = 4096u;
    static constexpr uint32_t kMaxChunk = 512u;           // FW_CHUNK data bytes (ACK detail of FW_BEGIN)

    // flash: the whole QSPI, offsets from its start. buf: kSector bytes of RAM for Install (the
    // Daisy passes SDRAM: its fast RAM is nearly full).
    void Init(Flash* flash, uint8_t* buf) { f_ = flash; buf_ = buf; }

    pa_status_t Begin(uint32_t size, const uint8_t sha256[32], uint16_t* chunk);
    pa_status_t Chunk(uint32_t offset, const uint8_t* data, size_t len);
    pa_status_t End();        // verify the staged image; PA_OK = ready to Install
    pa_status_t Install();    // copy it into place and verify; PA_OK = reboot into it

    bool Active() const { return st_ == State::Receiving; }
    bool Ready() const { return st_ == State::Ready; }
    uint32_t Size() const { return size_; }
    uint8_t Percent() const { return size_ ? uint8_t(uint64_t(received_) * 100u / size_) : 0; }
    void Abort() { st_ = State::Idle; }

    // Checks the first two words of an image: initial stack pointer and reset vector in the H750's
    // SRAM (DTCM 0x20000000, AXI SRAM 0x24000000), as for a BOOT_SRAM app.
    static bool LooksLikeDaisyApp(const uint8_t* image, uint32_t size);

private:
    bool HashMatches(uint32_t offset) const;
    enum class State { Idle, Receiving, Ready };
    Flash* f_ = nullptr;
    State st_ = State::Idle;
    uint32_t size_ = 0, received_ = 0, erasedTo_ = 0;
    uint8_t sha_[32] = {};
    uint8_t* buf_ = nullptr;
};

} // namespace pa
