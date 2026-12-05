// Pocket amp — Daisy Seed firmware, Proto 1 board.
// Hardware glue only: everything testable lives in ../core and is exercised by ../host.
// Pin map: README.md "Daisy Seed pin map".
#include "daisy_seed.h"
#include "../core/cobs_link.h"
#include "../core/engine.h"
#include "../core/protocol_server.h"

using namespace daisy;

namespace {

// ------------------------------------------------------------------ hardware
DaisySeed hw;
CpuLoadMeter cpu;
UartHandler uart;
Switch btnUp, btnDn;
GPIO hpDet, hpEn, espEn, espIo0;
RgbLed led;

constexpr size_t kBlockSize = 48;   // 1 ms at 48 kHz

// One 1 MB memory arena per chain slot, in the 64 MB SDRAM.
constexpr size_t kArenaBytes = 1u << 20;
uint8_t DSY_SDRAM_BSS arenaMem[pa::kSlots][kArenaBytes];

pa::Engine engine;
pa::ProtocolServer server;
pa::CobsLink espLink;

// ------------------------------------------------------------------ QSPI persistence
// QSPI map (8 MB): 0x000000-0x2FFFFF bootloader + firmware + update copy,
// 0x300000-0x6FFFFF files (later), 0x700000 presets/globals (64 KB).
class QspiStorage : public pa::Storage {
public:
    bool Load(pa::PersistImage& out) override
    {
        memcpy(&out, reinterpret_cast<const void*>(hw.qspi.GetData(kOffset)), sizeof out);
        return true;   // the engine checks magic/version/CRC itself
    }
    bool Save(const pa::PersistImage& img) override
    {
        static_assert(sizeof(pa::PersistImage) <= kSize, "persist image too large");
        const uint32_t base = 0x90000000u + kOffset;
        hw.qspi.Erase(base, base + sizeof img);   // ~9 x 4 KB sectors, a few hundred ms
        hw.qspi.Write(base, sizeof img, reinterpret_cast<uint8_t*>(const_cast<pa::PersistImage*>(&img)));
        return true;
    }
private:
    static constexpr uint32_t kOffset = 0x700000u;
    static constexpr uint32_t kSize = 0x10000u;
};
QspiStorage storage;

// ------------------------------------------------------------------ UART (ESP32 link)
// DMA receive runs in an interrupt; bytes go through a ring buffer to the main loop.
uint8_t DMA_BUFFER_MEM_SECTION uartDma[256];
constexpr size_t kRxRing = 4096;
uint8_t rxRing[kRxRing];
volatile size_t rxHead = 0;
size_t rxTail = 0;

void UartRx(uint8_t* data, size_t size, void*, UartHandler::Result res)
{
    if (res != UartHandler::Result::OK) return;
    size_t h = rxHead;
    for (size_t i = 0; i < size; i++) {
        size_t next = (h + 1) % kRxRing;
        if (next == rxTail) break;   // full: drop, the frame CRC catches it
        rxRing[h] = data[i];
        h = next;
    }
    rxHead = h;
}

void UartWrite(void*, const uint8_t* data, size_t len)
{
    uart.BlockingTransmit(const_cast<uint8_t*>(data), len, 100);
}

void PumpUart()
{
    uint8_t chunk[128];
    while (rxTail != rxHead) {
        size_t n = 0;
        while (rxTail != rxHead && n < sizeof chunk) { chunk[n++] = rxRing[rxTail]; rxTail = (rxTail + 1) % kRxRing; }
        espLink.Receive(chunk, n);
    }
}

// ------------------------------------------------------------------ audio
void AudioCallback(AudioHandle::InputBuffer in, AudioHandle::OutputBuffer out, size_t size)
{
    cpu.OnBlockStart();
    engine.ProcessAudio(in[0], out[0], out[1], size);   // guitar on AUDIO_IN_L
    cpu.OnBlockEnd();
}

void SleepMs(uint32_t ms) { System::Delay(ms); }

void MakeSerial(char out[12])
{
    // STM32H7 96-bit unique ID; the low 48 bits as 12 hex digits
    const uint32_t* uid = reinterpret_cast<const uint32_t*>(0x1FF1E800u);
    uint64_t v = (uint64_t(uid[1] & 0xFFFFu) << 32) | uid[0];
    static const char hex[] = "0123456789ABCDEF";
    for (int i = 11; i >= 0; i--) { out[i] = hex[v & 0xF]; v >>= 4; }
}

} // namespace

int main()
{
    hw.Init(true);   // 480 MHz
    hw.SetAudioBlockSize(kBlockSize);
    hw.SetAudioSampleRate(SaiHandle::Config::SampleRate::SAI_48KHZ);

    // Headphone amp muted until we know something is plugged in.
    hpEn.Init(seed::D10, GPIO::Mode::OUTPUT);
    hpEn.Write(false);
    hpDet.Init(seed::D9, GPIO::Mode::INPUT, GPIO::Pull::PULLUP);
    // ESP32 control lines stay inputs (released) so J4 flashing always works.
    espEn.Init(seed::D22, GPIO::Mode::INPUT, GPIO::Pull::NOPULL);
    espIo0.Init(seed::D23, GPIO::Mode::INPUT, GPIO::Pull::NOPULL);

    btnUp.Init(seed::D7);
    btnDn.Init(seed::D8);
    led.Init(seed::D17, seed::D19, seed::D18, true);   // R = PB1, G = PA6, B = PA7; common anode

    AdcChannelConfig adc;
    adc.InitSingle(seed::A0);
    hw.adc.Init(&adc, 1);
    hw.adc.Start();

    UartHandler::Config ucfg;
    ucfg.periph = UartHandler::Config::Peripheral::USART_1;
    ucfg.mode = UartHandler::Config::Mode::TX_RX;
    ucfg.baudrate = 921600;
    ucfg.pin_config.tx = seed::D13;
    ucfg.pin_config.rx = seed::D14;
    uart.Init(ucfg);

    void* arenas[pa::kSlots];
    for (int s = 0; s < pa::kSlots; s++) arenas[s] = arenaMem[s];
    pa::Engine::Config cfg;
    cfg.sampleRate = hw.AudioSampleRate();
    cfg.arenas = arenas;
    cfg.arenaBytes = kArenaBytes;
    cfg.storage = &storage;
    cfg.sleepMs = SleepMs;
    engine.Init(cfg);
    engine.SetMasterKnob(hw.adc.GetFloat(0));

    pa::DeviceInfo info;
    MakeSerial(info.serial);
    server.Init(&engine, info);
    espLink.Init(&server, UartWrite, nullptr);
    uart.DmaListenStart(uartDma, sizeof uartDma, UartRx, nullptr);

    cpu.Init(hw.AudioSampleRate(), hw.AudioBlockSize());
    hw.StartAudio(AudioCallback);
    engine.SetAudioRunning(true);

    uint32_t lastSlow = 0, clipUntil = 0;
    float pot = hw.adc.GetFloat(0);
    bool pairingSent = false;

    for (;;) {
        const uint32_t now = System::GetNow();
        PumpUart();

        // ---- buttons: up/down step presets; both held 3 s = Bluetooth pairing
        btnUp.Debounce();
        btnDn.Debounce();
        const bool both = btnUp.Pressed() && btnDn.Pressed();
        if (both && btnUp.TimeHeldMs() > 3000 && btnDn.TimeHeldMs() > 3000 && !pairingSent) {
            server.RequestBtPairing(espLink.Transport());
            pairingSent = true;
        }
        if (!btnUp.Pressed() && !btnDn.Pressed()) pairingSent = false;
        if (btnUp.FallingEdge() && !btnDn.Pressed() && !pairingSent) {
            engine.LoadPreset((engine.Current() + 1) % int(PA_PRESET_COUNT));
            server.PresetChangedByHardware();
        }
        if (btnDn.FallingEdge() && !btnUp.Pressed() && !pairingSent) {
            engine.LoadPreset((engine.Current() + int(PA_PRESET_COUNT) - 1) % int(PA_PRESET_COUNT));
            server.PresetChangedByHardware();
        }

        // ---- every 10 ms: volume pot, headphone detect, status
        if (now - lastSlow >= 10) {
            lastSlow = now;
            pot += 0.2f * (hw.adc.GetFloat(0) - pot);
            engine.SetMasterKnob(pot);
            const bool plugged = hpDet.Read();   // tip switch pulls low when nothing is plugged in
            hpEn.Write(plugged);
            server.SetHardwareStatus(plugged, false, uint8_t(cpu.GetAvgCpuLoad() * 100.f + 0.5f));
        }

        server.Poll(now);
        engine.Tick(now);

        // ---- status LED: green = normal, amber = edited, blue = tuner, red flash = clipping
        const float bright = engine.Global(PA_G_LED) * 0.01f;
        if (engine.TakeClipForLed()) clipUntil = now + 150;
        if (now < clipUntil) led.Set(bright, 0.f, 0.f);
        else if (engine.TunerOn()) led.Set(0.f, 0.f, bright);
        else if (engine.Dirty()) led.Set(bright, 0.5f * bright, 0.f);
        else led.Set(0.f, bright, 0.f);
        led.Update();
    }
}
