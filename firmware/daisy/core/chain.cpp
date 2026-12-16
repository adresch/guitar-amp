#include "chain.h"

namespace pa {

void Chain::SetFastArenas(void* const mem[kSlots], size_t bytes)
{
    for (int s = 0; s < kSlots; s++) slots_[s].arena.InitFast(mem[s], bytes);
}

void Chain::Init(float sr, void* const arenaMem[kSlots], size_t arenaBytes)
{
    sr_ = sr;
    fadeStep_ = 1.f / (0.005f * sr);   // 5 ms bypass crossfade
    for (int s = 0; s < kSlots; s++) {
        slots_[s] = Slot();
        slots_[s].arena.Init(arenaMem[s], arenaBytes);
    }
}

void Chain::Clear(int s)
{
    if (s < 0 || s >= kSlots) return;
    Slot& sl = slots_[s];
    if (sl.block) sl.block->~Block();
    sl.block = nullptr;
    sl.desc = nullptr;
    sl.enabled = false;
    sl.mix = 0.f;
    sl.arena.Reset();
}

bool Chain::Build(int s, uint16_t typeId, const float* values, bool enabled)
{
    Clear(s);
    if (typeId == kEmpty) return true;
    const BlockDesc* d = FindBlock(typeId);
    if (!d) return false;
    Slot& sl = slots_[s];
    sl.block = CreateBlock(typeId, sr_, sl.arena);
    if (!sl.block) { Clear(s); return false; }
    sl.desc = d;
    for (int p = 0; p < d->paramCount; p++) sl.block->SetParam(p, values ? values[p] : d->params[p].def);
    sl.block->Prepare();
    sl.enabled = enabled;
    sl.mix = enabled ? 1.f : 0.f;
    return true;
}

void Chain::Move(int from, int to)
{
    if (from < 0 || from >= kSlots || to < 0 || to >= kSlots || from == to) return;
    Slot tmp = slots_[from];
    if (from < to) for (int i = from; i < to; i++) slots_[i] = slots_[i + 1];
    else for (int i = from; i > to; i--) slots_[i] = slots_[i - 1];
    slots_[to] = tmp;
}

void Chain::SetEnabled(int s, bool on)
{
    if (s >= 0 && s < kSlots) slots_[s].enabled = on;
}

void Chain::SetParam(int s, int p, float v)
{
    if (s >= 0 && s < kSlots && slots_[s].block) slots_[s].block->SetParam(p, v);
}

bool Chain::HeavyParam(int s, int p) const
{
    return s >= 0 && s < kSlots && slots_[s].block && slots_[s].block->HeavyParam(p);
}

void Chain::Prepare(int s)
{
    if (s >= 0 && s < kSlots && slots_[s].block) slots_[s].block->Prepare();
}

void Chain::SnapBypass()
{
    for (auto& sl : slots_) sl.mix = sl.enabled ? 1.f : 0.f;
}

uint16_t Chain::TypeAt(int s) const
{
    return (s >= 0 && s < kSlots && slots_[s].desc) ? slots_[s].desc->typeId : 0;
}

void Chain::Process(float* l, float* r, size_t n)
{
    bool stereo = false, blewUp = false;
    for (auto& sl : slots_) {
        if (!sl.block) continue;
        const float target = sl.enabled ? 1.f : 0.f;
        if (sl.mix == 0.f && target == 0.f) continue;   // fully bypassed: costs nothing

        if (sl.desc->stereo && !stereo) {
            for (size_t i = 0; i < n; i++) r[i] = l[i];
            stereo = true;
        } else if (!sl.desc->stereo && stereo) {
            // A mono block after a stereo one sums to mono (documented in docs/daisy-firmware.md).
            for (size_t i = 0; i < n; i++) l[i] = 0.5f * (l[i] + r[i]);
            stereo = false;
        }

        const bool fading = sl.mix != 1.f || target != 1.f;
        if (fading) {
            for (size_t i = 0; i < n; i++) { dryL_[i] = l[i]; dryR_[i] = r[i]; }
        }
        const uint32_t c0 = cycles_ ? cycles_() : 0;
        sl.block->Process(l, stereo ? r : nullptr, n);
        if (cycles_) {
            const uint32_t c = cycles_() - c0;
            const int si = int(&sl - slots_);
            lastCyc_[si] = c;
            cycSum_[si] += c;   // read and cleared by TakeCycles (debug, races are harmless)
            if (c > cycMax_[si]) cycMax_[si] = c;
            cycN_[si]++;
        }
        if (!blewUp) {
            float sum = 0.f, dc = 0.f, sq = 0.f, pk = 0.f;
            for (size_t i = 0; i < n; i++) {
                float a = fabsf(l[i]);
                sum += a + (stereo ? fabsf(r[i]) : 0.f);
                dc += l[i];
                sq += l[i] * l[i];
                pk = a > pk ? a : pk;
            }
            const int s = int(&sl - slots_);
            if (!(sum < 1e6f)) { blowups_[s]++; blewUp = true; }
            else {   // debug level after this block (left channel), read by TakeSlotStats
                stDc_[s] += dc;
                stSq_[s] += sq;
                if (pk > stPk_[s]) stPk_[s] = pk;
                stN_[s] += uint32_t(n);
            }
        }
        if (fading) {
            float m = sl.mix;
            for (size_t i = 0; i < n; i++) {
                m += clampf(target - m, -fadeStep_, fadeStep_);
                l[i] = dryL_[i] + m * (l[i] - dryL_[i]);
                if (stereo) r[i] = dryR_[i] + m * (r[i] - dryR_[i]);
            }
            sl.mix = m;
        }
    }
    if (!stereo) for (size_t i = 0; i < n; i++) r[i] = l[i];
}

} // namespace pa
