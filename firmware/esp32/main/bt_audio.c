/* Bluetooth music: A2DP sink (Classic) -> I2S master -> Daisy SAI2. See bt_audio.h. */
#include "bt_audio.h"
#include "sdkconfig.h"

#include <stdlib.h>
#include <string.h>
#include "driver/i2s_std.h"
#include "esp_a2dp_api.h"
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "freertos/task.h"

static const char *TAG = "pa_audio";

/* Proto 1 wiring: ESP IO26 -> Daisy SAI2_SCK_B (PA2), IO25 -> SAI2_FS_B (PG9), IO22 -> SAI2_SD_B (PA0) */
#define I2S_BCK  26
#define I2S_WS   25
#define I2S_DOUT 22

#define RING_BYTES     (16 * 1024)   /* ~90 ms of 44.1 kHz stereo 16-bit */
#define PREFILL_BYTES  (6 * 1024)    /* start draining once ~35 ms are queued (absorbs radio jitter) */
#define CHUNK_BYTES    (240 * 4)

static i2s_chan_handle_t tx;
static RingbufHandle_t ring;
static volatile bool pairingOpen, mono;
static volatile uint8_t state;      /* 0 off, 1 connected, 2 streaming */
static volatile uint8_t codec;
static bt_audio_changed_fn changed;
static bt_audio_paired_fn paired;
static uint32_t sampleRate = 44100;

/* Reconnect at boot: the amp calls the last phone that played music, like a speaker does (phones,
 * iPhones especially, don't call a sink that just came back). A few tries over ~1 min, so a phone
 * whose Bluetooth was off or that was out of range still gets picked up shortly after; any
 * connection (ours or the phone's) stops it. */
#define RECONNECT_TRIES    6
#define RECONNECT_PERIOD_S 10
static esp_timer_handle_t reconnectTimer;
static esp_bd_addr_t lastPhone;
static int reconnectLeft;

static void set_state(uint8_t s)
{
    if (state == s) return;
    state = s;
    if (changed) changed();
}

/* ------------------------------------------------------------------ I2S */
static void i2s_setup(void)
{
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    cc.auto_clear = true;   /* DMA sends zeros when we have nothing: the clock never stops */
    cc.dma_desc_num = 6;
    cc.dma_frame_num = 240;
    i2s_std_config_t sc = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(44100),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {.mclk = I2S_GPIO_UNUSED, .bclk = I2S_BCK, .ws = I2S_WS, .dout = I2S_DOUT, .din = I2S_GPIO_UNUSED},
    };
    ESP_ERROR_CHECK(i2s_new_channel(&cc, &tx, NULL));
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(tx, &sc));
    ESP_ERROR_CHECK(i2s_channel_enable(tx));
}

static void set_rate(uint32_t hz)
{
    if (hz == sampleRate) return;
    sampleRate = hz;
    i2s_std_clk_config_t clk = I2S_STD_CLK_DEFAULT_CONFIG(hz);
    i2s_channel_disable(tx);
    i2s_channel_reconfig_std_clock(tx, &clk);
    i2s_channel_enable(tx);
    ESP_LOGI(TAG, "I2S at %lu Hz", (unsigned long)hz);
}

/* Moves decoded PCM from the ring to I2S. Waits for PREFILL_BYTES after every underflow. */
static void i2s_task(void *arg)
{
    (void)arg;
    bool prefilling = true;
    for (;;) {
        if (prefilling) {
            UBaseType_t waiting = 0;
            vRingbufferGetInfo(ring, NULL, NULL, NULL, NULL, &waiting);
            if (waiting < PREFILL_BYTES) { vTaskDelay(pdMS_TO_TICKS(5)); continue; }
            prefilling = false;
        }
        size_t n = 0;
        uint8_t *d = xRingbufferReceiveUpTo(ring, &n, pdMS_TO_TICKS(30), CHUNK_BYTES);
        if (!d) { prefilling = true; continue; }   /* underflow: I2S keeps clocking zeros */
        size_t written = 0;
        i2s_channel_write(tx, d, n, &written, portMAX_DELAY);
        vRingbufferReturnItem(ring, d);
    }
}

/* ------------------------------------------------------------------ reconnect to the last phone */
static bool load_last_phone(esp_bd_addr_t out)
{
    nvs_handle_t h;
    size_t len = sizeof(esp_bd_addr_t);
    if (nvs_open("pa", NVS_READONLY, &h) != ESP_OK) return false;
    bool ok = nvs_get_blob(h, "last_a2dp", out, &len) == ESP_OK && len == sizeof(esp_bd_addr_t);
    nvs_close(h);
    return ok;
}

static void save_last_phone(const esp_bd_addr_t bda)
{
    esp_bd_addr_t old;
    if (load_last_phone(old) && memcmp(old, bda, sizeof old) == 0) return;   /* spare the flash */
    nvs_handle_t h;
    if (nvs_open("pa", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_set_blob(h, "last_a2dp", bda, sizeof(esp_bd_addr_t));
    nvs_commit(h);
    nvs_close(h);
}

static void clear_last_phone(void)
{
    nvs_handle_t h;
    if (nvs_open("pa", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_erase_key(h, "last_a2dp");
    nvs_commit(h);
    nvs_close(h);
}

static bool is_bonded(const esp_bd_addr_t bda)
{
    int n = esp_bt_gap_get_bond_device_num();
    if (n <= 0) return false;
    esp_bd_addr_t *list = calloc((size_t)n, sizeof *list);
    if (!list) return false;
    esp_bt_gap_get_bond_device_list(&n, list);
    bool found = false;
    for (int i = 0; i < n && !found; i++) found = memcmp(list[i], bda, sizeof(esp_bd_addr_t)) == 0;
    free(list);
    return found;
}

static void stop_reconnect(void)
{
    reconnectLeft = 0;
    if (reconnectTimer) esp_timer_stop(reconnectTimer);
}

static void reconnect_try(void *arg)   /* esp_timer task */
{
    (void)arg;
    if (state || reconnectLeft <= 0) { stop_reconnect(); return; }
    reconnectLeft--;
    ESP_LOGI(TAG, "music: calling the last phone %02x:%02x:%02x:%02x:%02x:%02x (%d tries left)",
             lastPhone[0], lastPhone[1], lastPhone[2], lastPhone[3], lastPhone[4], lastPhone[5], reconnectLeft);
    esp_a2d_sink_connect(lastPhone);   /* fails quietly (page timeout) if the phone isn't there */
    if (reconnectLeft <= 0) esp_timer_stop(reconnectTimer);
}

static void start_reconnect(void)   /* A2DP sink ready (BT task) */
{
    if (!load_last_phone(lastPhone)) return;
    if (!is_bonded(lastPhone)) { clear_last_phone(); return; }   /* forgotten since */
    reconnectLeft = RECONNECT_TRIES;
    esp_timer_start_periodic(reconnectTimer, (uint64_t)RECONNECT_PERIOD_S * 1000000ull);
    reconnect_try(NULL);
}

/* ------------------------------------------------------------------ A2DP */
static void a2d_data_cb(const uint8_t *data, uint32_t len)
{
    if (!mono) {
        xRingbufferSend(ring, data, len, 0);   /* full: drop (the Daisy resampler copes) */
        return;
    }
    /* mono SBC: duplicate each sample to both I2S slots */
    int16_t buf[256];
    const int16_t *s = (const int16_t *)data;
    size_t n = len / 2;
    while (n) {
        size_t k = n > 128 ? 128 : n;
        for (size_t i = 0; i < k; i++) buf[2 * i] = buf[2 * i + 1] = s[i];
        xRingbufferSend(ring, buf, k * 4, 0);
        s += k;
        n -= k;
    }
}

static void a2d_cb(esp_a2d_cb_event_t event, esp_a2d_cb_param_t *p)
{
    switch (event) {
    case ESP_A2D_CONNECTION_STATE_EVT:
        if (p->conn_stat.state == ESP_A2D_CONNECTION_STATE_CONNECTED) {
            ESP_LOGI(TAG, "music: phone connected");
            stop_reconnect();
            save_last_phone(p->conn_stat.remote_bda);
            set_state(1);
        } else if (p->conn_stat.state == ESP_A2D_CONNECTION_STATE_DISCONNECTED) {
            ESP_LOGI(TAG, "music: phone disconnected");
            codec = 0;
            set_state(0);
        }
        break;
    case ESP_A2D_PROF_STATE_EVT:
        if (p->a2d_prof_stat.init_state == ESP_A2D_INIT_SUCCESS) start_reconnect();
        break;
    case ESP_A2D_AUDIO_STATE_EVT:
        if (p->audio_stat.state == ESP_A2D_AUDIO_STATE_STARTED) {
            ESP_LOGI(TAG, "music: streaming");
            set_state(2);
        } else if (state == 2) {
            ESP_LOGI(TAG, "music: paused");
            set_state(1);
        }
        break;
    case ESP_A2D_AUDIO_CFG_EVT:
        if (p->audio_cfg.mcc.type == ESP_A2D_MCT_SBC) {
            uint8_t sf = p->audio_cfg.mcc.cie.sbc_info.samp_freq;
            uint32_t hz = (sf & ESP_A2D_SBC_CIE_SF_48K) ? 48000 : (sf & ESP_A2D_SBC_CIE_SF_32K) ? 32000
                        : (sf & ESP_A2D_SBC_CIE_SF_16K) ? 16000 : 44100;
            mono = (p->audio_cfg.mcc.cie.sbc_info.ch_mode & ESP_A2D_SBC_CIE_CH_MODE_MONO) != 0;
            codec = 1;
            ESP_LOGI(TAG, "music: SBC %lu Hz %s", (unsigned long)hz, mono ? "mono" : "stereo");
            set_rate(hz);
            if (changed) changed();
        }
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------ Classic GAP (pairing) */
static void gap_cb(esp_bt_gap_cb_event_t event, esp_bt_gap_cb_param_t *p)
{
    switch (event) {
    case ESP_BT_GAP_CFM_REQ_EVT:   /* Secure Simple Pairing, numeric comparison: only in the window */
        ESP_LOGI(TAG, "music pairing request %s", pairingOpen ? "accepted" : "refused (pairing window closed)");
        esp_bt_gap_ssp_confirm_reply(p->cfm_req.bda, pairingOpen);
        break;
    case ESP_BT_GAP_PIN_REQ_EVT: {   /* legacy phones */
        esp_bt_pin_code_t pin = {'0', '0', '0', '0'};
        ESP_LOGI(TAG, "music PIN request %s", pairingOpen ? "accepted (0000)" : "refused (pairing window closed)");
        esp_bt_gap_pin_reply(p->pin_req.bda, pairingOpen, 4, pin);
        break;
    }
    case ESP_BT_GAP_AUTH_CMPL_EVT:
        if (p->auth_cmpl.stat == ESP_BT_STATUS_SUCCESS) {
            ESP_LOGI(TAG, "music: paired with %s", p->auth_cmpl.device_name);
            if (paired) paired();
        } else ESP_LOGW(TAG, "music: pairing failed (%d)", p->auth_cmpl.stat);
        break;
    default:
        break;
    }
}

void bt_audio_set_pairing(bool open)
{
#ifndef CONFIG_PA_REQUIRE_PAIRING_WINDOW   /* development build: any phone can pair for music, any time */
    open = true;
#endif
    pairingOpen = open;
    esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, open ? ESP_BT_GENERAL_DISCOVERABLE : ESP_BT_NON_DISCOVERABLE);
}

void bt_audio_forget_all(void)
{
    int n = esp_bt_gap_get_bond_device_num();
    if (n <= 0) { clear_last_phone(); return; }
    esp_bd_addr_t *list = calloc((size_t)n, sizeof *list);
    if (!list) return;
    esp_bt_gap_get_bond_device_list(&n, list);
    for (int i = 0; i < n; i++) esp_bt_gap_remove_bond_device(list[i]);
    free(list);
    stop_reconnect();
    clear_last_phone();
}

uint8_t bt_audio_state(void) { return state; }
uint8_t bt_audio_codec(void) { return codec; }

void bt_audio_init(const char *name, bt_audio_changed_fn on_change, bt_audio_paired_fn on_paired)
{
    changed = on_change;
    paired = on_paired;
    ring = xRingbufferCreate(RING_BYTES, RINGBUF_TYPE_BYTEBUF);
    const esp_timer_create_args_t rt = {.callback = reconnect_try, .name = "a2dp_reconnect"};
    ESP_ERROR_CHECK(esp_timer_create(&rt, &reconnectTimer));
    i2s_setup();
    xTaskCreatePinnedToCore(i2s_task, "bt_i2s", 3072, NULL, configMAX_PRIORITIES - 3, NULL, 1);

    esp_bt_gap_set_device_name(name);
    ESP_ERROR_CHECK(esp_bt_gap_register_callback(gap_cb));
    /* DisplayYesNo so the stack asks us (CFM_REQ) before bonding: that is where the window is enforced.
     * The phone shows a 6-digit code to confirm; the amp has no screen and accepts it inside the window. */
    esp_bt_io_cap_t iocap = ESP_BT_IO_CAP_IO;
    esp_bt_gap_set_security_param(ESP_BT_SP_IOCAP_MODE, &iocap, sizeof iocap);
    esp_bt_pin_code_t unused = {0};
    esp_bt_gap_set_pin(ESP_BT_PIN_TYPE_VARIABLE, 0, unused);

    ESP_ERROR_CHECK(esp_a2d_register_callback(a2d_cb));
    ESP_ERROR_CHECK(esp_a2d_sink_register_data_callback(a2d_data_cb));
    ESP_ERROR_CHECK(esp_a2d_sink_init());
    bt_audio_set_pairing(false);   /* connectable for bonded phones, hidden from new ones */
    ESP_LOGI(TAG, "music receiver ready (I2S BCK %d WS %d DOUT %d)", I2S_BCK, I2S_WS, I2S_DOUT);
}
