// Neural amp captures: NAM A2-Lite models, played by the "Capture" amp block (blocks.cpp).
//
// File (FileStore kind 1): a .namb, TONE3000's binary form of a .nam, holding an A2-Lite WaveNet
// (23 layers of 3 channels, 1,871 weights, 48 kHz, about 8 KB). The app converts a .nam to it
// before uploading. The inference engine is TONE3000's nam-a2-engine (third_party, MIT): its
// Cortex-M7 kernels on the Daisy, the same code with plain C kernels on a computer.
//
// Memory for the one running capture (a preset has at most one amp block):
//   hot   nam_a2lite_t + nam_a2lite_weights_t, about 9 KB, read every sample: ITCM on the Daisy
//   state the ring buffers, about 100 KB: internal AXI SRAM on the Daisy
// Without a pool (computer tests), the block takes both from its slot's arena.
#pragma once
#include <cstddef>
#include <cstdint>

namespace pa {

constexpr uint8_t kFileCapture = 1;

struct CaptureInfo {
    const float* weights = nullptr;   // points into the file
    uint32_t weightCount = 0;
    bool hasLoudness = false;
    float loudnessDb = 0.f;           // as measured by the trainer
};

// Checks a .namb file: container, CRC, A2-Lite shape, 48 kHz. Fills info when it's usable.
bool CaptureParse(const uint8_t* file, size_t size, CaptureInfo* info);

// Where capture files come from (FileStore on the amp, a table in tests): file contents by ID,
// or null when the amp doesn't have it.
using CaptureLookup = const uint8_t* (*)(uint32_t id, size_t* size);
void SetCaptureSource(CaptureLookup lookup);
const uint8_t* CaptureFile(uint32_t id, size_t* size);

// Fast memory for the running capture. The Capture created last takes it over.
void SetCapturePool(void* hot, size_t hotBytes, void* state, size_t stateBytes);
size_t CaptureHotBytes();     // with 32 bytes of alignment slack
size_t CaptureStateBytes();   // likewise

class Block;
struct Arena;
// What the last capture load did, for the log: 1 loaded, 0 none chosen, -1 another Capture holds
// the memory, -2 file not found, -3 file refused, -4 weights refused.
int CaptureLastLoad();

Block* CreateCaptureBlock(float sr, Arena& arena);   // blocks.cpp's factory calls this

} // namespace pa
