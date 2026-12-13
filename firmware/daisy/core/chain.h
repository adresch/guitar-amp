// The 8-slot effects chain (docs/protocol.md §3.3). Structural changes (Build/Clear/Move)
// must only happen while the engine has paused audio; SetParam/SetEnabled are safe any time.
#pragma once
#include "block.h"
#include "catalog.h"

namespace pa {

constexpr int kSlots = 8;
constexpr size_t kMaxBlockSize = 256;

class Chain {
public:
    void Init(float sr, void* const arenaMem[kSlots], size_t arenaBytes);

    bool Build(int slot, uint16_t typeId, const float* values, bool enabled);  // paused only
    void Clear(int slot);                                                    // paused only
    void Move(int from, int to);                                             // paused only
    void SetEnabled(int slot, bool on);
    void SetParam(int slot, int param, float value);
    void SnapBypass();   // paused only: jump bypass crossfades to their targets

    // mono input in l; stereo result in l and r. n <= kMaxBlockSize
    void Process(float* l, float* r, size_t n);

    // Debug: which block's output went inf/NaN (or absurdly large) first in a processing pass.
    uint32_t Blowups(int slot) const { return (slot >= 0 && slot < kSlots) ? blowups_[slot] : 0; }
    uint16_t TypeAt(int slot) const;

private:
    struct Slot {
        const BlockDesc* desc = nullptr;
        Block* block = nullptr;
        Arena arena;
        bool enabled = false;
        float mix = 0.f;
    };
    Slot slots_[kSlots];
    float sr_ = 48000.f, fadeStep_ = 0.f;
    float dryL_[kMaxBlockSize], dryR_[kMaxBlockSize];
    volatile uint32_t blowups_[kSlots] = {};
};

} // namespace pa
