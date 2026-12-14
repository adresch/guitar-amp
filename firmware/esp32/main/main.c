/*
 * Pocket amp — ESP32 Bluetooth bridge (ESP-IDF 6.1, Bluedroid).
 * BLE GATT server (Nordic UART UUIDs) <-> UART2 at 921600 to the Daisy, plus an A2DP sink for music (bt_audio.c).
 * All protocol logic is in ../core/pa_bridge.c (tested on a computer); this file is platform glue.
 *
 * Threading: Bluedroid callbacks run in the BT task and only copy data into a queue.
 * One bridge task owns pa_bridge_t: it drains the queue and the UART, and sends notifications.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "driver/uart.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_gap_ble_api.h"
#include "esp_gap_bt_api.h"
#include "esp_gatts_api.h"
#include "esp_gatt_common_api.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "psa/crypto.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "pa_bridge.h"
#include "bt_audio.h"

static const char *TAG = "pa";
static const uint8_t kFwVersion[3] = {0, 1, 0};

#ifdef CONFIG_PA_REQUIRE_PAIRING_WINDOW   /* menuconfig > Pocket amp */
#define PA_REQUIRE_PAIRING 1
#else
#define PA_REQUIRE_PAIRING 0
#endif

/* The bridge task waits 2 ms per loop. At a 100 Hz tick that rounds to 0 ticks and the task spins
 * on CPU 1 (task watchdog every 5 s, and the congestion retry in hook_notify stops waiting). */
_Static_assert(CONFIG_FREERTOS_HZ >= 1000, "set CONFIG_FREERTOS_HZ=1000 (see sdkconfig.defaults)");
#define PA_WAIT_MS(ms) (pdMS_TO_TICKS(ms) > 0 ? pdMS_TO_TICKS(ms) : 1)

/* ------------------------------------------------------------------ pins (README pin map) */
#define PA_UART      UART_NUM_2
#define PA_UART_TX   17   /* -> Daisy D14 (USART1 RX) */
#define PA_UART_RX   16   /* <- Daisy D13 (USART1 TX) */
#define PA_UART_BAUD 921600

/* ------------------------------------------------------------------ state shared with the BT task */
typedef enum { EV_BLE_DATA, EV_CONNECT, EV_DISCONNECT, EV_MTU, EV_BT_INFO } ev_type_t;
typedef struct {
    uint8_t type;
    uint16_t len;      /* EV_BLE_DATA: bytes; EV_MTU: the MTU */
    uint8_t data[PA_BLE_MAX_PACKET];
} ev_t;

static QueueHandle_t evq;
static pa_bridge_t bridge;
static char devName[24];

static volatile bool connected, notifyOn, congested, pairingOpen;
static esp_gatt_if_t gattsIf = ESP_GATT_IF_NONE;
static uint16_t connId;
static esp_timer_handle_t pairingTimer, rebootTimer;

/* ------------------------------------------------------------------ GATT table */
enum { IDX_SVC, IDX_RX_CHAR, IDX_RX_VAL, IDX_TX_CHAR, IDX_TX_VAL, IDX_TX_CCC, IDX_NB };
static uint16_t handles[IDX_NB];

/* 6E40000x-B5A3-F393-E0A9-E50E24DCCA9E, little-endian */
static const uint8_t uuidSvc[16] = {0x9E, 0xCA, 0xDC, 0x24, 0x0E, 0xE5, 0xA9, 0xE0, 0x93, 0xF3, 0xA3, 0xB5, 0x01, 0x00, 0x40, 0x6E};
static const uint8_t uuidRx[16] = {0x9E, 0xCA, 0xDC, 0x24, 0x0E, 0xE5, 0xA9, 0xE0, 0x93, 0xF3, 0xA3, 0xB5, 0x02, 0x00, 0x40, 0x6E};
static const uint8_t uuidTx[16] = {0x9E, 0xCA, 0xDC, 0x24, 0x0E, 0xE5, 0xA9, 0xE0, 0x93, 0xF3, 0xA3, 0xB5, 0x03, 0x00, 0x40, 0x6E};

static const uint16_t uuidPrimary = ESP_GATT_UUID_PRI_SERVICE;
static const uint16_t uuidCharDecl = ESP_GATT_UUID_CHAR_DECLARE;
static const uint16_t uuidCcc = ESP_GATT_UUID_CHAR_CLIENT_CONFIG;
static const uint8_t propWrite = ESP_GATT_CHAR_PROP_BIT_WRITE | ESP_GATT_CHAR_PROP_BIT_WRITE_NR;
static const uint8_t propNotify = ESP_GATT_CHAR_PROP_BIT_NOTIFY;
static uint8_t cccValue[2] = {0, 0};
static uint8_t rxValue[1], txValue[1];

#if PA_REQUIRE_PAIRING
#define PERM_W ESP_GATT_PERM_WRITE_ENCRYPTED
#define PERM_RW (ESP_GATT_PERM_READ_ENCRYPTED | ESP_GATT_PERM_WRITE_ENCRYPTED)
#else
#define PERM_W ESP_GATT_PERM_WRITE
#define PERM_RW (ESP_GATT_PERM_READ | ESP_GATT_PERM_WRITE)
#endif

static const esp_gatts_attr_db_t gattDb[IDX_NB] = {
    [IDX_SVC] = {{ESP_GATT_AUTO_RSP}, {ESP_UUID_LEN_16, (uint8_t *)&uuidPrimary, ESP_GATT_PERM_READ, 16, 16, (uint8_t *)uuidSvc}},
    [IDX_RX_CHAR] = {{ESP_GATT_AUTO_RSP}, {ESP_UUID_LEN_16, (uint8_t *)&uuidCharDecl, ESP_GATT_PERM_READ, 1, 1, (uint8_t *)&propWrite}},
    [IDX_RX_VAL] = {{ESP_GATT_RSP_BY_APP}, {ESP_UUID_LEN_128, (uint8_t *)uuidRx, PERM_W, PA_BLE_MAX_PACKET, 0, rxValue}},
    [IDX_TX_CHAR] = {{ESP_GATT_AUTO_RSP}, {ESP_UUID_LEN_16, (uint8_t *)&uuidCharDecl, ESP_GATT_PERM_READ, 1, 1, (uint8_t *)&propNotify}},
    [IDX_TX_VAL] = {{ESP_GATT_AUTO_RSP}, {ESP_UUID_LEN_128, (uint8_t *)uuidTx, ESP_GATT_PERM_READ, PA_BLE_MAX_PACKET, 0, txValue}},
    [IDX_TX_CCC] = {{ESP_GATT_AUTO_RSP}, {ESP_UUID_LEN_16, (uint8_t *)&uuidCcc, PERM_RW, 2, 2, cccValue}},
};

/* ------------------------------------------------------------------ advertising */
static esp_ble_adv_params_t advParams = {
    .adv_int_min = 0x40, .adv_int_max = 0x80, .adv_type = ADV_TYPE_IND, .own_addr_type = BLE_ADDR_TYPE_PUBLIC,
    .channel_map = ADV_CHNL_ALL, .adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY,
};
static uint8_t advPending;

static void start_advertising(void) { esp_ble_gap_start_advertising(&advParams); }

static void configure_advertising(void)
{
    esp_ble_adv_data_t adv = {
        .set_scan_rsp = false, .include_name = false, .include_txpower = false,
        .service_uuid_len = sizeof uuidSvc, .p_service_uuid = (uint8_t *)uuidSvc,
        .flag = ESP_BLE_ADV_FLAG_GEN_DISC | ESP_BLE_ADV_FLAG_BREDR_NOT_SPT,
    };
    esp_ble_adv_data_t rsp = {.set_scan_rsp = true, .include_name = true};
    advPending = 2;
    esp_ble_gap_config_adv_data(&adv);
    esp_ble_gap_config_adv_data(&rsp);
}

/* ------------------------------------------------------------------ bridge hooks (bridge task) */
static bool hook_notify(void *ctx, const uint8_t *pkt, size_t len)
{
    (void)ctx;
    for (int tries = 0; tries < 100; tries++) {
        if (!connected || !notifyOn) return false;
        if (!congested &&
            esp_ble_gatts_send_indicate(gattsIf, connId, handles[IDX_TX_VAL], (uint16_t)len, (uint8_t *)pkt, false) == ESP_OK)
            return true;
        vTaskDelay(PA_WAIT_MS(2));
    }
    return false;
}

static void hook_uart_write(void *ctx, const uint8_t *d, size_t n) { (void)ctx; uart_write_bytes(PA_UART, d, n); }
static bool hook_connected(void *ctx) { (void)ctx; return connected && notifyOn; }
static void hook_get_name(void *ctx, char n[24]) { (void)ctx; memcpy(n, devName, 24); }

static bool hook_set_name(void *ctx, const char n[24])
{
    (void)ctx;
    nvs_handle_t h;
    if (nvs_open("pa", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_str(h, "name", n) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;   /* takes effect after the next reboot */
}

static void hook_forget_all(void *ctx)
{
    (void)ctx;
    bt_audio_forget_all();   /* Classic (music) bonds too */
    int n = esp_ble_get_bond_device_num();
    if (n <= 0) return;
    esp_ble_bond_dev_t *list = calloc((size_t)n, sizeof *list);
    if (!list) return;
    esp_ble_get_bond_device_list(&n, list);
    for (int i = 0; i < n; i++) esp_ble_remove_bond_device(list[i].bd_addr);
    free(list);
}


static void post(uint8_t type, const uint8_t *data, uint16_t len);

static void pairing_closed(void *arg)
{
    (void)arg;
    pairingOpen = false;
    bt_audio_set_pairing(false);
    post(EV_BT_INFO, NULL, 0);   /* the Daisy's LED stops blinking */
    ESP_LOGI(TAG, "pairing window closed");
}

/* Bond counts when the window opened: a higher count later means a new phone paired. */
static int leBondsAtOpen, btBondsAtOpen;

static void hook_open_pairing(void *ctx, uint32_t seconds)
{
    (void)ctx;
    esp_timer_stop(pairingTimer);
    if (seconds) {
        leBondsAtOpen = esp_ble_get_bond_device_num();
        btBondsAtOpen = esp_bt_gap_get_bond_device_num();
    }
    pairingOpen = seconds > 0;
    bt_audio_set_pairing(pairingOpen);   /* discoverable for music pairing too */
    if (seconds) esp_timer_start_once(pairingTimer, (uint64_t)seconds * 1000000ull);
    post(EV_BT_INFO, NULL, 0);   /* the Daisy blinks its LED red/blue while the window is open */
    ESP_LOGI(TAG, "pairing window %s", seconds ? "open" : "closed");
}

static bool hook_pairing_open(void *ctx) { (void)ctx; return pairingOpen; }

/* After a successful BLE or Classic authentication (BT task): if it stored a new bond, a phone has just
 * paired, so close the window now instead of waiting out the 60 s (the Daisy's LED stops blinking).
 * A bonded phone that only reconnects stores nothing new and leaves the window open. A phone paired
 * for music can still pair the app afterwards: see ESP_GAP_BLE_SEC_REQ_EVT. */
static void close_pairing_if_new_bond(void)
{
    if (!pairingOpen) return;
    if (esp_ble_get_bond_device_num() <= leBondsAtOpen && esp_bt_gap_get_bond_device_num() <= btBondsAtOpen) return;
    ESP_LOGI(TAG, "a new phone paired: closing the pairing window");
    hook_open_pairing(NULL, 0);
}
static uint8_t hook_a2dp(void *ctx) { (void)ctx; return bt_audio_state(); }
static uint8_t hook_a2dp_codec(void *ctx) { (void)ctx; return bt_audio_codec(); }
static int8_t hook_rssi(void *ctx) { (void)ctx; return 0; }

/* OTA */
static esp_ota_handle_t otaHandle;
static const esp_partition_t *otaPart;
static psa_hash_operation_t sha;   /* SHA-256 of the incoming image (PSA Crypto, ESP-IDF 6 / Mbed TLS 4) */

static bool hook_ota_begin(void *ctx, uint32_t size)
{
    (void)ctx;
    otaPart = esp_ota_get_next_update_partition(NULL);
    if (!otaPart || size > otaPart->size) return false;
    sha = psa_hash_operation_init();
    if (psa_hash_setup(&sha, PSA_ALG_SHA_256) != PSA_SUCCESS) return false;
    if (esp_ota_begin(otaPart, size, &otaHandle) != ESP_OK) { psa_hash_abort(&sha); return false; }
    return true;
}

static bool hook_ota_write(void *ctx, const uint8_t *d, size_t n)
{
    (void)ctx;
    if (psa_hash_update(&sha, d, n) != PSA_SUCCESS) return false;
    return esp_ota_write(otaHandle, d, n) == ESP_OK;
}

static void hook_ota_abort(void *ctx)
{
    (void)ctx;
    esp_ota_abort(otaHandle);
    psa_hash_abort(&sha);
}

static bool hook_ota_finish(void *ctx, const uint8_t expected[32])
{
    (void)ctx;
    uint8_t got[32];
    size_t gotLen = 0;
    if (psa_hash_finish(&sha, got, sizeof got, &gotLen) != PSA_SUCCESS || gotLen != 32) {
        psa_hash_abort(&sha);
        esp_ota_abort(otaHandle);
        return false;
    }
    if (memcmp(got, expected, 32) != 0) { esp_ota_abort(otaHandle); return false; }
    if (esp_ota_end(otaHandle) != ESP_OK) return false;          /* also validates the image */
    return esp_ota_set_boot_partition(otaPart) == ESP_OK;
}

static void do_reboot(void *arg) { (void)arg; esp_restart(); }
static void hook_reboot_later(void *ctx, uint32_t ms) { (void)ctx; esp_timer_start_once(rebootTimer, (uint64_t)ms * 1000ull); }

/* ------------------------------------------------------------------ Bluedroid callbacks (BT task) */
static void post(uint8_t type, const uint8_t *data, uint16_t len)
{
    ev_t *e = malloc(sizeof *e);
    if (!e) return;
    e->type = type;
    e->len = len;
    if (data && len) memcpy(e->data, data, len > sizeof e->data ? sizeof e->data : len);
    if (xQueueSend(evq, &e, 0) != pdTRUE) free(e);
}

/* ---- BLE pairing by a phone already paired for music (see ESP_GAP_BLE_SEC_REQ_EVT) */
static bool verifyPending;
static esp_bd_addr_t leSnap[16];
static int leSnapN;

static int classic_bond_count(void) { return esp_bt_gap_get_bond_device_num(); }

static void snapshot_le_bonds(void)
{
    esp_ble_bond_dev_t list[16];
    int n = esp_ble_get_bond_device_num();
    if (n > 16) n = 16;
    if (n < 0) n = 0;
    esp_ble_get_bond_device_list(&n, list);
    leSnapN = n;
    for (int i = 0; i < n; i++) memcpy(leSnap[i], list[i].bd_addr, sizeof(esp_bd_addr_t));
}

/* Keep the new BLE bond only if its identity address (the phone's public address, the same one it
 * uses for Classic) belongs to a music-paired phone. Otherwise delete it and drop the link. */
static void ble_pairing_verify(const uint8_t *linkAddr)
{
    esp_ble_bond_dev_t le[16];
    esp_bd_addr_t bt[16];
    int nl = esp_ble_get_bond_device_num(), nb = esp_bt_gap_get_bond_device_num();
    if (nl > 16) nl = 16;
    if (nb > 16) nb = 16;
    if (nl < 0) nl = 0;
    if (nb < 0) nb = 0;
    esp_ble_get_bond_device_list(&nl, le);
    esp_bt_gap_get_bond_device_list(&nb, bt);
    for (int j = 0; j < nb; j++) ESP_LOGI(TAG, "music-paired: " ESP_BD_ADDR_STR, ESP_BD_ADDR_HEX(bt[j]));
    bool ok = true;
    for (int i = 0; i < nl; i++) {
        bool old = false, music = false;
        for (int j = 0; j < leSnapN; j++) old |= memcmp(le[i].bd_addr, leSnap[j], 6) == 0;
        if (old) continue;
        /* bd_addr can be the private address the phone connected with; its real (identity) address,
         * the one it also uses for Classic, comes with its ID key. Compare both. */
        const uint8_t *id = le[i].bond_key.pid_key.static_addr;
        for (int j = 0; j < nb; j++) music |= memcmp(id, bt[j], 6) == 0 || memcmp(le[i].bd_addr, bt[j], 6) == 0;
        ESP_LOGI(TAG, "new pairing: addr " ESP_BD_ADDR_STR " identity " ESP_BD_ADDR_STR " -> %s",
                 ESP_BD_ADDR_HEX(le[i].bd_addr), ESP_BD_ADDR_HEX(id), music ? "music-paired phone" : "unknown");
        if (music) continue;
        ok = false;
        esp_ble_remove_bond_device(le[i].bd_addr);
    }
    if (ok) {
        ESP_LOGI(TAG, "pairing kept: this phone is paired for music");
    } else {
        ESP_LOGW(TAG, "pairing refused (not a music-paired phone, window closed)");
        esp_ble_gap_disconnect((uint8_t *)linkAddr);
    }
}

static void gap_cb(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param)
{
    switch (event) {
    case ESP_GAP_BLE_ADV_DATA_SET_COMPLETE_EVT:
    case ESP_GAP_BLE_SCAN_RSP_DATA_SET_COMPLETE_EVT:
        if (advPending && --advPending == 0) start_advertising();
        break;
    case ESP_GAP_BLE_SEC_REQ_EVT: {
        bool accept = !PA_REQUIRE_PAIRING || pairingOpen;
        /* A phone paired for music (Classic) shares one device entry with the app's BLE link on the
         * phone, and pairing one transport can drop the other's keys there. Let such a phone pair BLE
         * again outside the window; ble_pairing_verify() checks on completion that it really is it. */
        if (!accept && classic_bond_count() > 0) {
            accept = true;
            snapshot_le_bonds();
            verifyPending = true;
            ESP_LOGI(TAG, "pairing request accepted provisionally (a music-paired phone?)");
        } else {
            ESP_LOGI(TAG, "pairing request %s", accept ? "accepted" : "refused (pairing window closed)");
        }
        esp_ble_gap_security_rsp(param->ble_security.ble_req.bd_addr, accept);
        break;
    }
    case ESP_GAP_BLE_AUTH_CMPL_EVT:
        if (param->ble_security.auth_cmpl.success) {
            ESP_LOGI(TAG, "link encrypted");
            close_pairing_if_new_bond();
        } else ESP_LOGW(TAG, "pairing failed (reason 0x%x)", param->ble_security.auth_cmpl.fail_reason);
        if (verifyPending) {
            verifyPending = false;
            if (param->ble_security.auth_cmpl.success) ble_pairing_verify(param->ble_security.auth_cmpl.bd_addr);
        }
        break;
    default:
        break;
    }
}

static void gatts_cb(esp_gatts_cb_event_t event, esp_gatt_if_t ifc, esp_ble_gatts_cb_param_t *param)
{
    switch (event) {
    case ESP_GATTS_REG_EVT:
        gattsIf = ifc;
        esp_ble_gap_set_device_name(devName);
        configure_advertising();
        esp_ble_gatts_create_attr_tab(gattDb, ifc, IDX_NB, 0);
        break;
    case ESP_GATTS_CREAT_ATTR_TAB_EVT:
        if (param->add_attr_tab.status == ESP_GATT_OK && param->add_attr_tab.num_handle == IDX_NB) {
            memcpy(handles, param->add_attr_tab.handles, sizeof handles);
            esp_ble_gatts_start_service(handles[IDX_SVC]);
        } else {
            ESP_LOGE(TAG, "attribute table failed (0x%x)", param->add_attr_tab.status);
        }
        break;
    case ESP_GATTS_CONNECT_EVT:
        connId = param->connect.conn_id;
        connected = true;
        notifyOn = false;
        congested = false;
#if PA_REQUIRE_PAIRING
        /* Start security ourselves only while the pairing window is open. Pairing that this side starts
         * never raises ESP_GAP_BLE_SEC_REQ_EVT (Bluedroid smp_proc_pair_cmd), so it would bypass the window
         * check in gap_cb, even for a device that only spoofs a bonded phone's address. Otherwise the phone
         * gets "insufficient encryption" on its first write: a bonded phone re-encrypts with its stored key,
         * any other phone starts pairing, which gap_cb accepts or refuses. */
        if (pairingOpen) esp_ble_set_encryption(param->connect.remote_bda, ESP_BLE_SEC_ENCRYPT_NO_MITM);
#endif
        post(EV_CONNECT, NULL, 0);
        break;
    case ESP_GATTS_DISCONNECT_EVT:
        connected = false;
        notifyOn = false;
        post(EV_DISCONNECT, NULL, 0);
        start_advertising();
        break;
    case ESP_GATTS_MTU_EVT:
        post(EV_MTU, NULL, param->mtu.mtu);
        break;
    case ESP_GATTS_CONGEST_EVT:
        congested = param->congest.congested;
        break;
    case ESP_GATTS_WRITE_EVT:
        if (param->write.handle == handles[IDX_RX_VAL]) {
            post(EV_BLE_DATA, param->write.value, param->write.len);
            if (param->write.need_rsp)
                esp_ble_gatts_send_response(ifc, param->write.conn_id, param->write.trans_id, ESP_GATT_OK, NULL);
        } else if (param->write.handle == handles[IDX_TX_CCC] && param->write.len == 2) {
            notifyOn = (param->write.value[0] & 1) != 0;
        }
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------ bridge task */
static void on_audio_changed(void) { post(EV_BT_INFO, NULL, 0); }

static void bridge_task(void *arg)
{
    (void)arg;
    uint8_t buf[256];
    int64_t lastInfo = 0;
    for (;;) {
        ev_t *e;
        while (xQueueReceive(evq, &e, 0) == pdTRUE) {
            switch (e->type) {
            case EV_BLE_DATA: pa_bridge_ble_rx(&bridge, e->data, e->len); break;
            case EV_CONNECT:
                pa_bridge_ble_reset(&bridge);
                pa_bridge_send_bt_info(&bridge, 1u << PA_SIDE_UART);   /* Daisy learns our version before HELLO */
                break;
            case EV_DISCONNECT: pa_bridge_ble_reset(&bridge); break;
            case EV_MTU: pa_bridge_set_mtu(&bridge, e->len); break;
            case EV_BT_INFO:   /* music state changed: tell the Daisy (STATUS.a2dp) and the app */
                pa_bridge_send_bt_info(&bridge, (1u << PA_SIDE_UART) | (1u << PA_SIDE_BLE));
                break;
            }
            free(e);
        }
        int n = uart_read_bytes(PA_UART, buf, sizeof buf, PA_WAIT_MS(2));
        if (n > 0) pa_bridge_uart_rx(&bridge, buf, (size_t)n);

        int64_t now = esp_timer_get_time();
        if (now - lastInfo > 10 * 1000000ll) {   /* the Daisy may have rebooted: refresh it */
            lastInfo = now;
            pa_bridge_send_bt_info(&bridge, 1u << PA_SIDE_UART);
        }
    }
}

/* ------------------------------------------------------------------ startup */
static void load_name(void)
{
    memset(devName, 0, sizeof devName);
    nvs_handle_t h;
    size_t len = sizeof devName;
    if (nvs_open("pa", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_str(h, "name", devName, &len) != ESP_OK) devName[0] = 0;
        nvs_close(h);
    }
    if (!devName[0]) {
        uint8_t mac[6];
        esp_read_mac(mac, ESP_MAC_BT);
        snprintf(devName, sizeof devName, "PocketAmp-%02X%02X", mac[4], mac[5]);
    }
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    if (psa_crypto_init() != PSA_SUCCESS) ESP_LOGE(TAG, "PSA crypto init failed: Bluetooth updates won't work");
    load_name();

    const esp_timer_create_args_t pt = {.callback = pairing_closed, .name = "pairing"};
    const esp_timer_create_args_t rt = {.callback = do_reboot, .name = "reboot"};
    ESP_ERROR_CHECK(esp_timer_create(&pt, &pairingTimer));
    ESP_ERROR_CHECK(esp_timer_create(&rt, &rebootTimer));

    /* UART to the Daisy */
    const uart_config_t uc = {
        .baud_rate = PA_UART_BAUD, .data_bits = UART_DATA_8_BITS, .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1, .flow_ctrl = UART_HW_FLOWCTRL_DISABLE, .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(PA_UART, 8192, 4096, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(PA_UART, &uc));
    ESP_ERROR_CHECK(uart_set_pin(PA_UART, PA_UART_TX, PA_UART_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    /* bridge */
    const pa_bridge_hooks_t hooks = {
        .ctx = NULL, .ble_notify = hook_notify, .uart_write = hook_uart_write, .ble_connected = hook_connected,
        .get_name = hook_get_name, .set_name = hook_set_name, .forget_all = hook_forget_all,
        .open_pairing = hook_open_pairing, .pairing_open = hook_pairing_open, .a2dp_state = hook_a2dp, .a2dp_codec = hook_a2dp_codec, .rssi = hook_rssi,
        .ota_begin = hook_ota_begin, .ota_write = hook_ota_write, .ota_finish = hook_ota_finish,
        .ota_abort = hook_ota_abort, .reboot_later = hook_reboot_later,
    };
    pa_bridge_init(&bridge, &hooks, kFwVersion);
    evq = xQueueCreate(32, sizeof(ev_t *));

    /* Bluetooth: dual-mode controller, BLE for the app and Classic A2DP for music */
    esp_bt_controller_config_t bt = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_bt_controller_init(&bt));
    ESP_ERROR_CHECK(esp_bt_controller_enable(ESP_BT_MODE_BTDM));
    ESP_ERROR_CHECK(esp_bluedroid_init());
    ESP_ERROR_CHECK(esp_bluedroid_enable());

    esp_ble_auth_req_t auth = ESP_LE_AUTH_REQ_SC_BOND;
    esp_ble_io_cap_t iocap = ESP_IO_CAP_NONE;   /* "just works": the amp has no screen */
    uint8_t keySize = 16, initKey = ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK, rspKey = initKey;
    esp_ble_gap_set_security_param(ESP_BLE_SM_AUTHEN_REQ_MODE, &auth, 1);
    esp_ble_gap_set_security_param(ESP_BLE_SM_IOCAP_MODE, &iocap, 1);
    esp_ble_gap_set_security_param(ESP_BLE_SM_MAX_KEY_SIZE, &keySize, 1);
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_INIT_KEY, &initKey, 1);
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_RSP_KEY, &rspKey, 1);

    bt_audio_init(devName, on_audio_changed, close_pairing_if_new_bond);   /* Bluetooth music (A2DP sink -> I2S to the Daisy) */

    ESP_ERROR_CHECK(esp_ble_gap_register_callback(gap_cb));
    ESP_ERROR_CHECK(esp_ble_gatts_register_callback(gatts_cb));
    ESP_ERROR_CHECK(esp_ble_gatts_app_register(0));
    esp_ble_gatt_set_local_mtu(247);

    xTaskCreatePinnedToCore(bridge_task, "bridge", 6144, NULL, 10, NULL, 1);

    /* Everything came up: keep this firmware (cancels the automatic rollback after an OTA update). */
    esp_ota_mark_app_valid_cancel_rollback();
    ESP_LOGI(TAG, "%s ready, firmware %d.%d.%d", devName, kFwVersion[0], kFwVersion[1], kFwVersion[2]);
}
