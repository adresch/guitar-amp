#include "protocol_server.h"
#include <cmath>
#include <cstring>

namespace pa {
namespace {

// Little-endian payload writer with a hard capacity limit.
struct Writer {
    uint8_t* p; size_t cap, n = 0; bool ok = true;
    Writer(uint8_t* buf, size_t c) : p(buf), cap(c) {}
    void Bytes(const void* d, size_t len)
    {
        if (n + len > cap) { ok = false; return; }
        memcpy(p + n, d, len); n += len;
    }
    void U8(uint8_t v) { Bytes(&v, 1); }
    void U16(uint16_t v) { uint8_t b[2] = {uint8_t(v), uint8_t(v >> 8)}; Bytes(b, 2); }
    void U32(uint32_t v) { Bytes(&v, 4); }
    void F32(float v) { Bytes(&v, 4); }    // Cortex-M7 and every host we target are little-endian
    void Str(const char* s, size_t field)
    {
        if (n + field > cap) { ok = false; return; }
        memset(p + n, 0, field);
        if (s) { size_t l = strlen(s); memcpy(p + n, s, l < field ? l : field); }
        n += field;
    }
};

} // namespace

void ProtocolServer::Init(Engine* engine, const DeviceInfo& info)
{
    e_ = engine;
    info_ = info;
    status_.battery_pct = engine->Caps().battery ? 0 : PA_BATTERY_NONE;
    status_.minutes_left = engine->Caps().battery ? 0 : PA_MINUTES_NONE;
}

static uint32_t U32At(const uint8_t* p) { uint32_t v; memcpy(&v, p, 4); return v; }

void ProtocolServer::SetFiles(FileStore* files, FileFn onChange, void* ctx)
{
    files_ = files;
    fileFn_ = onChange;
    fileCtx_ = ctx;
    UpdateStorageStatus();
}

void ProtocolServer::UpdateStorageStatus()
{
    if (!files_) return;
    const uint32_t b = files_->FreeBytes();
    status_.storage_free_mb = b ? (b + (1u << 20) - 1) >> 20 : 0;   // rounded up: 0 only when full
}

void ProtocolServer::HandleFile(int t, uint8_t type, uint8_t seq, const uint8_t* p, uint16_t n)
{
    if (!files_) { Ack(t, seq, PA_ERR_UNKNOWN_TYPE, type); return; }
    switch (type) {
    case PA_FILE_LIST: {
        if (n < 3) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        const uint8_t kind = p[0];
        const uint16_t first = uint16_t(p[1] | (p[2] << 8));
        const int total = files_->Count(kind);
        Writer w(payload_, sizeof payload_);
        w.U8(kind); w.U16(uint16_t(total)); w.U16(first); w.U8(0);
        uint8_t count = 0;
        for (int i = first; i < total && count < 16; i++, count++) {
            const FileStore::Entry* e = files_->At(kind, i);
            w.U32(e->id); w.U32(e->size); w.Str(e->name, 32);
        }
        payload_[5] = count;
        Send(t, PA_FILE_LIST_RESP, seq, payload_, uint16_t(w.n));
        return;
    }
    case PA_FILE_BEGIN: {
        if (n < 41) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        if (files_->Uploading() && uploadT_ != t) { Ack(t, seq, PA_ERR_BUSY); return; }
        char name[32];
        memcpy(name, p + 9, 32);
        uint16_t chunk = 0;
        const pa_status_t st = files_->Begin(p[0], U32At(p + 1), U32At(p + 5), name, &chunk);
        uploadT_ = st == PA_OK ? t : -1;
        chunks_ = 0;
        Ack(t, seq, st, chunk);
        return;
    }
    case PA_FILE_CHUNK: {
        if (n < 5) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        if (uploadT_ != t) { Ack(t, seq, PA_ERR_WRONG_STATE); return; }
        // ACK by position, not by count, so a resent window can't shift it: the chunk that ends
        // each 8-chunk window, the file's last chunk, and any chunk that fails.
        const uint32_t off = U32At(p);
        const pa_status_t st = files_->Chunk(off, p + 4, n - 4u);
        const bool windowEnd = ((off / FileStore::kMaxChunk) & 7u) == 7u || off + (n - 4u) >= files_->UploadSize();
        chunks_++;
        if (st != PA_OK || windowEnd) Ack(t, seq, st, uint16_t(chunks_));
        return;
    }
    case PA_FILE_END: {
        if (uploadT_ != t) { Ack(t, seq, PA_ERR_WRONG_STATE); return; }
        uint32_t id = 0;
        const pa_status_t st = files_->End(&id);
        uploadT_ = -1;
        Ack(t, seq, st);
        if (st != PA_OK) return;
        const FileStore::Entry* e = files_->Find(id);
        if (!e) return;
        if (fileFn_) fileFn_(fileCtx_, *e, true);
        Writer w(payload_, sizeof payload_);
        w.U8(e->kind); w.U32(e->id); w.Str(e->name, 32);
        Broadcast(PA_FILE_ADDED, payload_, uint16_t(w.n));
        UpdateStorageStatus();
        return;
    }
    case PA_FILE_DELETE: {
        if (n < 4) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        const FileStore::Entry* e = files_->Find(U32At(p));
        if (!e) { Ack(t, seq, PA_ERR_NOT_FOUND); return; }
        const FileStore::Entry copy = *e;
        const pa_status_t st = files_->Delete(copy.id);
        if (st == PA_OK && fileFn_) fileFn_(fileCtx_, copy, false);
        Ack(t, seq, st);
        UpdateStorageStatus();
        return;
    }
    }
}

int ProtocolServer::AddTransport(SendFn fn, void* ctx)
{
    if (txCount_ >= kMaxTransports) return -1;
    tx_[txCount_] = {fn, ctx};
    return txCount_++;
}

void ProtocolServer::Send(int t, uint8_t type, uint8_t seq, const void* payload, uint16_t len)
{
    if (t < 0 || t >= txCount_) return;
    size_t n = pa_frame_build(frame_, sizeof frame_, type, seq, payload, len);
    if (n) tx_[t].fn(tx_[t].ctx, frame_, n);
}

void ProtocolServer::Broadcast(uint8_t type, const void* payload, uint16_t len, int except)
{
    for (int t = 0; t < txCount_; t++) if (t != except) Send(t, type, 0, payload, len);
}

void ProtocolServer::Ack(int t, uint8_t seq, pa_status_t st, uint16_t detail)
{
    pa_ack_t a = {uint8_t(st), detail};
    Send(t, PA_ACK, seq, &a, sizeof a);
}

// File parameters (cab IRs) that point at a file no longer stored: those blocks fall back to
// their built-in model.
int ProtocolServer::MissingFiles(const pa_preset_t& pr) const
{
    if (!files_) return 0;
    int n = 0;
    for (const pa_slot_t& s : pr.slots) {
        const BlockDesc* d = s.type_id ? FindBlock(s.type_id) : nullptr;
        if (!d) continue;
        for (int i = 0; i < d->paramCount; i++) {
            if (d->params[i].unit != PA_UNIT_FILE) continue;
            const uint32_t id = uint32_t(roundf(s.values[i]));
            if (id != 0 && !files_->Find(id)) n++;
        }
    }
    return n;
}

void ProtocolServer::SendPresetData(int t, uint8_t seq, uint8_t type, int index, int except)
{
    // Built byte by byte: in pa_preset_data_t the preset sits at offset 3, which is not
    // word-aligned, so it is never accessed through that struct here.
    const bool edit = index == PA_EDIT_BUFFER;
    const pa_preset_t& pr = edit ? e_->Edit() : e_->Stored(index);
    const uint16_t len = uint16_t(3 + sizeof(pa_preset_t));
    payload_[0] = uint8_t(edit ? e_->Current() : index);
    payload_[1] = edit ? (e_->Dirty() ? 1 : 0) : 0;
    payload_[2] = uint8_t(MissingFiles(pr));
    memcpy(payload_ + 3, &pr, sizeof pr);
    if (t >= 0) Send(t, type, seq, payload_, len);
    else Broadcast(type, payload_, len, except);
}

void ProtocolServer::SendCatalogEntry(int t, uint8_t seq, uint16_t index)
{
    const BlockDesc& d = CatalogAt(index);
    Writer w(payload_, sizeof payload_);
    w.U16(uint16_t(CatalogCount()));
    w.U16(index);
    w.U16(d.typeId);
    w.Str(d.key, 24);
    w.Str(d.name, 20);
    w.U16(d.cpuCost);
    w.U8(d.stereo ? 1 : 0);
    w.U8(d.paramCount);
    for (int i = 0; i < d.paramCount; i++) {
        const ParamDesc& p = d.params[i];
        w.Str(p.key, 16);
        w.Str(p.name, 16);
        w.U8(p.unit); w.U8(p.curve); w.U8(p.flags);
        w.F32(p.min); w.F32(p.max); w.F32(p.def);
        w.U8(p.enumCount);
        for (int k = 0; k < p.enumCount; k++) w.Str(p.enumLabels[k], 12);
    }
    if (!w.ok) { Ack(t, seq, PA_ERR_BAD_ARG, index); return; }
    Send(t, PA_CATALOG_ENTRY, seq, payload_, uint16_t(w.n));
}

void ProtocolServer::SendPresetChanged()
{
    uint8_t p[2] = {uint8_t(e_->Current()), uint8_t(e_->Dirty() ? 1 : 0)};
    Broadcast(PA_PRESET_CHANGED, p, 2);
}

void ProtocolServer::PresetChangedByHardware() { SendPresetChanged(); }

void ProtocolServer::RequestBtPairing(int t)
{
    uint8_t on = 1;
    if (++mySeq_ == 0) mySeq_ = 1;
    Send(t, PA_BT_PAIRING, mySeq_, &on, 1);
}

void ProtocolServer::SetHardwareStatus(bool hp, bool usb, uint8_t cpu)
{
    status_.hp_plugged = hp ? 1 : 0;
    status_.usb_audio = usb ? 1 : 0;
    status_.cpu_pct = cpu;
}

void ProtocolServer::SendStatus()
{
    lastSent_ = status_;
    lastStatusMs_ = nowMs_;
    Broadcast(PA_STATUS, &status_, sizeof status_);
}

void ProtocolServer::Poll(uint32_t now)
{
    nowMs_ = now;
    // STATUS: on a meaningful change (at most twice a second), and a 5 s heartbeat
    bool changed = status_.hp_plugged != lastSent_.hp_plugged || status_.usb_audio != lastSent_.usb_audio ||
                   status_.a2dp != lastSent_.a2dp || status_.battery_pct != lastSent_.battery_pct ||
                   status_.charging != lastSent_.charging ||
                   (status_.cpu_pct > lastSent_.cpu_pct ? status_.cpu_pct - lastSent_.cpu_pct
                                                        : lastSent_.cpu_pct - status_.cpu_pct) >= 5;
    if ((changed && now - lastStatusMs_ >= 500) || now - lastStatusMs_ >= 5000) SendStatus();

    pa_tuner_data_t td;
    if (e_->TunerOn() && now - lastTunerMs_ >= 50 && e_->TunerPoll(td)) {
        lastTunerMs_ = now;
        Broadcast(PA_TUNER_DATA, &td, sizeof td);
    }

    if (meterOn_ && now - lastMeterMs_ >= 100) {
        lastMeterMs_ = now;
        float in, out; bool clip;
        e_->TakeMeters(in, out, clip);
        int8_t m[3] = {int8_t(clampf(linToDb(in), -120.f, 0.f)), int8_t(clampf(linToDb(out), -120.f, 0.f)),
                       int8_t(clip ? 1 : 0)};
        Broadcast(PA_LEVEL_METER, m, 3);
    }
}

void ProtocolServer::OnFrame(int t, const uint8_t* buf, size_t len)
{
    pa_frame_t f;
    if (pa_frame_parse(buf, len, &f) != PA_OK) return;   // corrupt: the sender times out and retries
    const uint8_t* p = f.payload;
    const uint16_t n = f.len;
    const uint8_t seq = f.seq;
    auto need = [&](uint16_t k) { if (n < k) { Ack(t, seq, PA_ERR_BAD_ARG); return false; } return true; };

    // Pass-through to the ESP32 (see SetEspTransport). BT_INFO is the ESP32's own event, not a request.
    if (espT_ >= 0 && t != espT_ && t < txCount_ && pa_is_esp_local(f.type) && f.type != PA_BT_INFO) {
        proxyT_ = t;
        proxyMs_ = nowMs_;
        tx_[espT_].fn(tx_[espT_].ctx, buf, len);
        return;
    }
    // ...and the ESP32's answers back: ACKs and BT_INFO with a sequence number (replies, not events)
    // and update progress. The Daisy still handles them below (its own ACKs are ignored anyway).
    if (t == espT_ && proxyT_ >= 0 && nowMs_ - proxyMs_ < kProxyMs &&
        (f.type == PA_ESP_FW_PROGRESS || (seq != 0 && (f.type == PA_ACK || f.type == PA_BT_INFO))))
        tx_[proxyT_].fn(tx_[proxyT_].ctx, buf, len);

    switch (f.type) {
    case PA_HELLO: {
        if (!need(2)) return;
        pa_hello_resp_t r = {};
        r.proto_major = PA_PROTO_MAJOR;
        r.proto_minor = PA_PROTO_MINOR;
        memcpy(r.fw_daisy, info_.fwDaisy, 3);
        memcpy(r.fw_esp, espFw_, 3);
        r.hw_rev = info_.hwRev;
        memcpy(r.serial, info_.serial, sizeof r.serial);
        r.catalog_hash = CatalogHash();
        r.preset_count = PA_PRESET_COUNT;
        r.slot_count = PA_SLOT_COUNT;
        Send(t, PA_HELLO_RESP, seq, &r, sizeof r);
        SendStatus();
        return;
    }
    case PA_PING: Ack(t, seq, PA_OK); return;

    case PA_GET_CATALOG: {
        if (!need(2)) return;
        uint16_t idx = uint16_t(p[0] | (p[1] << 8));
        if (idx >= CatalogCount()) { Ack(t, seq, PA_ERR_NOT_FOUND, idx); return; }
        SendCatalogEntry(t, seq, idx);
        return;
    }

    case PA_GET_PRESET_LIST: {
        if (!need(2)) return;
        unsigned first = p[0], count = p[1];
        if (first >= PA_PRESET_COUNT) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        if (count > 16) count = 16;
        if (first + count > PA_PRESET_COUNT) count = PA_PRESET_COUNT - first;
        Writer w(payload_, sizeof payload_);
        w.U8(uint8_t(first)); w.U8(uint8_t(count));
        for (unsigned i = first; i < first + count; i++) {
            const pa_preset_t& pr = e_->Stored(int(i));
            w.Bytes(pr.name, 24);
            w.U16(PresetAmpType(pr));
            w.U8(pr.flags);
        }
        Send(t, PA_PRESET_LIST, seq, payload_, uint16_t(w.n));
        return;
    }
    case PA_GET_PRESET:
        if (!need(1)) return;
        if (p[0] != PA_EDIT_BUFFER && p[0] >= PA_PRESET_COUNT) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        SendPresetData(t, seq, PA_PRESET_DATA, p[0]);
        return;
    case PA_LOAD_PRESET: {
        if (!need(1)) return;
        pa_status_t st = e_->LoadPreset(p[0]);
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetChanged();
        return;
    }
    case PA_SAVE_PRESET: {
        if (!need(2)) return;
        const pa_preset_t* data = nullptr;
        pa_preset_t tmp;
        if (p[1]) {
            if (!need(2 + sizeof(pa_preset_t))) return;
            memcpy(&tmp, p + 2, sizeof tmp);
            data = &tmp;
        }
        pa_status_t st = e_->SavePreset(p[0], data);
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetChanged();
        return;
    }
    case PA_RENAME_PRESET:
        if (!need(25)) return;
        Ack(t, seq, e_->RenamePreset(p[0], reinterpret_cast<const char*>(p + 1)));
        return;
    case PA_MOVE_PRESET: {
        if (!need(2)) return;
        pa_status_t st = e_->MovePreset(p[0], p[1]);
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetChanged();
        return;
    }
    case PA_CLEAR_PRESET: {
        if (!need(1)) return;
        pa_status_t st = e_->ClearPreset(p[0]);
        Ack(t, seq, st);
        if (st == PA_OK && p[0] == e_->Current()) SendPresetChanged();
        return;
    }

    case PA_SET_PARAM: {   // no response by design
        if (n < sizeof(pa_set_param_t)) return;
        pa_set_param_t sp;
        memcpy(&sp, p, sizeof sp);
        float applied;
        if (e_->SetParam(sp.slot, sp.param, sp.value, &applied) == PA_OK) {
            pa_param_changed_t pc = {sp.slot, sp.param, applied, uint8_t(t + 1)};
            Broadcast(PA_PARAM_CHANGED, &pc, sizeof pc, t);
        }
        return;
    }
    case PA_SET_BLOCK: {
        if (!need(3)) return;
        pa_status_t st = e_->SetBlock(p[0], uint16_t(p[1] | (p[2] << 8)));
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetData(-1, 0, PA_CHAIN_CHANGED, PA_EDIT_BUFFER, t);
        return;
    }
    case PA_SET_BLOCK_ENABLED: {
        if (!need(2)) return;
        pa_status_t st = e_->SetBlockEnabled(p[0], p[1] != 0);
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetData(-1, 0, PA_CHAIN_CHANGED, PA_EDIT_BUFFER, t);
        return;
    }
    case PA_MOVE_BLOCK: {
        if (!need(2)) return;
        pa_status_t st = e_->MoveBlock(p[0], p[1]);
        Ack(t, seq, st);
        if (st == PA_OK) SendPresetData(-1, 0, PA_CHAIN_CHANGED, PA_EDIT_BUFFER, t);
        return;
    }
    case PA_SET_PRESET_FIELD:
        if (!need(2)) return;
        Ack(t, seq, e_->SetPresetField(p[0], p + 1, size_t(n - 1)));
        return;

    case PA_GET_GLOBALS: {
        Writer w(payload_, sizeof payload_);
        uint8_t count = 0;
        w.U8(0);
        for (uint8_t k = 1; k < kGlobalCount; k++) {
            if (!e_->GlobalSupported(k)) continue;
            w.U8(k); w.F32(e_->Global(k)); count++;
        }
        payload_[0] = count;
        Send(t, PA_GLOBALS, seq, payload_, uint16_t(w.n));
        return;
    }
    case PA_SET_GLOBAL: {
        if (!need(5)) return;
        float v; memcpy(&v, p + 1, 4);
        if (p[0] == PA_G_METER_ON) { meterOn_ = v != 0.f; Ack(t, seq, PA_OK); return; }
        Ack(t, seq, e_->SetGlobal(p[0], v));
        return;
    }

    case PA_TUNER:
        if (!need(1)) return;
        e_->SetTuner(p[0] != 0);
        Ack(t, seq, PA_OK);
        return;

    case PA_BT_INFO:   // event from the ESP32: name[24], a2dp, codec, rssi, fw[3]
        if (n >= 30) { status_.a2dp = p[24]; memcpy(espFw_, p + 27, 3); }
        btPairing_ = n >= 31 && p[30] != 0;   // older ESP32 firmware sends 30 bytes
        return;
    case PA_ACK:       // answer to a request we sent (BT_PAIRING); nothing to do
        return;

    case PA_FILE_LIST: case PA_FILE_BEGIN: case PA_FILE_CHUNK: case PA_FILE_END: case PA_FILE_DELETE:
        HandleFile(t, f.type, seq, p, n);
        return;

    case PA_FW_BEGIN: case PA_FW_CHUNK: case PA_FW_END:
        HandleFirmware(t, f.type, seq, p, n);
        return;

    default:
        if (seq != 0) Ack(t, seq, PA_ERR_UNKNOWN_TYPE, f.type);
        return;
    }
}

void ProtocolServer::FwProgress(uint8_t stage, uint8_t pct)
{
    const uint8_t p[3] = {1, stage, pct};   // target 1 = Daisy
    if (fwT_ >= 0) Send(fwT_, PA_FW_PROGRESS, 0, p, 3);
}

void ProtocolServer::HandleFirmware(int t, uint8_t type, uint8_t seq, const uint8_t* p, uint16_t n)
{
    if (!fw_) { Ack(t, seq, PA_ERR_UNKNOWN_TYPE, type); return; }
    switch (type) {
    case PA_FW_BEGIN: {   // target u8 · size u32 · sha256[32]
        if (n < 37) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        if (p[0] != 1) { Ack(t, seq, PA_ERR_BAD_ARG); return; }   // only the Daisy (ESP32: 0xE4)
        if ((fw_->Active() || installPending_) && fwT_ != t) { Ack(t, seq, PA_ERR_BUSY); return; }
        uint16_t chunk = 0;
        const pa_status_t st = fw_->Begin(U32At(p + 1), p + 5, &chunk);
        fwT_ = st == PA_OK ? t : -1;
        fwChunks_ = 0;
        Ack(t, seq, st, chunk);
        if (st == PA_OK) FwProgress(1, 0);
        return;
    }
    case PA_FW_CHUNK: {   // same as FILE_CHUNK: ACK the chunk ending each 8-chunk window, the last, and failures
        if (n < 5) { Ack(t, seq, PA_ERR_BAD_ARG); return; }
        if (fwT_ != t) { Ack(t, seq, PA_ERR_WRONG_STATE); return; }
        const uint32_t off = U32At(p);
        const uint8_t before = fw_->Percent();
        const pa_status_t st = fw_->Chunk(off, p + 4, n - 4u);
        const bool windowEnd = ((off / FwUpdate::kMaxChunk) & 7u) == 7u || off + (n - 4u) >= fw_->Size();
        fwChunks_++;
        if (st != PA_OK || windowEnd) Ack(t, seq, st, uint16_t(fwChunks_));
        if (st == PA_OK && fw_->Percent() / 10 != before / 10) FwProgress(1, fw_->Percent());
        return;
    }
    case PA_FW_END: {
        if (fwT_ != t) { Ack(t, seq, PA_ERR_WRONG_STATE); return; }
        FwProgress(2, 100);
        const pa_status_t st = fw_->End();   // size, SHA-256, looks like a Daisy app
        Ack(t, seq, st);
        if (st != PA_OK) { FwProgress(255, 0); fwT_ = -1; return; }
        installPending_ = true;              // the main loop installs and reboots
        return;
    }
    }
}

bool ProtocolServer::InstallFirmware()
{
    if (!fw_) return false;
    FwProgress(3, 0);
    const bool ok = fw_->Install() == PA_OK;
    FwProgress(ok ? 4 : 255, ok ? 100 : 0);
    if (!ok) fwT_ = -1;
    return ok;
}

} // namespace pa
