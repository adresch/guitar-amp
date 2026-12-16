// Engine: owns the chain, the presets, the edit buffer, the global settings and the tuner.
// Everything except ProcessAudio() runs on the main loop.
#pragma once
#include <atomic>
#include <cstring>
#include "../../common/pa_protocol.h"
#include "chain.h"
#include "presets.h"
#include "tuner.h"

namespace pa {

constexpr int kGlobalCount = 16;   // keys 1..15 (pa_global_key_t); 0 unused

struct PersistImage {
    uint32_t magic;       // kPersistMagic
    uint32_t version;
    uint8_t current;
    uint8_t pad[3];
    float globals[kGlobalCount];
    pa_preset_t presets[PA_PRESET_COUNT];
    uint32_t crc;         // CRC-16 of everything above, widened
    bool operator==(const PersistImage& o) const { return memcmp(this, &o, sizeof *this) == 0; }
    bool operator!=(const PersistImage& o) const { return !(*this == o); }
};
constexpr uint32_t kPersistMagic = 0x50414D50;   // "PAMP"
constexpr uint32_t kPersistVersion = 1;

class Storage {
public:
    virtual ~Storage() {}
    virtual bool Load(PersistImage& out) = 0;
    virtual bool Save(const PersistImage& img) = 0;
};

struct BoardCaps {
    bool lineOut = false;    // Proto 1: no separate line out
    bool battery = false;    // Proto 1: USB powered
};

class Engine {
public:
    struct Config {
        float sampleRate = 48000.f;
        void* const* arenas = nullptr;       // kSlots regions (SDRAM on the Daisy)
        size_t arenaBytes = 0;
        void* const* fastArenas = nullptr;   // optional kSlots small fast regions (internal SRAM)
        size_t fastArenaBytes = 0;
        Storage* storage = nullptr;          // may be null (nothing persisted)
        void (*sleepMs)(uint32_t) = nullptr; // used while waiting for audio to pause
        BoardCaps caps;
    };

    void Init(const Config& cfg);
    void SetAudioRunning(bool running) { audioRunning_ = running; }

    // ---- audio thread
    // aux: optional stereo music (Bluetooth), mixed after the chain at the BT level global, before
    // the master volume and the limiter. nullptr = none.
    void ProcessAudio(const float* in, float* outL, float* outR, size_t n,
                      const float* auxL = nullptr, const float* auxR = nullptr);

    // ---- main loop
    pa_status_t LoadPreset(int index);
    pa_status_t SavePreset(int index, const pa_preset_t* data);   // data null = store edit buffer
    pa_status_t RenamePreset(int index, const char* name24);
    pa_status_t MovePreset(int from, int to);
    pa_status_t ClearPreset(int index);
    pa_status_t SetBlock(int slot, uint16_t typeId);
    pa_status_t SetBlockEnabled(int slot, bool on);
    pa_status_t MoveBlock(int from, int to);
    pa_status_t SetParam(int slot, int param, float value, float* applied);
    pa_status_t SetPresetField(uint8_t field, const uint8_t* value, size_t len);
    pa_status_t SetGlobal(uint8_t key, float value);
    bool GlobalSupported(uint8_t key) const;
    float Global(uint8_t key) const { return key < kGlobalCount ? globals_[key] : 0.f; }
    void SetMasterKnob(float v01);           // the hardware volume pot (global 4)
    // A capture file was added or removed: reload the blocks that use files (audio fades out
    // only if the chain has such a block).
    void FilesChanged();

    void SetTuner(bool on);
    bool TunerOn() const { return tunerOn_; }
    bool TunerPoll(pa_tuner_data_t& out);    // true when a new reading is ready

    void Tick(uint32_t nowMs);               // persistence debounce

    const pa_preset_t& Edit() const { return edit_; }
    const pa_preset_t& Stored(int i) const { return bank_[i]; }
    int Current() const { return current_; }
    bool Dirty() const { return dirty_; }
    const BoardCaps& Caps() const { return caps_; }

    // meters, read and reset by the main loop
    void TakeMeters(float& inPeak, float& outPeak, bool& clip);
    // Current peaks without resetting them (debug log; TakeMeters stays the owner of the reset).
    // Debug log meters: separate from TakeMeters (the app's), reset on every read.
    void TakeLogMeters(float& inPeak, float& outPeak) { inPeak = logInPeak_; outPeak = logOutPeak_; logInPeak_ = logOutPeak_ = 0.f; }
    uint32_t ChainFaults() const { return chainFaults_; }   // times the chain blew up and was rebuilt
    const Chain& GetChain() const { return chain_; }
    Chain& DebugChain() { return chain_; }
    bool TakeClipForLed() { bool c = clipLed_; clipLed_ = false; return c; }   // independent of TakeMeters

private:
    void Pause();
    void Resume();
    bool RebuildAll();
    void MarkPersist() { persistPending_ = true; persistChangedMs_ = lastTickMs_; }
    void SaveNow();
    void ApplyGlobalsToAudio();

    enum State : int { RUN, FADE_OUT, PAUSED, FADE_IN };
    std::atomic<int> state_{PAUSED};
    bool audioRunning_ = false;
    float fade_ = 0.f, fadeStep_ = 0.f;

    Chain chain_;
    Tuner tuner_;
    Config cfg_;
    BoardCaps caps_;
    pa_preset_t bank_[PA_PRESET_COUNT];
    pa_preset_t edit_;
    int current_ = 0;
    bool dirty_ = false;
    float globals_[kGlobalCount] = {};

    // values read by the audio thread
    volatile float inGain_ = 1.f, presetGain_ = 1.f, masterGain_ = 1.f, btGain_ = 0.5f;
    volatile bool tunerOn_ = false;
    float masterSmooth_ = 1.f, presetSmooth_ = 1.f, smoothA_ = 0.01f;
    volatile float inPeak_ = 0.f, outPeak_ = 0.f;
    volatile float logInPeak_ = 0.f, logOutPeak_ = 0.f;
    volatile bool clip_ = false, clipLed_ = false;
    volatile bool chainFault_ = false;   // audio thread saw inf/NaN out of the chain
    uint32_t chainFaults_ = 0;

    bool persistPending_ = false;
    uint32_t persistChangedMs_ = 0, lastTickMs_ = 0;
    PersistImage img_;
};

} // namespace pa
