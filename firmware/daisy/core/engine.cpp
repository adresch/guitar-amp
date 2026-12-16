#include "engine.h"
#include <cmath>
#include <cstddef>

namespace pa {

static uint32_t ImageCrc(const PersistImage& img)
{
    return pa_crc16(reinterpret_cast<const uint8_t*>(&img), offsetof(PersistImage, crc));
}

void Engine::Init(const Config& cfg)
{
    cfg_ = cfg;
    caps_ = cfg.caps;
    void* arenas[kSlots];
    for (int s = 0; s < kSlots; s++) arenas[s] = cfg.arenas[s];
    chain_.Init(cfg.sampleRate, arenas, cfg.arenaBytes);
    if (cfg.fastArenas) chain_.SetFastArenas(cfg.fastArenas, cfg.fastArenaBytes);
    tuner_.Init(cfg.sampleRate);
    fadeStep_ = 1.f / (0.005f * cfg.sampleRate);
    smoothA_ = 1.f - expf(-1.f / (0.02f * cfg.sampleRate));

    // defaults
    MakeFactoryBank(bank_);
    globals_[PA_G_INPUT_GAIN] = 0.f;
    globals_[PA_G_BT_LEVEL] = -6.f;
    globals_[PA_G_USB_LEVEL] = 0.f;
    globals_[PA_G_MASTER] = 1.f;
    globals_[PA_G_LINE_OUT] = 1.f;
    globals_[PA_G_TUNER_REF] = 440.f;
    globals_[PA_G_LED] = 40.f;
    globals_[PA_G_AUTO_OFF] = 0.f;
    globals_[PA_G_USB_MONITOR] = 0.f;
    current_ = 0;

    if (cfg.storage && cfg.storage->Load(img_) && img_.magic == kPersistMagic &&
        img_.version == kPersistVersion && img_.crc == ImageCrc(img_)) {
        // Saved presets win, except slots still holding an untouched Init preset: those keep the
        // factory preset, so factory presets added by a firmware update show up on existing units.
        for (unsigned i = 0; i < PA_PRESET_COUNT; i++) {
            pa_preset_t& saved = img_.presets[i];
            SanitizePreset(saved);
            if (!IsInitPreset(saved)) bank_[i] = saved;
        }
        for (int k = 1; k < kGlobalCount; k++) globals_[k] = img_.globals[k];
        current_ = img_.current < PA_PRESET_COUNT ? img_.current : 0;
    }
    ApplyGlobalsToAudio();
    edit_ = bank_[current_];
    state_ = PAUSED;
    RebuildAll();
    dirty_ = false;
    fade_ = 1.f;
    state_ = RUN;
}

// ------------------------------------------------------------------ audio thread
void Engine::ProcessAudio(const float* in, float* outL, float* outR, size_t n, const float* auxL, const float* auxR)
{
    if (n > kMaxBlockSize) n = kMaxBlockSize;
    int st = state_.load(std::memory_order_acquire);
    if (st == PAUSED) {
        for (size_t i = 0; i < n; i++) outL[i] = outR[i] = 0.f;
        return;
    }
    float ip = inPeak_;
    for (size_t i = 0; i < n; i++) {
        outL[i] = in[i] * inGain_;
        float a = fabsf(outL[i]);
        if (a > ip) ip = a;
    }
    inPeak_ = ip;
    { float lp = logInPeak_; for (size_t i = 0; i < n; i++) { float a = fabsf(outL[i]); if (a > lp) lp = a; } logInPeak_ = lp; }
    if (ip > 0.98f) clip_ = clipLed_ = true;
    tuner_.Feed(outL, n);

    chain_.Process(outL, outR, n);

    // A block whose state ran away (inf/NaN) would otherwise stay stuck at full scale through
    // the limiter, at any volume. Mute the block and let Tick() rebuild the chain with fresh state.
    float sum = 0.f;
    for (size_t i = 0; i < n; i++) sum += fabsf(outL[i]) + fabsf(outR[i]);
    if (!(sum < 1e6f)) {   // also catches NaN
        for (size_t i = 0; i < n; i++) outL[i] = outR[i] = 0.f;
        chainFault_ = true;
    }
    if (auxL && auxR) {   // music: not through the amp, but under the master volume and the limiter
        const float g = btGain_;
        for (size_t i = 0; i < n; i++) { outL[i] += auxL[i] * g; outR[i] += auxR[i] * g; }
    }

    float op = outPeak_, lop = logOutPeak_;
    const float target = tunerOn_ ? 0.f : masterGain_;
    for (size_t i = 0; i < n; i++) {
        masterSmooth_ += smoothA_ * (target - masterSmooth_);
        presetSmooth_ += smoothA_ * (presetGain_ - presetSmooth_);
        float g = masterSmooth_ * presetSmooth_;
        if (st == FADE_OUT) fade_ = fade_ > fadeStep_ ? fade_ - fadeStep_ : 0.f;
        else if (st == FADE_IN) fade_ = fade_ + fadeStep_ < 1.f ? fade_ + fadeStep_ : 1.f;
        g *= fade_;
        float l = outL[i] * g, r = outR[i] * g;
        // safety limiter above -1 dBFS
        if (fabsf(l) > 0.89f) l = (l > 0 ? 1.f : -1.f) * (0.89f + 0.11f * softClip((fabsf(l) - 0.89f) / 0.11f));
        if (fabsf(r) > 0.89f) r = (r > 0 ? 1.f : -1.f) * (0.89f + 0.11f * softClip((fabsf(r) - 0.89f) / 0.11f));
        outL[i] = l;
        outR[i] = r;
        float a = fabsf(l) > fabsf(r) ? fabsf(l) : fabsf(r);
        if (a > op) op = a;
        if (a > lop) lop = a;
    }
    outPeak_ = op;
    logOutPeak_ = lop;
    if (op > 0.97f) clip_ = clipLed_ = true;
    if (st == FADE_OUT && fade_ <= 0.f) state_.store(PAUSED, std::memory_order_release);
    else if (st == FADE_IN && fade_ >= 1.f) state_.store(RUN, std::memory_order_release);
}

// ------------------------------------------------------------------ pause / rebuild
void Engine::Pause()
{
    if (!audioRunning_) { state_ = PAUSED; fade_ = 0.f; return; }
    state_.store(FADE_OUT, std::memory_order_release);
    for (int i = 0; i < 100 && state_.load(std::memory_order_acquire) != PAUSED; i++)
        if (cfg_.sleepMs) cfg_.sleepMs(1);
    state_ = PAUSED;   // the audio thread is silent from here on even if it was slow to answer
}

void Engine::Resume()
{
    chain_.SnapBypass();
    if (!audioRunning_) { state_ = RUN; fade_ = 1.f; return; }
    state_.store(FADE_IN, std::memory_order_release);
}

bool Engine::RebuildAll()
{
    bool ok = true;
    for (int s = 0; s < kSlots; s++) {
        const pa_slot_t& sl = edit_.slots[s];
        if (!chain_.Build(s, sl.type_id, sl.values, sl.enabled)) { ok = false; ClearSlot(edit_.slots[s]); }
    }
    presetGain_ = dbToLin(edit_.level_db);
    return ok;
}

// ------------------------------------------------------------------ presets
pa_status_t Engine::LoadPreset(int i)
{
    if (i < 0 || i >= int(PA_PRESET_COUNT)) return PA_ERR_BAD_ARG;
    Pause();
    edit_ = bank_[i];
    current_ = i;
    dirty_ = false;
    RebuildAll();
    Resume();
    MarkPersist();
    return PA_OK;
}

pa_status_t Engine::SavePreset(int i, const pa_preset_t* data)
{
    if (i < 0 || i >= int(PA_PRESET_COUNT)) return PA_ERR_BAD_ARG;
    if (data) {
        pa_preset_t p = *data;
        SanitizePreset(p);
        pa_status_t st = CheckChainLimits(p);
        if (st != PA_OK) return st;
        bank_[i] = p;
        if (i == current_) {
            Pause();
            edit_ = p;
            dirty_ = false;
            RebuildAll();
            Resume();
        }
    } else {
        bank_[i] = edit_;
        current_ = i;
        dirty_ = false;
    }
    MarkPersist();
    return PA_OK;
}

pa_status_t Engine::RenamePreset(int i, const char* name24)
{
    if (i < 0 || i >= int(PA_PRESET_COUNT)) return PA_ERR_BAD_ARG;
    memcpy(bank_[i].name, name24, sizeof bank_[i].name);
    bank_[i].name[sizeof bank_[i].name - 1] = 0;
    if (i == current_) memcpy(edit_.name, bank_[i].name, sizeof edit_.name);
    MarkPersist();
    return PA_OK;
}

pa_status_t Engine::MovePreset(int from, int to)
{
    const int n = int(PA_PRESET_COUNT);
    if (from < 0 || from >= n || to < 0 || to >= n) return PA_ERR_BAD_ARG;
    if (from == to) return PA_OK;
    pa_preset_t tmp = bank_[from];
    if (from < to) for (int k = from; k < to; k++) bank_[k] = bank_[k + 1];
    else for (int k = from; k > to; k--) bank_[k] = bank_[k - 1];
    bank_[to] = tmp;
    // keep pointing at the same preset
    if (current_ == from) current_ = to;
    else if (from < to && current_ > from && current_ <= to) current_--;
    else if (from > to && current_ >= to && current_ < from) current_++;
    MarkPersist();
    return PA_OK;
}

pa_status_t Engine::ClearPreset(int i)
{
    if (i < 0 || i >= int(PA_PRESET_COUNT)) return PA_ERR_BAD_ARG;
    MakeInitPreset(bank_[i]);
    if (i == current_) return LoadPreset(i);
    MarkPersist();
    return PA_OK;
}

// ------------------------------------------------------------------ editing
pa_status_t Engine::SetBlock(int slot, uint16_t typeId)
{
    if (slot < 0 || slot >= kSlots) return PA_ERR_BAD_ARG;
    if (typeId != kEmpty && !FindBlock(typeId)) return PA_ERR_NOT_FOUND;
    pa_preset_t candidate = edit_;
    SetSlotBlock(candidate, slot, typeId);
    pa_status_t st = CheckChainLimits(candidate);
    if (st != PA_OK) return st;
    Pause();
    edit_ = candidate;
    const pa_slot_t& sl = edit_.slots[slot];
    bool ok = chain_.Build(slot, sl.type_id, sl.values, sl.enabled);
    if (!ok) ClearSlot(edit_.slots[slot]);
    Resume();
    dirty_ = true;
    return ok ? PA_OK : PA_ERR_STORAGE_FULL;   // block didn't fit in its memory arena
}

pa_status_t Engine::SetBlockEnabled(int slot, bool on)
{
    if (slot < 0 || slot >= kSlots || !edit_.slots[slot].type_id) return PA_ERR_BAD_ARG;
    edit_.slots[slot].enabled = on ? 1 : 0;
    chain_.SetEnabled(slot, on);
    dirty_ = true;
    return PA_OK;
}

pa_status_t Engine::MoveBlock(int from, int to)
{
    if (from < 0 || from >= kSlots || to < 0 || to >= kSlots) return PA_ERR_BAD_ARG;
    if (from == to) return PA_OK;
    Pause();
    pa_slot_t tmp = edit_.slots[from];
    if (from < to) for (int k = from; k < to; k++) edit_.slots[k] = edit_.slots[k + 1];
    else for (int k = from; k > to; k--) edit_.slots[k] = edit_.slots[k - 1];
    edit_.slots[to] = tmp;
    chain_.Move(from, to);
    Resume();
    dirty_ = true;
    return PA_OK;
}

pa_status_t Engine::SetParam(int slot, int param, float value, float* applied)
{
    if (slot < 0 || slot >= kSlots) return PA_ERR_BAD_ARG;
    const BlockDesc* d = FindBlock(edit_.slots[slot].type_id);
    if (!d || param < 0 || param >= d->paramCount) return PA_ERR_BAD_ARG;
    float v = ClampParam(d->params[param], value);
    edit_.slots[slot].values[param] = v;
    if (chain_.HeavyParam(slot, param)) {   // e.g. a new capture: load it with the audio faded out
        Pause();
        chain_.SetParam(slot, param, v);
        chain_.Prepare(slot);
        Resume();
    } else {
        chain_.SetParam(slot, param, v);
    }
    dirty_ = true;
    if (applied) *applied = v;
    return PA_OK;
}

void Engine::FilesChanged()
{
    bool any = false;
    for (int s = 0; s < kSlots; s++) any = any || chain_.HeavyParam(s, 0);
    if (!any) return;
    Pause();
    for (int s = 0; s < kSlots; s++) if (chain_.HeavyParam(s, 0)) chain_.Prepare(s);
    Resume();
}

pa_status_t Engine::SetPresetField(uint8_t field, const uint8_t* value, size_t len)
{
    float f = 0.f;
    if (field != 3) {
        if (len < 4) return PA_ERR_BAD_ARG;
        memcpy(&f, value, 4);
        if (!(f == f)) return PA_ERR_BAD_ARG;
    }
    switch (field) {
    case 1: edit_.tempo_bpm_x10 = uint16_t(clampf(f, 30.f, 300.f) * 10.f + 0.5f); break;
    case 2: edit_.level_db = clampf(f, -20.f, 6.f); presetGain_ = dbToLin(edit_.level_db); break;
    case 3:
        if (len < sizeof edit_.name) return PA_ERR_BAD_ARG;
        memcpy(edit_.name, value, sizeof edit_.name);
        edit_.name[sizeof edit_.name - 1] = 0;
        break;
    case 4: edit_.flags = (edit_.flags & ~1u) | (f != 0.f ? 1u : 0u); break;
    default: return PA_ERR_BAD_ARG;
    }
    dirty_ = true;
    return PA_OK;
}

// ------------------------------------------------------------------ globals
bool Engine::GlobalSupported(uint8_t key) const
{
    switch (key) {
    case PA_G_INPUT_GAIN: case PA_G_BT_LEVEL: case PA_G_USB_LEVEL: case PA_G_MASTER:
    case PA_G_TUNER_REF: case PA_G_LED: case PA_G_AUTO_OFF: case PA_G_USB_MONITOR:
        return true;
    case PA_G_LINE_OUT: return caps_.lineOut;
    default: return false;
    }
}

pa_status_t Engine::SetGlobal(uint8_t key, float v)
{
    if (!(v == v)) return PA_ERR_BAD_ARG;
    switch (key) {
    case PA_G_INPUT_GAIN: case PA_G_LINE_OUT: case PA_G_USB_MONITOR: v = v != 0.f ? 1.f : 0.f; break;
    case PA_G_BT_LEVEL: case PA_G_USB_LEVEL: v = clampf(v, -40.f, 0.f); break;
    case PA_G_TUNER_REF: v = clampf(v, 425.f, 455.f); break;
    case PA_G_LED: v = clampf(v, 0.f, 100.f); break;
    case PA_G_AUTO_OFF: v = clampf(floorf(v), 0.f, 240.f); break;
    case PA_G_MASTER: return PA_ERR_BAD_ARG;   // read-only: set by the volume pot
    default: return PA_ERR_BAD_ARG;
    }
    if (!GlobalSupported(key)) return PA_ERR_BAD_ARG;
    globals_[key] = v;
    ApplyGlobalsToAudio();
    MarkPersist();
    return PA_OK;
}

void Engine::SetMasterKnob(float v01)
{
    v01 = clampf(v01, 0.f, 1.f);
    globals_[PA_G_MASTER] = v01;
    // audio taper: about -50 dB at the bottom of the travel, 0 dB at the top
    masterGain_ = v01 < 0.01f ? 0.f : v01 * v01 * v01;
}

void Engine::ApplyGlobalsToAudio()
{
    inGain_ = globals_[PA_G_INPUT_GAIN] != 0.f ? 2.f : 1.f;
    btGain_ = globals_[PA_G_BT_LEVEL] <= -40.f ? 0.f : dbToLin(globals_[PA_G_BT_LEVEL]);   // slider bottom = off
}

// ------------------------------------------------------------------ tuner
void Engine::SetTuner(bool on) { tunerOn_ = on; }

bool Engine::TunerPoll(pa_tuner_data_t& out)
{
    float hz = 0.f;
    if (!tunerOn_ || !tuner_.Analyze(hz)) return false;
    out.hz = hz;
    if (hz <= 0.f) { out.note = 255; out.octave = 0; out.cents = 0; return true; }
    float midi = 69.f + 12.f * log2f(hz / globals_[PA_G_TUNER_REF]);
    int n = int(floorf(midi + 0.5f));
    out.note = uint8_t(((n % 12) + 12) % 12);
    out.octave = int8_t(n / 12 - 1);
    out.cents = int8_t(clampf((midi - float(n)) * 100.f, -50.f, 50.f));
    return true;
}

// ------------------------------------------------------------------ meters / persistence
void Engine::TakeMeters(float& in, float& out, bool& clip)
{
    in = inPeak_; out = outPeak_; clip = clip_;
    inPeak_ = 0.f; outPeak_ = 0.f; clip_ = false;
}

void Engine::Tick(uint32_t nowMs)
{
    lastTickMs_ = nowMs;
    if (chainFault_) {   // set by the audio thread: rebuild every block so its state starts from zero
        Pause();
        RebuildAll();
        chainFault_ = false;
        chainFaults_++;
        Resume();
    }
    if (persistPending_ && nowMs - persistChangedMs_ > 1500) SaveNow();
}

void Engine::SaveNow()
{
    persistPending_ = false;
    if (!cfg_.storage) return;
    memset(&img_, 0, sizeof img_);
    img_.magic = kPersistMagic;
    img_.version = kPersistVersion;
    img_.current = uint8_t(current_);
    for (int k = 0; k < kGlobalCount; k++) img_.globals[k] = globals_[k];
    memcpy(img_.presets, bank_, sizeof bank_);
    img_.crc = ImageCrc(img_);
    cfg_.storage->Save(img_);
}

} // namespace pa
