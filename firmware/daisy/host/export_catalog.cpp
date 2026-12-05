// Writes the firmware's block catalog and factory presets as JSON, for the app's built-in
// simulator (app/assets/firmware_catalog.json). Run `make export` after changing catalog.cpp
// or presets.cpp so the simulator always matches the real firmware.
#include <cstdio>
#include <string>
#include "../core/catalog.h"
#include "../core/presets.h"

using namespace pa;

static std::string Esc(const char* s)
{
    std::string o;
    for (; s && *s; s++) {
        if (*s == '"' || *s == '\\') o += '\\';
        o += *s;
    }
    return o;
}

int main(int argc, char** argv)
{
    FILE* f = argc > 1 ? fopen(argv[1], "w") : stdout;
    if (!f) return 1;
    fprintf(f, "{\n  \"catalogHash\": %u,\n  \"blocks\": [\n", CatalogHash());
    for (size_t i = 0; i < CatalogCount(); i++) {
        const BlockDesc& d = CatalogAt(i);
        fprintf(f, "    {\"typeId\": %u, \"key\": \"%s\", \"name\": \"%s\", \"cpuCost\": %u, \"stereo\": %s, \"params\": [",
                d.typeId, Esc(d.key).c_str(), Esc(d.name).c_str(), d.cpuCost, d.stereo ? "true" : "false");
        for (int k = 0; k < d.paramCount; k++) {
            const ParamDesc& p = d.params[k];
            fprintf(f, "%s\n      {\"key\": \"%s\", \"name\": \"%s\", \"unit\": %u, \"curve\": %u, \"flags\": %u, "
                       "\"min\": %g, \"max\": %g, \"def\": %g, \"enum\": [",
                    k ? "," : "", Esc(p.key).c_str(), Esc(p.name).c_str(), p.unit, p.curve, p.flags, p.min, p.max, p.def);
            for (int e = 0; e < p.enumCount; e++) fprintf(f, "%s\"%s\"", e ? ", " : "", Esc(p.enumLabels[e]).c_str());
            fprintf(f, "]}");
        }
        fprintf(f, "]}%s\n", i + 1 < CatalogCount() ? "," : "");
    }
    fprintf(f, "  ],\n  \"presets\": [\n");
    static pa_preset_t bank[PA_PRESET_COUNT];
    MakeFactoryBank(bank);
    for (unsigned i = 0; i < PA_PRESET_COUNT; i++) {
        const pa_preset_t& p = bank[i];
        fprintf(f, "    {\"name\": \"%s\", \"levelDb\": %g, \"tempo\": %g, \"slots\": [", Esc(p.name).c_str(), p.level_db,
                p.tempo_bpm_x10 / 10.0);
        for (unsigned s = 0; s < PA_SLOT_COUNT; s++) {
            const pa_slot_t& sl = p.slots[s];
            const BlockDesc* d = FindBlock(sl.type_id);
            fprintf(f, "%s{\"typeId\": %u, \"enabled\": %s, \"values\": [", s ? ", " : "", sl.type_id, sl.enabled ? "true" : "false");
            for (int k = 0; d && k < d->paramCount; k++) fprintf(f, "%s%g", k ? ", " : "", sl.values[k]);
            fprintf(f, "]}");
        }
        fprintf(f, "]}%s\n", i + 1 < PA_PRESET_COUNT ? "," : "");
    }
    fprintf(f, "  ]\n}\n");
    if (f != stdout) fclose(f);
    return 0;
}
