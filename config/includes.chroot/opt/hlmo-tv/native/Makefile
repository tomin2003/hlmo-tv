# SPDX-License-Identifier: GPL-3.0-or-later
CC ?= cc
CFLAGS ?= -O2 -g
CPPFLAGS ?=
WARN = -std=c17 -Wall -Wextra -Wpedantic -Werror
HARDEN = -fstack-protector-strong -D_FORTIFY_SOURCE=2
SOURCES = core.c keys.c files.c media.c transitions.c
BUILD ?= build
.PHONY: all runtime clean
all: runtime $(BUILD)/media-decision
runtime: $(BUILD)/libhlmo.so $(BUILD)/css-literal
$(BUILD):
	mkdir -p "$@"
$(BUILD)/libhlmo.so: $(SOURCES) hlmo.h | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(HARDEN) -pthread -fPIC -shared $(SOURCES) $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack -o "$@"
$(BUILD)/media-decision: media.c media_cli.c hlmo.h | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(HARDEN) media.c media_cli.c $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack -o "$@"
$(BUILD)/css-literal: css_literal.c | $(BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(HARDEN) $< $(LDFLAGS) -Wl,-z,relro,-z,now,-z,noexecstack -o "$@"
clean:
	rm -rf "$(BUILD)"
