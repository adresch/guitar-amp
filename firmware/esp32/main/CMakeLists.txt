idf_component_register(
    SRCS "main.c" "../core/pa_bridge.c"
    INCLUDE_DIRS "." "../core" "../../common"
    REQUIRES bt nvs_flash app_update esp_driver_uart esp_timer mbedtls)
