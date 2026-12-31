CXX ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -pthread
LDFLAGS ?= -pthread -ldl

SRCS := main.cpp app_commands.cpp screen_commands.cpp atspi_dbus.cpp x11_dyn.cpp jpeg_enc.cpp json.cpp keys.cpp
TEST_SRCS := tests/test_helper.cpp atspi_dbus.cpp jpeg_enc.cpp json.cpp keys.cpp
TARGET := atlas-helper
TEST_BIN := build/test_helper

.PHONY: all test clean

all: $(TARGET)

$(TARGET): $(SRCS) app_commands.hpp atspi_dbus.hpp x11_dyn.hpp screen_rects.hpp jpeg_enc.hpp json.hpp keys.hpp canvas.hpp base64.hpp worker.hpp
	$(CXX) $(CXXFLAGS) -o $@ $(SRCS) $(LDFLAGS)

$(TEST_BIN): $(TEST_SRCS) atspi_dbus.hpp canvas.hpp screen_rects.hpp base64.hpp worker.hpp jpeg_enc.hpp json.hpp keys.hpp
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ $(TEST_SRCS) $(LDFLAGS)

test: $(TEST_BIN)
	./$(TEST_BIN)

clean:
	rm -rf $(TARGET) build
