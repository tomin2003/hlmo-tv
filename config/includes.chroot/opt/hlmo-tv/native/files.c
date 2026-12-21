/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _GNU_SOURCE
#include "hlmo.h"
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int remove_file(const char *path)
{
    if (unlink(path) < 0 && errno != ENOENT) return errno;
    return 0;
}

static char *parent_dir(const char *path)
{
    char *parent = strdup(path);
    if (!parent) return NULL;
    char *slash = strrchr(parent, '/');
    if (!slash) { free(parent); return strdup("."); }
    if (slash == parent) slash[1] = '\0';
    else *slash = '\0';
    return parent;
}

static int ensure_parent(const char *path)
{
    char *dir = parent_dir(path);
    if (!dir) return ENOMEM;
    int error = 0;
    for (char *p = dir + (*dir == '/'); ; ++p) {
        if (*p != '/' && *p != '\0') continue;
        char saved = *p;
        *p = '\0';
        if (*dir && mkdir(dir, 0755) < 0 && errno != EEXIST) { error = errno; break; }
        *p = saved;
        if (!saved) break;
    }
    free(dir);
    return error;
}

int hlmo_atomic_write(const char *path, const void *data, size_t length, unsigned mode, int durable)
{
    if (!path || !*path || (!data && length) || (mode & ~0777u)) return EINVAL;
    size_t n = strlen(path);
    static const char suffix[] = ".hlmo-XXXXXX";
    if (n > SIZE_MAX - sizeof(suffix)) return ENAMETOOLONG;
    char *temp = malloc(n + sizeof(suffix));
    if (!temp) return ENOMEM;
    memcpy(temp, path, n);
    memcpy(temp+n, suffix, sizeof(suffix));
    int error = 0;
    int fd = mkostemp(temp, O_CLOEXEC);
    if (fd < 0) { error = errno; free(temp); return error; }
    const unsigned char *p = data;
    while (!error && length) {
        size_t chunk = length > 65536 ? 65536 : length;
        ssize_t written = write(fd, p, chunk);
        if (written < 0 && errno == EINTR) continue;
        if (written <= 0) { error = written < 0 ? errno : EIO; break; }
        p += written;
        length -= (size_t)written;
    }
    if (!error && fchmod(fd, (mode_t)mode) < 0) error = errno;
    if (!error && durable && fsync(fd) < 0) error = errno;
    if (close(fd) < 0 && !error) error = errno;
    if (!error && rename(temp, path) < 0) error = errno;
    if (error) (void)unlink(temp);
    else if (durable) {
        char *dir = parent_dir(path);
        if (!dir) error = ENOMEM;
        else {
            int dfd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
            if (dfd < 0) error = errno;
            else {
                if (fsync(dfd) < 0) error = errno;
                if (close(dfd) < 0 && !error) error = errno;
            }
            free(dir);
        }
    }
    free(temp);
    return error;
}

static const char live_pins[] =
    "Package: linux-* initramfs-tools* grub* shim* live-boot* live-config* firmware-* systemd-boot* "
    "amd64-microcode intel-microcode *nvidia* libcuda1 libnvcuvid1\n"
    "Pin: version *\nPin-Priority: -1\n";
static const char live_apt[] =
    "APT::Periodic::Enable \"0\";\n"
    "Unattended-Upgrade::Package-Blacklist {\n"
    " \"^linux-\"; \"^initramfs-tools\"; \"^grub\"; \"^shim\";\n"
    " \"^live-(boot|config)\"; \"^firmware-\"; \"^systemd-boot\";\n"
    " \"^(amd64|intel)-microcode$\"; \"nvidia\"; \"^lib(cuda|nvcuvid)1$\";\n};\n";
static const char disabled_apt[] =
    "APT::Periodic::Enable \"0\";\n"
    "#clear Unattended-Upgrade::Allowed-Origins;\n"
    "#clear Unattended-Upgrade::Origins-Pattern;\n";

static int install_text(const char *path, const char *content)
{
    /* Avoid writes to durable overlays when configuration is unchanged. */
    FILE *in = fopen(path, "r");
    if (in) {
        bool same = true;
        for (const char *p = content; *p; ++p)
            if (fgetc(in) != (unsigned char)*p) { same = false; break; }
        if (same && fgetc(in) != EOF) same = false;
        if (ferror(in)) same = false;
        if (fclose(in) != 0) same = false;
        if (same) return 0;
    }
    int error = ensure_parent(path);
    return error ? error : hlmo_atomic_write(path, content, strlen(content), 0644, 1);
}

int hlmo_update_policy(const char *mode, const char *enabled, const char *policy, const char *pins)
{
    if (!mode || !enabled || !policy || !pins) return EINVAL;
    bool installed = !strcmp(mode, "Installed");
    bool live = !strcmp(mode, "Persistent live") || !strcmp(mode, "Stateless live");
    /* Fail closed if policy installation is interrupted or fails. */
    int error = remove_file(enabled);
    if (error || !strcmp(mode, "Read-only")) return error;
    if (installed) {
        error = remove_file(policy);
        if (!error) error = remove_file(pins);
    } else if (live) {
        error = install_text(policy, live_apt);
        if (!error) error = install_text(pins, live_pins);
    } else {
        error = install_text(policy, disabled_apt);
        if (!error) error = remove_file(pins);
    }
    if (!error && (installed || live)) {
        error = ensure_parent(enabled);
        if (!error) error = hlmo_atomic_write(enabled, "", 0, 0644, 0);
    }
    return error;
}
