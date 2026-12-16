# Host tests for the ESP32 bridge core (no ESP-IDF needed):  make test
CC ?= cc
CFLAGS = -std=c99 -O2 -Wall -Wextra -Werror -I../core -I../../common
BUILD ?= build
test: $(BUILD)/test_bridge
	$(BUILD)/test_bridge
$(BUILD)/test_bridge: test_bridge.c ../core/pa_bridge.c ../core/pa_bridge.h ../../common/pa_protocol.h
	mkdir -p $(BUILD) && $(CC) $(CFLAGS) test_bridge.c ../core/pa_bridge.c -o $@
clean:
	rm -rf $(BUILD)
.PHONY: test clean

# Phone <-> bridge <-> Daisy firmware core, all on the computer
DAISY = ../../daisy/core
DAISY_SRC = $(DAISY)/blocks.cpp $(DAISY)/catalog.cpp $(DAISY)/chain.cpp $(DAISY)/presets.cpp \
            $(DAISY)/engine.cpp $(DAISY)/tuner.cpp $(DAISY)/protocol_server.cpp $(DAISY)/ir.cpp $(DAISY)/file_store.cpp $(DAISY)/fw_update.cpp $(DAISY)/sha256.cpp
CXX ?= c++
e2e: $(BUILD)/test_e2e
	$(BUILD)/test_e2e
$(BUILD)/test_e2e: test_end_to_end.cpp ../core/pa_bridge.c $(DAISY_SRC) $(DAISY)/*.h
	mkdir -p $(BUILD) && $(CC) $(CFLAGS) -c ../core/pa_bridge.c -o $(BUILD)/pa_bridge.o && \
	$(CXX) -std=c++17 -O2 -Wall -Wextra -Wno-unused-parameter -I../core -I../../common test_end_to_end.cpp $(DAISY_SRC) $(BUILD)/pa_bridge.o -o $@
.PHONY: e2e
