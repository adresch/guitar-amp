// Base class for every effect block in the chain.
#pragma once
#include <atomic>
#include "dsp.h"

namespace pa {

constexpr int kMaxParams = 10;

class Block {
public:
    virtual ~Block() {}
    // Allocates buffers from the slot's arena. Called on the main loop while audio is paused.
    virtual bool Init(float sr, Arena& arena) = 0;
    // In-place processing. Mono blocks use l only; stereo blocks get a valid r as well.
    virtual void Process(float* l, float* r, size_t n) = 0;

    // Parameters whose change needs heavy work (loading a file): the engine applies them on the
    // main loop with audio paused, then calls Prepare().
    virtual bool HeavyParam(int) const { return false; }
    // Main loop, audio paused: load what the current parameters need. Called after Chain::Build
    // has set the parameters, after a heavy parameter changes, and when files change.
    virtual void Prepare() {}

    // Main loop: store the value (display units, already clamped). The audio thread
    // recomputes coefficients at the start of its next buffer.
    void SetParam(int i, float v)
    {
        if (i < 0 || i >= kMaxParams) return;
        p_[i] = v;
        dirty_.store(true, std::memory_order_release);
    }

protected:
    virtual void Update() = 0;   // audio thread: recompute coefficients from p_
    void CheckUpdate()
    {
        if (dirty_.exchange(false, std::memory_order_acquire)) Update();
    }
    float p_[kMaxParams] = {};
    std::atomic<bool> dirty_{true};
    float sr_ = 48000.f;
};

// Factory implemented in blocks.cpp. Returns nullptr if the type is unknown or the arena is too small.
Block* CreateBlock(uint16_t type_id, float sr, Arena& arena);

} // namespace pa
