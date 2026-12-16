# Builds the Daisy firmware core on your computer (no Daisy, no ARM toolchain needed).
#   make test     protocol + engine tests
#   make render   renders the factory presets to WAV files in ./out
CXX ?= c++
CXXFLAGS = -std=c++17 -O2 -Wall -Wextra -Wno-unused-parameter
CORE = ../core/blocks.cpp ../core/catalog.cpp ../core/chain.cpp ../core/presets.cpp \
       ../core/engine.cpp ../core/tuner.cpp ../core/protocol_server.cpp ../core/ir.cpp ../core/file_store.cpp ../core/fw_update.cpp ../core/sha256.cpp
BUILD ?= build

# TONE3000's NAM A2-Lite engine (C): the Cortex-M7 code, with its plain C kernels on a computer.
NAM = ../../third_party/nam-a2-engine
NAM_DEFS = -DNAM_A2LITE_MAX_BUFFER_SIZE=48
NAM_INC = -I$(NAM)/engines/cortex-m7/a2lite -I$(NAM)/namb
CXXFLAGS += $(NAM_INC) $(NAM_DEFS)
NAM_OBJ = $(BUILD)/nam_a2lite.o $(BUILD)/namb_reader.o
CORE += ../core/capture.cpp

$(BUILD)/nam_a2lite.o: $(NAM)/engines/cortex-m7/a2lite/nam_a2lite.c | $(BUILD)
	$(CC) -std=c99 -O2 $(NAM_INC) $(NAM_DEFS) -c $< -o $@
$(BUILD)/namb_reader.o: $(NAM)/namb/namb_reader.c | $(BUILD)
	$(CC) -std=c99 -O2 $(NAM_INC) -c $< -o $@

all: test

$(BUILD):
	mkdir -p $(BUILD)

$(BUILD)/test_engine: test_engine.cpp $(CORE) $(NAM_OBJ) ../core/*.h ../../common/pa_protocol.h | $(BUILD)
	$(CXX) $(CXXFLAGS) test_engine.cpp $(CORE) $(NAM_OBJ) -o $@

$(BUILD)/render: render.cpp $(CORE) $(NAM_OBJ) ../core/*.h | $(BUILD)
	$(CXX) $(CXXFLAGS) render.cpp $(CORE) $(NAM_OBJ) -o $@

$(BUILD)/test_capture: test_capture.cpp $(CORE) $(NAM_OBJ) ../core/*.h | $(BUILD)
	$(CXX) $(CXXFLAGS) test_capture.cpp $(CORE) $(NAM_OBJ) -o $@

test: $(BUILD)/test_engine $(BUILD)/test_capture
	$(BUILD)/test_engine
	$(BUILD)/test_capture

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
