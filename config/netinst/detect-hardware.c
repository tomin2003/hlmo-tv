/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Determine installer package requirements from the target's visible hardware. */
#define _POSIX_C_SOURCE 200809L
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

/* Sorted, fixed package names: never emit sysfs text as package arguments. */
enum package {
    AMD_UCODE, AMD_GRAPHICS, ATHEROS, BRCM, INTEL_GRAPHICS, IWLWIFI,
    MEDIATEK, MISC_NONFREE, NVIDIA_GRAPHICS, REALTEK, SOF, I965,
    INTEL_MEDIA, INTEL_UCODE, MESA, PACKAGE_COUNT
};
static const char *const names[PACKAGE_COUNT] = {
    "amd64-microcode", "firmware-amd-graphics", "firmware-atheros", "firmware-brcm80211",
    "firmware-intel-graphics", "firmware-iwlwifi", "firmware-mediatek", "firmware-misc-nonfree",
    "firmware-nvidia-graphics", "firmware-realtek", "firmware-sof-signed", "i965-va-driver",
    "intel-media-va-driver", "intel-microcode", "mesa-va-drivers"
};

typedef struct { bool packages[PACKAGE_COUNT]; bool nvidia; } selection;

static void select_pci(selection *out, const char *vendor, const char *kind)
{
    if (!strncmp(kind,"0x03",4)) {
        if (!strcmp(vendor,"0x8086")) {
            out->packages[INTEL_MEDIA] = out->packages[I965] = out->packages[INTEL_GRAPHICS] = true;
        } else if (!strcmp(vendor,"0x1002")) {
            out->packages[MESA] = out->packages[AMD_GRAPHICS] = true;
        } else if (!strcmp(vendor,"0x10de")) {
            out->nvidia = true;
            out->packages[NVIDIA_GRAPHICS] = out->packages[MISC_NONFREE] = out->packages[MESA] = true;
        }
    }
    if (!strncmp(kind,"0x02",4)) {
        static const struct { const char *vendor; enum package package; } wifi[] = {
            {"0x8086",IWLWIFI},{"0x168c",ATHEROS},{"0x17cb",ATHEROS},{"0x14e4",BRCM},
            {"0x10ec",REALTEK},{"0x14c3",MEDIATEK}
        };
        for (size_t i=0; i<sizeof(wifi)/sizeof(*wifi); ++i)
            if (!strcmp(vendor,wifi[i].vendor)) out->packages[wifi[i].package] = true;
    }
}

static int read_field(int dir, const char *name, char *out, size_t capacity)
{
    int fd = openat(dir,name,O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t n;
    do { n=read(fd,out,capacity-1); } while (n<0 && errno==EINTR);
    int saved=errno;
    close(fd);
    if (n<0) { errno=saved; return -1; }
    if (n==0 || (size_t)n == capacity-1) { errno=EINVAL; return -1; }
    out[n]='\0';
    out[strcspn(out,"\r\n\t ")]='\0';
    return 0;
}

static int scan_pci(selection *out, const char *path)
{
    DIR *dir=opendir(path);
    if (!dir) return -1;
    int error=0;
    for (;;) {
        errno=0;
        struct dirent *entry=readdir(dir);
        if (!entry) { error=errno; break; }
        if (entry->d_name[0]=='.') continue;
        int dev=openat(dirfd(dir),entry->d_name,O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (dev<0) { if (errno==ENOENT) continue; error=errno; break; }
        char vendor[32],kind[32];
        if (read_field(dev,"vendor",vendor,sizeof(vendor))<0 ||
            read_field(dev,"class",kind,sizeof(kind))<0) {
            error=errno;
            close(dev);
            if (error==ENOENT) { error=0; continue; } /* hotplug */
            break;
        }
        close(dev);
        select_pci(out,vendor,kind);
    }
    if (closedir(dir)<0 && !error) error=errno;
    if (error) { errno=error; return -1; }
    return 0;
}

static int scan_cpu(selection *out, const char *path)
{
    FILE *file=fopen(path,"r");
    if (!file) return -1;
    char *line=NULL;
    size_t size=0;
    bool intel=false,amd=false;
    while (getline(&line,&size,file)>=0) {
        intel |= strstr(line,"GenuineIntel")!=NULL;
        amd |= strstr(line,"AuthenticAMD")!=NULL;
    }
    int error=ferror(file)?EIO:0;
    free(line);
    if (fclose(file)!=0 && !error) error=errno;
    if (error) { errno=error; return -1; }
    if (intel) out->packages[INTEL_UCODE]=out->packages[SOF]=true;
    else if (amd) out->packages[AMD_UCODE]=true;
    return 0;
}

int main(int argc, char **argv)
{
    const char *pci="/sys/bus/pci/devices", *cpu="/proc/cpuinfo", *marker="nvidia-required";
    /* Fixture paths are supported explicitly; the installer uses fixed defaults. */
    if (argc==4) { pci=argv[1]; cpu=argv[2]; marker=argv[3]; }
    else if (argc!=1) { fprintf(stderr,"usage: %s [PCI_DIRECTORY CPUINFO NVIDIA_MARKER]\n",argv[0]); return 2; }
    selection out={0};
    if (scan_cpu(&out,cpu)<0 || scan_pci(&out,pci)<0) { perror("hardware detection"); return 1; }
    if (out.nvidia) {
        int fd=open(marker,O_WRONLY | O_CREAT | O_CLOEXEC | O_NOFOLLOW,0644);
        if (fd<0) { perror("NVIDIA marker"); return 1; }
        if (close(fd)<0) { perror("NVIDIA marker"); return 1; }
    } else if (unlink(marker)<0 && errno!=ENOENT) { perror("NVIDIA marker"); return 1; }
    bool first=true;
    for (size_t i=0; i<PACKAGE_COUNT; ++i) {
        if (!out.packages[i]) continue;
        if (printf("%s%s",first?"":" ",names[i])<0) return 1;
        first=false;
    }
    return putchar('\n')==EOF || fflush(stdout)==EOF;
}
