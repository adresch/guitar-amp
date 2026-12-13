// Files uploaded by the app (docs/protocol.md §3.6, §4.8): cab IRs now, neural captures later.
//
// Layout in the flash region given to Init (Proto 1: QSPI 0x300000, 4 MB reserved):
//   sector 0 (4 KB)        directory: magic, version, 32 entries, CRC32
//   slot i at 64 KB*(i+1)  one file each, up to 64 KB
// An upload goes into a free slot: FILE_BEGIN picks it, FILE_CHUNKs write it (each 4 KB sector is
// erased when the first chunk reaches it, so no single call blocks for long), FILE_END checks the
// CRC32 and only then adds it to the directory. A half-written slot is simply never listed.
//
// File ID: CRC32 of the contents, low 24 bits (fits exactly in a float parameter). Uploading a file
// that is already stored returns the existing ID.
#pragma once
#include <cstddef>
#include <cstdint>
#include "../../common/pa_protocol.h"

namespace pa {

class Flash {   // the platform's flash, addressed from the start of the file region
public:
    virtual ~Flash() = default;
    virtual const uint8_t* Map(uint32_t offset) = 0;                        // memory-mapped read
    virtual bool EraseSector(uint32_t offset) = 0;                          // 4 KB, offset aligned
    virtual bool Write(uint32_t offset, const uint8_t* data, size_t len) = 0;
};

uint32_t Crc32(const uint8_t* data, size_t len, uint32_t crc = 0);   // IEEE 802.3 (zlib)

class FileStore {
public:
    static constexpr int kSlots = 32;
    static constexpr uint32_t kSlotBytes = 64u * 1024u;
    static constexpr uint32_t kSector = 4096u;
    static constexpr uint32_t kMaxChunk = 256u;   // FILE_CHUNK data bytes (ACK detail of FILE_BEGIN)

    struct Entry {
        uint32_t id;      // 0 = free
        uint32_t size;
        uint8_t kind;     // 1 capture, 2 IR, 3 backup
        uint8_t pad[3];
        char name[32];
    };

    void Init(Flash* flash);
    int Count(uint8_t kind) const;                       // kind 0 = all
    const Entry* At(uint8_t kind, int index) const;      // index-th file of that kind
    const Entry* Find(uint32_t id) const;
    const uint8_t* Data(uint32_t id) const;              // memory-mapped contents, null if missing
    uint32_t FreeBytes() const;

    // Upload. Begin returns PA_OK and the accepted chunk size, or an error.
    pa_status_t Begin(uint8_t kind, uint32_t size, uint32_t crc, const char* name32, uint16_t* chunk);
    pa_status_t Chunk(uint32_t offset, const uint8_t* data, size_t len);
    pa_status_t End(uint32_t* id);                       // id of the stored (or identical existing) file
    pa_status_t Delete(uint32_t id);
    bool Uploading() const { return up_.active; }
    uint32_t UploadSize() const { return up_.size; }

private:
    struct Dir {
        uint32_t magic, version;
        Entry e[kSlots];
        uint32_t crc;
    };
    static constexpr uint32_t kMagic = 0x53465041u;   // "APFS"
    bool SaveDir();
    uint32_t SlotOffset(int slot) const { return kSlotBytes * uint32_t(slot + 1); }
    int SlotOf(uint32_t id) const;

    Flash* f_ = nullptr;
    Dir dir_ = {};
    struct Upload {
        bool active = false;
        int slot = -1;
        uint8_t kind = 0;
        uint32_t size = 0, crc = 0, received = 0, erasedTo = 0;
        char name[32] = {};
    } up_;
};

} // namespace pa
