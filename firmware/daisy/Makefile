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
	core/engine.cpp core/tuner.cpp core/protocol_server.cpp

LIBDAISY_DIR ?= ../third_party/libDaisy
DAISYSP_DIR ?= ../third_party/DaisySP
CPP_STANDARD = -std=gnu++17
OPT = -O2

SYSTEM_FILES_DIR = $(LIBDAISY_DIR)/core
include $(SYSTEM_FILES_DIR)/Makefile

C_INCLUDES += -Icore -I../common
