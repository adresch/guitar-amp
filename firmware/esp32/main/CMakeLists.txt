idf_component_register(
    SRCS "main.c" "bt_audio.c" "../core/pa_bridge.c"
    INCLUDE_DIRS "." "../core" "../../common"
    REQUIRES bt nvs_flash app_update esp_driver_uart esp_driver_i2s esp_ringbuf esp_timer mbedtls)
