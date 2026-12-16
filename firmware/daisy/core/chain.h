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
    void SetFastArenas(void* const mem[kSlots], size_t bytes);   // before any block is created

    bool Build(int slot, uint16_t typeId, const float* values, bool enabled);  // paused only
    void Clear(int slot);                                                    // paused only
    void Move(int from, int to);                                             // paused only
    void SetEnabled(int slot, bool on);
    void SetParam(int slot, int param, float value);
    bool HeavyParam(int slot, int param) const;   // see Block::HeavyParam
    void Prepare(int slot);                                                  // paused only
    void SnapBypass();   // paused only: jump bypass crossfades to their targets

    // mono input in l; stereo result in l and r. n <= kMaxBlockSize
    void Process(float* l, float* r, size_t n);

    // Debug: which block's output went inf/NaN (or absurdly large) first in a processing pass.
    void SetCycleCounter(uint32_t (*f)()) { cycles_ = f; }   // debug: per-block cost
    uint32_t LastCycles(int slot) const { return (slot >= 0 && slot < kSlots) ? lastCyc_[slot] : 0; }
    // Average and worst cycles per buffer since the last call (debug).
    void TakeCycles(int slot, uint32_t& avg, uint32_t& max)
    {
        avg = cycN_[slot] ? uint32_t(cycSum_[slot] / cycN_[slot]) : 0;
        max = cycMax_[slot];
        cycSum_[slot] = 0; cycN_[slot] = 0; cycMax_[slot] = 0;
    }
    uint32_t Blowups(int slot) const { return (slot >= 0 && slot < kSlots) ? blowups_[slot] : 0; }
    // Debug: level after a block since the last call (left channel): peak, mean (DC) and RMS. False if
    // the block did not run. Not synchronized with the audio thread: values are approximate.
    bool TakeSlotStats(int slot, float& peak, float& dc, float& rms)
    {
        if (slot < 0 || slot >= kSlots || stN_[slot] == 0) return false;
        const float n = float(stN_[slot]);
        peak = stPk_[slot]; dc = stDc_[slot] / n; rms = sqrtf(stSq_[slot] / n);
        stPk_[slot] = stDc_[slot] = stSq_[slot] = 0.f; stN_[slot] = 0;
        return true;
    }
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
    uint32_t (*cycles_)() = nullptr;
    volatile uint32_t lastCyc_[kSlots] = {};
    volatile uint64_t cycSum_[kSlots] = {};
    volatile uint32_t cycN_[kSlots] = {}, cycMax_[kSlots] = {};
    volatile float stPk_[kSlots] = {}, stDc_[kSlots] = {}, stSq_[kSlots] = {};
    volatile uint32_t stN_[kSlots] = {};
};

} // namespace pa
