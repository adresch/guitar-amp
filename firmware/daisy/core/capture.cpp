#include "capture.h"
#include <cmath>
#include <cstring>
#include <new>
#include "block.h"
extern "C" {
#include "namb_reader.h"
#include "nam_a2lite.h"
}

namespace pa {
namespace {
CaptureLookup gLookup = nullptr;

double ReadF64(const uint8_t* p)
{
    double d;
    memcpy(&d, p, sizeof d);
    return d;
}
} // namespace

bool CaptureParse(const uint8_t* file, size_t size, CaptureInfo* info)
{
    if (!file) return false;
    namb_model_t m;
    if (namb_parse(file, size, &m) != NAMB_OK) return false;
    if (namb_verify_crc(file, size) != NAMB_OK) return false;
    if (namb_check_a2lite(&m) != NAMB_OK) return false;
    if (m.sample_rate != 0.0 && std::fabs(m.sample_rate - 48000.0) > 1.0) return false;
    if (info) {
        info->weights = m.weights;
        info->weightCount = m.weight_count;
        // Metadata block at 32: flags at +3 (0x01 loudness present), loudness f64 at +12.
        // Out-of-range values count as absent, as in TONE3000's pedal firmware.
        const uint8_t flags = file[35];
        const double loud = ReadF64(file + 44);
        info->hasLoudness = (flags & 0x01) && std::isfinite(loud) && loud > -100.0 && loud <= 0.0;
        info->loudnessDb = info->hasLoudness ? float(loud) : 0.f;
    }
    return true;
}

void SetCaptureSource(CaptureLookup lookup) { gLookup = lookup; }

const uint8_t* CaptureFile(uint32_t id, size_t* size)
{
    return (gLookup && id) ? gLookup(id, size) : nullptr;
}

size_t CaptureHotBytes() { return sizeof(nam_a2lite_t) + sizeof(nam_a2lite_weights_t) + 64; }
size_t CaptureStateBytes() { return sizeof(nam_a2lite_state_t) + 32; }

} // namespace pa

// ---------------------------------------------------------------- the Capture block

namespace pa {
namespace {

struct Pool {
    uint8_t* hot = nullptr;
    size_t hotBytes = 0;
    uint8_t* state = nullptr;
    size_t stateBytes = 0;
    const void* owner = nullptr;
} gPool;

int gLastLoad = 0;   // CaptureLastLoad()

uint8_t* Align32(void* p) { return reinterpret_cast<uint8_t*>((reinterpret_cast<uintptr_t>(p) + 31u) & ~uintptr_t(31)); }

constexpr float kTargetLoudnessDb = -18.f;   // what NAM players normalize captures to

// 0 capture (file ID, 0 = none), 1 input gain dB, 2 output level dB.
// Without a usable capture the block passes the signal through at its level, and the app shows
// the capture as missing.
class CaptureAmp : public Block {
public:
    ~CaptureAmp() override
    {
        if (gPool.owner == this) gPool.owner = nullptr;
    }
    bool Init(float sr, Arena& a) override
    {
        sr_ = sr;
        uint8_t *hot = nullptr, *state = nullptr;
        if (gPool.hot && gPool.state) {   // the newest Capture takes the fast pool over
            hot = Align32(gPool.hot);
            state = Align32(gPool.state);
            gPool.owner = this;
        } else {
            hot = static_cast<uint8_t*>(a.Alloc(CaptureHotBytes()));
            state = static_cast<uint8_t*>(a.Alloc(CaptureStateBytes()));
            if (!hot || !state) return false;
            hot = Align32(hot);
            state = Align32(state);
        }
        inst_ = reinterpret_cast<nam_a2lite_t*>(hot);
        weights_ = reinterpret_cast<nam_a2lite_weights_t*>(hot + ((sizeof(nam_a2lite_t) + 31u) & ~size_t(31)));
        state_ = reinterpret_cast<nam_a2lite_state_t*>(state);
        return true;
    }
    bool HeavyParam(int i) const override { return i == 0; }
    void Prepare() override
    {
        loaded_ = false;
        if (gPool.hot && gPool.owner != this) { gLastLoad = -1; return; }   // a newer Capture owns the memory
        const uint32_t id = uint32_t(roundf(clampf(p_[0], 0.f, 16777215.f)));
        if (id == 0) { gLastLoad = 0; return; }
        size_t size = 0;
        const uint8_t* file = CaptureFile(id, &size);
        if (!file) { gLastLoad = -2; return; }
        CaptureInfo info;
        if (!CaptureParse(file, size, &info)) { gLastLoad = -3; return; }
        if (nam_a2lite_load_weights(weights_, info.weights, int(info.weightCount)) != 0) { gLastLoad = -4; return; }
        gLastLoad = 1;
        nam_a2lite_init(inst_, weights_, state_);
        nam_a2lite_prewarm(inst_);   // ~6,300 samples of silence: about 55 ms on the Daisy, audio is paused
        normGain_ = info.hasLoudness ? dbToLin(kTargetLoudnessDb - info.loudnessDb) : 1.f;
        loaded_ = true;
    }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        if (!loaded_) {
            for (size_t i = 0; i < n; i++) l[i] *= level_;
            return;
        }
        const float post = normGain_ * level_;
        for (size_t done = 0; done < n;) {
            const int k = int(n - done < size_t(NAM_A2LITE_MAX_BUFFER_SIZE) ? n - done : size_t(NAM_A2LITE_MAX_BUFFER_SIZE));
            float* x = l + done;
            for (int i = 0; i < k; i++) {
                inSmooth_ += 0.002f * (input_ - inSmooth_);
                in_[i] = x[i] * inSmooth_;
            }
            const float* inp = in_;
            float* outp = x;
            nam_a2lite_process(inst_, &inp, &outp, k);
            for (int i = 0; i < k; i++) x[i] *= post;
            done += size_t(k);
        }
    }
protected:
    void Update() override
    {
        input_ = dbToLin(clampf(p_[1], -12.f, 12.f));
        level_ = dbToLin(clampf(p_[2], -20.f, 10.f));
    }
private:
    nam_a2lite_t* inst_ = nullptr;
    nam_a2lite_weights_t* weights_ = nullptr;
    nam_a2lite_state_t* state_ = nullptr;
    bool loaded_ = false;
    float input_ = 1.f, inSmooth_ = 1.f, level_ = 1.f, normGain_ = 1.f;
    float in_[NAM_A2LITE_MAX_BUFFER_SIZE];
};

} // namespace

int CaptureLastLoad() { return gLastLoad; }

void SetCapturePool(void* hot, size_t hotBytes, void* state, size_t stateBytes)
{
    const bool ok = hot && state && hotBytes >= CaptureHotBytes() && stateBytes >= CaptureStateBytes();
    gPool.hot = ok ? static_cast<uint8_t*>(hot) : nullptr;
    gPool.state = ok ? static_cast<uint8_t*>(state) : nullptr;
    gPool.hotBytes = ok ? hotBytes : 0;
    gPool.stateBytes = ok ? stateBytes : 0;
    gPool.owner = nullptr;
}

Block* CreateCaptureBlock(float sr, Arena& a)
{
    void* p = a.Alloc(sizeof(CaptureAmp));
    if (!p) return nullptr;
    Block* b = new (p) CaptureAmp();
    if (!b->Init(sr, a)) { b->~Block(); return nullptr; }
    return b;
}

} // namespace pa
