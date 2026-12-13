// Pocket amp — Daisy Seed firmware, Proto 1 board.
// Hardware glue only: everything testable lives in ../core and is exercised by ../host.
// Pin map: README.md "Daisy Seed pin map".
#include "daisy_seed.h"
#include "usb_log.h"
#include "bt_audio_rx.h"
#include "../core/cobs_link.h"
#include "../core/engine.h"
#include "../core/protocol_server.h"

using namespace daisy;

// ------------------------------------------------------------------ crash recorder (see usb_log.h)
// Survives the reset in backup SRAM (usblog::crash). Always built: a fault now reboots the amp
// instead of locking the core up (libDaisy's default handlers execute "bkpt").

extern "C" __attribute__((used)) void pa_fault_record(const uint32_t* frame, uint32_t kind)
{
    usblog::crash.count = (usblog::crash.magic == usblog::kCrashMagic ? usblog::crash.count : 0u) + 1u;
    usblog::crash.kind = kind;
    usblog::crash.pc = frame[6];    // stacked exception frame: r0 r1 r2 r3 r12 lr pc xpsr
    usblog::crash.lr = frame[5];
    usblog::crash.psr = frame[7];
    usblog::crash.cfsr = SCB->CFSR;
    usblog::crash.hfsr = SCB->HFSR;
    usblog::crash.mmfar = SCB->MMFAR;
    usblog::crash.bfar = SCB->BFAR;
    usblog::crash.magic = usblog::kCrashMagic;
    SCB_CleanDCache();   // the record must reach backup SRAM before the reset
    __DSB();
    NVIC_SystemReset();
}

// Pick the stack that was in use (MSP or PSP) and pass the exception frame to pa_fault_record.
#define PA_FAULT_HANDLER(name, kind)                                                         \
    extern "C" __attribute__((naked)) void name()                                            \
    {                                                                                        \
        asm volatile("tst lr, #4\n ite eq\n mrseq r0, msp\n mrsne r0, psp\n movs r1, #" #kind \
                     "\n b pa_fault_record\n");                                              \
    }
// HardFault_Handler is defined (strongly) by libDaisy's system.cpp, also with "bkpt". So main()
// enables the MemManage, BusFault and UsageFault exceptions: almost every fault then lands in these
// handlers instead of escalating to HardFault.
PA_FAULT_HANDLER(MemManage_Handler, 4)
PA_FAULT_HANDLER(BusFault_Handler, 5)
PA_FAULT_HANDLER(UsageFault_Handler, 6)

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
btrx::Rx btRx;   // Bluetooth music from the ESP32 (SAI2, resampled to 48 kHz)
float btL[kBlockSize], btR[kBlockSize];

void AudioCallback(AudioHandle::InputBuffer in, AudioHandle::OutputBuffer out, size_t size)
{
    cpu.OnBlockStart();
    if (size > kBlockSize) size = kBlockSize;
    btRx.Read(btL, btR, size);
    engine.ProcessAudio(in[0], out[0], out[1], size, btL, btR);   // guitar on AUDIO_IN_L
    cpu.OnBlockEnd();
}

void SleepMs(uint32_t ms) { System::Delay(ms); }

// ------------------------------------------------------------------ USB serial log (debug)
// With PA_USB_LOG=1 (Makefile), the Daisy's micro-USB is a serial port that prints boot info,
// the last crash, every frame on the ESP32 link and a status line every 5 s.
// Main loop only, never from interrupts. Never blocks: see usb_log.h.
#if PA_USB_LOG
usblog::Log ulog;
usblog::CrashRecord lastCrash;   // copied at boot, then the backup-SRAM record is cleared

const char* FaultName(uint32_t k)
{
    switch (k) { case 3: return "HardFault"; case 4: return "MemManage"; case 5: return "BusFault"; case 6: return "UsageFault"; }
    return "fault";
}

int PeakDb(float p) { return p < 1e-5f ? -99 : int(lroundf(20.f * log10f(p))); }   // no %f in nano printf

void LogCrash()
{
    if (lastCrash.magic != usblog::kCrashMagic) { ulog.Printf("last crash: none"); return; }
    ulog.Printf("last crash: %s x%lu pc=0x%08lX lr=0x%08lX cfsr=0x%08lX hfsr=0x%08lX mmfar=0x%08lX bfar=0x%08lX",
                FaultName(lastCrash.kind), lastCrash.count, lastCrash.pc, lastCrash.lr, lastCrash.cfsr,
                lastCrash.hfsr, lastCrash.mmfar, lastCrash.bfar);
}
const char* MsgName(uint8_t t)
{
    switch (t) {
    case PA_HELLO: return "HELLO";            case PA_HELLO_RESP: return "HELLO_RESP";
    case PA_PING: return "PING";              case PA_GET_CATALOG: return "GET_CATALOG";
    case PA_CATALOG_ENTRY: return "CATALOG_ENTRY";
    case PA_GET_PRESET_LIST: return "GET_PRESET_LIST"; case PA_PRESET_LIST: return "PRESET_LIST";
    case PA_GET_PRESET: return "GET_PRESET";  case PA_PRESET_DATA: return "PRESET_DATA";
    case PA_LOAD_PRESET: return "LOAD_PRESET"; case PA_SAVE_PRESET: return "SAVE_PRESET";
    case PA_RENAME_PRESET: return "RENAME_PRESET"; case PA_SET_PARAM: return "SET_PARAM";
    case PA_SET_BLOCK: return "SET_BLOCK";    case PA_PARAM_CHANGED: return "PARAM_CHANGED";
    case PA_CHAIN_CHANGED: return "CHAIN_CHANGED"; case PA_GET_GLOBALS: return "GET_GLOBALS";
    case PA_GLOBALS: return "GLOBALS";        case PA_SET_GLOBAL: return "SET_GLOBAL";
    case PA_TUNER: return "TUNER";            case PA_TUNER_DATA: return "TUNER_DATA";
    case PA_STATUS: return "STATUS";          case PA_PRESET_CHANGED: return "PRESET_CHANGED";
    case PA_LEVEL_METER: return "LEVEL_METER"; case PA_ACK: return "ACK";
    case PA_BT_INFO: return "BT_INFO";        case PA_BT_PAIRING: return "BT_PAIRING";
    default: return "?";
    }
}

uint32_t logRx = 0, logTx = 0;

void LogFrame(void*, bool rx, const uint8_t* f, size_t len)
{
    (rx ? logRx : logTx)++;
    if (len < PA_FRAME_OVERHEAD) return;
    const uint8_t type = f[0];
    // Skip the chatty ones: meters, tuner data and the knob stream would flood the port.
    if (type == PA_LEVEL_METER || type == PA_TUNER_DATA || type == PA_SET_PARAM || type == PA_PARAM_CHANGED) return;
    const unsigned plen = unsigned(f[2] | (f[3] << 8));
    if (type == PA_ACK && plen >= 1)
        ulog.Printf("%6lu %s %s seq=%u status=%u", System::GetNow(), rx ? "ESP>" : ">ESP", MsgName(type), f[1], f[4]);
    else
        ulog.Printf("%6lu %s %s (0x%02X) seq=%u len=%u", System::GetNow(), rx ? "ESP>" : ">ESP", MsgName(type), type, f[1], plen);
}
#endif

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
    // Route faults to the recorders above (reboot + report) rather than libDaisy's lockup.
    SCB->SHCSR |= SCB_SHCSR_MEMFAULTENA_Msk | SCB_SHCSR_BUSFAULTENA_Msk | SCB_SHCSR_USGFAULTENA_Msk;
    SCB->CCR |= SCB_CCR_DIV_0_TRP_Msk;   // integer divide by zero: fault instead of a silent 0
#if PA_USB_LOG
    // Take the crash record left by the previous run (if any), then clear it.
    memcpy(&lastCrash, const_cast<const usblog::CrashRecord*>(&usblog::crash), sizeof lastCrash);
    usblog::crash.magic = 0;
    ulog.Init(&hw.usb_handle);   // never waits for a terminal: the amp must boot on its own
#endif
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
#if PA_USB_LOG
    espLink.SetTap(LogFrame, nullptr);
#endif
    uart.DmaListenStart(uartDma, sizeof uartDma, UartRx, nullptr);

    cpu.Init(hw.AudioSampleRate(), hw.AudioBlockSize());
    btRx.Init();
    hw.StartAudio(AudioCallback);
    engine.SetAudioRunning(true);

    uint32_t lastSlow = 0, clipUntil = 0;
    float pot = hw.adc.GetFloat(0);
    bool pairingSent = false;
    bool btStartTried = false;
#if PA_USB_LOG
    uint32_t lastLog = 0;
    bool bootLogged = false;
#endif

    for (;;) {
        const uint32_t now = System::GetNow();
        PumpUart();

#if PA_USB_LOG
        // The boot lines stay in the ring buffer until a terminal opens the port (new lines are
        // dropped once it is full, old ones kept), and every 6th status line repeats the crash report.
        if (!bootLogged && now > 1500) {
            bootLogged = true;
            ulog.Printf("Pocket amp Daisy fw %u.%u.%u, serial %.12s, preset %d, UART 921600 to ESP32",
                        info.fwDaisy[0], info.fwDaisy[1], info.fwDaisy[2], info.serial, engine.Current() + 1);
            static const char* const kBoard[] = {"Seed rev4 (AK4556)", "Seed 1.1 (WM8731)", "Seed 2 DFM (PCM3060)"};
            ulog.Printf("board: %s", kBoard[int(hw.CheckBoardVersion()) % 3]);
            LogCrash();
        }
        if (now - lastLog >= 5000) {
            lastLog = now;
            ulog.Printf("%6lu status: fw %u.%u.%u preset %d cpu %u%% hp %s btn %c%c | ESP link rx %lu tx %lu bad %lu | log dropped %lu",
                        now, info.fwDaisy[0], info.fwDaisy[1], info.fwDaisy[2], engine.Current() + 1,
                        unsigned(cpu.GetAvgCpuLoad() * 100.f + 0.5f), hpDet.Read() ? "in" : "out",
                        btnUp.Pressed() ? 'U' : '-', btnDn.Pressed() ? 'D' : '-',
                        logRx, logTx, espLink.BadFrames(), ulog.Dropped());
            float inPk, outPk;
            engine.TakeLogMeters(inPk, outPk);
            ulog.Printf("%6lu audio: pot %d%% in %d dBFS out %d dBFS tuner %s hp amp %s chain resets %lu",
                        now, int(pot * 100.f + 0.5f), PeakDb(inPk), PeakDb(outPk),
                        engine.TunerOn() ? "ON (output muted)" : "off", hpEn.Read() ? "enabled" : "muted",
                        (unsigned long)engine.ChainFaults());
            ulog.Printf("%6lu music: %s, in %lu Hz, fill %d frames, resyncs %lu, SAI restarts %lu (last SR 0x%02lX)", now,
                        !btRx.Ok() ? "SAI2 DMA init FAILED" : btRx.Started() ? "SAI2 running" : "SAI2 stopped",
                        (unsigned long)btRx.InRate(), btRx.Fill(), (unsigned long)btRx.Resyncs(),
                        (unsigned long)btRx.Restarts(), (unsigned long)btRx.LastSr());
            for (int s = 0; s < pa::kSlots; s++) {
                const pa::Chain& ch = engine.GetChain();
                if (ch.Blowups(s) == 0) continue;
                const pa::BlockDesc* d = pa::FindBlock(ch.TypeAt(s));
                ulog.Printf("%6lu   blew up first: slot %d %s x%lu", now, s + 1, d ? d->name : "?",
                            (unsigned long)ch.Blowups(s));
            }
            if ((now / 5000) % 6 == 0) LogCrash();
        }
        // Serial commands for hands-free flashing (see firmware/tools/remote_flash.sh):
        //   dfu       reboot into the Daisy bootloader and stay there until flashed
        //   esp-boot  reset the ESP32 into its ROM download mode (IO0 low during reset)
        //   esp-run   reset the ESP32 into its firmware
        // The ESP32 lines go back to inputs afterwards so the J4 buttons keep working.
        {
            char cmd[32];
            while (ulog.PopLine(cmd, sizeof cmd)) {
                const bool toDl = strcmp(cmd, "esp-boot") == 0;
                if (strcmp(cmd, "dfu") == 0) {
                    ulog.Printf("cmd: rebooting into the Daisy bootloader");
                    for (uint32_t t = System::GetNow(); System::GetNow() - t < 50;) ulog.Flush();
                    System::ResetToBootloader(System::BootloaderMode::DAISY_INFINITE_TIMEOUT);
                } else if (toDl || strcmp(cmd, "esp-run") == 0) {
                    if (toDl) { espIo0.Init(seed::D23, GPIO::Mode::OUTPUT); espIo0.Write(false); }
                    espEn.Init(seed::D22, GPIO::Mode::OPEN_DRAIN);
                    espEn.Write(false);
                    System::Delay(50);
                    espEn.Init(seed::D22, GPIO::Mode::INPUT, GPIO::Pull::NOPULL);   // EN rises: ESP32 samples IO0
                    System::Delay(100);
                    espIo0.Init(seed::D23, GPIO::Mode::INPUT, GPIO::Pull::NOPULL);
                    ulog.Printf("cmd: ESP32 reset into %s", toDl ? "download mode" : "firmware");
                } else if (strcmp(cmd, "bt-off") == 0) {
                    btRx.Stop();
                    ulog.Printf("cmd: music receiver stopped");
                } else if (strcmp(cmd, "bt-on") == 0) {
                    btRx.Begin();
                    ulog.Printf("cmd: music receiver started");
                } else {
                    ulog.Printf("cmd: unknown '%s' (dfu, esp-boot, esp-run, bt-on, bt-off)", cmd);
                }
            }
        }
        ulog.Flush();
#endif

        // ---- buttons: up/down step presets; both held 3 s = Bluetooth pairing
        btnUp.Debounce();
        btnDn.Debounce();
        const bool both = btnUp.Pressed() && btnDn.Pressed();
        if (both && btnUp.TimeHeldMs() > 3000 && btnDn.TimeHeldMs() > 3000 && !pairingSent) {
            server.RequestBtPairing(espLink.Transport());
            pairingSent = true;
#if PA_USB_LOG
            ulog.Printf("%6lu buttons: both held 3 s, asking the ESP32 to open pairing", now);
#endif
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
        if (!btStartTried && now > 3000) {   // late start: see Rx::Init
            btStartTried = true;
#if PA_USB_LOG
            ulog.Printf("%6lu music: starting the SAI2 receiver", now);
#endif
            btRx.Begin();
#if PA_USB_LOG
            ulog.Printf("%6lu music: SAI2 receiver started", System::GetNow());
#endif
        }
        btRx.Service();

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
