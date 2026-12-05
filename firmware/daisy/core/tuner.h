// Guitar tuner: the audio thread feeds decimated samples, the main loop runs YIN on them.
#pragma once
#include <atomic>
#include <cstddef>
#include <cstdint>
#include "dsp.h"

namespace pa {

class Tuner {
public:
    static constexpr int kDecim = 4;
    static constexpr int kRing = 2048;      // power of two
    static constexpr int kWindow = 1024;

    void Init(float sr);
    void Feed(const float* in, size_t n);   // audio thread
    // Main loop. Returns false when there isn't enough new audio yet.
    // hz = 0 means no clear pitch (silence or noise).
    bool Analyze(float& hz);

private:
    float sr_ = 48000.f, dsr_ = 12000.f;
    OnePole aa1_, aa2_;
    float acc_ = 0.f;
    int phase_ = 0;
    float ring_[kRing] = {};
    std::atomic<uint32_t> w_{0};
    uint32_t lastRead_ = 0;
    float buf_[kWindow];
    float d_[kWindow / 2];
};

} // namespace pa
