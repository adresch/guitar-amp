// Block catalog: what the app learns about every block type (docs/protocol.md §3.1–3.2).
#pragma once
#include <cstddef>
#include <cstdint>

namespace pa {

enum BlockTypeId : uint16_t {
    kEmpty = 0x0000,
    kGate = 0x0101, kSqueeze = 0x0102,
    kBoost = 0x0201, kEmber = 0x0202, kFuzz = 0x0203, kDistortion = 0x0204,
    kRanchero = 0x0301, kAlbion = 0x0302, kObsidian = 0x0303, kVelvet = 0x0304, kCapture = 0x0305,
    kBluebird = 0x0306, kRegent = 0x0307, kSovereign = 0x0308, kRedwood = 0x0309, kTitan = 0x030A,
    kCab = 0x0401,
    kEq5 = 0x0501,
    kChorus = 0x0601, kPhaser = 0x0602, kTremolo = 0x0603, kWah = 0x0604, kFlanger = 0x0605,
    kDigitalDelay = 0x0701, kTapeEcho = 0x0702,
    kSpring = 0x0801, kPlate = 0x0802, kHall = 0x0803,
    kVolume = 0x0901,
};

struct ParamDesc {
    const char* key;
    const char* name;
    uint8_t unit, curve, flags;
    float min, max, def;
    uint8_t enumCount;
    const char* const* enumLabels;
};

struct BlockDesc {
    uint16_t typeId;
    const char* key;
    const char* name;
    uint16_t cpuCost;      // tenths of a percent, measured on the Daisy (Cab: with an IR)
    bool stereo;
    uint8_t paramCount;
    ParamDesc params[10];
};

size_t CatalogCount();
const BlockDesc& CatalogAt(size_t i);
const BlockDesc* FindBlock(uint16_t typeId);
uint32_t CatalogHash();   // FNV-1a over everything the app caches

inline uint8_t BlockCategory(uint16_t typeId) { return uint8_t(typeId >> 8); }

} // namespace pa
