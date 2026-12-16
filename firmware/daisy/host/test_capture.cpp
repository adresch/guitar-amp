// Host tests for neural captures (core/capture.cpp): file checks, accuracy against
// NeuralAmpModelerCore's own output, the fast-memory pool, and the engine's capture switching.
// Test data comes from nam-a2-engine (third_party): its example A2-Lite model with golden output
// computed by NeuralAmpModelerCore, and TONE3000's demo captures.
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include "../core/block.h"
#include "../core/capture.h"
#include "../core/catalog.h"
#include "../core/engine.h"

using namespace pa;

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static const std::string kNam = "../../third_party/nam-a2-engine/";

static std::vector<uint8_t> ReadFile(const std::string& path)
{
    std::vector<uint8_t> d;
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) { printf("missing test file %s\n", path.c_str()); return d; }
    fseek(f, 0, SEEK_END);
    d.resize(size_t(ftell(f)));
    fseek(f, 0, SEEK_SET);
    if (fread(d.data(), 1, d.size(), f) != d.size()) d.clear();
    fclose(f);
    return d;
}

static std::vector<float> ReadRaw(const std::string& path)
{
    std::vector<uint8_t> b = ReadFile(path);
    std::vector<float> x(b.size() / 4);
    memcpy(x.data(), b.data(), x.size() * 4);
    return x;
}

// The capture "file system" the blocks look files up in.
static std::vector<uint8_t> gFiles[4];
// Real file IDs are 24-bit CRCs: an odd one above 2^23 must survive the float parameter exactly.
static constexpr uint32_t kBigOddId = 0x848a07;

static const uint8_t* Lookup(uint32_t id, size_t* size)
{
    if (id == kBigOddId) id = 1;
    if (id < 1 || id > 4 || gFiles[id - 1].empty()) return nullptr;
    *size = gFiles[id - 1].size();
    return gFiles[id - 1].data();
}

// Error-to-signal ratio in dB.
static double EsrDb(const float* y, const float* ref, size_t n)
{
    double err = 0, sig = 0;
    for (size_t i = 0; i < n; i++) {
        const double e = double(y[i]) - double(ref[i]);
        err += e * e;
        sig += double(ref[i]) * double(ref[i]);
    }
    return 10.0 * log10(err / sig);
}

static std::vector<float> RunBlock(Block* b, const std::vector<float>& x, size_t block)
{
    std::vector<float> y = x;
    for (size_t i = 0; i < y.size(); i += block) b->Process(y.data() + i, nullptr, std::min(block, y.size() - i));
    return y;
}

int main()
{
    const std::vector<uint8_t> lite = ReadFile(kNam + "weights/a2lite.namb");
    const std::vector<uint8_t> full = ReadFile(kNam + "weights/a2full.namb");
    const std::vector<float> di = ReadRaw(kNam + "test/golden_input.raw");
    const std::vector<float> golden = ReadRaw(kNam + "test/golden_a2lite_output.raw");
    CHECK(lite.size() == 7980 && !full.empty() && di.size() == 96000 && golden.size() == 96000);

    // ---- file checks
    {
        CaptureInfo info;
        CHECK(CaptureParse(lite.data(), lite.size(), &info));
        CHECK(info.weightCount == 1871 && info.weights != nullptr);
        CHECK(!CaptureParse(full.data(), full.size(), nullptr));   // A2-Full: too heavy, refused
        CHECK(!CaptureParse(nullptr, 0, nullptr));
        CHECK(!CaptureParse(lite.data(), 100, nullptr));            // truncated
        std::vector<uint8_t> bad = lite;
        bad[4000] ^= 0x40;                                           // a flipped bit in the weights
        CHECK(!CaptureParse(bad.data(), bad.size(), nullptr));
        const char* demos[] = {"5153", "ac10", "ampeg", "deluxe", "dumble", "jc", "jcm"};
        for (const char* d : demos) {
            std::vector<uint8_t> f = ReadFile(kNam + "test/captures/" + d + "-a2lite.namb");
            CaptureInfo ci;
            CHECK(CaptureParse(f.data(), f.size(), &ci));
            CHECK(ci.hasLoudness && ci.loudnessDb < 0.f && ci.loudnessDb > -60.f);
        }
    }

    // ---- accuracy: the Capture block against NeuralAmpModelerCore, through the slot's arena
    gFiles[0] = lite;
    SetCaptureSource(Lookup);
    std::vector<uint8_t> arenaMem(1u << 20);
    CaptureInfo liteInfo;
    CaptureParse(lite.data(), lite.size(), &liteInfo);
    const float norm = liteInfo.hasLoudness ? powf(10.f, (-18.f - liteInfo.loudnessDb) / 20.f) : 1.f;
    std::vector<float> expect(golden.size());
    for (size_t i = 0; i < golden.size(); i++) expect[i] = golden[i] * norm;
    for (size_t block : {size_t(48), size_t(17), size_t(256)}) {
        Arena a;
        a.Init(arenaMem.data(), arenaMem.size());
        Block* b = CreateBlock(kCapture, 48000.f, a);
        CHECK(b != nullptr);
        if (!b) continue;
        CHECK(b->HeavyParam(0) && !b->HeavyParam(1));
        b->SetParam(0, 1.f);
        b->SetParam(1, 0.f);
        b->SetParam(2, 0.f);
        b->Prepare();
        const std::vector<float> y = RunBlock(b, di, block);
        const double esr = EsrDb(y.data(), expect.data(), y.size());
        printf("  capture vs NeuralAmpModelerCore, %zu-sample blocks: ESR %.1f dB\n", block, esr);
        CHECK(esr < -100.0);
        b->~Block();
    }

    // ---- the fast pool (ITCM + AXI SRAM on the Daisy) gives the same output
    {
        std::vector<uint8_t> hot(CaptureHotBytes()), state(CaptureStateBytes());
        SetCapturePool(hot.data(), hot.size(), state.data(), state.size());
        Arena a;
        a.Init(arenaMem.data(), arenaMem.size());
        const size_t before = a.used;
        Block* b = CreateBlock(kCapture, 48000.f, a);
        CHECK(b && a.used - before < 1024);   // only the block object came from the arena
        b->SetParam(0, 1.f);
        b->Prepare();
        const std::vector<float> y = RunBlock(b, di, 48);
        CHECK(EsrDb(y.data(), expect.data(), y.size()) < -100.0);
        // A second Capture takes the pool over; the first one stops using it on its next Prepare.
        Arena a2;
        std::vector<uint8_t> m2(1u << 16);
        a2.Init(m2.data(), m2.size());
        Block* b2 = CreateBlock(kCapture, 48000.f, a2);
        CHECK(b2 != nullptr);
        b->Prepare();
        std::vector<float> dry(48, 0.25f), out = dry;
        b->Process(out.data(), nullptr, 48);
        CHECK(out[0] == 0.25f);   // not loaded: passes through at its level (0 dB)
        b2->~Block();
        b->~Block();
        SetCapturePool(nullptr, 0, nullptr, 0);
    }

    // ---- missing or unusable file: passes through at its level
    {
        gFiles[1] = full;   // id 2: an A2-Full file
        Arena a;
        a.Init(arenaMem.data(), arenaMem.size());
        Block* b = CreateBlock(kCapture, 48000.f, a);
        for (float id : {0.f, 2.f, 3.f}) {
            b->SetParam(0, id);
            b->SetParam(2, -6.f);
            b->Prepare();
            std::vector<float> x(48, 0.5f);
            b->Process(x.data(), nullptr, 48);
            CHECK(fabsf(x[0] - 0.5f * powf(10.f, -6.f / 20.f)) < 1e-6f);
        }
        b->~Block();
    }

    // ---- 24-bit file IDs above 2^23 (odd ones used to be rounded up by one, so never found)
    {
        const BlockDesc* d = FindBlock(kCapture);
        for (uint32_t id : {kBigOddId, 0x800001u, 0xFFFFFFu, 0x7FFFFFu})
            CHECK(uint32_t(ClampParam(d->params[0], float(id))) == id);
        Arena a;
        a.Init(arenaMem.data(), arenaMem.size());
        Block* b = CreateBlock(kCapture, 48000.f, a);
        b->SetParam(0, ClampParam(d->params[0], float(kBigOddId)));
        b->Prepare();
        CHECK(CaptureLastLoad() == 1);
        b->~Block();
    }

    // ---- through the engine: swap the amp for a Capture, pick a capture, files change
    {
        std::vector<void*> mem;
        for (int s = 0; s < kSlots; s++) mem.push_back(calloc(1, 1u << 20));
        Engine engine;
        Engine::Config cfg;
        cfg.arenas = mem.data();
        cfg.arenaBytes = 1u << 20;
        engine.Init(cfg);
        int ampSlot = -1;
        for (int s = 0; s < kSlots; s++)
            if (BlockCategory(engine.Edit().slots[s].type_id) == 3) ampSlot = s;
        CHECK(ampSlot >= 0);
        CHECK(engine.SetBlock(ampSlot, kCapture) == PA_OK);
        auto rms = [&](float hz) {
            float in[48], l[48], r[48], ph = 0.f;
            double sq = 0;
            bool finite = true;
            for (int b = 0; b < 1500; b++) {   // 1 s to settle (compressor, reverb), then 0.5 s measured
                for (int i = 0; i < 48; i++) { in[i] = 0.2f * sinf(ph); ph += 6.2831853f * hz / 48000.f; }
                engine.ProcessAudio(in, l, r, 48);
                if (b < 1000) continue;
                for (int i = 0; i < 48; i++) { sq += double(l[i]) * l[i]; finite = finite && std::isfinite(l[i]); }
            }
            return finite ? sqrt(sq / (500.0 * 48.0)) : -1.0;
        };
        const double dryRms = rms(220.f);   // no capture chosen yet: passes through
        float applied = 0.f;
        gFiles[2] = ReadFile(kNam + "test/captures/jcm-a2lite.namb");   // id 3
        CHECK(engine.SetParam(ampSlot, 0, 3.f, &applied) == PA_OK && applied == 3.f);
        const double capRms = rms(220.f);
        printf("  engine: dry %.4f, with the JCM capture %.4f RMS\n", dryRms, capRms);
        CHECK(capRms > 0.0 && fabs(capRms - dryRms) > 0.1 * dryRms);
        gFiles[2].clear();                  // the file is deleted
        engine.FilesChanged();
        CHECK(fabs(rms(220.f) - dryRms) < 0.02 * dryRms);
        gFiles[2] = ReadFile(kNam + "test/captures/jcm-a2lite.namb");   // uploaded again
        engine.FilesChanged();
        CHECK(fabs(rms(220.f) - capRms) < 0.02 * capRms);
        for (void* m : mem) free(m);
    }

    printf("%s %d capture checks%s\n", fails ? "FAILED:" : "all", checks, fails ? "" : " passed");
    return fails ? 1 : 0;
}
