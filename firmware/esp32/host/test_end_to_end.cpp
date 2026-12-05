// End to end on a computer: fake phone <-BLE packets-> ESP32 bridge <-UART bytes-> Daisy firmware core.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <vector>
#include "../../daisy/core/cobs_link.h"
#include "../../daisy/core/engine.h"
#include "../../daisy/core/protocol_server.h"
extern "C" {
#include "pa_bridge.h"
}

using namespace pa;
static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static std::deque<uint8_t> toDaisy, toEsp;          // the UART wire, both directions
static std::vector<std::vector<uint8_t>> notifs;    // BLE notifications to the phone
static const uint16_t kMtu = 185;

static bool Notify(void*, const uint8_t* p, size_t n) { notifs.emplace_back(p, p + n); return true; }
static void EspUart(void*, const uint8_t* d, size_t n) { toDaisy.insert(toDaisy.end(), d, d + n); }
static bool Conn(void*) { return true; }
static void Name(void*, char n[24]) { memset(n, 0, 24); strcpy(n, "PocketAmp-TEST"); }
static void DaisyUart(void*, const uint8_t* d, size_t n) { toEsp.insert(toEsp.end(), d, d + n); }

static pa_bridge_t bridge;
static Engine engine;
static ProtocolServer server;
static CobsLink link;
static uint8_t appCtr = 0, appSeq = 0;

static void Pump()
{
    for (int round = 0; round < 10 && (!toDaisy.empty() || !toEsp.empty()); round++) {
        std::vector<uint8_t> a(toDaisy.begin(), toDaisy.end()); toDaisy.clear();
        if (!a.empty()) link.Receive(a.data(), a.size());
        std::vector<uint8_t> b(toEsp.begin(), toEsp.end()); toEsp.clear();
        if (!b.empty()) pa_bridge_uart_rx(&bridge, b.data(), b.size());
    }
}

static void AppSend(uint8_t type, const void* payload, uint16_t len)
{
    uint8_t fr[PA_MAX_FRAME];
    if (++appSeq == 0) appSeq = 1;
    size_t n = pa_frame_build(fr, sizeof fr, type, type == PA_SET_PARAM ? 0 : appSeq, payload, len);
    size_t chunk = kMtu - 4, off = 0;
    bool first = true;
    do {
        uint8_t pkt[200];
        size_t k = n - off < chunk ? n - off : chunk;
        pkt[0] = uint8_t((appCtr & 0x3F) | (first ? 0x80 : 0) | (off + k == n ? 0x40 : 0));
        memcpy(pkt + 1, fr + off, k);
        pa_bridge_ble_rx(&bridge, pkt, k + 1);
        appCtr = (appCtr + 1) & 0x3F;
        off += k; first = false;
    } while (off < n);
    Pump();
}

// Reassembles all notifications received so far into frames, then clears them.
static std::vector<std::vector<uint8_t>> AppReceive()
{
    std::vector<std::vector<uint8_t>> out;
    std::vector<uint8_t> cur;
    for (auto& p : notifs) {
        if (p[0] & 0x80) cur.clear();
        cur.insert(cur.end(), p.begin() + 1, p.end());
        if (p[0] & 0x40) out.push_back(cur);
    }
    notifs.clear();
    return out;
}

static bool FindFrame(const std::vector<std::vector<uint8_t>>& frames, uint8_t type, pa_frame_t& f)
{
    for (auto& fr : frames)
        if (pa_frame_parse(fr.data(), fr.size(), &f) == PA_OK && f.type == type) return true;
    return false;
}

int main()
{
    std::vector<void*> mem;
    for (int s = 0; s < kSlots; s++) mem.push_back(malloc(1u << 20));
    Engine::Config cfg;
    cfg.arenas = mem.data();
    cfg.arenaBytes = 1u << 20;
    engine.Init(cfg);
    server.Init(&engine, DeviceInfo());
    link.Init(&server, DaisyUart, nullptr);

    pa_bridge_hooks_t h = {};
    h.ble_notify = Notify; h.uart_write = EspUart; h.ble_connected = Conn; h.get_name = Name;
    const uint8_t fw[3] = {0, 1, 0};
    pa_bridge_init(&bridge, &h, fw);
    pa_bridge_set_mtu(&bridge, kMtu);

    // ESP32 boot: tells the Daisy its version
    pa_bridge_send_bt_info(&bridge, 1u << PA_SIDE_UART);
    Pump();

    // the app's connect sequence (protocol §5)
    uint8_t hello[3] = {1, 0, 1};
    AppSend(PA_HELLO, hello, 3);
    auto rx = AppReceive();
    pa_frame_t f;
    CHECK(FindFrame(rx, PA_HELLO_RESP, f));
    pa_hello_resp_t hr; memcpy(&hr, f.payload, sizeof hr);
    CHECK(hr.proto_major == 1 && hr.fw_esp[1] == 1);              // ESP version reached the Daisy
    CHECK(FindFrame(rx, PA_STATUS, f));

    int entries = 0;
    for (uint16_t i = 0; i < CatalogCount(); i++) {
        uint8_t p[2] = {uint8_t(i), uint8_t(i >> 8)};
        AppSend(PA_GET_CATALOG, p, 2);
        rx = AppReceive();
        if (FindFrame(rx, PA_CATALOG_ENTRY, f)) entries++;
    }
    CHECK(entries == int(CatalogCount()));

    for (uint8_t first = 0; first < 64; first += 16) {
        uint8_t p[2] = {first, 16};
        AppSend(PA_GET_PRESET_LIST, p, 2);
        rx = AppReceive();
        CHECK(FindFrame(rx, PA_PRESET_LIST, f) && f.payload[1] == 16);
    }
    uint8_t edit = 255;
    AppSend(PA_GET_PRESET, &edit, 1);
    rx = AppReceive();
    CHECK(FindFrame(rx, PA_PRESET_DATA, f) && f.len == sizeof(pa_preset_data_t));

    // knob drag: 30 SET_PARAMs, no replies, last value wins
    for (int i = 0; i <= 30; i++) {
        pa_set_param_t sp = {1, 0, i / 3.f};
        AppSend(PA_SET_PARAM, &sp, sizeof sp);
    }
    rx = AppReceive();
    CHECK(rx.empty());
    CHECK(engine.Edit().slots[1].values[0] == 10.f);

    // load preset 03 over the whole chain
    uint8_t idx = 2;
    AppSend(PA_LOAD_PRESET, &idx, 1);
    rx = AppReceive();
    CHECK(FindFrame(rx, PA_ACK, f) && f.payload[0] == PA_OK);
    CHECK(FindFrame(rx, PA_PRESET_CHANGED, f) && f.payload[0] == 2);
    CHECK(engine.Current() == 2);

    // ESP-local request answered without reaching the Daisy
    size_t before = toDaisy.size();
    AppSend(PA_BT_GET_INFO, nullptr, 0);
    rx = AppReceive();
    CHECK(FindFrame(rx, PA_BT_INFO, f) && strcmp(reinterpret_cast<const char*>(f.payload), "PocketAmp-TEST") == 0);
    CHECK(before == 0);

    // pairing request from the Daisy's buttons reaches the bridge, and its ACK returns to the Daisy
    server.RequestBtPairing(link.Transport());
    Pump();
    CHECK(AppReceive().empty());

    printf(fails ? "%d of %d end-to-end checks FAILED\n" : "all %d end-to-end checks passed (phone <-> ESP32 bridge <-> Daisy)\n",
           fails ? fails : checks, checks);
    for (void* m : mem) free(m);
    return fails != 0;
}
