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
FftTables gTableStore;            // constructed at startup
const FftTables& Tables() { return gTableStore; }
IrLibrary* gLib = nullptr;
} // namespace

void SetIrLibrary(IrLibrary* lib) { gLib = lib; }

namespace {
float* gPool = nullptr;
size_t gPoolBytes = 0;
} // namespace
void SetConvolverPool(void* mem, size_t bytes) { gPool = static_cast<float*>(mem); gPoolBytes = bytes; }
const IrLibrary* GetIrLibrary() { return gLib; }

// In-place radix-2 FFT of n = 128 or 64 points (unscaled; inverse uses e^{+i}).
static void Fft(float* re, float* im, int n, bool inverse)
{
    const FftTables& t = Tables();
    const int shift = n == kIrFft ? 0 : 1;   // 6-bit reversal = 7-bit reversal >> 1 for i < 64
    for (int i = 0; i < n; i++) {
        const int j = t.rev[i] >> shift;
        if (j > i) {
            float a = re[i]; re[i] = re[j]; re[j] = a;
            a = im[i]; im[i] = im[j]; im[j] = a;
        }
    }
    const float sg = inverse ? 1.f : -1.f;
    for (int len = 2; len <= n; len <<= 1) {
        const int half = len >> 1, step = kIrFft / len;
        for (int i = 0; i < n; i += len) {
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

void Fft128(float* re, float* im, bool inverse) { Fft(re, im, kIrFft, inverse); }

// Spectrum of 128 real samples via one 64-point complex FFT (even samples as re, odd as im) and a
// split pass. Writes the packed 64 bins (Nyquist in xi[0]). zr/zi: 64-float scratch.
static void RealFft128(const float* x, float* zr, float* zi, float* xr, float* xi)
{
    const FftTables& t = Tables();
    for (int n = 0; n < kIrPart; n++) { zr[n] = x[2 * n]; zi[n] = x[2 * n + 1]; }
    Fft(zr, zi, kIrPart, false);
    xr[0] = zr[0] + zi[0];
    xi[0] = zr[0] - zi[0];
    for (int k = 1; k < kIrPart; k++) {
        const int j = kIrPart - k;
        const float er = 0.5f * (zr[k] + zr[j]), ei = 0.5f * (zi[k] - zi[j]);
        const float orr = 0.5f * (zi[k] + zi[j]), oi = -0.5f * (zr[k] - zr[j]);
        xr[k] = er + t.c[k] * orr + t.s[k] * oi;
        xi[k] = ei + t.c[k] * oi - t.s[k] * orr;
    }
}

// Inverse of a packed Hermitian spectrum: writes the last 64 of the 128 real samples, scaled by 1/128
// (one 64-point complex inverse FFT after the merge pass). zr/zi: 64-float scratch.
static void RealIfft128Tail(const float* yr, const float* yi, float* zr, float* zi, float* out)
{
    const FftTables& t = Tables();
    zr[0] = yr[0] + yi[0];
    zi[0] = yr[0] - yi[0];
    for (int k = 1; k < kIrPart; k++) {
        const int j = kIrPart - k;
        const float er = yr[k] + yr[j], ei = yi[k] - yi[j];
        const float dr = yr[k] - yr[j], di = yi[k] + yi[j];
        const float orr = dr * t.c[k] - di * t.s[k], oi = dr * t.s[k] + di * t.c[k];
        zr[k] = er - oi;
        zi[k] = ei + orr;
    }
    Fft(zr, zi, kIrPart, true);
    const float g = 1.f / float(kIrFft);
    for (int n = kIrPart / 2; n < kIrPart; n++) {
        out[2 * n - kIrPart] = zr[n] * g;
        out[2 * n + 1 - kIrPart] = zi[n] * g;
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
    constexpr size_t n = kIrMaxParts * kIrBins;
    if (gPool && gPoolBytes >= ConvolverPoolBytes()) {
        fdlRe_ = gPool; fdlIm_ = gPool + n; irRe_ = gPool + 2 * n; irIm_ = gPool + 3 * n;
        re_ = gPool + 4 * n; im_ = re_ + kIrFft;
    } else {
        fdlRe_ = a.FastFloats(n);
        fdlIm_ = a.FastFloats(n);
        irRe_ = a.FastFloats(n);
        irIm_ = a.FastFloats(n);
        re_ = a.FastFloats(kIrFft);
        im_ = a.FastFloats(kIrFft);
    }
    Reset();
    return fdlRe_ && fdlIm_ && irRe_ && irIm_ && re_ && im_;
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
    RealFft128(in_, re_, im_, fdlRe_ + pos_ * kIrBins, fdlIm_ + pos_ * kIrBins);

    // Y = sum over partitions of X(now - p) * H(p)
    // Two partitions per pass halves the accumulator loads and stores.
    float yr[kIrBins] = {}, yi[kIrBins] = {};
    int q = pos_;
    int p = 0;
    for (; p + 1 < irParts_; p += 2) {
        const int q2 = q > 0 ? q - 1 : kIrMaxParts - 1;
        const float* __restrict ar = fdlRe_ + q * kIrBins;
        const float* __restrict ai = fdlIm_ + q * kIrBins;
        const float* __restrict br = fdlRe_ + q2 * kIrBins;
        const float* __restrict bi = fdlIm_ + q2 * kIrBins;
        const float* __restrict hr = irRe_ + p * kIrBins;
        const float* __restrict hi = irIm_ + p * kIrBins;
        const float* __restrict gr = hr + kIrBins;
        const float* __restrict gi = hi + kIrBins;
        yr[0] += ar[0] * hr[0] + br[0] * gr[0];   // DC and Nyquist are real
        yi[0] += ai[0] * hi[0] + bi[0] * gi[0];
        for (int b = 1; b < kIrBins; b++) {
            yr[b] += ar[b] * hr[b] - ai[b] * hi[b] + br[b] * gr[b] - bi[b] * gi[b];
            yi[b] += ar[b] * hi[b] + ai[b] * hr[b] + br[b] * gi[b] + bi[b] * gr[b];
        }
        q = q2 > 0 ? q2 - 1 : kIrMaxParts - 1;
    }
    if (p < irParts_) {
        const float* ar = fdlRe_ + q * kIrBins;
        const float* ai = fdlIm_ + q * kIrBins;
        const float* hr = irRe_ + p * kIrBins;
        const float* hi = irIm_ + p * kIrBins;
        yr[0] += ar[0] * hr[0];
        yi[0] += ai[0] * hi[0];
        for (int b = 1; b < kIrBins; b++) {
            yr[b] += ar[b] * hr[b] - ai[b] * hi[b];
            yi[b] += ar[b] * hi[b] + ai[b] * hr[b];
        }
    }
    if (++pos_ == kIrMaxParts) pos_ = 0;

    // Inverse FFT of the Hermitian spectrum; the last 64 samples are the valid (overlap-save) output.
    RealIfft128Tail(yr, yi, re_, im_, out_);
}

} // namespace pa
