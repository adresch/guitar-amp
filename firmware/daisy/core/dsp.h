// Small DSP building blocks shared by every effect block. Header-only, no allocation.
#pragma once
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <new>

namespace pa {

constexpr float kPi = 3.14159265358979f;
constexpr float kTwoPi = 6.28318530717959f;
constexpr float kDenorm = 1e-18f;   // added in feedback paths so filters never go denormal

inline float clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }
inline float dbToLin(float db) { return powf(10.f, db * 0.05f); }
inline float linToDb(float x) { return x > 1e-9f ? 20.f * log10f(x) : -180.f; }
inline float lerpf(float a, float b, float t) { return a + (b - a) * t; }

// Smooth saturator: tanh-like, cheap, exact limit at +-1.
inline float softClip(float x)
{
    if (x > 3.f) return 1.f;
    if (x < -3.f) return -1.f;
    float x2 = x * x;
    return x * (27.f + x2) / (27.f + 9.f * x2);
}

// One-pole parameter smoother (per-sample).
struct Smoother {
    float y = 0.f, a = 1.f;
    void Init(float sr, float ms) { a = 1.f - expf(-1.f / (ms * 0.001f * sr)); }
    void Reset(float v) { y = v; }
    float Process(float target) { y += a * (target - y); return y; }
};

struct OnePole {           // lowpass; Highpass() = x - lowpass
    float a = 0.f, z = 0.f;
    void SetCutoff(float sr, float hz) { a = 1.f - expf(-kTwoPi * hz / sr); }
    float Lowpass(float x) { z += a * (x - z) + kDenorm; return z; }
    float Highpass(float x) { return x - Lowpass(x); }
    void Reset() { z = 0.f; }
};

// RBJ biquad, transposed direct form II.
struct Biquad {
    float b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0, z1 = 0, z2 = 0;
    void Reset() { z1 = z2 = 0.f; }
    float Process(float x)
    {
        float y = b0 * x + z1;
        z1 = b1 * x - a1 * y + z2 + kDenorm;
        z2 = b2 * x - a2 * y;
        return y;
    }
    void Set(float nb0, float nb1, float nb2, float na0, float na1, float na2)
    {
        float inv = 1.f / na0;
        b0 = nb0 * inv; b1 = nb1 * inv; b2 = nb2 * inv; a1 = na1 * inv; a2 = na2 * inv;
    }
    void Lowpass(float sr, float f, float q = 0.7071f)
    {
        float w = kTwoPi * clampf(f, 10.f, sr * 0.49f) / sr, c = cosf(w), al = sinf(w) / (2.f * q);
        Set((1 - c) * .5f, 1 - c, (1 - c) * .5f, 1 + al, -2 * c, 1 - al);
    }
    void Highpass(float sr, float f, float q = 0.7071f)
    {
        float w = kTwoPi * clampf(f, 10.f, sr * 0.49f) / sr, c = cosf(w), al = sinf(w) / (2.f * q);
        Set((1 + c) * .5f, -(1 + c), (1 + c) * .5f, 1 + al, -2 * c, 1 - al);
    }
    void Peak(float sr, float f, float q, float db)
    {
        float A = powf(10.f, db / 40.f), w = kTwoPi * clampf(f, 10.f, sr * 0.49f) / sr;
        float c = cosf(w), al = sinf(w) / (2.f * q);
        Set(1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A);
    }
    void LowShelf(float sr, float f, float db)
    {
        float A = powf(10.f, db / 40.f), w = kTwoPi * clampf(f, 10.f, sr * 0.49f) / sr;
        float c = cosf(w), s = sinf(w), al = s / 2.f * sqrtf(2.f), sa = 2.f * sqrtf(A) * al;
        Set(A * ((A + 1) - (A - 1) * c + sa), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sa),
            (A + 1) + (A - 1) * c + sa, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sa);
    }
    void HighShelf(float sr, float f, float db)
    {
        float A = powf(10.f, db / 40.f), w = kTwoPi * clampf(f, 10.f, sr * 0.49f) / sr;
        float c = cosf(w), s = sinf(w), al = s / 2.f * sqrtf(2.f), sa = 2.f * sqrtf(A) * al;
        Set(A * ((A + 1) + (A - 1) * c + sa), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sa),
            (A + 1) - (A - 1) * c + sa, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sa);
    }
};

// Bump allocator over a fixed memory region (one per chain slot, in SDRAM on the Daisy), plus an
// optional small fast region (internal SRAM on the Daisy) for buffers read many times per sample.
struct Arena {
    uint8_t* base = nullptr;
    size_t cap = 0, used = 0;
    uint8_t* fast = nullptr;
    size_t fastCap = 0, fastUsed = 0;
    void Init(void* mem, size_t bytes) { base = static_cast<uint8_t*>(mem); cap = bytes; used = 0; }
    void InitFast(void* mem, size_t bytes) { fast = static_cast<uint8_t*>(mem); fastCap = bytes; fastUsed = 0; }
    void Reset() { used = 0; fastUsed = 0; }
    // Zeroed floats from the fast region, or from the normal one when the fast region is full.
    float* FastFloats(size_t n)
    {
        const size_t start = (fastUsed + 15u) & ~size_t(15), bytes = n * sizeof(float);
        if (!fast || start + bytes > fastCap) return Floats(n);
        fastUsed = start + bytes;
        float* p = reinterpret_cast<float*>(fast + start);
        memset(p, 0, bytes);
        return p;
    }
    void* Alloc(size_t n)
    {
        size_t start = (used + 15u) & ~size_t(15);
        if (start + n > cap) return nullptr;
        used = start + n;
        return base + start;
    }
    float* Floats(size_t n)
    {
        float* p = static_cast<float*>(Alloc(n * sizeof(float)));
        if (p) memset(p, 0, n * sizeof(float));
        return p;
    }
    template <class T> T* New()
    {
        void* p = Alloc(sizeof(T));
        return p ? new (p) T() : nullptr;
    }
};

// Circular delay line with fractional (linear) read.
struct DelayLine {
    float* buf = nullptr;
    uint32_t size = 0, w = 0;
    bool Init(Arena& a, uint32_t samples)
    {
        size = samples + 2;
        buf = a.Floats(size);
        w = 0;
        return buf != nullptr;
    }
    void Write(float x) { buf[w] = x; if (++w >= size) w = 0; }
    // delay in samples, 1 .. size-2 (read before Write() of the current sample)
    float Read(float d) const
    {
        d = clampf(d, 1.f, float(size - 2));
        float rp = float(w) - d;
        if (rp < 0.f) rp += float(size);
        uint32_t i0 = uint32_t(rp);
        float f = rp - float(i0);
        uint32_t i1 = i0 + 1 >= size ? 0 : i0 + 1;
        return buf[i0] + f * (buf[i1] - buf[i0]);
    }
};

struct Lfo {
    float phase = 0.f, inc = 0.f;
    void SetRate(float sr, float hz) { inc = hz / sr; }
    float Sine() { float s = sinf(kTwoPi * phase); phase += inc; if (phase >= 1.f) phase -= 1.f; return s; }
};

} // namespace pa
