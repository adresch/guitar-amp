#include "ir.h"
#include <cmath>
#include <cstring>

namespace pa {

namespace {
struct FftTables {
    float c[kIrFft / 2], s[kIrFft / 2];
    uint8_t rev[kIrFft];
    FftTables()
    {
        for (int i = 0; i < kIrFft / 2; i++) {
            c[i] = cosf(2.f * float(M_PI) * float(i) / float(kIrFft));
            s[i] = sinf(2.f * float(M_PI) * float(i) / float(kIrFft));
        }
        for (int i = 0; i < kIrFft; i++) {
            int r = 0;
            for (int b = 0; b < 7; b++) r |= ((i >> b) & 1) << (6 - b);
            rev[i] = uint8_t(r);
        }
    }
};
const FftTables& Tables() { static FftTables t; return t; }
IrLibrary* gLib = nullptr;
} // namespace

void SetIrLibrary(IrLibrary* lib) { gLib = lib; }
const IrLibrary* GetIrLibrary() { return gLib; }

void Fft128(float* re, float* im, bool inverse)
{
    const FftTables& t = Tables();
    for (int i = 0; i < kIrFft; i++) {
        const int j = t.rev[i];
        if (j > i) {
            float a = re[i]; re[i] = re[j]; re[j] = a;
            a = im[i]; im[i] = im[j]; im[j] = a;
        }
    }
    const float sg = inverse ? 1.f : -1.f;
    for (int len = 2; len <= kIrFft; len <<= 1) {
        const int half = len >> 1, step = kIrFft / len;
        for (int i = 0; i < kIrFft; i += len) {
            for (int k = 0; k < half; k++) {
                const float wr = t.c[k * step], wi = sg * t.s[k * step];
                const int a = i + k, b = a + half;
                const float xr = re[b] * wr - im[b] * wi, xi = re[b] * wi + im[b] * wr;
                re[b] = re[a] - xr; im[b] = im[a] - xi;
                re[a] += xr; im[a] += xi;
            }
        }
    }
}

void IrLibrary::Init(IrSpectra* mem)
{
    Tables();   // build the FFT tables here, not on first use in the audio thread
    mem_ = mem;
    for (int i = 0; i < kMax; i++) mem_[i].id = 0;
}

bool IrLibrary::Load(uint32_t id, const uint8_t* file, size_t size)
{
    if (!mem_ || !id || !file || size < sizeof(IrFileHeader)) return false;
    IrFileHeader h;
    memcpy(&h, file, sizeof h);
    if (h.magic != kIrMagic || h.version != 1 || h.channels != 1 || h.rate != 48000u) return false;
    if (h.frames < 1 || h.frames > uint32_t(kIrMaxFrames) || size < sizeof h + h.frames * 4u) return false;
    if (Get(id)) return true;
    IrSpectra* d = nullptr;
    for (int i = 0; i < kMax && !d; i++) if (!mem_[i].id) d = &mem_[i];
    if (!d) return false;

    const uint8_t* samples = file + sizeof h;   // may be unaligned: read with memcpy
    auto x = [samples](uint32_t i) { float v; memcpy(&v, samples + 4u * i, 4); return v; };
    double e = 0;
    for (uint32_t i = 0; i < h.frames; i++) { const float v = x(i); if (!std::isfinite(v)) return false; e += double(v) * v; }
    if (e < 1e-12) return false;
    const float g = float(1.0 / sqrt(e));   // unit energy: white noise passes at the same RMS

    d->parts = int((h.frames + kIrPart - 1) / kIrPart);
    float re[kIrFft], im[kIrFft];
    for (int p = 0; p < d->parts; p++) {
        for (int i = 0; i < kIrFft; i++) {
            const uint32_t k = uint32_t(p * kIrPart + i);
            re[i] = (i < kIrPart && k < h.frames) ? x(k) * g : 0.f;
            im[i] = 0.f;
        }
        Fft128(re, im, false);
        for (int b = 0; b < kIrBins; b++) { d->re[p][b] = re[b]; d->im[p][b] = im[b]; }
        d->im[p][0] = re[kIrPart];   // Nyquist (real) packed next to DC
    }
    __atomic_store_n(&d->id, id, __ATOMIC_RELEASE);
    return true;
}

void IrLibrary::Remove(uint32_t id)
{
    for (int i = 0; mem_ && i < kMax; i++) if (mem_[i].id == id) mem_[i].id = 0;
}

const IrSpectra* IrLibrary::Get(uint32_t id) const
{
    if (!mem_ || !id) return nullptr;
    for (int i = 0; i < kMax; i++) if (__atomic_load_n(&mem_[i].id, __ATOMIC_ACQUIRE) == id) return &mem_[i];
    return nullptr;
}

bool Convolver::Init(Arena& a)
{
    fdlRe_ = a.FastFloats(kIrMaxParts * kIrBins);
    fdlIm_ = a.FastFloats(kIrMaxParts * kIrBins);
    irRe_ = a.FastFloats(kIrMaxParts * kIrBins);
    irIm_ = a.FastFloats(kIrMaxParts * kIrBins);
    Reset();
    return fdlRe_ && fdlIm_ && irRe_ && irIm_;
}

void Convolver::Reset()
{
    if (fdlRe_) memset(fdlRe_, 0, sizeof(float) * kIrMaxParts * kIrBins);
    if (fdlIm_) memset(fdlIm_, 0, sizeof(float) * kIrMaxParts * kIrBins);
    memset(in_, 0, sizeof in_);
    memset(out_, 0, sizeof out_);
    k_ = 0;
    pos_ = 0;
    irId_ = 0;
}

float Convolver::Process(float x, const IrSpectra& ir)
{
    const float y = out_[k_];
    in_[kIrPart + k_] = x;
    if (++k_ == kIrPart) {
        Frame(ir);
        memcpy(in_, in_ + kIrPart, sizeof(float) * kIrPart);
        k_ = 0;
    }
    return y;
}

void Convolver::Frame(const IrSpectra& ir)
{
    if (ir.id != irId_) {   // new IR: copy its spectra into fast memory (~16 KB, once)
        irParts_ = ir.parts < kIrMaxParts ? ir.parts : kIrMaxParts;
        for (int p = 0; p < irParts_; p++) {
            memcpy(irRe_ + p * kIrBins, ir.re[p], sizeof(float) * kIrBins);
            memcpy(irIm_ + p * kIrBins, ir.im[p], sizeof(float) * kIrBins);
        }
        irId_ = ir.id;
    }
    // Spectrum of the last 128 input samples into the frequency-domain delay line.
    memcpy(re_, in_, sizeof re_);
    memset(im_, 0, sizeof im_);
    Fft128(re_, im_, false);
    float* xr = fdlRe_ + pos_ * kIrBins;
    float* xi = fdlIm_ + pos_ * kIrBins;
    memcpy(xr, re_, sizeof(float) * kIrBins);
    memcpy(xi, im_, sizeof(float) * kIrBins);
    xi[0] = re_[kIrPart];   // pack Nyquist

    // Y = sum over partitions of X(now - p) * H(p)
    float yr[kIrBins] = {}, yi[kIrBins] = {};
    int q = pos_;
    for (int p = 0; p < irParts_; p++) {
        const float* ar = fdlRe_ + q * kIrBins;
        const float* ai = fdlIm_ + q * kIrBins;
        const float* hr = irRe_ + p * kIrBins;
        const float* hi = irIm_ + p * kIrBins;
        yr[0] += ar[0] * hr[0];   // DC and Nyquist are real
        yi[0] += ai[0] * hi[0];
        for (int b = 1; b < kIrBins; b++) {
            yr[b] += ar[b] * hr[b] - ai[b] * hi[b];
            yi[b] += ar[b] * hi[b] + ai[b] * hr[b];
        }
        if (--q < 0) q = kIrMaxParts - 1;
    }
    if (++pos_ == kIrMaxParts) pos_ = 0;

    // Inverse FFT of the Hermitian spectrum; the last 64 samples are the valid (overlap-save) output.
    re_[0] = yr[0]; im_[0] = 0.f;
    re_[kIrPart] = yi[0]; im_[kIrPart] = 0.f;   // unpack Nyquist
    for (int b = 1; b < kIrBins; b++) {
        re_[b] = yr[b]; im_[b] = yi[b];
        re_[kIrFft - b] = yr[b]; im_[kIrFft - b] = -yi[b];
    }
    Fft128(re_, im_, true);
    const float k = 1.f / float(kIrFft);
    for (int i = 0; i < kIrPart; i++) out_[i] = re_[kIrPart + i] * k;
}

} // namespace pa
