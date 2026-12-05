#include "tuner.h"
#include <cmath>

namespace pa {

void Tuner::Init(float sr)
{
    sr_ = sr;
    dsr_ = sr / kDecim;
    aa1_.SetCutoff(sr, 1500.f);
    aa2_.SetCutoff(sr, 1500.f);
}

void Tuner::Feed(const float* in, size_t n)
{
    uint32_t w = w_.load(std::memory_order_relaxed);
    for (size_t i = 0; i < n; i++) {
        acc_ += aa2_.Lowpass(aa1_.Lowpass(in[i]));
        if (++phase_ == kDecim) {
            ring_[w & (kRing - 1)] = acc_ * (1.f / kDecim);
            w++;
            acc_ = 0.f;
            phase_ = 0;
        }
    }
    w_.store(w, std::memory_order_release);
}

// YIN (de Cheveigné & Kawahara 2002): difference function, cumulative mean
// normalisation, absolute threshold, parabolic interpolation.
bool Tuner::Analyze(float& hz)
{
    uint32_t w = w_.load(std::memory_order_acquire);
    if (w - lastRead_ < 600 || w < uint32_t(kWindow)) return false;   // ~50 ms of new audio
    lastRead_ = w;
    float rms = 0.f;
    for (int i = 0; i < kWindow; i++) {
        buf_[i] = ring_[(w - kWindow + i) & (kRing - 1)];
        rms += buf_[i] * buf_[i];
    }
    rms = sqrtf(rms / kWindow);
    hz = 0.f;
    if (rms < 0.002f) return true;

    const int tauMin = int(dsr_ / 1000.f);   // 1 kHz
    const int tauMax = int(dsr_ / 60.f);     // 60 Hz (drop tunings)
    const int W = kWindow - tauMax;
    d_[0] = 1.f;
    float running = 0.f;
    for (int tau = 1; tau <= tauMax; tau++) {
        float s = 0.f;
        for (int j = 0; j < W; j++) { float df = buf_[j] - buf_[j + tau]; s += df * df; }
        running += s;
        d_[tau] = running > 0.f ? s * tau / running : 1.f;
    }
    int best = -1;
    for (int tau = tauMin; tau < tauMax; tau++) {
        if (d_[tau] < 0.12f) {
            while (tau + 1 < tauMax && d_[tau + 1] < d_[tau]) tau++;
            best = tau;
            break;
        }
    }
    if (best < 0) return true;
    float t = float(best);
    if (best > 1 && best < tauMax) {
        float a = d_[best - 1], b = d_[best], c = d_[best + 1];
        float den = a - 2.f * b + c;
        if (fabsf(den) > 1e-9f) t += 0.5f * (a - c) / den;
    }
    hz = dsr_ / t;
    return true;
}

} // namespace pa
