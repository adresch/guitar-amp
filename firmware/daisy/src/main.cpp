// Pocket amp — Daisy Seed firmware, Proto 1 board.
// Hardware glue only: everything testable lives in ../core and is exercised by ../host.
// Pin map: README.md "Daisy Seed pin map".
#include "daisy_seed.h"
#include "usb_log.h"
#include "bt_audio_rx.h"
#include "../core/cobs_link.h"
#include "../core/engine.h"
#include "../core/protocol_server.h"
#include "../core/file_store.h"
#include "../core/ir.h"
#include "../core/capture.h"

extern "C" char __fini_array_end;   // end of the firmware image in AXI SRAM (linker script)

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

// ------------------------------------------------------------------ hang detector
// TIM7 ticks at 10 Hz with the highest interrupt priority (main() moves every other interrupt down
// one level). If the main loop has not advanced for 5 s, it records what the CPU was running (the
// interrupted PC/LR, and in xPSR the exception number if it was stuck in an interrupt) as crash
// kind 7 "Hang" and resets: the amp recovers by itself and the next boot reports where it hung.
volatile uint32_t pa_heartbeat = 0;
volatile uint32_t pa_cbCount = 0, pa_cbCycles = 0, pa_cbMax = 0;   // audio callback stats (DWT cycles)
// Extra detail for a hang, after the crash record in backup SRAM: what the CPU ran on each of the
// last 16 detector ticks, and what the audio callback and each effect block cost.
struct HangExtra {
    uint32_t magic;
    uint32_t pc[16], exc[16];
    uint32_t cbPerSec, cbCycles, cbMax, slotCyc[8], slotType[8];
};
inline volatile HangExtra& hangExtra = *reinterpret_cast<volatile HangExtra*>(0x38800900u);
uint16_t pa_slotTypes[8];
uint32_t engine_slot_cycles(int s);   // defined after the engine object
HangExtra lastHang;                   // copied at boot, like lastCrash   // copied by the main loop (the chain is not safe to walk from here)
extern "C" __attribute__((used)) void pa_hang_check(const uint32_t* frame)
{
    static uint32_t last = 0, stalled = 0, cb0 = 0;
    TIM7->SR = 0;
    if (pa_heartbeat != last) { last = pa_heartbeat; stalled = 0; return; }
    ++stalled;
    if (stalled == 30) { cb0 = pa_cbCount; hangExtra.magic = 0; }
    if (stalled >= 34 && stalled < 50) {
        hangExtra.pc[stalled - 34] = frame[6];
        hangExtra.exc[stalled - 34] = frame[7] & 0x1FFu;
    }
    if (stalled < 50) return;   // 5 s: a preset save (9 flash sectors) may take ~3 s
    hangExtra.cbPerSec = (pa_cbCount - cb0) / 2;   // over the last 2 s
    hangExtra.cbCycles = pa_cbCycles;
    hangExtra.cbMax = pa_cbMax;
    for (int s = 0; s < 8; s++) { hangExtra.slotCyc[s] = engine_slot_cycles(s); hangExtra.slotType[s] = pa_slotTypes[s]; }
    hangExtra.magic = 0x4A4E4748u;
    pa_fault_record(frame, 7);
}
extern "C" __attribute__((naked)) void TIM7_IRQHandler()
{
    asm volatile("tst lr, #4\n ite eq\n mrseq r0, msp\n mrsne r0, psp\n b pa_hang_check\n");
}

void StartHangDetector()
{
    // Everything libDaisy set to priority 0 goes to 1, so TIM7 alone can interrupt a stuck handler.
    for (int irq = 0; irq < 150; irq++)
        if (NVIC_GetPriority(IRQn_Type(irq)) == 0) NVIC_SetPriority(IRQn_Type(irq), 1);
    __HAL_RCC_TIM7_CLK_ENABLE();
    TIM7->PSC = 23999;   // 240 MHz timer clock -> 10 kHz
    TIM7->ARR = 999;     // -> 10 Hz
    TIM7->EGR = TIM_EGR_UG;
    TIM7->SR = 0;
    TIM7->DIER = TIM_DIER_UIE;
    NVIC_SetPriority(TIM7_IRQn, 0);
    NVIC_EnableIRQ(TIM7_IRQn);
    TIM7->CR1 = TIM_CR1_CEN;
}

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
usblog::Log ulog;

// Files (cab IRs) in QSPI 0x300000-0x6FFFFF, see core/file_store.h; the firmware update (core/
// fw_update.h) uses a second instance over the whole QSPI. Erase and write leave
// memory-mapped mode for a moment (the firmware runs from SRAM, so that's safe), then the
// D-cache lines of the changed range are dropped so reads through the map see the new bytes.
class QspiFlash : public pa::Flash {
public:
    explicit QspiFlash(uint32_t base) : kBase(base) {}
    const uint8_t* Map(uint32_t o) override { return static_cast<const uint8_t*>(hw.qspi.GetData(kBase + o)); }
    bool EraseSector(uint32_t o) override
    {
        // Erase(), not EraseSector(): only Erase() leaves memory-mapped mode first (EraseSector
        // alone waits forever for the flash's busy flag).
        const uint32_t a = 0x90000000u + kBase + o;
        const bool ok = hw.qspi.Erase(a, a + 4096u) == daisy::QSPIHandle::Result::OK;
        Invalidate(o, 4096);
        return ok;
    }
    bool Write(uint32_t o, const uint8_t* d, size_t n) override
    {
        const bool ok = hw.qspi.Write(0x90000000u + kBase + o, n, const_cast<uint8_t*>(d)) == daisy::QSPIHandle::Result::OK;
        Invalidate(o, n);
        return ok;
    }
private:
    const uint32_t kBase;
    void Invalidate(uint32_t o, size_t n) const
    {
        const uint32_t a = (0x90000000u + kBase + o) & ~31u;
        const uint32_t e = 0x90000000u + kBase + o + uint32_t(n);
        SCB_InvalidateDCache_by_Addr(reinterpret_cast<uint32_t*>(a), int32_t(e - a));
    }
};
QspiFlash qspiFlash(0x300000u);
QspiFlash qspiWhole(0);            // firmware update: app at 0x40000, staging at 0x100000
pa::FwUpdate fwUpdate;
uint8_t DSY_SDRAM_BSS fwBuf[pa::FwUpdate::kSector];
pa::FileStore files;
pa::IrSpectra DSY_SDRAM_BSS irMem[pa::IrLibrary::kMax];
pa::IrLibrary irLib;

// Neural captures (FileStore kind 1) stay in QSPI; the Capture block reads one when it loads it.
uintptr_t gCapHot = 0, gCapAxi = 0;   // capture pool addresses, for the log

const uint8_t* CaptureLookup(uint32_t id, size_t* size)
{
    const pa::FileStore::Entry* e = files.Find(id);
    if (!e || e->kind != pa::kFileCapture) return nullptr;
    *size = e->size;
    return files.Data(id);
}

void OnFileChanged(void*, const pa::FileStore::Entry& e, bool added)
{
    if (e.kind == pa::kFileCapture) {
        const bool ok = !added || pa::CaptureParse(files.Data(e.id), e.size, nullptr);
        ulog.Printf("file: capture %06lx \"%s\" %lu bytes %s", (unsigned long)e.id, e.name, (unsigned long)e.size,
                    !added ? "removed" : ok ? "ok" : "REJECTED (not an A2-Lite .namb)");
        engine.FilesChanged();   // a preset that uses it (re)loads it now
        return;
    }
    if (e.kind != 2) return;
    if (!added) { irLib.Remove(e.id); return; }
    const bool ok = irLib.Load(e.id, files.Data(e.id), e.size);
    ulog.Printf("file: IR %06lx \"%s\" %lu bytes %s", (unsigned long)e.id, e.name, (unsigned long)e.size,
                ok ? "loaded" : "REJECTED (not a PAIR v1 48 kHz file)");
}

// The protocol over the USB serial port (frames between 0x00 bytes, see usb_log.h).
pa::CobsLink usbLink;
void UsbFrameWrite(void*, const uint8_t* data, size_t len) { ulog.WriteFrame(data, len); }
void UsbFrameSink(void*, const uint8_t* data, size_t len) { usbLink.Receive(data, len); }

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

// USART1 interrupt guard. When the ESP32 resets, its TX line glitches and the Daisy's UART sees a
// framing/noise error. libDaisy's error callback then leaves listener mode but keeps the IDLE
// interrupt enabled, and only clears the IDLE flag in listener mode: the interrupt fires forever and
// starves the main loop, USB and the app link (audio, at a higher priority, keeps playing). The guard
// runs libDaisy's handler, then clears whatever flag is left. The main loop restarts the listener.
extern "C" void USART1_IRQHandler();   // libDaisy's
uint32_t uartRestarts = 0;
void Usart1Guard()
{
    USART1_IRQHandler();
    const uint32_t isr = USART1->ISR;
    if (isr & USART_ISR_IDLE) USART1->ICR = USART_ICR_IDLECF;
    if (isr & (USART_ISR_PE | USART_ISR_FE | USART_ISR_NE | USART_ISR_ORE))
        USART1->ICR = USART_ICR_PECF | USART_ICR_FECF | USART_ICR_NECF | USART_ICR_ORECF;
}
// Copy of the vector table with the USART1 entry pointing at the guard (16 core + 150 IRQ vectors).
alignas(1024) uint32_t DMA_BUFFER_MEM_SECTION vectors[16 + 150];
void InstallUartGuard()
{
    __disable_irq();
    memcpy(vectors, reinterpret_cast<const void*>(SCB->VTOR), sizeof vectors);
    vectors[16 + USART1_IRQn] = reinterpret_cast<uint32_t>(&Usart1Guard);
    __DSB();
    SCB->VTOR = reinterpret_cast<uint32_t>(vectors);
    __DSB();
    __ISB();
    __enable_irq();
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

// Debug test signal replacing the guitar input (USB command test N): 0 off, 1 sine 110 Hz -12 dBFS,
// 2 noise -12 dBFS, 3 noise 0 dBFS, 4 bursts (noise 0 dBFS, 150 ms on / 350 ms off, like strums).
volatile int testSignal = 0;
float testIn[kBlockSize];
uint32_t testRng = 22222u, testPos = 0;
float TestNoise() { testRng = testRng * 1664525u + 1013904223u; return float(int32_t(testRng)) * (1.f / 2147483648.f); }

void AudioCallback(AudioHandle::InputBuffer in, AudioHandle::OutputBuffer out, size_t size)
{
    cpu.OnBlockStart();
    const uint32_t c0 = DWT->CYCCNT;
    if (size > kBlockSize) size = kBlockSize;
    btRx.Read(btL, btR, size);
    const float* guitar = in[0];
    if (const int t = testSignal) {
        for (size_t i = 0; i < size && i < kBlockSize; i++, testPos++) {
            float x = 0.f;
            if (t == 1) x = 0.25f * sinf(6.2831853f * 110.f * float(testPos % 48000u) / 48000.f);
            else if (t == 2) x = 0.25f * TestNoise();
            else if (t == 3) x = TestNoise();
            else if (t == 4) x = (testPos % 24000u) < 7200u ? TestNoise() : 0.f;
            testIn[i] = x;
        }
        guitar = testIn;
    }
    engine.ProcessAudio(guitar, out[0], out[1], size, btL, btR);   // guitar on AUDIO_IN_L
    if (testSignal) for (size_t i = 0; i < size; i++) out[0][i] = out[1][i] = 0.f;   // never to the ears
    const uint32_t d = DWT->CYCCNT - c0;   // 480 000 cycles = the whole 1 ms block
    pa_cbCycles = d;
    if (d > pa_cbMax) pa_cbMax = d;
    pa_cbCount++;
    cpu.OnBlockEnd();
}

void SleepMs(uint32_t ms) { System::Delay(ms); }

// ------------------------------------------------------------------ USB serial log (debug)
// With PA_USB_LOG=1 (Makefile), the Daisy's micro-USB is a serial port that prints boot info,
// the last crash, every frame on the ESP32 link and a status line every 5 s.
// Main loop only, never from interrupts. Never blocks: see usb_log.h.
#if PA_USB_LOG
usblog::CrashRecord lastCrash;   // copied at boot, then the backup-SRAM record is cleared

const char* FaultName(uint32_t k)
{
    switch (k) { case 3: return "HardFault"; case 4: return "MemManage"; case 5: return "BusFault"; case 6: return "UsageFault"; case 7: return "Hang (main loop stopped 5 s)"; }
    return "fault";
}

int PeakDb(float p) { return p < 1e-5f ? -99 : int(lroundf(20.f * log10f(p))); }   // no %f in nano printf

void LogCrash()
{
    if (lastCrash.magic != usblog::kCrashMagic) { ulog.Printf("last crash: none"); return; }
    ulog.Printf("last crash: %s x%lu pc=0x%08lX lr=0x%08lX cfsr=0x%08lX hfsr=0x%08lX mmfar=0x%08lX bfar=0x%08lX",
                FaultName(lastCrash.kind), lastCrash.count, lastCrash.pc, lastCrash.lr, lastCrash.cfsr,
                lastCrash.hfsr, lastCrash.mmfar, lastCrash.bfar);
    const uint32_t exc = lastCrash.psr & 0x1FFu;   // what the CPU was in: 0 main loop, >=16 IRQ (exc-16)
    if (exc >= 16) ulog.Printf("  it was running interrupt %lu (IRQn)", (unsigned long)(exc - 16));
    else ulog.Printf("  it was running %s", exc == 0 ? "the main loop" : "a system exception");
    if (lastHang.magic != 0x4A4E4748u) return;
    ulog.Printf("  audio callbacks %lu/s (1000 normal), last %lu cycles, max %lu (480000 = 100%%)",
                (unsigned long)lastHang.cbPerSec, (unsigned long)lastHang.cbCycles, (unsigned long)lastHang.cbMax);
    for (int k = 0; k < 16; k++)
        ulog.Printf("  sample %2d: pc=0x%08lX exc %lu", k, (unsigned long)lastHang.pc[k], (unsigned long)lastHang.exc[k]);
    for (int k = 0; k < 8; k++) {
        if (!lastHang.slotType[k]) continue;
        const pa::BlockDesc* d = pa::FindBlock(uint16_t(lastHang.slotType[k]));
        ulog.Printf("  slot %d %s: %lu cycles", k + 1, d ? d->name : "?", (unsigned long)lastHang.slotCyc[k]);
    }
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
    if (type == PA_LEVEL_METER || type == PA_TUNER_DATA || type == PA_SET_PARAM || type == PA_PARAM_CHANGED ||
        type == PA_ESP_FW_CHUNK) return;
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

uint32_t engine_slot_cycles(int s) { return engine.GetChain().LastCycles(s); }

int main()
{
    hw.Init(true);   // 480 MHz
    // Flush denormals to zero and use the default NaN, in this context (FPSCR) and in every
    // interrupt's (FPDSCR): decaying signals otherwise hit the M7's slow denormal path. The NAM
    // engine relies on it; the other blocks don't mind.
    __set_FPSCR(__get_FPSCR() | (1u << 24) | (1u << 25));
    FPU->FPDSCR |= (1u << 24) | (1u << 25);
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
    // The D2 SRAM (0x30008000, 256 KB) is outside every linker section: 32 KB per slot, used by
    // the cab IR convolution (its buffers are read 1500 times a second; from SDRAM that cost 33 % CPU).
    static void* fastArenas[pa::kSlots];
    for (int s = 0; s < pa::kSlots; s++) fastArenas[s] = reinterpret_cast<void*>(0x30008000u + 0x8000u * uint32_t(s));
    static_assert(pa::kSlots * 0x8000u <= 0x40000u, "D2 SRAM is 256 KB");
    cfg.fastArenas = fastArenas;
    cfg.fastArenaBytes = 0x8000u;
    cfg.storage = &storage;
    cfg.sleepMs = SleepMs;
    // ITCM (0x00000000, 64 KB) holds no code or data in this build: the Cab's convolution buffers
    // go there (0-wait, no cache misses). Start at 0x1000 so no pointer is near null.
    pa::SetConvolverPool(reinterpret_cast<void*>(0x00001000u), pa::ConvolverPoolBytes());
    // The running neural capture: its weights and hot buffers (9 KB) in ITCM after the convolver's,
    // its ring buffers (100 KB) in the AXI SRAM the firmware doesn't use (it runs from the start of
    // the 480 KB the bootloader gives it).
    {
        const uintptr_t hot = (0x1000u + pa::ConvolverPoolBytes() + 31u) & ~uintptr_t(31);
        const uintptr_t axiFree = (reinterpret_cast<uintptr_t>(&__fini_array_end) + 31u) & ~uintptr_t(31);
        const uintptr_t axiEnd = 0x24000000u + 480u * 1024u;
        const bool fits = hot + pa::CaptureHotBytes() <= 0x10000u && axiFree + pa::CaptureStateBytes() <= axiEnd;
        gCapHot = hot; gCapAxi = fits ? axiFree : 0;
        if (fits)
            pa::SetCapturePool(reinterpret_cast<void*>(hot), pa::CaptureHotBytes(),
                               reinterpret_cast<void*>(axiFree), pa::CaptureStateBytes());
        ulog.Printf("capture memory: ITCM 0x%05lx, AXI SRAM 0x%08lx (%lu KB free after it)%s", (unsigned long)hot,
                    (unsigned long)axiFree, (unsigned long)((axiEnd - axiFree - pa::CaptureStateBytes()) / 1024u),
                    fits ? "" : " DOESN'T FIT: captures use the slot arena (slow)");
    }
    pa::SetCaptureSource(CaptureLookup);
    engine.Init(cfg);
    engine.SetMasterKnob(hw.adc.GetFloat(0));

    pa::DeviceInfo info;
    MakeSerial(info.serial);
    server.Init(&engine, info);
    espLink.Init(&server, UartWrite, nullptr);
    server.SetEspTransport(espLink.Transport());   // USB -> ESP32 pass-through (ESP32 updates)
#if PA_USB_LOG
    espLink.SetTap(LogFrame, nullptr);
#endif
    NVIC_DisableIRQ(DMA1_Stream5_IRQn);   // same race as the restart in the main loop
    uart.DmaListenStart(uartDma, sizeof uartDma, UartRx, nullptr);
    NVIC_EnableIRQ(DMA1_Stream5_IRQn);
    InstallUartGuard();

    files.Init(&qspiFlash);
    fwUpdate.Init(&qspiWhole, fwBuf);
    irLib.Init(irMem);
    pa::SetIrLibrary(&irLib);
    for (int i = 0; i < files.Count(2); i++) OnFileChanged(nullptr, *files.At(2, i), true);
    server.SetFiles(&files, OnFileChanged, nullptr);
    engine.FilesChanged();   // the boot preset may use a capture: the files are readable only now
    server.SetFirmware(&fwUpdate);
    usbLink.Init(&server, UsbFrameWrite, nullptr);
    ulog.SetFrameSink(UsbFrameSink, nullptr);

    cpu.Init(hw.AudioSampleRate(), hw.AudioBlockSize());
    btRx.Init();
    hw.StartAudio(AudioCallback);
    engine.SetAudioRunning(true);

    uint32_t lastSlow = 0, clipUntil = 0;
    float pot = hw.adc.GetFloat(0);
    bool pairingSent = false;
    bool chord = false;   // both buttons have been down together since they were last both up
    bool btStartTried = false;
#if PA_USB_LOG
    uint32_t lastLog = 0;
    bool bootLogged = false;
#endif

    memcpy(&lastHang, const_cast<const HangExtra*>(&hangExtra), sizeof lastHang);
    hangExtra.magic = 0;
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;   // cycle counter for the timing debug
    DWT->CYCCNT = 0;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
    engine.DebugChain().SetCycleCounter([]() -> uint32_t { return DWT->CYCCNT; });
    StartHangDetector();
    for (;;) {
        pa_heartbeat++;
        for (int s = 0; s < 8; s++) pa_slotTypes[s] = engine.GetChain().TypeAt(s);
        const uint32_t now = System::GetNow();
        // A UART error stopped the receiver (ESP32 reset): start it again, at most 10 times a second.
        // The UART's DMA interrupt stays masked meanwhile: libDaisy records which UART owns the DMA only
        // after starting it, and ignores (never clears) an interrupt that comes before, which then
        // fires forever. Unmasked afterwards, a pending one is handled normally.
        static uint32_t lastUartRestart = 0;
        if (!uart.IsListening() && now - lastUartRestart >= 100) {
            lastUartRestart = now;
            NVIC_DisableIRQ(DMA1_Stream5_IRQn);
            uart.DmaListenStop();
            uart.DmaListenStart(uartDma, sizeof uartDma, UartRx, nullptr);
            NVIC_EnableIRQ(DMA1_Stream5_IRQn);
            uartRestarts++;
        }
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
            ulog.Printf("%6lu status: fw %u.%u.%u preset %d cpu %u%% hp %s btn %c%c | ESP link rx %lu tx %lu bad %lu uart restarts %lu | log dropped %lu",
                        now, info.fwDaisy[0], info.fwDaisy[1], info.fwDaisy[2], engine.Current() + 1,
                        unsigned(cpu.GetAvgCpuLoad() * 100.f + 0.5f), hpDet.Read() ? "in" : "out",
                        btnUp.Pressed() ? 'U' : '-', btnDn.Pressed() ? 'D' : '-',
                        logRx, logTx, espLink.BadFrames(), (unsigned long)uartRestarts, ulog.Dropped());
            float inPk, outPk;
            engine.TakeLogMeters(inPk, outPk);
            ulog.Printf("%6lu audio: pot %d%% in %d dBFS out %d dBFS tuner %s hp amp %s chain resets %lu cpu %d%%",
                        now, int(pot * 100.f + 0.5f), PeakDb(inPk), PeakDb(outPk),
                        engine.TunerOn() ? "ON (output muted)" : "off", hpEn.Read() ? "enabled" : "muted",
                        (unsigned long)engine.ChainFaults(), int(cpu.GetAvgCpuLoad() * 100.f + 0.5f));
            ulog.Printf("%6lu capture: last load %d, pool ITCM 0x%05lx AXI 0x%08lx", now, pa::CaptureLastLoad(),
                        (unsigned long)gCapHot, (unsigned long)gCapAxi);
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
            for (int s = 0; s < pa::kSlots; s++) {   // level after each running block (left channel)
                float pk, dc, rms;
                if (!engine.DebugChain().TakeSlotStats(s, pk, dc, rms)) continue;
                const pa::BlockDesc* d = pa::FindBlock(engine.GetChain().TypeAt(s));
                uint32_t cavg, cmax;
                engine.DebugChain().TakeCycles(s, cavg, cmax);
                // CPU in tenths of a percent of one 48-sample buffer (1 ms = 480 000 cycles at 480 MHz)
                const uint32_t budget = uint32_t(480000000.f / hw.AudioSampleRate() * hw.AudioBlockSize());
                ulog.Printf("%6lu   after slot %d %-12s peak %d rms %d dc %c%d dBFS cpu %lu/%lu permille",
                            now, s + 1, d ? d->name : "?", PeakDb(pk), PeakDb(rms), dc < 0 ? '-' : '+',
                            PeakDb(fabsf(dc)), (unsigned long)(cavg * 1000ull / budget),
                            (unsigned long)(cmax * 1000ull / budget));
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
                } else if (strncmp(cmd, "preset ", 7) == 0) {
                    int p = atoi(cmd + 7);
                    ulog.Printf("cmd: load preset %d: status %d", p, int(engine.LoadPreset(p - 1)));
                } else if (strncmp(cmd, "factory ", 8) == 0) {
                    // Replace saved preset N with today's factory version (saved copies override it).
                    static pa_preset_t DSY_SDRAM_BSS factory[PA_PRESET_COUNT];
                    const int p = atoi(cmd + 8);
                    pa_status_t st = PA_ERR_BAD_ARG;
                    if (p >= 1 && p <= int(PA_PRESET_COUNT)) {
                        pa::MakeFactoryBank(factory);
                        st = engine.SavePreset(p - 1, &factory[p - 1]);
                    }
                    ulog.Printf("cmd: preset %d reset to factory: status %d", p, int(st));
                } else if (strcmp(cmd, "reboot") == 0) {
                    ulog.Printf("cmd: rebooting");
                    for (uint32_t t0 = System::GetNow(); System::GetNow() - t0 < 100;) ulog.Flush();
                    NVIC_SystemReset();
                } else if (strcmp(cmd, "irs") == 0) {
                    for (int i = 0; i < files.Count(2); i++) {
                        const pa::FileStore::Entry* e = files.At(2, i);
                        ulog.Printf("cmd: IR %06lx \"%s\" %lu B %s", (unsigned long)e->id, e->name,
                                    (unsigned long)e->size, irLib.Get(e->id) ? "loaded" : "NOT LOADED");
                    }
                } else if (strncmp(cmd, "param ", 6) == 0) {   // param SLOT INDEX VALUE (slot 1-8)
                    int sl = 0, pi = 0; float v = 0.f, got = 0.f;
                    sl = atoi(cmd + 6);
                    const char* q = strchr(cmd + 6, ' ');
                    if (q) { pi = atoi(q + 1); q = strchr(q + 1, ' '); }
                    if (q) v = strtof(q + 1, nullptr);
                    const int st = q ? int(engine.SetParam(sl - 1, pi, v, &got)) : -1;
                    ulog.Printf("cmd: slot %d param %d = %d/100 -> status %d", sl, pi, int(v * 100.f), st);
                } else if (strncmp(cmd, "test ", 5) == 0) {
                    testSignal = atoi(cmd + 5);
                    ulog.Printf("cmd: test signal %d (0 off, 1 sine, 2 noise, 3 hot noise, 4 bursts)", int(testSignal));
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
        // A preset steps when its button is released alone. Once both have been down together (a
        // pairing hold, or any chord), no release counts until both are up: they never come up in the
        // same instant, and the second one used to step the preset.
        if (both) chord = true;
        if (btnUp.FallingEdge() && !btnDn.Pressed() && !chord) {
            engine.LoadPreset((engine.Current() + 1) % int(PA_PRESET_COUNT));
            server.PresetChangedByHardware();
        }
        if (btnDn.FallingEdge() && !btnUp.Pressed() && !chord) {
            engine.LoadPreset((engine.Current() + int(PA_PRESET_COUNT) - 1) % int(PA_PRESET_COUNT));
            server.PresetChangedByHardware();
        }
        if (!btnUp.Pressed() && !btnDn.Pressed()) { pairingSent = false; chord = false; }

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

        // ---- firmware update from the app: FW_END has verified the staged image
        if (server.TakeFirmwareInstall()) {
#if PA_USB_LOG
            ulog.Printf("%6lu fw: installing the new firmware", now);
#endif
            hpEn.Write(false);                 // mute the headphone amp: audio stops at the reset
            const bool ok = server.InstallFirmware();
#if PA_USB_LOG
            ulog.Printf("%6lu fw: %s", System::GetNow(), ok ? "installed, rebooting" : "install FAILED, keeping the running firmware");
#endif
            const uint32_t t0 = System::GetNow();
            while (System::GetNow() - t0 < 300) ulog.Flush();   // let the last progress frame and log out
            if (ok) NVIC_SystemReset();        // the bootloader loads the new image from QSPI
        }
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

        // ---- status LED: green = normal, amber = edited, blue = tuner, red flash = clipping,
        //      red/blue alternating = Bluetooth pairing window open
        const float bright = engine.Global(PA_G_LED) * 0.01f;
        const float shown = bright > 0.1f ? bright : 0.1f;   // pairing must be visible even with the LED dimmed off
        if (engine.TakeClipForLed()) clipUntil = now + 150;
        if (server.BtPairingOpen()) {
            if ((now / 300) % 2) led.Set(0.f, 0.f, shown); else led.Set(shown, 0.f, 0.f);
        } else if (now < clipUntil) led.Set(bright, 0.f, 0.f);
        else if (engine.TunerOn()) led.Set(0.f, 0.f, bright);
        else if (engine.Dirty()) led.Set(bright, 0.5f * bright, 0.f);
        else led.Set(0.f, bright, 0.f);
        led.Update();
    }
}
