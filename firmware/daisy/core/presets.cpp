#include "presets.h"
#include <cmath>
#include <cstring>

namespace pa {

float ClampParam(const ParamDesc& d, float v)
{
    if (!(v == v)) v = d.def;   // NaN
    if (v < d.min) v = d.min;
    if (v > d.max) v = d.max;
    // roundf, not floorf(v + 0.5f): above 2^23 the + 0.5 itself rounds to even, which changed odd
    // file IDs (24-bit) by one.
    if (d.curve == 2 || d.unit == PA_UNIT_ENUM || d.unit == PA_UNIT_FILE) v = roundf(v);
    return v;
}

void ClearSlot(pa_slot_t& s) { memset(&s, 0, sizeof s); }

bool SetSlotBlock(pa_preset_t& p, int slot, uint16_t typeId, bool enabled)
{
    if (slot < 0 || slot >= int(PA_SLOT_COUNT)) return false;
    pa_slot_t& s = p.slots[slot];
    ClearSlot(s);
    if (typeId == kEmpty) return true;
    const BlockDesc* d = FindBlock(typeId);
    if (!d) return false;
    s.type_id = typeId;
    s.enabled = enabled ? 1 : 0;
    for (int i = 0; i < d->paramCount; i++) s.values[i] = d->params[i].def;
    return true;
}

bool SetSlotParam(pa_preset_t& p, int slot, const char* key, float value)
{
    const BlockDesc* d = FindBlock(p.slots[slot].type_id);
    if (!d) return false;
    for (int i = 0; i < d->paramCount; i++) {
        if (strcmp(d->params[i].key, key) == 0) {
            p.slots[slot].values[i] = ClampParam(d->params[i], value);
            return true;
        }
    }
    return false;
}

void SetName(pa_preset_t& p, const char* name)
{
    memset(p.name, 0, sizeof p.name);
    size_t n = strlen(name);
    memcpy(p.name, name, n < sizeof p.name - 1 ? n : sizeof p.name - 1);
}

static void Header(pa_preset_t& p, const char* name)
{
    memset(&p, 0, sizeof p);
    p.format = PA_PRESET_FORMAT;
    p.tempo_bpm_x10 = 1200;
    SetName(p, name);
}

void MakeInitPreset(pa_preset_t& p)
{
    Header(p, "Init");
    SetSlotBlock(p, 0, kRanchero);
    SetSlotBlock(p, 1, kCab);
}

// Factory presets: the six shown in the app mockups, two for "Boulevard", one for bass, the rest Init.
void MakeFactoryBank(pa_preset_t bank[PA_PRESET_COUNT])
{
    for (unsigned i = 0; i < PA_PRESET_COUNT; i++) MakeInitPreset(bank[i]);
    pa_preset_t* p;

    p = &bank[0]; Header(*p, "Sunday clean"); p->level_db = -9.f;   // level-matched to the others
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -66);   // idle hiss off
    SetSlotBlock(*p, 1, kSqueeze); SetSlotParam(*p, 1, "sustain", 4);
    SetSlotBlock(*p, 2, kRanchero); SetSlotParam(*p, 2, "volume", 3.5f); SetSlotParam(*p, 2, "tone", 6.5f);
    SetSlotBlock(*p, 3, kCab); SetSlotParam(*p, 3, "cab", 0);
    SetSlotBlock(*p, 4, kSpring); SetSlotParam(*p, 4, "mix", 30);

    p = &bank[1]; Header(*p, "Edge of breakup");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -66);   // idle hiss off
    SetSlotBlock(*p, 1, kSqueeze); SetSlotParam(*p, 1, "sustain", 2.5f);
    SetSlotBlock(*p, 2, kVelvet); SetSlotParam(*p, 2, "gain", 5.5f);
    SetSlotBlock(*p, 3, kCab); SetSlotParam(*p, 3, "cab", 1);
    SetSlotBlock(*p, 4, kPlate); SetSlotParam(*p, 4, "mix", 18);

    p = &bank[2]; Header(*p, "Plexi crunch");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -65);
    SetSlotBlock(*p, 1, kBoost); SetSlotParam(*p, 1, "gain", 8);
    SetSlotBlock(*p, 2, kAlbion);
    SetSlotBlock(*p, 3, kCab); SetSlotParam(*p, 3, "cab", 2);
    SetSlotBlock(*p, 4, kDigitalDelay); SetSlotParam(*p, 4, "mix", 18);
    SetSlotBlock(*p, 5, kPlate, false);

    p = &bank[3]; Header(*p, "Drop C rhythm");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -58);
    SetSlotBlock(*p, 1, kEmber); SetSlotParam(*p, 1, "drive", 1); SetSlotParam(*p, 1, "level", 6);
    SetSlotBlock(*p, 2, kObsidian); SetSlotParam(*p, 2, "channel", 3);
    SetSlotBlock(*p, 3, kCab); SetSlotParam(*p, 3, "cab", 2); SetSlotParam(*p, 3, "low_cut", 90);
    SetSlotBlock(*p, 4, kDigitalDelay, false);
    SetSlotBlock(*p, 5, kHall, false);

    p = &bank[4]; Header(*p, "Soaring lead");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -62);
    SetSlotBlock(*p, 1, kObsidian); SetSlotParam(*p, 1, "channel", 2); SetSlotParam(*p, 1, "mid", 6);
    SetSlotBlock(*p, 2, kCab); SetSlotParam(*p, 2, "cab", 2);
    SetSlotBlock(*p, 3, kDigitalDelay); SetSlotParam(*p, 3, "time", 450); SetSlotParam(*p, 3, "mix", 22);
    SetSlotBlock(*p, 4, kHall); SetSlotParam(*p, 4, "mix", 20);

    p = &bank[5]; Header(*p, "Ambient swells");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -66);   // idle hiss off
    SetSlotBlock(*p, 1, kRanchero); SetSlotParam(*p, 1, "volume", 3);
    SetSlotBlock(*p, 2, kCab);
    SetSlotBlock(*p, 3, kChorus); SetSlotParam(*p, 3, "mix", 35);
    SetSlotBlock(*p, 4, kTapeEcho); SetSlotParam(*p, 4, "mix", 30); SetSlotParam(*p, 4, "repeats", 50);
    SetSlotBlock(*p, 5, kHall); SetSlotParam(*p, 5, "decay", 8); SetSlotParam(*p, 5, "mix", 40);

    // Mid-gain British crunch for pop-punk power chords. No reverb on purpose (dry and tight).
    p = &bank[6]; Header(*p, "Boulevard");
    SetSlotBlock(*p, 0, kGate); SetSlotParam(*p, 0, "threshold", -62); SetSlotParam(*p, 0, "release", 80);
    SetSlotBlock(*p, 1, kBoost); SetSlotParam(*p, 1, "gain", 5); SetSlotParam(*p, 1, "tone", 6);
    SetSlotBlock(*p, 2, kAlbion);
    SetSlotParam(*p, 2, "drive", 6.5f); SetSlotParam(*p, 2, "bass", 4.5f); SetSlotParam(*p, 2, "middle", 7);
    SetSlotParam(*p, 2, "treble", 6); SetSlotParam(*p, 2, "presence", 6); SetSlotParam(*p, 2, "master", 6);
    SetSlotBlock(*p, 3, kCab); SetSlotParam(*p, 3, "cab", 2); SetSlotParam(*p, 3, "blend", 70);
    SetSlotParam(*p, 3, "low_cut", 90); SetSlotParam(*p, 3, "high_cut", 7500);

    // Same rig band-limited to a thin "radio" sound for the intro, with a gentle tremolo.
    p = &bank[7]; bank[7] = bank[6]; SetName(*p, "Boulevard intro");
    SetSlotParam(*p, 3, "low_cut", 300); SetSlotParam(*p, 3, "high_cut", 3000);
    SetSlotBlock(*p, 4, kTremolo); SetSlotParam(*p, 4, "rate", 4); SetSlotParam(*p, 4, "depth", 30);

    // For a bass guitar: compressed, warm valve bass into an 8x10, low cut opened right up.
    p = &bank[8]; Header(*p, "Bass DI");
    SetSlotBlock(*p, 0, kSqueeze); SetSlotParam(*p, 0, "sustain", 4); SetSlotParam(*p, 0, "attack", 15);
    SetSlotBlock(*p, 1, kTitan);
    SetSlotBlock(*p, 2, kCab); SetSlotParam(*p, 2, "cab", 6); SetSlotParam(*p, 2, "low_cut", 30);
    SetSlotParam(*p, 2, "high_cut", 5000);
}

bool IsInitPreset(const pa_preset_t& p)
{
    pa_preset_t init;
    MakeInitPreset(init);
    SanitizePreset(init);
    return memcmp(&init, &p, sizeof p) == 0;
}

void SanitizePreset(pa_preset_t& p)
{
    p.format = PA_PRESET_FORMAT;
    if (p.tempo_bpm_x10 < 300 || p.tempo_bpm_x10 > 3000) p.tempo_bpm_x10 = 1200;
    if (!(p.level_db == p.level_db) || p.level_db < -20.f || p.level_db > 6.f) p.level_db = 0.f;
    p.name[sizeof p.name - 1] = 0;
    memset(p.reserved, 0, sizeof p.reserved);
    for (auto& s : p.slots) {
        const BlockDesc* d = FindBlock(s.type_id);
        if (!d) { ClearSlot(s); continue; }
        s.enabled = s.enabled ? 1 : 0;
        s.reserved0 = 0;
        memset(s.reserved, 0, sizeof s.reserved);
        for (int i = 0; i < int(PA_MAX_PARAMS); i++)
            s.values[i] = i < d->paramCount ? ClampParam(d->params[i], s.values[i]) : 0.f;
    }
}

uint16_t ChainCpuCost(const pa_preset_t& p)
{
    unsigned sum = 0;
    for (const auto& s : p.slots) {
        const BlockDesc* d = FindBlock(s.type_id);
        if (d) sum += d->cpuCost;
    }
    return uint16_t(sum > 0xFFFF ? 0xFFFF : sum);
}

pa_status_t CheckChainLimits(const pa_preset_t& p)
{
    int amps = 0, cabs = 0;
    for (const auto& s : p.slots) {
        uint8_t c = BlockCategory(s.type_id);
        if (s.type_id && c == PA_CAT_AMP) amps++;
        if (s.type_id && c == PA_CAT_CAB) cabs++;
    }
    if (amps > 1 || cabs > 1) return PA_ERR_BAD_ARG;
    if (ChainCpuCost(p) > PA_CPU_BUDGET) return PA_ERR_CPU_LIMIT;
    return PA_OK;
}

uint16_t PresetAmpType(const pa_preset_t& p)
{
    for (const auto& s : p.slots)
        if (s.type_id && BlockCategory(s.type_id) == PA_CAT_AMP) return s.type_id;
    return 0;
}

} // namespace pa
