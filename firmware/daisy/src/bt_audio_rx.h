// Bluetooth music from the ESP32: I2S on SAI2 block B (Daisy is the clock slave), resampled to 48 kHz.
//
// Wiring (Proto 1): ESP IO26 BCK -> PA2 SAI2_SCK_B (pin 35), IO25 WS -> PG9 SAI2_FS_B (pin 34),
// IO22 DOUT -> PA0 SAI2_SD_B (pin 32). 16-bit stereo, standard I2S (Philips), 44.1 kHz usually.
//
// libDaisy's SaiHandle always generates the clocks, so this drives the SAI registers directly.
// A circular DMA fills a ring in D2 SRAM (not cached); there is no interrupt: the audio callback reads
// the DMA position. The ESP32 and the Daisy run on different crystals, so the resampler's speed follows
// the ring's fill level (about 6 ms of audio) and never drifts. The input rate is measured from the
// DMA progress, so 32/44.1/48 kHz streams all work without telling the Daisy.
#pragma once
#include "daisy_seed.h"
#include <cmath>

namespace btrx {

constexpr uint32_t kFrames = 2048;              // stereo int16 frames in the ring (~46 ms at 44.1 kHz)
constexpr uint32_t kHalfwords = kFrames * 2;
constexpr float kTargetFill = 288.f;            // frames kept between the DMA and the reader
static int16_t DMA_BUFFER_MEM_SECTION ring[kHalfwords];   // header used by main.cpp only

class Rx {
public:
    void Init()
    {
        __HAL_RCC_GPIOA_CLK_ENABLE();
        __HAL_RCC_GPIOG_CLK_ENABLE();
        __HAL_RCC_SAI2_CLK_ENABLE();   // kernel clock: PLL3 (libDaisy sets SAI23 there); unused as slave
        __HAL_RCC_DMA2_CLK_ENABLE();

        GPIO_InitTypeDef g = {};
        g.Mode = GPIO_MODE_AF_PP;
        g.Pull = GPIO_PULLDOWN;   // ESP32 missing or in reset: lines read 0, no clock, silence
        g.Speed = GPIO_SPEED_FREQ_LOW;
        g.Pin = GPIO_PIN_0; g.Alternate = GPIO_AF10_SAI2; HAL_GPIO_Init(GPIOA, &g);   // SD_B
        g.Pin = GPIO_PIN_2; g.Alternate = GPIO_AF8_SAI2;  HAL_GPIO_Init(GPIOA, &g);   // SCK_B
        g.Pin = GPIO_PIN_9; g.Alternate = GPIO_AF10_SAI2; HAL_GPIO_Init(GPIOG, &g);   // FS_B

        dma_.Instance = DMA2_Stream5;   // free in libDaisy (it uses DMA1 0-6, DMA2 0-4)
        dma_.Init.Request = DMA_REQUEST_SAI2_B;
        dma_.Init.Direction = DMA_PERIPH_TO_MEMORY;
        dma_.Init.PeriphInc = DMA_PINC_DISABLE;
        dma_.Init.MemInc = DMA_MINC_ENABLE;
        dma_.Init.PeriphDataAlignment = DMA_PDATAALIGN_HALFWORD;
        dma_.Init.MemDataAlignment = DMA_MDATAALIGN_HALFWORD;
        dma_.Init.Mode = DMA_CIRCULAR;
        dma_.Init.Priority = DMA_PRIORITY_HIGH;
        dma_.Init.FIFOMode = DMA_FIFOMODE_DISABLE;
        ok_ = HAL_DMA_Init(&dma_) == HAL_OK;
        // Not started here: main.cpp calls Begin() a few seconds after boot, so the USB serial
        // commands (dfu) stay reachable even if the receiver misbehaves.
    }

    void Begin() { if (ok_ && !started_) { started_ = true; Start(); } }
    void Stop()
    {
        started_ = false;
        restarting_ = true;
        SAI2_Block_B->CR1 &= ~(SAI_xCR1_SAIEN | SAI_xCR1_DMAEN);
        DMA2_Stream5->CR &= ~DMA_SxCR_EN;
    }
    bool Started() const { return started_; }

    // Main loop: restart the SAI if it lost frame sync (the ESP32 rebooted or changed rate).
    void Service()
    {
        if (!ok_ || !started_) return;
        const uint32_t now = daisy::System::GetNow();
        if (now - lastRestart_ < 100) return;   // at most 10 restarts a second
        uint32_t sr = SAI2_Block_B->SR;
        if (sr & (SAI_xSR_AFSDET | SAI_xSR_LFSDET | SAI_xSR_OVRUDR)) {
            lastRestart_ = now;
            lastSr_ = sr;
            Start();
            restarts_++;
        }
    }

    // Audio callback: n frames at 48 kHz into l/r (overwritten). Silence when no stream.
    void Read(float* l, float* r, size_t n)
    {
        const uint32_t w = WritePos();
        // ---- measure the input rate over ~0.5 s of output
        rateIn_ += (w - lastW_ + kFrames) % kFrames;
        lastW_ = w;
        rateOut_ += n;
        if (rateOut_ >= 24000) {
            float hz = float(rateIn_) * 48000.f / float(rateOut_);
            uint32_t snap = 0;
            static const uint32_t kRates[] = {16000, 32000, 44100, 48000};
            for (uint32_t c : kRates) if (fabsf(hz - float(c)) < 0.03f * float(c)) snap = c;
            if (snap != inRate_) { inRate_ = snap; resync_ = true; }
            rateIn_ = rateOut_ = 0;
        }
        if (!inRate_ || restarting_) {
            for (size_t i = 0; i < n; i++) l[i] = r[i] = 0.f;
            resync_ = true;
            return;
        }
        // ---- keep the reader a fixed distance behind the DMA
        float fill = float((w - ri_ + kFrames) % kFrames) - frac_;
        if (resync_ || fill < 8.f || fill > float(kFrames) - 64.f) {
            if (!resync_) resyncs_++;
            ri_ = (w + kFrames - uint32_t(kTargetFill)) % kFrames;
            frac_ = 0.f;
            fillS_ = kTargetFill;
            resync_ = false;
            fill = kTargetFill;
        }
        fillS_ += 0.002f * (fill - fillS_);
        float corr = (fillS_ - kTargetFill) * 2e-5f;   // +-100 frames -> +-0.2 %
        corr = corr > 0.005f ? 0.005f : (corr < -0.005f ? -0.005f : corr);
        const float step = float(inRate_) / 48000.f * (1.f + corr);
        fillNow_ = fill;

        for (size_t i = 0; i < n; i++) {
            // 4-point Hermite between frames ri_ and ri_+1
            uint32_t i0 = (ri_ + kFrames - 1) % kFrames, i1 = ri_, i2 = (ri_ + 1) % kFrames, i3 = (ri_ + 2) % kFrames;
            l[i] = Hermite(ring[2 * i0], ring[2 * i1], ring[2 * i2], ring[2 * i3], frac_);
            r[i] = Hermite(ring[2 * i0 + 1], ring[2 * i1 + 1], ring[2 * i2 + 1], ring[2 * i3 + 1], frac_);
            frac_ += step;
            while (frac_ >= 1.f) { frac_ -= 1.f; ri_ = (ri_ + 1) % kFrames; }
        }
    }

    // diagnostics (main loop)
    bool Ok() const { return ok_; }
    uint32_t InRate() const { return inRate_; }      // 0: no I2S clock from the ESP32
    int Fill() const { return int(fillNow_); }
    uint32_t Resyncs() const { return resyncs_; }
    uint32_t Restarts() const { return restarts_; }
    uint32_t LastSr() const { return lastSr_; }

private:
    static float Hermite(int16_t a, int16_t b, int16_t c, int16_t d, float t)
    {
        const float k = 1.f / 32768.f;
        float y0 = a * k, y1 = b * k, y2 = c * k, y3 = d * k;
        float c1 = 0.5f * (y2 - y0);
        float c2 = y0 - 2.5f * y1 + 2.f * y2 - 0.5f * y3;
        float c3 = 0.5f * (y3 - y0) + 1.5f * (y1 - y2);
        return ((c3 * t + c2) * t + c1) * t + y1;
    }

    uint32_t WritePos() const
    {
        uint32_t hw = kHalfwords - __HAL_DMA_GET_COUNTER(&dma_);
        return (hw / 2) % kFrames;   // whole frames written so far
    }

    void Start()
    {
        restarting_ = true;
        SAI_Block_TypeDef* b = SAI2_Block_B;
        b->CR1 &= ~(SAI_xCR1_SAIEN | SAI_xCR1_DMAEN);
        for (int i = 0; i < 100000 && (b->CR1 & SAI_xCR1_SAIEN); i++) {}
        // Stop the stream by hand: HAL_DMA_Abort waits on HAL_GetTick with no other way out.
        DMA2_Stream5->CR &= ~DMA_SxCR_EN;
        for (int i = 0; i < 100000 && (DMA2_Stream5->CR & DMA_SxCR_EN); i++) {}
        dma_.State = HAL_DMA_STATE_READY;
        __HAL_UNLOCK(&dma_);
        // slave receiver, 16-bit data, sampled on the rising SCK edge (I2S), asynchronous
        b->CR1 = (3u << SAI_xCR1_MODE_Pos) | (4u << SAI_xCR1_DS_Pos) | SAI_xCR1_CKSTR;
        b->CR2 = (2u << SAI_xCR2_FTH_Pos) | SAI_xCR2_FFLUSH;
        // 32-bit frame, FS active low for 16 bits = left channel, one bit before the data (Philips)
        b->FRCR = (31u << SAI_xFRCR_FRL_Pos) | (15u << SAI_xFRCR_FSALL_Pos) | SAI_xFRCR_FSDEF | SAI_xFRCR_FSOFF;
        b->SLOTR = (1u << SAI_xSLOTR_NBSLOT_Pos) | (3u << SAI_xSLOTR_SLOTEN_Pos);   // 2 slots of 16 bits
        b->CLRFR = 0x77;
        HAL_DMA_Start(&dma_, uint32_t(&b->DR), uint32_t(ring), kHalfwords);
        lastW_ = 0;
        b->CR1 |= SAI_xCR1_DMAEN;
        b->CR1 |= SAI_xCR1_SAIEN;
        resync_ = true;
        restarting_ = false;
    }

    DMA_HandleTypeDef dma_ = {};
    bool ok_ = false, started_ = false;
    uint32_t lastRestart_ = 0, lastSr_ = 0;
    volatile bool restarting_ = false, resync_ = true;
    uint32_t ri_ = 0, lastW_ = 0, rateIn_ = 0, rateOut_ = 0;
    float frac_ = 0.f, fillS_ = kTargetFill;
    volatile float fillNow_ = 0.f;
    volatile uint32_t inRate_ = 0, resyncs_ = 0, restarts_ = 0;
};

} // namespace btrx
