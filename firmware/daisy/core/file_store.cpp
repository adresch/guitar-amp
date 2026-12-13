#include "file_store.h"
#include <cstring>

namespace pa {

uint32_t Crc32(const uint8_t* data, size_t len, uint32_t crc)
{
    crc = ~crc;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

void FileStore::Init(Flash* flash)
{
    f_ = flash;
    memcpy(&dir_, f_->Map(0), sizeof dir_);
    const bool ok = dir_.magic == kMagic && dir_.version == 1 &&
                    dir_.crc == Crc32(reinterpret_cast<const uint8_t*>(&dir_), offsetof(Dir, crc));
    if (!ok) {   // blank or damaged: start empty (the slots' data is simply forgotten)
        memset(&dir_, 0, sizeof dir_);
        dir_.magic = kMagic;
        dir_.version = 1;
    }
    for (auto& e : dir_.e) e.name[31] = 0;
    up_ = Upload();
}

int FileStore::Count(uint8_t kind) const
{
    int n = 0;
    for (const auto& e : dir_.e) n += e.id && (kind == 0 || e.kind == kind);
    return n;
}

const FileStore::Entry* FileStore::At(uint8_t kind, int index) const
{
    for (const auto& e : dir_.e)
        if (e.id && (kind == 0 || e.kind == kind) && index-- == 0) return &e;
    return nullptr;
}

int FileStore::SlotOf(uint32_t id) const
{
    if (!id) return -1;
    for (int i = 0; i < kSlots; i++) if (dir_.e[i].id == id) return i;
    return -1;
}

const FileStore::Entry* FileStore::Find(uint32_t id) const
{
    const int s = SlotOf(id);
    return s < 0 ? nullptr : &dir_.e[s];
}

const uint8_t* FileStore::Data(uint32_t id) const
{
    const int s = SlotOf(id);
    return s < 0 ? nullptr : f_->Map(SlotOffset(s));
}

uint32_t FileStore::FreeBytes() const
{
    return uint32_t(kSlots - Count(0)) * kSlotBytes;
}

bool FileStore::SaveDir()
{
    dir_.crc = Crc32(reinterpret_cast<const uint8_t*>(&dir_), offsetof(Dir, crc));
    return f_->EraseSector(0) && f_->Write(0, reinterpret_cast<const uint8_t*>(&dir_), sizeof dir_);
}

pa_status_t FileStore::Begin(uint8_t kind, uint32_t size, uint32_t crc, const char* name32, uint16_t* chunk)
{
    if (!f_) return PA_ERR_STORAGE;
    if (kind < 1 || kind > 3 || size == 0) return PA_ERR_BAD_ARG;
    if (size > kSlotBytes) return PA_ERR_STORAGE_FULL;   // too big for one slot
    int slot = -1;
    for (int i = 0; i < kSlots && slot < 0; i++) if (!dir_.e[i].id) slot = i;
    if (slot < 0) return PA_ERR_STORAGE_FULL;
    up_ = Upload();
    up_.active = true;
    up_.slot = slot;
    up_.kind = kind;
    up_.size = size;
    up_.crc = crc;
    memcpy(up_.name, name32, 31);
    up_.name[31] = 0;
    if (chunk) *chunk = uint16_t(kMaxChunk);
    return PA_OK;
}

pa_status_t FileStore::Chunk(uint32_t offset, const uint8_t* data, size_t len)
{
    if (!up_.active) return PA_ERR_WRONG_STATE;
    if (len == 0 || len > kMaxChunk || offset + len > up_.size) return PA_ERR_BAD_ARG;
    const uint32_t base = SlotOffset(up_.slot);
    // Erase every sector this chunk touches the first time a chunk reaches it. Chunks may arrive out
    // of order or twice (retries): erasedTo is a bit mask of the slot's 16 sectors.
    for (uint32_t s = offset / kSector; s <= (offset + uint32_t(len) - 1) / kSector; s++) {
        if (up_.erasedTo & (1u << s)) continue;
        if (!f_->EraseSector(base + s * kSector)) return PA_ERR_STORAGE;
        up_.erasedTo |= 1u << s;
    }
    if (!f_->Write(base + offset, data, len)) return PA_ERR_STORAGE;
    up_.received += uint32_t(len);
    return PA_OK;
}

pa_status_t FileStore::End(uint32_t* id)
{
    if (!up_.active) return PA_ERR_WRONG_STATE;
    up_.active = false;
    // Every sector must have been written at least once, then the whole file must match its CRC.
    const uint32_t sectors = (up_.size + kSector - 1) / kSector;
    if (up_.erasedTo != (sectors >= 32 ? 0xFFFFFFFFu : (1u << sectors) - 1u)) return PA_ERR_CRC_MISMATCH;
    const uint32_t crc = Crc32(f_->Map(SlotOffset(up_.slot)), up_.size);
    if (crc != up_.crc) return PA_ERR_CRC_MISMATCH;
    uint32_t fid = crc & 0xFFFFFFu;
    if (!fid) fid = 1;
    if (SlotOf(fid) >= 0) {   // the same file is already stored: keep that one
        if (id) *id = fid;
        return PA_OK;
    }
    Entry& e = dir_.e[up_.slot];
    e = Entry();
    e.id = fid;
    e.size = up_.size;
    e.kind = up_.kind;
    memcpy(e.name, up_.name, sizeof e.name);
    if (!SaveDir()) { e = Entry(); return PA_ERR_STORAGE; }
    if (id) *id = fid;
    return PA_OK;
}

pa_status_t FileStore::Delete(uint32_t id)
{
    const int s = SlotOf(id);
    if (s < 0) return PA_ERR_NOT_FOUND;
    dir_.e[s] = Entry();
    return SaveDir() ? PA_OK : PA_ERR_STORAGE;
}

} // namespace pa
