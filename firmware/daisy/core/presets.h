// Preset helpers: Init preset, factory bank, validation (docs/protocol.md §3.4–3.5).
#pragma once
#include "../../common/pa_protocol.h"
#include "catalog.h"

namespace pa {

void ClearSlot(pa_slot_t& s);
// Sets a slot to a block with its default values. Returns false for an unknown type.
bool SetSlotBlock(pa_preset_t& p, int slot, uint16_t typeId, bool enabled = true);
// Sets one parameter by its catalog key. Returns false if the slot has no such parameter.
bool SetSlotParam(pa_preset_t& p, int slot, const char* key, float value);
void SetName(pa_preset_t& p, const char* name);

void MakeInitPreset(pa_preset_t& p);
void MakeFactoryBank(pa_preset_t bank[PA_PRESET_COUNT]);
bool IsInitPreset(const pa_preset_t& p);   // untouched Init slot (as saved: sanitized)

// Clamps every value to its range, empties unknown block types and fixes the header.
void SanitizePreset(pa_preset_t& p);
// Checks the chain limits: at most one amp, one cab, total CPU <= budget.
pa_status_t CheckChainLimits(const pa_preset_t& p);
uint16_t ChainCpuCost(const pa_preset_t& p);
uint16_t PresetAmpType(const pa_preset_t& p);   // first amp block, 0 if none

float ClampParam(const ParamDesc& d, float v);

} // namespace pa
