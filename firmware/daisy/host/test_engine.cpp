// Host tests: drive the Daisy engine through the protocol exactly as the app/ESP32 will.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include "../core/cobs_link.h"
#include "../core/engine.h"
#include "../core/protocol_server.h"
#include "../core/fw_update.h"
#include "../core/sha256.h"

using namespace pa;

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

struct MemStorage : Storage {
    bool has = false;
    PersistImage img;
    int saves = 0;
    bool Load(PersistImage& o) override { if (!has) return false; o = img; return true; }
    bool Save(const PersistImage& i) override { img = i; has = true; saves++; return true; }
};

// QSPI stand-in: 4 KB erase to 0xFF, writes can only clear bits (as on the real flash).
struct MemFlash : Flash {
    std::vector<uint8_t> m = std::vector<uint8_t>(0x200000, 0xFF);
    int erases = 0, failWritesAt = -1;
    const uint8_t* Map(uint32_t o) override { return m.data() + o; }
    bool EraseSector(uint32_t o) override { if (o % 4096) return false; memset(&m[o], 0xFF, 4096); erases++; return true; }
    bool Write(uint32_t o, const uint8_t* d, size_t n) override
    {
        if (failWritesAt >= 0 && o <= uint32_t(failWritesAt) && uint32_t(failWritesAt) < o + n) return false;
        for (size_t i = 0; i < n; i++) m[o + i] &= d[i];
        return true;
    }
};

struct Capture {
    std::vector<std::vector<uint8_t>> frames;
    static void Fn(void* ctx, const uint8_t* f, size_t n) { static_cast<Capture*>(ctx)->frames.emplace_back(f, f + n); }
    void Clear() { frames.clear(); }
    // first frame of a given type (decoded); returns false if none
    bool Find(uint8_t type, pa_frame_t& out) const
    {
        for (auto& f : frames)
            if (pa_frame_parse(f.data(), f.size(), &out) == PA_OK && out.type == type) return true;
        return false;
    }
    int Count(uint8_t type) const
    {
        int c = 0; pa_frame_t f;
        for (auto& fr : frames) if (pa_frame_parse(fr.data(), fr.size(), &f) == PA_OK && f.type == type) c++;
        return c;
    }
};

struct Rig {
    std::vector<void*> mem;
    Engine engine;
    ProtocolServer server;
    Capture app, other;   // transport 0 = BLE via ESP32, transport 1 = USB
    int tApp = -1, tOther = -1;
    uint8_t seq = 0;
    explicit Rig(Storage* st, bool captureTransports = true)
    {
        for (int s = 0; s < kSlots; s++) mem.push_back(malloc(1u << 20));
        Engine::Config cfg;
        cfg.arenas = mem.data();
        cfg.arenaBytes = 1u << 20;
        cfg.storage = st;
        engine.Init(cfg);
        DeviceInfo info;
        strcpy(info.serial, "TEST0001");
        server.Init(&engine, info);
        if (!captureTransports) return;
        tApp = server.AddTransport(&Capture::Fn, &app);
        tOther = server.AddTransport(&Capture::Fn, &other);
    }
    ~Rig() { for (void* m : mem) free(m); }
    void Req(uint8_t type, const std::vector<uint8_t>& payload = {})
    {
        app.Clear(); other.Clear();
        if (++seq == 0) seq = 1;
        uint8_t fr[PA_MAX_FRAME];
        size_t n = pa_frame_build(fr, sizeof fr, type, seq, payload.data(), uint16_t(payload.size()));
        server.OnFrame(tApp, fr, n);
    }
    int AckStatus()
    {
        pa_frame_t f;
        if (!app.Find(PA_ACK, f)) return -1;
        return f.payload[0];
    }
    void Audio(float seconds, float hz = 0.f)
    {
        float in[48], l[48], r[48];
        static float ph = 0.f;
        int blocks = int(seconds * 1000.f);
        for (int b = 0; b < blocks; b++) {
            for (int i = 0; i < 48; i++) {
                in[i] = hz > 0.f ? 0.3f * sinf(ph) : 0.f;
                ph += kTwoPi * hz / 48000.f;
                if (ph > kTwoPi) ph -= kTwoPi;
            }
            engine.ProcessAudio(in, l, r, 48);
        }
    }
};

static std::vector<uint8_t> F32(float v) { std::vector<uint8_t> b(4); memcpy(b.data(), &v, 4); return b; }
static std::vector<uint8_t> Cat(std::vector<uint8_t> a, const std::vector<uint8_t>& b) { a.insert(a.end(), b.begin(), b.end()); return a; }

int main()
{
    setvbuf(stdout, nullptr, _IONBF, 0);
    MemStorage storage;
    {
        Rig rig(&storage);

        // ---- HELLO
        rig.Req(PA_HELLO, {1, 0, 1});
        pa_frame_t f;
        CHECK(rig.app.Find(PA_HELLO_RESP, f));
        pa_hello_resp_t h; memcpy(&h, f.payload, sizeof h);
        CHECK(h.proto_major == 1 && h.preset_count == 64 && h.slot_count == 8);
        CHECK(h.catalog_hash == CatalogHash());
        CHECK(rig.app.Find(PA_STATUS, f));
        pa_status_msg_t stt; memcpy(&stt, f.payload, sizeof stt);
        CHECK(stt.battery_pct == PA_BATTERY_NONE && stt.minutes_left == PA_MINUTES_NONE);

        // ---- catalog: every entry decodes, keys unique, fits one frame
        std::vector<std::string> keys;
        for (uint16_t i = 0; i < CatalogCount(); i++) {
            rig.Req(PA_GET_CATALOG, {uint8_t(i), uint8_t(i >> 8)});
            CHECK(rig.app.Find(PA_CATALOG_ENTRY, f));
            uint16_t count = uint16_t(f.payload[0] | f.payload[1] << 8);
            CHECK(count == CatalogCount());
            char key[25] = {}; memcpy(key, f.payload + 6, 24);
            for (auto& k : keys) CHECK(k != key);
            keys.push_back(key);
            uint8_t pc = f.payload[6 + 24 + 20 + 3];
            size_t expect = 6 + 24 + 20 + 2 + 1 + 1;
            const BlockDesc& d = CatalogAt(i);
            for (int k = 0; k < pc; k++) expect += 48 + 12 * d.params[k].enumCount;
            CHECK(f.len == expect);
        }
        rig.Req(PA_GET_CATALOG, {200, 0});
        CHECK(rig.AckStatus() == PA_ERR_NOT_FOUND);

        // ---- preset list + edit buffer
        rig.Req(PA_GET_PRESET_LIST, {0, 16});
        CHECK(rig.app.Find(PA_PRESET_LIST, f));
        CHECK(f.payload[1] == 16 && f.len == 2 + 16 * 27);
        CHECK(strncmp(reinterpret_cast<const char*>(f.payload + 2), "Sunday clean", 24) == 0);
        CHECK((f.payload[2 + 24] | f.payload[2 + 25] << 8) == kRanchero);
        rig.Req(PA_GET_PRESET, {255});
        CHECK(rig.app.Find(PA_PRESET_DATA, f));
        pa_preset_data_t pd; memcpy(&pd, f.payload, sizeof pd);
        pa_preset_t pdp; memcpy(&pdp, pd.preset, sizeof pdp);
        CHECK(pd.index == 0 && pd.dirty == 0 && pdp.slots[2].type_id == kRanchero);   // Gate, Squeeze, Ranchero, Cab

        // ---- SET_PARAM: clamped, no reply, echoed to the other transport
        pa_set_param_t sp = {1, 0, 99.f};
        std::vector<uint8_t> spb(sizeof sp); memcpy(spb.data(), &sp, sizeof sp);
        rig.Req(PA_SET_PARAM, spb);
        CHECK(rig.app.frames.empty());
        CHECK(rig.other.Find(PA_PARAM_CHANGED, f));
        pa_param_changed_t pc; memcpy(&pc, f.payload, sizeof pc);
        CHECK(pc.slot == 1 && pc.param == 0 && pc.value == 10.f && pc.source == 1);
        CHECK(rig.engine.Edit().slots[1].values[0] == 10.f && rig.engine.Dirty());

        // ---- chain limits and editing
        rig.Req(PA_SET_BLOCK, {5, uint8_t(kAlbion & 0xFF), uint8_t(kAlbion >> 8)});
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // second amp refused
        rig.Req(PA_SET_BLOCK, {5, uint8_t(kCab & 0xFF), uint8_t(kCab >> 8)});
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // second cab refused
        rig.Req(PA_SET_BLOCK, {5, 0x99, 0x09});
        CHECK(rig.AckStatus() == PA_ERR_NOT_FOUND);
        rig.Req(PA_SET_BLOCK, {5, uint8_t(kDigitalDelay & 0xFF), uint8_t(kDigitalDelay >> 8)});
        CHECK(rig.AckStatus() == PA_OK);
        CHECK(rig.other.Find(PA_CHAIN_CHANGED, f));
        CHECK(rig.engine.Edit().slots[5].type_id == kDigitalDelay);
        rig.Req(PA_MOVE_BLOCK, {5, 0});                                  // delay to the front
        CHECK(rig.AckStatus() == PA_OK);
        CHECK(rig.engine.Edit().slots[0].type_id == kDigitalDelay && rig.engine.Edit().slots[3].type_id == kRanchero);
        rig.Req(PA_SET_BLOCK_ENABLED, {0, 0});
        CHECK(rig.AckStatus() == PA_OK && rig.engine.Edit().slots[0].enabled == 0);
        rig.Req(PA_SET_BLOCK_ENABLED, {7, 1});
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // empty slot
        rig.Audio(0.2f, 196.f);                                          // process with the edited chain

        // ---- CPU budget check (synthetic preset)
        // Costs are the measured ones from the catalog, so this follows them if they're re-measured.
        const int amp = FindBlock(kRanchero)->cpuCost, cab = FindBlock(kCab)->cpuCost, hall = FindBlock(kHall)->cpuCost;
        const int fit = (int(PA_CPU_BUDGET) - amp - cab) / hall;         // halls that fit next to amp + cab
        CHECK(fit >= 1 && fit < 6);
        pa_preset_t heavy; MakeInitPreset(heavy);                        // Ranchero + cab
        for (int s = 2; s < 2 + fit; s++) SetSlotBlock(heavy, s, kHall);
        CHECK(CheckChainLimits(heavy) == PA_OK);
        CHECK(ChainCpuCost(heavy) == amp + cab + fit * hall);
        SetSlotBlock(heavy, 2 + fit, kHall);                             // one more is over the budget
        CHECK(CheckChainLimits(heavy) == PA_ERR_CPU_LIMIT);

        // ---- save to 10, load another, persistence
        rig.Req(PA_SET_PRESET_FIELD, Cat({3}, std::vector<uint8_t>(24, 0)));
        CHECK(rig.AckStatus() == PA_OK);
        std::vector<uint8_t> nm(25, 0); nm[0] = 3; memcpy(nm.data() + 1, "My edit", 7);
        rig.Req(PA_SET_PRESET_FIELD, nm);
        rig.Req(PA_SAVE_PRESET, {10, 0});
        CHECK(rig.AckStatus() == PA_OK);
        CHECK(rig.app.Find(PA_PRESET_CHANGED, f) && f.payload[0] == 10 && f.payload[1] == 0);
        pa_preset_t saved = rig.engine.Stored(10);
        CHECK(strcmp(saved.name, "My edit") == 0 && saved.slots[0].type_id == kDigitalDelay);
        rig.Req(PA_LOAD_PRESET, {3});
        CHECK(rig.AckStatus() == PA_OK && rig.engine.Current() == 3 && !rig.engine.Dirty());
        CHECK(rig.engine.Edit().slots[2].type_id == kObsidian);
        rig.Req(PA_LOAD_PRESET, {64});
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);
        rig.Req(PA_SET_GLOBAL, Cat({PA_G_TUNER_REF}, F32(442.f)));
        CHECK(rig.AckStatus() == PA_OK);
        rig.Req(PA_SET_GLOBAL, Cat({PA_G_LINE_OUT}, F32(1.f)));
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // Proto 1 has no line out
        rig.Req(PA_GET_GLOBALS);
        CHECK(rig.app.Find(PA_GLOBALS, f));
        bool found442 = false;
        for (int k = 0; k < f.payload[0]; k++) {
            float v; memcpy(&v, f.payload + 1 + k * 5 + 1, 4);
            CHECK(f.payload[1 + k * 5] != PA_G_LINE_OUT);
            if (f.payload[1 + k * 5] == PA_G_TUNER_REF && v == 442.f) found442 = true;
        }
        CHECK(found442);
        rig.engine.Tick(100);
        CHECK(storage.saves == 0);                                       // debounced
        rig.engine.Tick(5000);
        rig.engine.Tick(7000);
        CHECK(storage.saves == 1);

        // ---- preset move keeps the current preset selected
        rig.Req(PA_MOVE_PRESET, {3, 20});
        CHECK(rig.AckStatus() == PA_OK && rig.engine.Current() == 20);
        CHECK(strcmp(rig.engine.Stored(20).name, "Drop C rhythm") == 0);
        rig.Req(PA_MOVE_PRESET, {20, 3});

        // ---- tuner (442 Hz reference set above)
        rig.Req(PA_SET_GLOBAL, Cat({PA_G_TUNER_REF}, F32(440.f)));
        rig.Req(PA_TUNER, {1});
        CHECK(rig.AckStatus() == PA_OK);
        struct { float hz; int note, oct; } notes[] = {{110.f, 9, 2}, {82.41f, 4, 2}, {329.63f, 4, 4}, {65.41f, 0, 2}};
        for (auto& nt : notes) {
            rig.Audio(0.3f, nt.hz);
            pa_tuner_data_t td = {};
            bool got = false;
            for (int k = 0; k < 4 && !got; k++) {
                rig.Audio(0.06f, nt.hz);
                rig.app.Clear();
                rig.server.Poll(100000 + k * 100);
                if (rig.app.Find(PA_TUNER_DATA, f)) { memcpy(&td, f.payload, sizeof td); got = true; }
            }
            CHECK(got);
            printf("  tuner %.2f Hz -> note %d oct %d %+d cents (%.2f Hz)\n", nt.hz, td.note, td.octave, td.cents, td.hz);
            CHECK(td.note == nt.note && td.octave == nt.oct && abs(td.cents) <= 3);
        }
        rig.Req(PA_TUNER, {0});

        // ---- robustness
        uint8_t junk[12] = {PA_PING, 9, 2, 0, 1, 2, 0xAB, 0xCD};
        rig.app.Clear();
        rig.server.OnFrame(rig.tApp, junk, 8);
        CHECK(rig.app.frames.empty());                                   // bad CRC: silently dropped
        rig.Req(PA_FILE_LIST, {1, 0, 0});
        CHECK(rig.AckStatus() == PA_ERR_UNKNOWN_TYPE);
        rig.Req(PA_SAVE_PRESET, {1, 1, 0});
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // truncated preset
        pa_preset_t bad; MakeInitPreset(bad);
        SetSlotBlock(bad, 2, kAlbion);
        std::vector<uint8_t> sv = {7, 1}; sv.resize(2 + sizeof bad); memcpy(sv.data() + 2, &bad, sizeof bad);
        rig.Req(PA_SAVE_PRESET, sv);
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);                       // two amps refused on save too

        // ---- BT_INFO event from the ESP32 updates STATUS.a2dp
        std::vector<uint8_t> bt(30, 0); bt[24] = 2; bt[27] = 1; bt[28] = 0; bt[29] = 3;
        uint8_t fr[64]; size_t fn = pa_frame_build(fr, sizeof fr, PA_BT_INFO, 0, bt.data(), 30);
        rig.app.Clear();
        rig.server.OnFrame(rig.tApp, fr, fn);
        CHECK(rig.app.frames.empty());
        rig.server.Poll(200000);
        CHECK(rig.app.Find(PA_STATUS, f) && f.payload[7] == 2);
    }

    // ---- a fresh engine restores what was saved
    {
        Rig rig(&storage);
        CHECK(strcmp(rig.engine.Stored(10).name, "My edit") == 0);
        CHECK(rig.engine.Current() == 3 && rig.engine.Global(PA_G_TUNER_REF) == 442.f);
    }

    // ---- COBS UART link end to end
    {
        Rig rig(nullptr, false);
        static std::vector<uint8_t> wire;
        CobsLink link;
        link.Init(&rig.server, [](void*, const uint8_t* d, size_t n) { wire.insert(wire.end(), d, d + n); }, nullptr);
        uint8_t fr[64], enc[80];
        size_t n = pa_frame_build(fr, sizeof fr, PA_PING, 77, nullptr, 0);
        size_t e = pa_cobs_encode(fr, n, enc, sizeof enc);
        link.Receive(enc, 3);                 // split across two reads
        link.Receive(enc + 3, e - 3);
        CHECK(link.Transport() == 0 && !wire.empty() && wire.back() == 0);
        if (wire.empty()) wire.push_back(0);
        uint8_t dec[64];
        size_t dn = pa_cobs_decode(wire.data(), wire.size() - 1, dec, sizeof dec);
        pa_frame_t f;
        CHECK(dn && pa_frame_parse(dec, dn, &f) == PA_OK && f.type == PA_ACK && f.seq == 77 && f.payload[0] == PA_OK);
    }

    {
        // ---- USB -> ESP32 pass-through: 0xE* requests from USB go to the ESP32 unchanged, and its
        //      replies (ACK, BT_INFO with a seq, ESP_FW_PROGRESS) come back to USB
        MemStorage st;
        Rig rig(&st);
        const int tEsp = rig.tApp, tUsb = rig.tOther;   // here transport 0 plays the ESP32's UART
        rig.server.SetEspTransport(tEsp);
        uint8_t begin[36] = {0x00, 0x10, 0x00, 0x00};   // size 4096, sha all zero
        uint8_t fr[PA_MAX_FRAME];
        size_t n = pa_frame_build(fr, sizeof fr, PA_ESP_FW_BEGIN, 41, begin, sizeof begin);
        rig.app.Clear(); rig.other.Clear();
        rig.server.OnFrame(tUsb, fr, n);
        CHECK(rig.app.frames.size() == 1 && rig.app.frames[0] == std::vector<uint8_t>(fr, fr + n));
        CHECK(rig.other.frames.empty());                 // the Daisy doesn't answer it itself
        // the ESP32's ACK and progress event go back to USB
        uint8_t ack[3] = {PA_OK, 0xFC, 0x03};
        n = pa_frame_build(fr, sizeof fr, PA_ACK, 41, ack, 3);
        rig.server.OnFrame(tEsp, fr, n);
        uint8_t prog[3] = {2, 1, 0};
        n = pa_frame_build(fr, sizeof fr, PA_ESP_FW_PROGRESS, 0, prog, 3);
        rig.server.OnFrame(tEsp, fr, n);
        pa_frame_t f;
        CHECK(rig.other.Find(PA_ACK, f) && f.seq == 41 && f.payload[0] == PA_OK);
        CHECK(rig.other.Find(PA_ESP_FW_PROGRESS, f));
        // a BT_INFO event (seq 0) is not a reply: the Daisy uses it but doesn't forward it
        rig.other.Clear();
        uint8_t bt[31] = {};
        n = pa_frame_build(fr, sizeof fr, PA_BT_INFO, 0, bt, 31);
        rig.server.OnFrame(tEsp, fr, n);
        CHECK(rig.other.frames.empty());
        // without an ESP32 transport set, 0xE* from USB is still refused as before
        Rig rig2(&st);
        n = pa_frame_build(fr, sizeof fr, PA_ESP_FW_BEGIN, 7, begin, sizeof begin);
        rig2.server.OnFrame(rig2.tOther, fr, n);
        CHECK(rig2.other.Find(PA_ACK, f) && f.payload[0] == PA_ERR_UNKNOWN_TYPE);
    }

    // ---- SHA-256 known answers (FIPS 180-4)
    {
        auto hex = [](const uint8_t* h) { char s[65]; for (int i = 0; i < 32; i++) snprintf(s + 2 * i, 3, "%02x", h[i]); return std::string(s); };
        uint8_t h[32];
        Sha256::Hash(reinterpret_cast<const uint8_t*>("abc"), 3, h);
        CHECK(hex(h) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        const char* two = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
        Sha256::Hash(reinterpret_cast<const uint8_t*>(two), strlen(two), h);
        CHECK(hex(h) == "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
        std::vector<uint8_t> mil(1000000, 'a');
        Sha256 s; for (size_t i = 0; i < mil.size(); i += 777) s.Update(mil.data() + i, std::min<size_t>(777, mil.size() - i));
        s.Final(h);
        CHECK(hex(h) == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    }

    // ---- Daisy firmware update (§4.9): stage, verify, install
    {
        MemStorage st;
        Rig rig(&st);
        MemFlash flash;
        uint8_t ram[FwUpdate::kSector];
        FwUpdate fw; fw.Init(&flash, ram);
        rig.server.SetFirmware(&fw);
        // a fake app image: SP in DTCM, reset vector in AXI SRAM (Thumb), then pseudo-random bytes
        std::vector<uint8_t> img(70001);
        uint32_t x = 12345; for (auto& b : img) { x = x * 1103515245u + 12345u; b = uint8_t(x >> 16); }
        const uint32_t sp = 0x20020000u, rv = 0x240007B5u;
        memcpy(img.data(), &sp, 4); memcpy(img.data() + 4, &rv, 4);
        uint8_t sha[32]; Sha256::Hash(img.data(), img.size(), sha);
        const std::vector<uint8_t> oldApp(flash.m.begin() + FwUpdate::kAppOffset, flash.m.begin() + FwUpdate::kAppOffset + 80000);
        auto begin = [&](uint32_t size, const uint8_t* h, uint8_t target = 1) {
            std::vector<uint8_t> b{target}; b.resize(37); memcpy(&b[1], &size, 4); memcpy(&b[5], h, 32);
            rig.Req(PA_FW_BEGIN, b);
        };
        auto chunk = [&](uint32_t off, size_t n) {
            std::vector<uint8_t> b(4 + n); memcpy(b.data(), &off, 4); memcpy(&b[4], &img[off], n);
            rig.Req(PA_FW_CHUNK, b);
        };
        auto send = [&]() { for (uint32_t off = 0; off < img.size(); off += 512) chunk(off, std::min<size_t>(512, img.size() - off)); };
        pa_frame_t f;

        begin(uint32_t(img.size()), sha, 2);                        // target 2 isn't the Daisy
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);
        begin(600u * 1024u, sha);                                    // too big for the SRAM
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG);
        rig.Req(PA_FW_CHUNK, {0, 0, 0, 0, 1});                       // no BEGIN yet
        CHECK(rig.AckStatus() == PA_ERR_WRONG_STATE);

        begin(uint32_t(img.size()), sha);
        CHECK(rig.AckStatus() == PA_OK && rig.app.Find(PA_ACK, f) && (f.payload[1] | f.payload[2] << 8) == 512);
        CHECK(rig.app.Find(PA_FW_PROGRESS, f) && f.payload[0] == 1 && f.payload[1] == 1);
        // ACKs: only at the end of each 8-chunk window
        chunk(0, 512); CHECK(rig.app.frames.empty() || !rig.app.Find(PA_ACK, f));
        for (uint32_t off = 512; off < 7 * 512; off += 512) chunk(off, 512);
        chunk(7 * 512, 512); CHECK(rig.AckStatus() == PA_OK);
        chunk(7 * 512, 512); CHECK(rig.AckStatus() == PA_OK);        // a resent chunk is accepted
        chunk(10 * 512, 512); CHECK(rig.AckStatus() == PA_ERR_WRONG_STATE);   // a gap is refused
        for (uint32_t off = 8 * 512; off < img.size(); off += 512) chunk(off, std::min<size_t>(512, img.size() - off));
        CHECK(rig.AckStatus() == PA_OK);                             // last chunk ACKed
        CHECK(memcmp(&flash.m[FwUpdate::kStageOffset], img.data(), img.size()) == 0);
        CHECK(memcmp(&flash.m[FwUpdate::kAppOffset], oldApp.data(), oldApp.size()) == 0);   // app untouched so far
        rig.Req(PA_FW_END);
        CHECK(rig.AckStatus() == PA_OK && rig.app.Find(PA_FW_PROGRESS, f) && f.payload[1] == 2);
        CHECK(rig.server.TakeFirmwareInstall() && !rig.server.TakeFirmwareInstall());
        rig.app.Clear();
        CHECK(rig.server.InstallFirmware());
        CHECK(memcmp(&flash.m[FwUpdate::kAppOffset], img.data(), img.size()) == 0);
        CHECK(rig.app.Count(PA_FW_PROGRESS) == 2 && rig.app.frames.back()[0] != 0);
        { pa_frame_t last; pa_frame_parse(rig.app.frames.back().data(), rig.app.frames.back().size(), &last);
          CHECK(last.type == PA_FW_PROGRESS && last.payload[1] == 4 && last.payload[2] == 100); }

        // wrong hash: refused at END, nothing installed
        std::vector<uint8_t> appNow(flash.m.begin() + FwUpdate::kAppOffset, flash.m.begin() + FwUpdate::kAppOffset + img.size());
        uint8_t bad[32]; memcpy(bad, sha, 32); bad[0] ^= 1;
        begin(uint32_t(img.size()), bad); send(); rig.Req(PA_FW_END);
        CHECK(rig.AckStatus() == PA_ERR_CRC_MISMATCH && !rig.server.TakeFirmwareInstall());
        CHECK(rig.app.Find(PA_FW_PROGRESS, f) && rig.app.frames.back().size() > 0);
        // not a Daisy app (e.g. an ESP32 image starts with 0xE9): refused at END
        img[0] = 0xE9; img[1] = img[2] = img[3] = 0; Sha256::Hash(img.data(), img.size(), sha);
        begin(uint32_t(img.size()), sha); send(); rig.Req(PA_FW_END);
        CHECK(rig.AckStatus() == PA_ERR_BAD_ARG && !rig.server.TakeFirmwareInstall());
        CHECK(memcmp(&flash.m[FwUpdate::kAppOffset], appNow.data(), appNow.size()) == 0);
        // the other transport can't start an update while one is in progress
        begin(uint32_t(img.size()), sha);
        uint8_t fr[PA_MAX_FRAME]; std::vector<uint8_t> b{1}; b.resize(37);
        size_t n = pa_frame_build(fr, sizeof fr, PA_FW_BEGIN, 9, b.data(), 37);
        rig.other.Clear(); rig.server.OnFrame(rig.tOther, fr, n);
        CHECK(rig.other.Find(PA_ACK, f) && f.payload[0] == PA_ERR_BUSY);
        // a failed write during install reports failure and can be retried
        memcpy(img.data(), &sp, 4); Sha256::Hash(img.data(), img.size(), sha);
        begin(uint32_t(img.size()), sha); send(); rig.Req(PA_FW_END);
        CHECK(rig.AckStatus() == PA_OK && rig.server.TakeFirmwareInstall());
        flash.failWritesAt = int(FwUpdate::kAppOffset + 20000);
        CHECK(!rig.server.InstallFirmware());
        flash.failWritesAt = -1;
        CHECK(fw.Install() == PA_OK && memcmp(&flash.m[FwUpdate::kAppOffset], img.data(), img.size()) == 0);
        // without SetFirmware, FW_BEGIN is still "unknown type"
        Rig rig2(&st);
        n = pa_frame_build(fr, sizeof fr, PA_FW_BEGIN, 7, b.data(), 37);
        rig2.server.OnFrame(rig2.tApp, fr, n);
        CHECK(rig2.app.Find(PA_ACK, f) && f.payload[0] == PA_ERR_UNKNOWN_TYPE);
    }

    printf(fails ? "%d of %d checks FAILED\n" : "all %d engine/protocol checks passed\n", fails ? fails : checks, checks);
    return fails != 0;
}
