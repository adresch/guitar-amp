// Cab impulse responses: file format, the in-memory library and the convolution engine.
//
// IR file (FileStore kind 2), "PAIR" version 1, little-endian:
//   u32 magic "PAIR" · u16 version 1 · u16 channels 1 · u32 rate 48000 · u32 frames (1..2048) · f32 × frames
// The app (or tools/ir_upload.py) converts WAV files to this: first channel, resampled to 48 kHz,
// trimmed to 2048 samples (43 ms, plenty for a cab).
//
// Convolution: uniformly partitioned, overlap-save, 64-sample partitions with a 128-point FFT.
// 64 samples (1.3 ms) of latency. Spectra are packed as 64 complex values per partition: bin 0
// holds DC in re and the Nyquist bin in im (both are real for a real signal). Each Cab keeps its
// delay line and a copy of its IR's spectra in the slot's fast arena (32 KB, internal SRAM).
#pragma once
#include <cstddef>
#include <cstdint>
#include "dsp.h"

namespace pa {

constexpr uint32_t kIrMagic = 0x52494150u;   // "PAIR"
constexpr int kIrMaxFrames = 2048;
constexpr int kIrPart = 64;                  // partition (and frame) length
constexpr int kIrFft = 2 * kIrPart;          // 128
constexpr int kIrBins = kIrPart;             // packed: DC + Nyquist share bin 0
constexpr int kIrMaxParts = kIrMaxFrames / kIrPart;   // 32

struct IrFileHeader {
    uint32_t magic;
    uint16_t version, channels;
    uint32_t rate, frames;
};
static_assert(sizeof(IrFileHeader) == 16, "IR header layout");

// In-place complex FFT of 128 points; the inverse is not scaled (divide by 128).
void Fft128(float* re, float* im, bool inverse);

struct IrSpectra {
    volatile uint32_t id;   // 0 = free; written last when loading
    int parts;
    float re[kIrMaxParts][kIrBins], im[kIrMaxParts][kIrBins];
};
static_assert(sizeof(float) * kIrMaxParts * kIrBins * 4 == 32768, "a Cab's fast buffers fill 32 KB");

class IrLibrary {
public:
    static constexpr int kMax = 32;
    void Init(IrSpectra* mem);   // kMax entries
    // Main thread. Parses a PAIR file, normalizes it to unit energy and precomputes its spectra.
    bool Load(uint32_t id, const uint8_t* file, size_t size);
    void Remove(uint32_t id);
    const IrSpectra* Get(uint32_t id) const;   // audio thread
private:
    IrSpectra* mem_ = nullptr;
};

// Fast memory for the convolver's 33 KB of buffers (Daisy: the otherwise unused ITCM). A preset
// has at most one Cab, so one region is enough: the Cab created last takes it over. Without it,
// the buffers come from the slot's fast arena. Needs ConvolverPoolBytes().
void SetConvolverPool(void* mem, size_t bytes);
constexpr size_t ConvolverPoolBytes() { return (4 * kIrMaxParts * kIrBins + 2 * kIrFft) * sizeof(float); }

// The library the Cab blocks use (set by the platform; null on the host = model only).
void SetIrLibrary(IrLibrary* lib);
const IrLibrary* GetIrLibrary();

// Streaming convolution with an IrSpectra. Buffers come from the block's arena.
class Convolver {
public:
    bool Init(Arena& arena);
    float Process(float x, const IrSpectra& ir);   // one sample in, one sample out (64 samples late)
    void Reset();
private:
    void Frame(const IrSpectra& ir);
    float* fdlRe_ = nullptr;   // kIrMaxParts × kIrBins input spectra, newest at pos_
    float* fdlIm_ = nullptr;
    float* irRe_ = nullptr;    // copy of the current IR's spectra (fast memory)
    float* irIm_ = nullptr;
    float* re_ = nullptr;      // FFT work arrays, kIrFft each (shared through the pool: blocks run one at a time)
    float* im_ = nullptr;
    uint32_t irId_ = 0;
    int irParts_ = 0;
    float in_[kIrFft] = {}, out_[kIrPart] = {};
    int k_ = 0, pos_ = 0;
};

} // namespace pa
