// Daisy side of docs/protocol.md: decodes frames, drives the Engine, sends responses and events.
// Transport-agnostic: the UART/BLE link and (later) USB register a send function.
#pragma once
#include "../../common/pa_protocol.h"
#include "engine.h"
#include "file_store.h"
#include "fw_update.h"

namespace pa {

struct DeviceInfo {
#ifndef PA_FW_PATCH
#define PA_FW_PATCH 0
#endif
    uint8_t fwDaisy[3] = {0, 4, PA_FW_PATCH};   // 0.4: neural captures (0.3: firmware update from the app; 0.2: files, cab IRs)
    uint8_t hwRev = 1;               // Proto 1
    char serial[12] = {};
};

class ProtocolServer {
public:
    using SendFn = void (*)(void* ctx, const uint8_t* frame, size_t len);
    static constexpr int kMaxTransports = 2;

    void Init(Engine* engine, const DeviceInfo& info);
    int AddTransport(SendFn fn, void* ctx);                     // returns its id
    void OnFrame(int transport, const uint8_t* buf, size_t len);
    // The transport that leads to the ESP32 (the UART). ESP32-local messages (0xE*) arriving on any
    // other transport (USB) are passed through to it unchanged, and its answers come back: this is
    // how a computer updates the ESP32 firmware through the Daisy's USB port (tools/amp_usb.py esp-flash).
    void SetEspTransport(int t) { espT_ = t; }
    void Poll(uint32_t nowMs);                                  // periodic events

    // Files (§4.8). onChange runs on the main loop after a file is stored (added) or deleted.
    using FileFn = void (*)(void* ctx, const FileStore::Entry& e, bool added);
    void SetFiles(FileStore* files, FileFn onChange, void* ctx);

    // Firmware update (§4.9). After FW_END has verified the staged image, the main loop takes the
    // install request, calls InstallFirmware() (a few seconds) and, if that succeeds, resets.
    void SetFirmware(FwUpdate* fw) { fw_ = fw; }
    bool TakeFirmwareInstall() { const bool r = installPending_; installPending_ = false; return r; }
    bool InstallFirmware();   // sends FW_PROGRESS installing / done / failed to the updating transport

    // hardware-originated changes
    void PresetChangedByHardware();
    void RequestBtPairing(int transport);                       // both buttons held

    // status inputs from the board
    void SetHardwareStatus(bool hpPlugged, bool usbAudio, uint8_t cpuPct);
    bool BtPairingOpen() const { return btPairing_; }   // from the ESP32's BT_INFO

private:
    void Send(int t, uint8_t type, uint8_t seq, const void* payload, uint16_t len);
    void Broadcast(uint8_t type, const void* payload, uint16_t len, int except = -1);
    void Ack(int t, uint8_t seq, pa_status_t st, uint16_t detail = 0);
    void SendPresetData(int t, uint8_t seq, uint8_t type, int index, int except = -1);
    int MissingFiles(const pa_preset_t& pr) const;
    void SendCatalogEntry(int t, uint8_t seq, uint16_t index);
    void SendPresetChanged();
    void SendStatus();
    void HandleFile(int t, uint8_t type, uint8_t seq, const uint8_t* p, uint16_t n);
    void HandleFirmware(int t, uint8_t type, uint8_t seq, const uint8_t* p, uint16_t n);
    void FwProgress(uint8_t stage, uint8_t pct);
    void UpdateStorageStatus();

    Engine* e_ = nullptr;
    DeviceInfo info_;
    struct Tx { SendFn fn; void* ctx; } tx_[kMaxTransports] = {};
    int txCount_ = 0;
    uint8_t frame_[PA_MAX_FRAME];
    uint8_t payload_[PA_MAX_PAYLOAD];

    pa_status_msg_t status_ = {}, lastSent_ = {};
    uint8_t espFw_[3] = {0, 0, 0};
    int espT_ = -1;               // transport to the ESP32
    int proxyT_ = -1;             // transport whose ESP32-local requests were passed through last
    uint32_t proxyMs_ = 0;        // when (answers go back to it for kProxyMs after that)
    static constexpr uint32_t kProxyMs = 30000;   // ESP_FW_BEGIN erases the update slot first: seconds
    bool btPairing_ = false;
    uint32_t lastStatusMs_ = 0, lastTunerMs_ = 0, lastMeterMs_ = 0, nowMs_ = 0;
    uint8_t mySeq_ = 0;
    bool meterOn_ = false;
    FileStore* files_ = nullptr;
    FileFn fileFn_ = nullptr;
    void* fileCtx_ = nullptr;
    int uploadT_ = -1;            // transport that owns the current upload
    FwUpdate* fw_ = nullptr;
    int fwT_ = -1;                // transport that owns the firmware update
    uint32_t fwChunks_ = 0;
    bool installPending_ = false;
    uint32_t chunks_ = 0;         // FILE_CHUNKs since FILE_BEGIN (ACK every 8th)   // LEVEL_METER stream, switched with SET_GLOBAL key 100 (not persisted)
};

} // namespace pa
