#include "catalog.h"
#include <cstring>
#include "../../common/pa_protocol.h"

namespace pa {
namespace {

// unit / curve / flags shorthands
constexpr uint8_t DB = PA_UNIT_DB, MS = PA_UNIT_MS, HZ = PA_UNIT_HZ, PCT = PA_UNIT_PCT,
                  EN = PA_UNIT_ENUM, FILE_ = PA_UNIT_FILE, K10 = PA_UNIT_KNOB10;
constexpr uint8_t LIN = 0, LOG = 1, STEP = 2;
constexpr uint8_t SYNC = 1, HIDDEN = 2, MAIN = 4;

const char* const kChannels[] = {"Clean", "Crunch", "Lead", "Tight"};
const char* const kWahModes[] = {"Auto", "Fixed"};
const char* const kBright[] = {"Normal", "Bright"};
const char* const kCabNames[] = {"1x12 Open", "2x12 Alnico", "4x12 Closed", "4x10 Tweed",
                                 "1x10 Small", "2x10 Open", "8x10 Bass", "1x15 Bass"};
const char* const kMidFreqs[] = {"220 Hz", "450 Hz", "800 Hz", "1.6 kHz", "3 kHz"};

#define KNOB(k, n, d) {k, n, K10, LIN, MAIN, 0.f, 10.f, d, 0, nullptr}
#define LEVEL_HIDDEN {"level", "Level", DB, LIN, HIDDEN, -20.f, 10.f, 0.f, 0, nullptr}

const BlockDesc kCatalog[] = {
    {kGate, "dyn.gate", "Gate", 5, false, 2, {
        {"threshold", "Threshold", DB, LIN, MAIN, -90.f, -20.f, -60.f, 0, nullptr},
        {"release", "Release", MS, LOG, 0, 5.f, 500.f, 80.f, 0, nullptr}}},
    {kSqueeze, "dyn.comp", "Squeeze", 42, false, 4, {
        KNOB("sustain", "Sustain", 5.f),
        {"attack", "Attack", MS, LOG, 0, 1.f, 50.f, 8.f, 0, nullptr},
        {"level", "Level", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"blend", "Blend", PCT, LIN, MAIN, 0.f, 100.f, 100.f, 0, nullptr}}},
    {kBoost, "drv.boost", "Clean boost", 6, false, 2, {
        {"gain", "Gain", DB, LIN, MAIN, 0.f, 20.f, 6.f, 0, nullptr},
        KNOB("tone", "Tone", 5.f)}},
    {kEmber, "drv.ember", "Ember OD", 12, false, 3, {
        KNOB("drive", "Drive", 5.f), KNOB("tone", "Tone", 5.f),
        {"level", "Level", DB, LIN, MAIN, -20.f, 10.f, 0.f, 0, nullptr}}},
    // CPU costs of the five pedals below are estimates, not yet measured on the Daisy.
    {kFuzz, "drv.fuzz", "Hornet Fuzz", 15, false, 3, {
        KNOB("fuzz", "Fuzz", 7.f), KNOB("tone", "Tone", 5.f),
        {"level", "Level", DB, LIN, MAIN, -20.f, 10.f, 0.f, 0, nullptr}}},
    {kDistortion, "drv.dist", "Grinder DS", 15, false, 3, {
        KNOB("distortion", "Distortion", 6.f), KNOB("filter", "Filter", 4.f),
        {"level", "Level", DB, LIN, MAIN, -20.f, 10.f, 0.f, 0, nullptr}}},
    {kRanchero, "amp.ranchero57", "Ranchero 57", 128, false, 5, {
        KNOB("volume", "Volume", 4.f), KNOB("tone", "Tone", 6.f), KNOB("sag", "Sag", 5.f),
        KNOB("master", "Master", 6.f), LEVEL_HIDDEN}},
    {kAlbion, "amp.albion", "Albion JTM", 153, false, 7, {
        KNOB("presence", "Presence", 5.f), KNOB("bass", "Bass", 5.f), KNOB("middle", "Middle", 6.f),
        KNOB("treble", "Treble", 6.f), KNOB("drive", "Drive", 6.f), KNOB("master", "Master", 5.f), LEVEL_HIDDEN}},
    {kObsidian, "amp.obsidian", "Obsidian HG", 175, false, 7, {
        {"channel", "Channel", EN, STEP, MAIN, 0.f, 3.f, 2.f, 4, kChannels},
        KNOB("gain", "Gain", 7.f), KNOB("low", "Low", 5.f), KNOB("mid", "Mid", 4.f),
        KNOB("high", "High", 6.f), KNOB("master", "Master", 5.f), LEVEL_HIDDEN}},
    {kVelvet, "amp.velvet", "Velvet ODS", 160, false, 7, {
        KNOB("gain", "Gain", 5.f), KNOB("bass", "Bass", 5.f), KNOB("mid", "Mid", 6.f),
        KNOB("treble", "Treble", 5.f), KNOB("presence", "Presence", 5.f), KNOB("master", "Master", 5.f),
        LEVEL_HIDDEN}},
    // CPU costs of the five below are estimates from amps with the same number of stages,
    // not yet measured on the Daisy.
    {kBluebird, "amp.bluebird", "Bluebird 65", 130, false, 7, {
        KNOB("volume", "Volume", 4.f), KNOB("treble", "Treble", 6.f), KNOB("middle", "Middle", 4.f),
        KNOB("bass", "Bass", 5.f), {"bright", "Bright", EN, STEP, MAIN, 0.f, 1.f, 0.f, 2, kBright},
        KNOB("master", "Master", 6.f), LEVEL_HIDDEN}},
    {kRegent, "amp.regent", "Regent 30", 130, false, 6, {
        KNOB("volume", "Volume", 5.f), KNOB("treble", "Treble", 6.f), KNOB("bass", "Bass", 5.f),
        KNOB("cut", "Cut", 3.f), KNOB("master", "Master", 6.f), LEVEL_HIDDEN}},
    {kSovereign, "amp.sovereign", "Sovereign 83", 155, false, 7, {
        KNOB("gain", "Gain", 6.f), KNOB("bass", "Bass", 5.f), KNOB("middle", "Middle", 7.f),
        KNOB("treble", "Treble", 6.f), KNOB("presence", "Presence", 5.f), KNOB("master", "Master", 5.f),
        LEVEL_HIDDEN}},
    {kRedwood, "amp.redwood", "Redwood Lead", 175, false, 7, {
        KNOB("gain", "Gain", 7.f), KNOB("bass", "Bass", 5.f), KNOB("middle", "Middle", 4.f),
        KNOB("treble", "Treble", 6.f), KNOB("presence", "Presence", 5.f), KNOB("master", "Master", 5.f),
        LEVEL_HIDDEN}},
    {kTitan, "amp.titan", "Titan 300B", 155, false, 7, {
        KNOB("gain", "Gain", 4.f), KNOB("bass", "Bass", 6.f), KNOB("mid", "Mid", 5.f),
        {"mid_freq", "Mid freq", EN, STEP, MAIN, 0.f, 4.f, 1.f, 5, kMidFreqs},
        KNOB("treble", "Treble", 5.f), KNOB("master", "Master", 5.f), LEVEL_HIDDEN}},
    // A neural capture (NAM A2-Lite) instead of a modelled amp. CPU measured on board 1:
    // 44.6 % average, 45.4 % peak (TONE3000 quote about 41 % for their engine).
    {kCapture, "amp.capture", "Capture", 450, false, 3, {
        {"capture", "Capture", FILE_, STEP, HIDDEN, 0.f, 16777215.f, 0.f, 0, nullptr},
        {"input", "Input", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"level", "Level", DB, LIN, MAIN, -20.f, 10.f, 0.f, 0, nullptr}}},
    {kCab, "cab.ir", "Cab", 90, false, 9, {
        {"cab", "Cab", EN, STEP, MAIN, 0.f, 7.f, 0.f, 8, kCabNames},
        {"ir", "IR set", FILE_, STEP, HIDDEN, 0.f, 16777215.f, 0.f, 0, nullptr},
        {"mic_a_pos", "Mic A position", PCT, LIN, 0, 0.f, 100.f, 20.f, 0, nullptr},
        {"mic_a_dist", "Mic A distance", PCT, LIN, 0, 0.f, 100.f, 10.f, 0, nullptr},
        {"mic_b_pos", "Mic B position", PCT, LIN, 0, 0.f, 100.f, 60.f, 0, nullptr},
        {"mic_b_dist", "Mic B distance", PCT, LIN, 0, 0.f, 100.f, 40.f, 0, nullptr},
        {"blend", "Mic blend", PCT, LIN, MAIN, 0.f, 100.f, 65.f, 0, nullptr},
        {"low_cut", "Low cut", HZ, LOG, 0, 20.f, 300.f, 70.f, 0, nullptr},
        {"high_cut", "High cut", HZ, LOG, 0, 3000.f, 16000.f, 9000.f, 0, nullptr}}},
    {kEq5, "eq.5band", "5-band EQ", 16, false, 6, {
        {"b100", "100 Hz", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"b400", "400 Hz", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"b800", "800 Hz", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"b1k6", "1.6 kHz", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"b3k2", "3.2 kHz", DB, LIN, MAIN, -12.f, 12.f, 0.f, 0, nullptr},
        {"level", "Level", DB, LIN, 0, -12.f, 12.f, 0.f, 0, nullptr}}},
    {kChorus, "mod.chorus", "Chorus", 42, true, 3, {
        {"rate", "Rate", HZ, LOG, MAIN, 0.1f, 5.f, 0.8f, 0, nullptr},
        {"depth", "Depth", PCT, LIN, MAIN, 0.f, 100.f, 50.f, 0, nullptr},
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 50.f, 0, nullptr}}},
    {kTremolo, "mod.trem", "Tremolo", 21, false, 3, {
        {"rate", "Rate", HZ, LOG, MAIN | SYNC, 1.f, 12.f, 5.f, 0, nullptr},
        {"depth", "Depth", PCT, LIN, MAIN, 0.f, 100.f, 50.f, 0, nullptr},
        {"shape", "Shape", PCT, LIN, MAIN, 0.f, 100.f, 0.f, 0, nullptr}}},
    {kPhaser, "mod.phaser", "Phaser", 30, false, 4, {
        {"rate", "Rate", HZ, LOG, MAIN, 0.05f, 8.f, 0.5f, 0, nullptr},
        {"depth", "Depth", PCT, LIN, MAIN, 0.f, 100.f, 70.f, 0, nullptr},
        {"feedback", "Feedback", PCT, LIN, MAIN, 0.f, 90.f, 30.f, 0, nullptr},
        {"mix", "Mix", PCT, LIN, 0, 0.f, 100.f, 50.f, 0, nullptr}}},
    {kWah, "mod.wah", "Wah", 15, false, 5, {
        {"mode", "Mode", EN, STEP, MAIN, 0.f, 1.f, 0.f, 2, kWahModes},
        KNOB("position", "Position", 2.f), KNOB("sensitivity", "Sensitivity", 6.f),
        KNOB("resonance", "Resonance", 5.f),
        {"level", "Level", DB, LIN, MAIN, -20.f, 10.f, 0.f, 0, nullptr}}},
    {kFlanger, "mod.flanger", "Flanger", 25, false, 5, {
        {"rate", "Rate", HZ, LOG, MAIN, 0.05f, 5.f, 0.3f, 0, nullptr},
        {"depth", "Depth", PCT, LIN, MAIN, 0.f, 100.f, 60.f, 0, nullptr},
        KNOB("manual", "Manual", 3.f),
        {"feedback", "Feedback", PCT, LIN, MAIN, 0.f, 90.f, 50.f, 0, nullptr},
        {"mix", "Mix", PCT, LIN, 0, 0.f, 100.f, 50.f, 0, nullptr}}},
    {kDigitalDelay, "dly.digital", "Digital delay", 13, true, 4, {
        {"time", "Time", MS, LOG, MAIN | SYNC, 20.f, 2000.f, 380.f, 0, nullptr},
        {"repeats", "Repeats", PCT, LIN, MAIN, 0.f, 95.f, 30.f, 0, nullptr},
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 25.f, 0, nullptr},
        KNOB("tone", "Tone", 7.f)}},
    {kTapeEcho, "dly.tape", "Tape echo", 55, true, 4, {
        {"time", "Time", MS, LOG, MAIN | SYNC, 50.f, 1000.f, 420.f, 0, nullptr},
        {"repeats", "Repeats", PCT, LIN, MAIN, 0.f, 100.f, 38.f, 0, nullptr},
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 24.f, 0, nullptr},
        KNOB("wobble", "Wobble", 4.f)}},
    {kSpring, "rev.spring", "Spring", 192, true, 4, {
        KNOB("decay", "Decay", 5.f), KNOB("tone", "Tone", 5.f),
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 25.f, 0, nullptr},
        {"predelay", "Pre-delay", MS, LIN, 0, 0.f, 100.f, 0.f, 0, nullptr}}},
    {kPlate, "rev.plate", "Plate", 167, true, 4, {
        KNOB("decay", "Decay", 5.f), KNOB("tone", "Tone", 6.f),
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 25.f, 0, nullptr},
        {"predelay", "Pre-delay", MS, LIN, 0, 0.f, 100.f, 10.f, 0, nullptr}}},
    {kHall, "rev.hall", "Hall", 167, true, 4, {
        KNOB("decay", "Decay", 6.f), KNOB("tone", "Tone", 5.f),
        {"mix", "Mix", PCT, LIN, MAIN, 0.f, 100.f, 25.f, 0, nullptr},
        {"predelay", "Pre-delay", MS, LIN, 0, 0.f, 100.f, 30.f, 0, nullptr}}},
    {kVolume, "utl.volume", "Volume", 2, false, 1, {
        {"level", "Level", DB, LIN, MAIN, -40.f, 12.f, 0.f, 0, nullptr}}},
};
constexpr size_t kCount = sizeof(kCatalog) / sizeof(kCatalog[0]);

uint32_t fnv(uint32_t h, const void* p, size_t n)
{
    const uint8_t* b = static_cast<const uint8_t*>(p);
    for (size_t i = 0; i < n; i++) { h ^= b[i]; h *= 16777619u; }
    return h;
}
uint32_t fnvStr(uint32_t h, const char* s) { return s ? fnv(h, s, strlen(s) + 1) : h; }

} // namespace

size_t CatalogCount() { return kCount; }
const BlockDesc& CatalogAt(size_t i) { return kCatalog[i < kCount ? i : 0]; }

const BlockDesc* FindBlock(uint16_t id)
{
    for (const auto& d : kCatalog) if (d.typeId == id) return &d;
    return nullptr;
}

uint32_t CatalogHash()
{
    uint32_t h = 2166136261u;
    for (const auto& d : kCatalog) {
        h = fnv(h, &d.typeId, 2);
        h = fnvStr(fnvStr(h, d.key), d.name);
        h = fnv(h, &d.cpuCost, 2);
        for (int i = 0; i < d.paramCount; i++) {
            const ParamDesc& p = d.params[i];
            h = fnvStr(fnvStr(h, p.key), p.name);
            uint8_t b[3] = {p.unit, p.curve, p.flags};
            h = fnv(h, b, 3);
            float r[3] = {p.min, p.max, p.def};
            h = fnv(h, r, sizeof r);
            for (int e = 0; e < p.enumCount; e++) h = fnvStr(h, p.enumLabels[e]);
        }
    }
    return h;
}

} // namespace pa
