#include "fw_update.h"

#include <cstring>

#include "sha256.h"

namespace pa {

bool FwUpdate::LooksLikeDaisyApp(const uint8_t* image, uint32_t size)
{
    if (size < 8) return false;
    uint32_t sp, reset;
    memcpy(&sp, image, 4);
    memcpy(&reset, image + 4, 4);
    const bool spOk = (sp >= 0x20000000u && sp <= 0x20020000u) || (sp >= 0x24000000u && sp <= 0x24080000u);
    const bool resetOk = reset >= 0x24000000u && reset < 0x24000000u + kMaxSize && (reset & 1u);   // Thumb
    return spOk && resetOk;
}

pa_status_t FwUpdate::Begin(uint32_t size, const uint8_t sha256[32], uint16_t* chunk)
{
    if (!f_ || !buf_) return PA_ERR_STORAGE;
    if (size < 8 || size > kMaxSize) return PA_ERR_BAD_ARG;
    size_ = size;
    received_ = 0;
    erasedTo_ = 0;
    memcpy(sha_, sha256, 32);
    st_ = State::Receiving;
    if (chunk) *chunk = uint16_t(kMaxChunk);
    return PA_OK;
}

pa_status_t FwUpdate::Chunk(uint32_t offset, const uint8_t* data, size_t len)
{
    if (st_ != State::Receiving) return PA_ERR_WRONG_STATE;
    if (len == 0 || len > kMaxChunk || offset + len > size_) return PA_ERR_BAD_ARG;
    if (offset + len <= received_) return PA_OK;                 // a resent chunk already written
    if (offset != received_) return PA_ERR_WRONG_STATE;          // a gap: the sender resends the window
    while (erasedTo_ < offset + len) {                           // erase sectors as the data reaches them
        if (!f_->EraseSector(kStageOffset + erasedTo_)) return PA_ERR_STORAGE;
        erasedTo_ += kSector;
    }
    if (!f_->Write(kStageOffset + offset, data, len)) return PA_ERR_STORAGE;
    received_ += uint32_t(len);
    return PA_OK;
}

bool FwUpdate::HashMatches(uint32_t offset) const
{
    uint8_t got[32];
    Sha256::Hash(f_->Map(offset), size_, got);
    return memcmp(got, sha_, 32) == 0;
}

pa_status_t FwUpdate::End()
{
    if (st_ != State::Receiving) return PA_ERR_WRONG_STATE;
    st_ = State::Idle;
    if (received_ != size_) return PA_ERR_BAD_ARG;
    if (!HashMatches(kStageOffset)) return PA_ERR_CRC_MISMATCH;
    if (!LooksLikeDaisyApp(f_->Map(kStageOffset), size_)) return PA_ERR_BAD_ARG;   // e.g. an ESP32 image
    st_ = State::Ready;
    return PA_OK;
}

pa_status_t FwUpdate::Install()
{
    if (st_ != State::Ready) return PA_ERR_WRONG_STATE;
    for (int attempt = 0; attempt < 2; attempt++) {
        // 4 KB at a time through RAM: the QSPI can't be read through its memory map while it's
        // being erased or written.
        bool ok = true;
        for (uint32_t off = 0; off < size_ && ok; off += kSector) {
            const uint32_t n = size_ - off < kSector ? size_ - off : kSector;
            memcpy(buf_, f_->Map(kStageOffset + off), n);
            ok = f_->EraseSector(kAppOffset + off) && f_->Write(kAppOffset + off, buf_, n);
        }
        if (ok && HashMatches(kAppOffset)) {
            st_ = State::Idle;
            return PA_OK;
        }
    }
    return PA_ERR_STORAGE;   // still Ready: Install can be tried again; the staged copy is intact
}

} // namespace pa
