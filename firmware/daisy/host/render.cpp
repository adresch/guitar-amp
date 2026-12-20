// Renders every factory preset to a WAV file so you can listen to the DSP on a computer,
// checks the output for NaN/overload, and times each block type.
//
//   ./render <out_dir> [input.wav]     (input: mono or stereo, 16/24-bit PCM or 32-bit float, 48 kHz)
// Without an input file a synthetic guitar riff (Karplus-Strong) is used.
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include "../core/engine.h"

using namespace pa;
static const float kSr = 48000.f;

static std::vector<float> SynthRiff()
{
    // E2 power chords, a few single notes, a ringing chord; plucks summed like a DI signal.
    struct Note { float t, hz, len; };
    std::vector<Note> notes;
    float t = 0.1f;
    const float riff[] = {82.41f, 82.41f, 110.f, 82.41f, 98.f, 82.41f, 123.47f, 110.f};
    for (int rep = 0; rep < 2; rep++)
        for (float hz : riff) { notes.push_back({t, hz, 0.25f}); notes.push_back({t, hz * 1.5f, 0.25f}); t += 0.25f; }
    const float lead[] = {329.63f, 392.f, 440.f, 493.88f, 440.f, 392.f};
    for (float hz : lead) { notes.push_back({t, hz, 0.3f}); t += 0.3f; }
    for (float hz : {82.41f, 123.47f, 164.81f, 207.65f, 246.94f, 329.63f}) notes.push_back({t + 0.02f * hz / 82.f, hz, 2.5f});
    std::vector<float> out(size_t((t + 3.f) * kSr), 0.f);
    srand(3);
    for (auto& n : notes) {
        int period = int(kSr / n.hz);
        std::vector<float> ks(period);
        for (auto& v : ks) v = (rand() / float(RAND_MAX) * 2.f - 1.f);
        size_t start = size_t(n.t * kSr), len = size_t(n.len * kSr);
        int idx = 0;
        for (size_t i = 0; i < len && start + i < out.size(); i++) {
            int nx = (idx + 1) % period;
            float y = ks[idx];
            ks[idx] = 0.996f * 0.5f * (ks[idx] + ks[nx]);
            idx = nx;
            float env = i > len - 600 ? float(len - i) / 600.f : 1.f;   // palm-mute style release
            out[start + i] += 0.12f * y * env;
        }
    }
    return out;
}

static bool ReadWav(const char* path, std::vector<float>& out)
{
    FILE* f = fopen(path, "rb");
    if (!f) return false;
    std::vector<uint8_t> d;
    uint8_t buf[65536]; size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) d.insert(d.end(), buf, buf + n);
    fclose(f);
    if (d.size() < 44 || memcmp(d.data(), "RIFF", 4) || memcmp(d.data() + 8, "WAVE", 4)) return false;
    size_t p = 12; int fmt = 0, ch = 0, bits = 0;
    while (p + 8 <= d.size()) {
        uint32_t sz; memcpy(&sz, &d[p + 4], 4);
        if (!memcmp(&d[p], "fmt ", 4)) { fmt = d[p + 8] | d[p + 9] << 8; ch = d[p + 10]; bits = d[p + 22]; }
        if (!memcmp(&d[p], "data", 4)) {
            size_t bps = size_t(bits / 8), frames = sz / (bps * ch);
            for (size_t i = 0; i < frames; i++) {
                const uint8_t* s = &d[p + 8 + i * bps * ch];
                float v = 0.f;
                if (fmt == 3 && bits == 32) memcpy(&v, s, 4);
                else if (bits == 16) v = int16_t(s[0] | s[1] << 8) / 32768.f;
                else if (bits == 24) v = float(int32_t(uint32_t(s[0] << 8 | s[1] << 16 | s[2] << 24)) >> 8) / 8388608.f;
                out.push_back(v);
            }
            return !out.empty();
        }
        p += 8 + sz + (sz & 1);
    }
    return false;
}

static void WriteWav(const std::string& path, const std::vector<float>& l, const std::vector<float>& r)
{
    FILE* f = fopen(path.c_str(), "wb");
    if (!f) { printf("cannot write %s\n", path.c_str()); return; }
    uint32_t frames = uint32_t(l.size()), data = frames * 8, riff = 36 + data, sr = 48000, br = sr * 8;
    uint16_t fmt = 3, ch = 2, align = 8, bits = 32; uint32_t fmtLen = 16;
    fwrite("RIFF", 1, 4, f); fwrite(&riff, 4, 1, f); fwrite("WAVEfmt ", 1, 8, f); fwrite(&fmtLen, 4, 1, f);
    fwrite(&fmt, 2, 1, f); fwrite(&ch, 2, 1, f); fwrite(&sr, 4, 1, f); fwrite(&br, 4, 1, f);
    fwrite(&align, 2, 1, f); fwrite(&bits, 2, 1, f); fwrite("data", 1, 4, f); fwrite(&data, 4, 1, f);
    for (uint32_t i = 0; i < frames; i++) { fwrite(&l[i], 4, 1, f); fwrite(&r[i], 4, 1, f); }
    fclose(f);
}

int main(int argc, char** argv)
{
    if (argc < 2) { printf("usage: %s <out_dir> [input.wav]\n", argv[0]); return 2; }
    std::string dir = argv[1];
    std::vector<float> in;
    if (argc > 2 && !ReadWav(argv[2], in)) { printf("could not read %s\n", argv[2]); return 2; }
    if (in.empty()) in = SynthRiff();

    std::vector<void*> mem;
    for (int s = 0; s < kSlots; s++) mem.push_back(malloc(1u << 20));
    Engine::Config cfg;
    cfg.arenas = mem.data();
    cfg.arenaBytes = 1u << 20;
    Engine e;
    e.Init(cfg);
    e.SetMasterKnob(1.f);

    std::vector<float> dry(in);
    WriteWav(dir + "/00_dry_input.wav", dry, dry);
    int bad = 0;
    printf("%-18s %8s %8s %10s\n", "preset", "peak dB", "rms dB", "x realtime");
    for (int p = 0; p < int(PA_PRESET_COUNT); p++) {
        if (strcmp(e.Stored(p).name, "Init") == 0) continue;   // render the named factory presets
        e.LoadPreset(p);
        std::vector<float> L(in.size()), R(in.size());
        auto t0 = std::chrono::steady_clock::now();
        for (size_t i = 0; i + 48 <= in.size(); i += 48) e.ProcessAudio(&in[i], &L[i], &R[i], 48);
        double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        double peak = 0, sum = 0; bool nan = false;
        for (size_t i = 0; i < L.size(); i++) {
            if (!std::isfinite(L[i]) || !std::isfinite(R[i])) nan = true;
            peak = std::max(peak, double(std::max(fabsf(L[i]), fabsf(R[i]))));
            sum += 0.5 * (L[i] * L[i] + R[i] * R[i]);
        }
        double rms = sqrt(sum / L.size());
        char name[64];
        snprintf(name, sizeof name, "%02d_%s.wav", p + 1, e.Stored(p).name);
        for (char* c = name; *c; c++) if (*c == ' ') *c = '_';
        WriteWav(dir + "/" + name, L, R);
        printf("%-18s %8.1f %8.1f %10.0f%s\n", e.Stored(p).name, 20 * log10(peak + 1e-12), 20 * log10(rms + 1e-12),
               (in.size() / kSr) / secs, nan ? "  NaN!" : "");
        if (nan || peak < 1e-4) bad++;
    }

    // Per-block timing on this computer: only the relative numbers mean anything for the Daisy.
    printf("\n%-16s %12s\n", "block", "ns / sample");
    std::vector<float> l(48), r(48);
    for (size_t i = 0; i < CatalogCount(); i++) {
        const BlockDesc& d = CatalogAt(i);
        Arena a; a.Init(mem[0], 1u << 20);
        Block* b = CreateBlock(d.typeId, kSr, a);
        if (!b) { printf("%-16s could not be created\n", d.key); bad++; continue; }
        for (int k = 0; k < d.paramCount; k++) b->SetParam(k, d.params[k].def);
        const int blocks = 20000;
        auto t0 = std::chrono::steady_clock::now();
        for (int k = 0; k < blocks; k++) {
            for (int j = 0; j < 48; j++) { l[j] = in[(k * 48 + j) % in.size()]; r[j] = l[j]; }
            b->Process(l.data(), d.stereo ? r.data() : nullptr, 48);
        }
        double ns = std::chrono::duration<double, std::nano>(std::chrono::steady_clock::now() - t0).count() / (blocks * 48.0);
        printf("%-16s %12.1f\n", d.key, ns);
        b->~Block();
    }
    for (void* m : mem) free(m);
    printf(bad ? "\n%d problems\n" : "\nrendered OK\n", bad);
    return bad != 0;
}
