// All effect blocks. Parameter indexes must match the order in catalog.cpp.
#include "block.h"
#include "ir.h"
#include "capture.h"
#include "catalog.h"

namespace pa {
namespace {

inline float knob(float k) { return clampf(k, 0.f, 10.f) * 0.1f; }   // 0..10 -> 0..1
inline float bip(float k) { return (clampf(k, 0.f, 10.f) - 5.f) * 0.2f; }  // 0..10 -> -1..1

// ---------------------------------------------------------------- dynamics
class Gate : public Block {   // 0 threshold dB, 1 release ms
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float a = fabsf(l[i]);
            env_ = a > env_ ? a : env_ * envRel_;
            if (env_ > open_) { open = true; hold_ = holdLen_; }
            else if (env_ < close_) { if (hold_ > 0) hold_--; else open = false; }
            float target = open ? 1.f : 0.f;
            g_ += (target > g_ ? atk_ : rel_) * (target - g_);
            l[i] *= g_;
        }
    }
    bool open = false;
protected:
    void Update() override
    {
        open_ = dbToLin(p_[0]);
        close_ = dbToLin(p_[0] - 4.f);
        envRel_ = expf(-1.f / (0.010f * sr_));
        atk_ = 1.f - expf(-1.f / (0.0005f * sr_));
        rel_ = 1.f - expf(-1.f / (clampf(p_[1], 5.f, 500.f) * 0.001f * sr_ / 3.f));
        holdLen_ = int(0.010f * sr_);
    }
private:
    float env_ = 0, g_ = 0, open_ = 0, close_ = 0, envRel_ = 0, atk_ = 1, rel_ = 1;
    int hold_ = 0, holdLen_ = 480;
};

class Squeeze : public Block {   // 0 sustain, 1 attack ms, 2 level dB, 3 blend %
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float a = fabsf(l[i]);
            env_ += (a > env_ ? atk_ : rel_) * (a - env_);
            float envDb = linToDb(env_ + 1e-9f);
            float grDb = envDb > thr_ ? (thr_ - envDb) * slope_ : 0.f;
            float g = dbToLin(grDb + makeup_);
            l[i] *= (blend_ * g + (1.f - blend_)) * level_;
        }
    }
protected:
    void Update() override
    {
        float s = knob(p_[0]);
        thr_ = -10.f - 30.f * s;
        float ratio = 2.f + 6.f * s;
        slope_ = 1.f - 1.f / ratio;
        makeup_ = -thr_ * slope_ * 0.25f;   // partial auto make-up: keeps presets level-matched
        atk_ = 1.f - expf(-1.f / (clampf(p_[1], 1.f, 50.f) * 0.001f * sr_));
        rel_ = 1.f - expf(-1.f / (0.150f * sr_));
        level_ = dbToLin(p_[2]);
        blend_ = clampf(p_[3], 0.f, 100.f) * 0.01f;
    }
private:
    float env_ = 0, thr_ = -25, slope_ = .5f, makeup_ = 0, atk_ = 1, rel_ = 1, level_ = 1, blend_ = 1;
};

// ---------------------------------------------------------------- drive
class Boost : public Block {   // 0 gain dB, 1 tone
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) l[i] = hi_.Process(lo_.Process(l[i])) * g_;
    }
protected:
    void Update() override
    {
        g_ = dbToLin(p_[0]);
        float t = bip(p_[1]);
        hi_.HighShelf(sr_, 1500.f, 6.f * t);
        lo_.LowShelf(sr_, 200.f, -3.f * t);
    }
private:
    Biquad lo_, hi_;
    float g_ = 1;
};

class EmberOD : public Block {   // 0 drive, 1 tone, 2 level dB
public:
    bool Init(float sr, Arena&) override { sr_ = sr; hp_.SetCutoff(sr, 720.f); aa_.Lowpass(sr, 6500.f); return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = l[i];
            float clipped = 0.6f * softClip(hp_.Highpass(x) * g_ / 0.6f);
            float y = aa_.Process(x + clipped);
            l[i] = tone_.Process(y) * level_;
        }
    }
protected:
    void Update() override
    {
        g_ = dbToLin(lerpf(12.f, 42.f, knob(p_[0])));
        tone_.Lowpass(sr_, 700.f * powf(7.f, knob(p_[1])), 0.6f);
        level_ = dbToLin(p_[2]) * 0.7f;
    }
private:
    OnePole hp_;
    Biquad aa_, tone_;
    float g_ = 1, level_ = 1;
};

// Silicon fuzz: a big, asymmetric, nearly square clip with a mid-scooped tone blend.
class Fuzz : public Block {   // 0 fuzz, 1 tone, 2 level dB
public:
    bool Init(float sr, Arena&) override
    {
        sr_ = sr;
        hp_.SetCutoff(sr, 90.f);
        pre_.Lowpass(sr, 5000.f);
        post_.Lowpass(sr, 7000.f);
        toneLp_.SetCutoff(sr, 450.f);
        toneHp_.SetCutoff(sr, 1100.f);
        return true;
    }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = pre_.Process(hp_.Highpass(l[i])) * g_;
            float y = softClip(softClip(x + 0.35f) * 3.f) - biasOut_;   // two stages, the second near square
            y = post_.Process(y);
            float lo = toneLp_.Lowpass(y), hi = toneHp_.Highpass(y);
            l[i] = (lo * (1.f - t_) + hi * t_ * 1.6f) * level_;
        }
    }
protected:
    void Update() override
    {
        g_ = dbToLin(lerpf(18.f, 50.f, knob(p_[0])));
        t_ = knob(p_[1]);
        biasOut_ = softClip(softClip(0.35f) * 3.f);
        level_ = dbToLin(p_[2]) * 0.25f;
    }
private:
    OnePole hp_, toneLp_, toneHp_;
    Biquad pre_, post_;
    float g_ = 1, t_ = .5f, biasOut_ = 0, level_ = 1;
};

// Op-amp distortion: gain into hard-ish diode clipping, the op-amp's bandwidth shrinking as gain
// goes up, then a lowpass Filter knob (clockwise = darker, as on the classic pedal).
class Distortion : public Block {   // 0 distortion, 1 filter, 2 level dB
public:
    bool Init(float sr, Arena&) override { sr_ = sr; hp_.SetCutoff(sr, 60.f); gainHp_.SetCutoff(sr, 500.f); return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = hp_.Highpass(l[i]);
            float a = opamp_.Process(x + gainHp_.Highpass(x) * g_);   // gain rises above 500 Hz
            float y = clampf(a, -3.f, 3.f);
            y = softClip(y * 1.5f);                                   // silicon diodes to ground
            l[i] = filter_.Lowpass(y) * level_;
        }
    }
protected:
    void Update() override
    {
        float d = knob(p_[0]);
        g_ = dbToLin(lerpf(14.f, 50.f, d));
        opamp_.Lowpass(sr_, lerpf(14000.f, 4500.f, d), 0.6f);
        filter_.SetCutoff(sr_, 16000.f * powf(500.f / 16000.f, knob(p_[1])));
        level_ = dbToLin(p_[2]) * 0.22f;
    }
private:
    OnePole hp_, gainHp_, filter_;
    Biquad opamp_;
    float g_ = 1, level_ = 1;
};

// ---------------------------------------------------------------- amps
enum Role : int8_t { R_NONE = -1, R_GAIN, R_BASS, R_MID, R_TREBLE, R_PRESENCE, R_MASTER, R_SAG, R_TONE, R_CHANNEL, R_LEVEL, R_BRIGHT, R_CUT, R_MIDFREQ, R_COUNT };

struct AmpVoicing {
    float gainMinDb, gainMaxDb;
    int stages;
    float stageGain[4], bias[4], couplingHz[4];
    float stageLpHz;
    float brightHz, brightDb;
    float bassHz, midHz, midQ, trebleHz, toneRangeDb;
    float presenceHz;
    float powerMin, powerMax;
    float sagMax;
    float outTrimDb;
    int8_t roles[kMaxParams];   // param index -> role
};

const AmpVoicing vRanchero = {-6, 24, 2, {2.0f, 3.0f}, {0.15f, 0.25f}, {40, 90}, 9000, 1500, 3,
                              120, 700, 0.7f, 2500, 9, 4000, 0.5f, 3.0f, 0.8f, -4,
                              {R_GAIN, R_TONE, R_SAG, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE, R_NONE, R_NONE}};
const AmpVoicing vAlbion = {0, 30, 3, {2.5f, 4.0f, 3.0f}, {0.1f, 0.2f, 0.1f}, {80, 120, 160}, 7000, 2000, 4,
                            100, 650, 0.8f, 3000, 10, 3500, 0.6f, 2.5f, 0.3f, -6,
                            {R_PRESENCE, R_BASS, R_MID, R_TREBLE, R_GAIN, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
const AmpVoicing vObsidian = {6, 42, 4, {3, 5, 5, 3}, {0.2f, 0.1f, 0.25f, 0.1f}, {100, 150, 250, 300}, 6500, 1200, 2,
                              90, 500, 0.9f, 3200, 12, 4500, 0.7f, 2.0f, 0.15f, -8,
                              {R_CHANNEL, R_GAIN, R_BASS, R_MID, R_TREBLE, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
const AmpVoicing vVelvet = {-3, 30, 3, {2.0f, 3.5f, 2.5f}, {0.05f, 0.1f, 0.05f}, {60, 100, 140}, 6000, 2500, 2,
                            110, 800, 0.6f, 2800, 9, 4000, 0.5f, 2.2f, 0.35f, -6,
                            {R_GAIN, R_BASS, R_MID, R_TREBLE, R_PRESENCE, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
// Blackface-style clean: two gentle stages and lots of headroom, scooped mids, Bright switch.
const AmpVoicing vBluebird = {-4, 16, 2, {1.5f, 2.0f}, {0.05f, 0.1f}, {30, 60}, 11000, 2500, 2,
                              100, 500, 0.6f, 3000, 10, 4000, 0.5f, 1.6f, 0.4f, -1,
                              {R_GAIN, R_TREBLE, R_MID, R_BASS, R_BRIGHT, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
// Class-A chime: asymmetric stages that break up early, top-boost treble, a power stage that
// distorts and sags, and a Cut control taming the highs after the tone stack.
const AmpVoicing vRegent = {-4, 26, 2, {2.5f, 3.0f}, {0.2f, 0.3f}, {60, 120}, 10000, 2800, 4,
                            120, 900, 0.7f, 2200, 10, 2500, 0.8f, 3.5f, 0.6f, -5,
                            {R_GAIN, R_TREBLE, R_BASS, R_CUT, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE, R_NONE}};
// 80s British crunch: three hot, tighter stages than the Albion, mid-forward.
const AmpVoicing vSovereign = {0, 36, 3, {3.0f, 4.5f, 3.5f}, {0.15f, 0.25f, 0.1f}, {100, 160, 200}, 6500, 1800, 4,
                               100, 700, 0.8f, 2800, 10, 3800, 0.6f, 2.4f, 0.25f, -7,
                               {R_GAIN, R_BASS, R_MID, R_TREBLE, R_PRESENCE, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
// Californian lead: four cascaded stages with a darker inter-stage filter for a smooth, compressed lead.
const AmpVoicing vRedwood = {4, 40, 4, {3.0f, 4.5f, 4.5f, 2.5f}, {0.15f, 0.1f, 0.2f, 0.05f}, {90, 140, 200, 250}, 5500, 1500, 2,
                             90, 650, 0.8f, 3000, 11, 4000, 0.6f, 1.8f, 0.15f, -8,
                             {R_GAIN, R_BASS, R_MID, R_TREBLE, R_PRESENCE, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};
// Bass amp (big all-tube head): low coupling corners keep the lows, a low bass shelf, a wide
// tone range, a five-position mid frequency, and a power stage that growls when pushed.
const AmpVoicing vTitan = {-6, 30, 3, {2.0f, 3.0f, 2.5f}, {0.05f, 0.15f, 0.05f}, {12, 18, 25}, 8000, 2000, 2,
                           50, 450, 0.8f, 3500, 12, 5000, 0.5f, 2.0f, 0.35f, -4,
                           {R_GAIN, R_BASS, R_MID, R_MIDFREQ, R_TREBLE, R_MASTER, R_LEVEL, R_NONE, R_NONE, R_NONE}};

// Generic tube-style amp: 4x oversampled cascade of asymmetric soft-clipping stages,
// passive-style tone stack, then a sagging power stage with presence.
class Amp : public Block {
public:
    explicit Amp(const AmpVoicing& v) : v_(v) {}
    bool Init(float sr, Arena&) override
    {
        sr_ = sr;
        const float osr = sr * kOS;
        for (int k = 0; k < 2; k++) {
            float q = k == 0 ? 0.5412f : 1.3066f;
            up_[k].Lowpass(osr, 0.42f * sr, q);
            down_[k].Lowpass(osr, 0.42f * sr, q);
        }
        for (int s = 0; s < v_.stages; s++) {
            coupling_[s].SetCutoff(osr, v_.couplingHz[s]);
            stageLp_[s].SetCutoff(osr, v_.stageLpHz);
        }
        dc_.SetCutoff(sr, 20.f);
        sagEnv_.SetCutoff(sr, 8.f);
        return true;
    }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = bright_.Process(tight_.Process(l[i] * preGain_));
            float out = 0.f;
            for (int o = 0; o < kOS; o++) {
                float u = up_[1].Process(up_[0].Process(o == 0 ? x * kOS : 0.f));
                for (int s = 0; s < v_.stages; s++) {
                    float h = coupling_[s].Highpass(u);
                    u = stageLp_[s].Lowpass(softClip(h * v_.stageGain[s] + v_.bias[s]) - biasOut_[s]);
                }
                float d = down_[1].Process(down_[0].Process(u));
                if (o == 0) out = d;
            }
            float y = dc_.Highpass(out);
            y = mid_.Process(treble_.Process(bass_.Process(y)));
            y *= power_;
            float env = sagEnv_.Lowpass(fabsf(y));
            y = softClip(y / (1.f + sag_ * env * 2.f));
            y = presence_.Process(y);
            l[i] = y * outGain_;
        }
    }
protected:
    void Update() override
    {
        float r[R_COUNT] = {5, 5, 5, 5, 5, 5, 0, 5, 2, 0, 0, 0, 1};   // defaults for roles a model lacks
        bool has[R_COUNT] = {};
        for (int i = 0; i < kMaxParams; i++) {
            int role = v_.roles[i];
            if (role < 0) continue;
            r[role] = p_[i];
            has[role] = true;
        }
        const bool hasPresence = has[R_PRESENCE], hasTone = has[R_TONE];
        float gainDb = lerpf(v_.gainMinDb, v_.gainMaxDb, knob(r[R_GAIN]));
        float tightHz = 20.f;
        int channel = int(r[R_CHANNEL] + 0.5f);
        if (has[R_CHANNEL]) {
            static const float kOffset[4] = {-30.f, -14.f, 0.f, 0.f};
            gainDb += kOffset[channel & 3];
            if (channel == 3) tightHz = 180.f;
        }
        preGain_ = dbToLin(gainDb);
        // Bright switch: a cap across the volume pot, so it adds most at low volume.
        float brightDb = v_.brightDb;
        if (r[R_BRIGHT] > 0.5f) brightDb += 6.f * (1.f - 0.7f * knob(r[R_GAIN]));
        bright_.HighShelf(sr_, v_.brightHz, brightDb);
        tight_.Highpass(sr_, tightHz, 0.7f);
        for (int s = 0; s < v_.stages; s++) biasOut_[s] = softClip(v_.bias[s]);

        float range = v_.toneRangeDb;
        if (hasTone) {
            float t = bip(r[R_TONE]);
            bass_.LowShelf(sr_, v_.bassHz, -0.5f * range * t);
            treble_.HighShelf(sr_, v_.trebleHz, range * t);
            mid_.Peak(sr_, v_.midHz, v_.midQ, 0.f);
        } else {
            bass_.LowShelf(sr_, v_.bassHz, range * bip(r[R_BASS]));
            static const float kMidHz[5] = {220.f, 450.f, 800.f, 1600.f, 3000.f};
            float midHz = has[R_MIDFREQ] ? kMidHz[int(clampf(r[R_MIDFREQ], 0.f, 4.f) + 0.5f)] : v_.midHz;
            mid_.Peak(sr_, midHz, v_.midQ, range * bip(r[R_MID]));
            treble_.HighShelf(sr_, v_.trebleHz, range * bip(r[R_TREBLE]));
        }
        float presenceDb = hasPresence ? 6.f * bip(r[R_PRESENCE]) : 0.f;
        if (has[R_CUT]) presenceDb = -12.f * knob(r[R_CUT]);   // Cut: highs down after the tone stack
        presence_.HighShelf(sr_, v_.presenceHz, presenceDb);
        float m = knob(r[R_MASTER]);
        power_ = lerpf(v_.powerMin, v_.powerMax, m);
        sag_ = v_.sagMax * (has[R_SAG] ? knob(r[R_SAG]) : 0.5f);
        outGain_ = dbToLin(v_.outTrimDb + r[R_LEVEL]) * (0.35f + 0.65f * m);
    }
private:
    static constexpr int kOS = 4;
    const AmpVoicing& v_;
    Biquad up_[2], down_[2], tight_, bright_, bass_, mid_, treble_, presence_;
    OnePole coupling_[4], stageLp_[4], dc_, sagEnv_;
    float biasOut_[4] = {}, preGain_ = 1, power_ = 1, sag_ = 0, outGain_ = 1;
};

// ---------------------------------------------------------------- cab
struct CabVoicing { float resHz, resQ, shelfHz, shelfDb, lpHz, peakHz, peakDb, notchHz, notchDb; };
constexpr int kCabCount = 8;   // indexes are stored in presets: only ever append
const CabVoicing kCabs[kCabCount] = {
    {110, 1.2f, 150, -3, 5500, 2400, 4, 900, -3},    // 1x12 open back
    {100, 1.3f, 150, 0, 6000, 2800, 5, 1200, -2},    // 2x12 alnico
    {85, 1.6f, 150, 3, 5000, 2200, 5, 700, -4},      // 4x12 closed
    {120, 1.1f, 200, -2, 6500, 3000, 3, 1000, -2},   // 4x10 tweed
    {140, 1.0f, 200, -4, 6000, 2600, 3, 1100, -2},   // 1x10 small combo: little low end, boxy
    {115, 1.1f, 180, -2, 6500, 3000, 4, 1000, -2},   // 2x10 open back: bright, airy
    {55, 1.4f, 120, 4, 4500, 1500, 2, 600, -3},      // 8x10 bass: deep, no tweeter
    {45, 1.2f, 100, 3, 3500, 1000, 2, 450, -3},      // 1x15 bass: round, dark
};

// Built-in cab simulation with two virtual mics (A dynamic, B ribbon).
// 0 cab, 1 IR file (0 = built-in), 2 mic A position %, 3 mic A distance %,
// 4 mic B position %, 5 mic B distance %, 6 blend % (A), 7 low cut Hz, 8 high cut Hz
// Cab: an uploaded impulse response when the "ir" parameter names one the amp has (convolution,
// see ir.h), otherwise the built-in filter model with its two virtual mics. Low/high cut apply to both.
class Cab : public Block {
public:
    bool Init(float sr, Arena& a) override { sr_ = sr; return conv_.Init(a); }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        const IrLibrary* lib = GetIrLibrary();
        const IrSpectra* ir = (lib && irId_) ? lib->Get(irId_) : nullptr;
        if (ir) {
            if (!usingIr_) { conv_.Reset(); usingIr_ = true; }
            for (size_t i = 0; i < n; i++)
                l[i] = hiCut_.Process(loCut_.Process(conv_.Process(l[i], *ir))) * kIrTrim;
            return;
        }
        usingIr_ = false;
        for (size_t i = 0; i < n; i++) {
            float x = notch_.Process(peak_.Process(shelf_.Process(res_.Process(l[i]))));
            x = lp_[1].Process(lp_[0].Process(x));
            float a = aLp_.Process(aPres_.Process(aProx_.Process(x)));
            float b = bLp_.Process(bPres_.Process(bProx_.Process(x)));
            float y = a * blend_ + b * (1.f - blend_);
            l[i] = hiCut_.Process(loCut_.Process(y)) * 0.9f;
        }
    }
protected:
    void Update() override
    {
        const CabVoicing& c = kCabs[int(clampf(p_[0], 0.f, float(kCabCount - 1)) + 0.5f)];
        res_.Highpass(sr_, c.resHz, c.resQ);
        shelf_.LowShelf(sr_, c.shelfHz, c.shelfDb);
        peak_.Peak(sr_, c.peakHz, 1.5f, c.peakDb);
        notch_.Peak(sr_, c.notchHz, 1.2f, c.notchDb);
        lp_[0].Lowpass(sr_, c.lpHz, 0.5412f);
        lp_[1].Lowpass(sr_, c.lpHz, 1.3066f);
        float ap = clampf(p_[2], 0, 100) * .01f, ad = clampf(p_[3], 0, 100) * .01f;
        float bp = clampf(p_[4], 0, 100) * .01f, bd = clampf(p_[5], 0, 100) * .01f;
        aPres_.Peak(sr_, 4000.f, 1.f, lerpf(5.f, -3.f, ap));
        aLp_.Lowpass(sr_, lerpf(9000.f, 3500.f, ap), 0.7f);
        aProx_.LowShelf(sr_, 180.f, lerpf(6.f, 0.f, ad));
        bPres_.Peak(sr_, 3500.f, 0.8f, lerpf(1.f, -4.f, bp));
        bLp_.Lowpass(sr_, 7000.f * lerpf(1.f, 0.6f, bp), 0.6f);
        bProx_.LowShelf(sr_, 150.f, lerpf(8.f, 0.f, bd));
        blend_ = clampf(p_[6], 0, 100) * .01f;
        irId_ = uint32_t(roundf(clampf(p_[1], 0.f, 16777215.f)));
        loCut_.Highpass(sr_, clampf(p_[7], 20.f, 300.f), 0.7f);
        hiCut_.Lowpass(sr_, clampf(p_[8], 3000.f, 16000.f), 0.7f);
    }
private:
    Biquad res_, shelf_, peak_, notch_, lp_[2], aPres_, aLp_, aProx_, bPres_, bLp_, bProx_, loCut_, hiCut_;
    float blend_ = 0.65f;
    static constexpr float kIrTrim = 0.7f;   // IRs are unit-energy; this lands them within ~2 dB of the model
    Convolver conv_;
    uint32_t irId_ = 0;
    bool usingIr_ = false;
};

// ---------------------------------------------------------------- eq / utility
class Eq5 : public Block {   // 0..4 bands dB, 5 level dB
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = l[i];
            for (auto& b : bands_) x = b.Process(x);
            l[i] = x * level_;
        }
    }
protected:
    void Update() override
    {
        static const float f[5] = {100, 400, 800, 1600, 3200};
        for (int b = 0; b < 5; b++) bands_[b].Peak(sr_, f[b], 1.1f, clampf(p_[b], -12, 12));
        level_ = dbToLin(p_[5]);
    }
private:
    Biquad bands_[5];
    float level_ = 1;
};

class Volume : public Block {   // 0 level dB
public:
    bool Init(float sr, Arena&) override { sr_ = sr; s_.Init(sr, 20.f); s_.Reset(1.f); return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) l[i] *= s_.Process(g_);
    }
protected:
    void Update() override { g_ = dbToLin(p_[0]); }
private:
    Smoother s_;
    float g_ = 1;
};

// ---------------------------------------------------------------- modulation
class Chorus : public Block {   // stereo. 0 rate Hz, 1 depth %, 2 mix %
public:
    bool Init(float sr, Arena& a) override { sr_ = sr; lfoR_.phase = 0.25f; return dl_.Init(a, uint32_t(0.05f * sr)); }
    void Process(float* l, float* r, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float m = 0.5f * (l[i] + r[i]);
            float wl = dl_.Read(base_ + range_ * lfoL_.Sine());
            float wr = dl_.Read(base_ + range_ * lfoR_.Sine());
            dl_.Write(m);
            l[i] = l[i] * dry_ + wl * wet_;
            r[i] = r[i] * dry_ + wr * wet_;
        }
    }
protected:
    void Update() override
    {
        lfoL_.SetRate(sr_, clampf(p_[0], 0.1f, 5.f));
        lfoR_.SetRate(sr_, clampf(p_[0], 0.1f, 5.f));
        base_ = 0.007f * sr_;
        range_ = 0.003f * sr_ * clampf(p_[1], 0, 100) * .01f;
        float mix = clampf(p_[2], 0, 100) * .01f;
        wet_ = mix;
        dry_ = 1.f - 0.5f * mix;
    }
private:
    DelayLine dl_;
    Lfo lfoL_, lfoR_;
    float base_ = 300, range_ = 0, wet_ = .5f, dry_ = .75f;
};

class Tremolo : public Block {   // 0 rate Hz, 1 depth %, 2 shape %
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float s = softClip(k_ * lfo_.Sine()) * norm_;
            l[i] *= 1.f - depth_ * (0.5f + 0.5f * s);
        }
    }
protected:
    void Update() override
    {
        lfo_.SetRate(sr_, clampf(p_[0], 1.f, 12.f));
        depth_ = clampf(p_[1], 0, 100) * .01f;
        k_ = 1.f + 2.f * clampf(p_[2], 0, 100) * .01f;
        norm_ = 1.f / softClip(k_);
    }
private:
    Lfo lfo_;
    float depth_ = .5f, k_ = 1, norm_ = 1;
};

// Wah: a resonant state-variable bandpass swept 350 Hz - 2.2 kHz, either by your picking (Auto,
// an envelope follower) or parked at one spot (Fixed, the "cocked wah" sound).
class Wah : public Block {   // 0 mode (Auto/Fixed), 1 position, 2 sensitivity, 3 resonance, 4 level dB
public:
    bool Init(float sr, Arena&) override { sr_ = sr; atk_ = 1.f - expf(-1.f / (0.004f * sr)); rel_ = 1.f - expf(-1.f / (0.12f * sr)); return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float x = l[i];
            float a = fabsf(x);
            env_ += (a > env_ ? atk_ : rel_) * (a - env_);
            float pos = posS_.Process(auto_ ? clampf(pos_ + sens_ * env_, 0.f, 1.f) : pos_);
            if ((i & 7) == 0) {                                  // filter frequency every 8 samples
                float w = kPi * 350.f * powf(6.3f, pos) / sr_;    // 350 Hz .. 2.2 kHz
                f_ = 2.f * w * (1.f - w * w * (1.f / 6.f));       // 2 sin(w), w < 0.15
            }
            const float f = f_;
            // Chamberlin SVF, run twice per sample for stability at high resonance
            for (int k = 0; k < 2; k++) {
                lp_ += 0.5f * f * bp_;
                float hp = x - lp_ - damp_ * bp_;
                bp_ += 0.5f * f * hp + kDenorm;
            }
            l[i] = (bp_ * bpGain_ + 0.15f * lp_) * level_;
        }
    }
protected:
    void Update() override
    {
        auto_ = p_[0] < 0.5f;
        pos_ = knob(p_[1]);
        sens_ = 8.f * knob(p_[2]);
        float q = lerpf(1.5f, 9.f, knob(p_[3]));
        damp_ = 1.f / q;
        bpGain_ = 1.8f / sqrtf(q);   // keeps the level roughly even as resonance goes up
        level_ = dbToLin(p_[4]);
        posS_.Init(sr_, 6.f);
    }
private:
    Smoother posS_;
    float env_ = 0, atk_ = 1, rel_ = 1, lp_ = 0, bp_ = 0, f_ = 0.1f;
    float pos_ = .5f, sens_ = 0, damp_ = .3f, bpGain_ = 1, level_ = 1;
    bool auto_ = true;
};

// Phaser: four first-order allpass stages swept 200 Hz - 1.6 kHz by a sine LFO, with feedback.
class Phaser : public Block {   // 0 rate Hz, 1 depth %, 2 feedback %, 3 mix %
public:
    bool Init(float sr, Arena&) override { sr_ = sr; return true; }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            if ((i & 7) == 0) {   // allpass frequency every 8 samples
                float sweep = 0.5f + 0.5f * depth_ * lfo_.Sine();
                float w = kPi * 200.f * powf(8.f, sweep) / sr_;
                float t = w * (1.f + w * w * (1.f / 3.f));   // tan(w), w < 0.11
                a_ = (t - 1.f) / (t + 1.f);
            }
            const float a = a_;
            float u = l[i] + fb_ * last_;
            for (int s = 0; s < 4; s++) {
                float y = a * u + z_[s];
                z_[s] = u - a * y + kDenorm;
                u = y;
            }
            last_ = u;
            l[i] = l[i] * dry_ + u * wet_;
        }
    }
protected:
    void Update() override
    {
        lfo_.SetRate(sr_, clampf(p_[0], 0.05f, 8.f) * 8.f);   // the LFO steps once every 8 samples
        depth_ = clampf(p_[1], 0, 100) * .01f;
        fb_ = clampf(p_[2], 0, 90) * .01f * 0.9f;
        float mix = clampf(p_[3], 0, 100) * .01f;
        wet_ = mix * (1.f - 0.5f * fb_);
        dry_ = 1.f - 0.5f * mix;
    }
private:
    Lfo lfo_;
    float z_[4] = {}, last_ = 0, a_ = -0.9f, depth_ = .7f, fb_ = 0, wet_ = .5f, dry_ = .75f;
};

// Flanger: a 0.3-6 ms delay swept by a sine LFO, mixed with the dry signal, with feedback.
class Flanger : public Block {   // 0 rate Hz, 1 depth %, 2 manual, 3 feedback %, 4 mix %
public:
    bool Init(float sr, Arena& a) override { sr_ = sr; return dl_.Init(a, uint32_t(0.008f * sr)); }
    void Process(float* l, float*, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float d = base_ + range_ * (0.5f + 0.5f * lfo_.Sine());
            float w = dl_.Read(d);
            dl_.Write(l[i] + fb_ * w);
            l[i] = l[i] * dry_ + w * wet_;
        }
    }
protected:
    void Update() override
    {
        lfo_.SetRate(sr_, clampf(p_[0], 0.05f, 5.f));
        base_ = (0.3f + 1.7f * knob(p_[2])) * 0.001f * sr_;
        range_ = 4.f * 0.001f * sr_ * clampf(p_[1], 0, 100) * .01f;
        fb_ = clampf(p_[3], 0, 90) * .01f;
        float mix = clampf(p_[4], 0, 100) * .01f;
        wet_ = mix * (1.f - 0.5f * fb_);
        dry_ = 1.f - 0.5f * mix;
    }
private:
    DelayLine dl_;
    Lfo lfo_;
    float base_ = 50, range_ = 100, fb_ = 0, wet_ = .5f, dry_ = .75f;
};

// ---------------------------------------------------------------- delays
class DigitalDelay : public Block {   // stereo. 0 time ms, 1 repeats %, 2 mix %, 3 tone
public:
    bool Init(float sr, Arena& a) override
    {
        sr_ = sr;
        time_.Init(sr, 120.f);
        time_.Reset(0.38f * sr);
        return dl_.Init(a, uint32_t(2.05f * sr));
    }
    void Process(float* l, float* r, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float d = time_.Process(target_);
            float w = dl_.Read(d);
            dl_.Write(0.5f * (l[i] + r[i]) + tone_.Lowpass(w) * fb_);
            l[i] += w * mix_;
            r[i] += w * mix_;
        }
    }
protected:
    void Update() override
    {
        target_ = clampf(p_[0], 20.f, 2000.f) * 0.001f * sr_;
        fb_ = clampf(p_[1], 0.f, 95.f) * .01f;
        mix_ = clampf(p_[2], 0, 100) * .01f;
        tone_.SetCutoff(sr_, 1000.f * powf(12.f, knob(p_[3])));
    }
private:
    DelayLine dl_;
    Smoother time_;
    OnePole tone_;
    float target_ = 18000, fb_ = .3f, mix_ = .25f;
};

class TapeEcho : public Block {   // stereo. 0 time ms, 1 repeats %, 2 mix %, 3 wobble
public:
    bool Init(float sr, Arena& a) override
    {
        sr_ = sr;
        time_.Init(sr, 250.f);
        time_.Reset(0.42f * sr);
        hp_.SetCutoff(sr, 120.f);
        lp_.Lowpass(sr, 3500.f, 0.6f);
        wow_.SetRate(sr, 0.6f);
        flutter_.SetRate(sr, 6.3f);
        return dl_.Init(a, uint32_t(1.1f * sr));
    }
    void Process(float* l, float* r, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float mod = 1.f + wob_ * (0.004f * wow_.Sine() + 0.0015f * flutter_.Sine());
            float d = time_.Process(target_) * mod;
            float wl = dl_.Read(d), wr = dl_.Read(d * 1.03f);
            float f = softClip(1.2f * lp_.Process(hp_.Highpass(wl))) * (1.f / 1.2f);
            dl_.Write(0.5f * (l[i] + r[i]) + f * fb_);
            l[i] += wl * mix_;
            r[i] += wr * mix_;
        }
    }
protected:
    void Update() override
    {
        target_ = clampf(p_[0], 50.f, 1000.f) * 0.001f * sr_;
        fb_ = clampf(p_[1], 0.f, 100.f) * .0105f;
        mix_ = clampf(p_[2], 0, 100) * .01f;
        wob_ = knob(p_[3]);
    }
private:
    DelayLine dl_;
    Smoother time_;
    OnePole hp_;
    Biquad lp_;
    Lfo wow_, flutter_;
    float target_ = 20000, fb_ = .38f, mix_ = .24f, wob_ = .4f;
};

// ---------------------------------------------------------------- reverbs
// Freeverb-style network, 8 combs + 4 allpasses per side, three voicings.
// gain: wet level trim so every voicing is about as loud at the same mix. Measured on the board with
// noise at -12 dBFS, decay 5, tone 5: the short spring network came out 14 dB above the plate.
struct ReverbVoicing { float scale, fbMin, fbMax, inHp, dampMin, dampMax; bool spring; float gain; };
const ReverbVoicing vSpring = {0.45f, 0.60f, 0.86f, 300.f, 0.15f, 0.6f, true, 0.2f};   // -14 dB
const ReverbVoicing vPlate = {0.80f, 0.75f, 0.95f, 150.f, 0.05f, 0.45f, false, 1.f};
const ReverbVoicing vHall = {1.40f, 0.80f, 0.97f, 120.f, 0.10f, 0.60f, false, 1.f};

class Reverb : public Block {   // stereo. 0 decay, 1 tone, 2 mix %, 3 predelay ms
public:
    explicit Reverb(const ReverbVoicing& v) : v_(v) {}
    bool Init(float sr, Arena& a) override
    {
        sr_ = sr;
        static const int kComb[8] = {1116, 1188, 1277, 1356, 1422, 1491, 1557, 1617};
        static const int kAp[4] = {556, 441, 341, 225};
        static const int kChirp[4] = {37, 53, 71, 97};
        float k = v_.scale * sr / 44100.f;
        for (int s = 0; s < 2; s++) {
            int spread = s ? 23 : 0;
            for (int c = 0; c < 8; c++) if (!comb_[s][c].Init(a, int((kComb[c] + spread) * k))) return false;
            for (int c = 0; c < 4; c++) if (!ap_[s][c].Init(a, int((kAp[c] + spread) * k))) return false;
            for (int c = 0; c < 4; c++) if (!chirp_[s][c].Init(a, int(kChirp[c] * sr / 44100.f) + s * 3)) return false;
        }
        inHp_.SetCutoff(sr, v_.inHp);
        return pre_.Init(a, uint32_t(0.11f * sr));
    }
    void Process(float* l, float* r, size_t n) override
    {
        CheckUpdate();
        for (size_t i = 0; i < n; i++) {
            float in = inHp_.Highpass(pre_.Read(predelay_)) * 0.015f;
            pre_.Write(0.5f * (l[i] + r[i]));
            float out[2];
            for (int s = 0; s < 2; s++) {
                float acc = 0.f;
                for (auto& c : comb_[s]) acc += c.Process(in, fb_, damp_);
                for (auto& a : ap_[s]) acc = a.Process(acc, 0.5f);
                if (v_.spring) for (auto& a : chirp_[s]) acc = a.Process(acc, 0.65f);
                out[s] = acc;
            }
            l[i] += out[0] * wet_;
            r[i] += out[1] * wet_;
        }
    }
protected:
    void Update() override
    {
        fb_ = lerpf(v_.fbMin, v_.fbMax, knob(p_[0]));
        damp_ = lerpf(v_.dampMax, v_.dampMin, knob(p_[1]));
        wet_ = clampf(p_[2], 0, 100) * .01f * 3.f * v_.gain;
        predelay_ = 1.f + clampf(p_[3], 0.f, 100.f) * 0.001f * sr_;
    }
private:
    struct Comb {
        float* buf = nullptr; int size = 0, i = 0; float store = 0;
        bool Init(Arena& a, int n) { size = n < 2 ? 2 : n; buf = a.Floats(size); return buf; }
        float Process(float x, float fb, float damp)
        {
            float y = buf[i];
            store = y * (1.f - damp) + store * damp + kDenorm;
            buf[i] = x + store * fb;
            if (++i >= size) i = 0;
            return y;
        }
    };
    struct Allpass {
        float* buf = nullptr; int size = 0, i = 0;
        bool Init(Arena& a, int n) { size = n < 2 ? 2 : n; buf = a.Floats(size); return buf; }
        float Process(float x, float g)
        {
            float b = buf[i];
            float y = -x + b;
            buf[i] = x + b * g + kDenorm;
            if (++i >= size) i = 0;
            return y;
        }
    };
    const ReverbVoicing& v_;
    Comb comb_[2][8];
    Allpass ap_[2][4], chirp_[2][4];
    DelayLine pre_;
    OnePole inHp_;
    float fb_ = .8f, damp_ = .3f, wet_ = .5f, predelay_ = 1;
};

template <class T, class... A> Block* make(Arena& a, A&&... args)
{
    void* p = a.Alloc(sizeof(T));
    return p ? new (p) T(args...) : nullptr;
}

} // namespace

Block* CreateBlock(uint16_t id, float sr, Arena& a)
{
    Block* b = nullptr;
    switch (id) {
    case kGate: b = make<Gate>(a); break;
    case kSqueeze: b = make<Squeeze>(a); break;
    case kBoost: b = make<Boost>(a); break;
    case kEmber: b = make<EmberOD>(a); break;
    case kFuzz: b = make<Fuzz>(a); break;
    case kDistortion: b = make<Distortion>(a); break;
    case kRanchero: b = make<Amp>(a, vRanchero); break;
    case kAlbion: b = make<Amp>(a, vAlbion); break;
    case kObsidian: b = make<Amp>(a, vObsidian); break;
    case kVelvet: b = make<Amp>(a, vVelvet); break;
    case kBluebird: b = make<Amp>(a, vBluebird); break;
    case kRegent: b = make<Amp>(a, vRegent); break;
    case kSovereign: b = make<Amp>(a, vSovereign); break;
    case kRedwood: b = make<Amp>(a, vRedwood); break;
    case kTitan: b = make<Amp>(a, vTitan); break;
    case kCab: b = make<Cab>(a); break;
    case kCapture: return CreateCaptureBlock(sr, a);
    case kEq5: b = make<Eq5>(a); break;
    case kChorus: b = make<Chorus>(a); break;
    case kTremolo: b = make<Tremolo>(a); break;
    case kPhaser: b = make<Phaser>(a); break;
    case kWah: b = make<Wah>(a); break;
    case kFlanger: b = make<Flanger>(a); break;
    case kDigitalDelay: b = make<DigitalDelay>(a); break;
    case kTapeEcho: b = make<TapeEcho>(a); break;
    case kSpring: b = make<Reverb>(a, vSpring); break;
    case kPlate: b = make<Reverb>(a, vPlate); break;
    case kHall: b = make<Reverb>(a, vHall); break;
    case kVolume: b = make<Volume>(a); break;
    default: return nullptr;
    }
    if (b && !b->Init(sr, a)) { b->~Block(); return nullptr; }
    return b;
}

} // namespace pa
