# SPDX-License-Identifier: GPL-3.0-or-later
CC ?= cc
CFLAGS ?= -O2 -g
CPPFLAGS ?=
WARN = -std=c17 -Wall -Wextra -Wpedantic -Werror
HARDEN = -fstack-protector-strong -D_FORTIFY_SOURCE=2
SOURCES = core.c keys.c files.c media.c transitions.c
MANAGER = $(filter-out ../manager/main.c,$(wildcard ../manager/*.c))
PKGS = gio-2.0 json-c libmicrohttpd libevdev gstreamer-1.0
MANAGER_FLAGS = $(shell pkg-config --cflags $(PKGS))
MANAGER_LIBS = $(shell pkg-config --libs $(PKGS))
MANAGER_WARN = -std=c17 -Wall -Wextra -Wpedantic -Wformat=2 -Werror=implicit-function-declaration -Werror=incompatible-pointer-types
BUILD ?= build
.PHONY: all runtime clean
all: runtime $(BUILD)/media-decision
runtime: $(BUILD)/hlmo-tv $(BUILD)/css-literal
$(BUILD):
	mkdir -p "$@"
$(BUILD)/hlmo-tv: $(SOURCES) hlmo.h $(MANAGER) ../manager/main.c ../manager/manager.h | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(MANAGER_WARN) $(HARDEN) -I. $(MANAGER_FLAGS) $(SOURCES) $(MANAGER) ../manager/main.c $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack $(MANAGER_LIBS) -pthread -o "$@"
$(BUILD)/media-decision: media.c media_cli.c hlmo.h | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(HARDEN) media.c media_cli.c $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack -o "$@"
$(BUILD)/css-literal: css_literal.c | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(HARDEN) $< $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack -o "$@"
clean:
	rm -rf "$(BUILD)"
