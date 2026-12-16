# Pocket amp — Daisy Seed firmware (Proto 1).
# Needs the Daisy toolchain (arm-none-eabi-gcc, make, dfu-util) and libDaisy, see docs/daisy-firmware.md.
#   make                 build
#   make program-dfu     flash over the Daisy's micro-USB (bootloader mode)
TARGET = pocket_amp

# The firmware is larger than the H750's 128 KB internal flash: it is stored in QSPI and
# copied to SRAM at boot by the Daisy bootloader (flash it once with `make program-boot`).
APP_TYPE = BOOT_SRAM

CPP_SOURCES = src/main.cpp \
	core/blocks.cpp core/catalog.cpp core/chain.cpp core/presets.cpp \
	core/engine.cpp core/tuner.cpp core/protocol_server.cpp \
	core/file_store.cpp core/ir.cpp core/fw_update.cpp core/sha256.cpp core/capture.cpp

# TONE3000's NAM A2-Lite engine (MIT, third_party/nam-a2-engine): Cortex-M7 assembly kernels,
# built with the flags its benchmarks were measured with.
NAM_DIR ?= ../third_party/nam-a2-engine
C_SOURCES = $(NAM_DIR)/engines/cortex-m7/a2lite/nam_a2lite.c $(NAM_DIR)/namb/namb_reader.c

LIBDAISY_DIR ?= ../third_party/libDaisy
DAISYSP_DIR ?= ../third_party/DaisySP
CPP_STANDARD = -std=gnu++17
OPT = -O2

SYSTEM_FILES_DIR = $(LIBDAISY_DIR)/core
include $(SYSTEM_FILES_DIR)/Makefile

C_INCLUDES += -Icore -I../common -I$(NAM_DIR)/engines/cortex-m7/a2lite -I$(NAM_DIR)/namb
C_DEFS += -DNAM_A2LITE_MAX_BUFFER_SIZE=48
$(BUILD_DIR)/nam_a2lite.o: CFLAGS += -ffast-math

# Debug log over the Daisy's micro-USB (USB serial port). Build without it: make PA_USB_LOG=0
PA_USB_LOG ?= 1
C_DEFS += -DPA_USB_LOG=$(PA_USB_LOG)

# Third number of the firmware version (protocol_server.h fwDaisy), e.g. for a test build:
#   make BUILD_DIR=build_test PA_FW_PATCH=1
PA_FW_PATCH ?= 0
C_DEFS += -DPA_FW_PATCH=$(PA_FW_PATCH)
