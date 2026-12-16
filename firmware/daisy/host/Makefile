# Builds the Daisy firmware core on your computer (no Daisy, no ARM toolchain needed).
#   make test     protocol + engine tests
#   make render   renders the factory presets to WAV files in ./out
CXX ?= c++
CXXFLAGS = -std=c++17 -O2 -Wall -Wextra -Wno-unused-parameter
CORE = ../core/blocks.cpp ../core/catalog.cpp ../core/chain.cpp ../core/presets.cpp \
       ../core/engine.cpp ../core/tuner.cpp ../core/protocol_server.cpp ../core/ir.cpp ../core/file_store.cpp ../core/fw_update.cpp ../core/sha256.cpp
BUILD ?= build

all: test

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/test_engine: test_engine.cpp $(CORE) ../core/*.h ../../common/pa_protocol.h | $(BUILD)
	$(CXX) $(CXXFLAGS) test_engine.cpp $(CORE) -o $@

$(BUILD)/render: render.cpp $(CORE) ../core/*.h | $(BUILD)
	$(CXX) $(CXXFLAGS) render.cpp $(CORE) -o $@

test: $(BUILD)/test_engine
	$(BUILD)/test_engine

render: $(BUILD)/render
	mkdir -p out && $(BUILD)/render out $(INPUT)

clean:
	rm -rf $(BUILD) out

.PHONY: all test render clean

# Catalog + factory presets as JSON for the app's simulator
EXPORT_OUT ?= ../../../app/assets/firmware_catalog.json
$(BUILD)/export_catalog: export_catalog.cpp ../core/catalog.cpp ../core/presets.cpp ../core/*.h | $(BUILD)
	$(CXX) $(CXXFLAGS) export_catalog.cpp ../core/catalog.cpp ../core/presets.cpp -o $@
export: $(BUILD)/export_catalog
	mkdir -p $(dir $(EXPORT_OUT)) && $(BUILD)/export_catalog $(EXPORT_OUT)
.PHONY: export
