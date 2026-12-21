/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef HLMO_MANAGER_H
#define HLMO_MANAGER_H
#define _GNU_SOURCE
#include <gio/gio.h>
#include <glib.h>
#include <json-c/json.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <unistd.h>
#include "hlmo.h"

typedef struct json_object J;
G_DEFINE_AUTOPTR_CLEANUP_FUNC(J, json_object_put)
#define OBJ() json_object_new_object()
#define ARR() json_object_new_array()
static inline J *STR(const char *s){return json_object_new_string(s?s:"");}
#define BOOL(v) json_object_new_boolean(!!(v))
#define INT(v) json_object_new_int64(v)
#define ADD(o,k,v) json_object_object_add((o),(k),(v))
#define APP(a,v) json_object_array_add((a),(v))
#define LEN(a) json_object_array_length(a)
#define AT(a,i) json_object_array_get_idx((a),(i))
#define EACH(a,i) for(size_t i=0; (a) && json_object_is_type((a),json_type_array) && i<LEN(a);++i)
#define EQ(a,b) (g_strcmp0((a),(b))==0)
#define RUN(t,...) command((t),(const char *const[]){__VA_ARGS__,NULL},NULL)
#define CMD(t,...) command_ok((t),(const char *const[]){__VA_ARGS__,NULL},NULL)

extern const char *hlmo_base;
extern const char *hlmo_state;
extern hlmo_transitions *transitions;
extern _Atomic sig_atomic_t stopping;
extern const char *user_agent;
extern bool api_test_mode;

J *get(J *o,const char *k);
const char *str(J *o,const char *k);
const char *sval(J *v);
const char *required(J *o,const char *k);
bool boolean(J *o,const char*k);
int64_t integer(J *o,const char*k);
J *copy(J *o);
J *parse(const char *s);
J *load_json(const char *path);
J *lines(const char *s);
J *error_json(const char *s);
J *fail(const char *fmt,...) G_GNUC_PRINTF(1,2);
void clear_error(void);
const char *last_error(void);
char *read_text(const char *path);
bool write_data(const char *path,const char *data,unsigned mode,bool durable);
bool write_json(const char *path,J *value,unsigned mode,bool durable);
char *command(int seconds,const char *const *argv,const char *input);
bool command_ok(int seconds,const char *const *argv,const char *input);
J *command_json(int seconds,const char *const *argv);
char *state_path(const char *name);
char *base_path(const char *name);
char *feedback_path(const char *name);
double now_sec(void);
J *config_read(void);
bool config_save(const char *key,J *value);
bool config_merge(J *changes);
J *config_defaults(void);
GDBusConnection *system_bus(void);
GVariant *bus_call(GDBusConnection *bus,const char *name,const char *path,const char *iface,const char *method,GVariant *args,const GVariantType *type,int ms,GCancellable *cancel);
GVariant *property(GDBusConnection *bus,const char *name,const char *path,const char *iface,const char *key);
const char *vstr(GVariant *props,const char *key);
bool vbool(GVariant *props,const char *key);

J *storage_status(bool candidates);
J *storage_action(const char *action,J *data);
int storage_prepare(void);
int update_run(const char *kind);
J *updates_action(const char *action,J *data);
J *ssh_action(const char *action,J *data);
J *time_action(const char *action,J *data);
char *clock_text(void);

J *network_action(const char *action,J *data);
J *network_indicators(void);
J *bluetooth_action(const char *action,J *data);
J *bluetooth_status(void);
J *bluetooth_indicators(void);
bool bluetooth_hid_ready(const char *root,const char *mac);
J *pairing_status(void);
void bluetooth_shutdown(void);

J *audio_action(const char *action,J *data);
J *volume_read(void);
void audio_startup(void);
void audio_poll(void);
void audio_restore_route(void);
void audio_shutdown(void);
void audio_volume_key(const char *action);

J *display_action(const char *action,J *data);
J *display_list(void);
char *preferred_hdmi(void);
bool validate_display(const char *output,const char *mode);
bool preview_target(char **output,char **mode);
void preview_started(bool ok);
bool preview_expired(void);
bool preview_clear(void);

J *remote_action(const char *action,J *data);
void remote_abort(void);
void *input_worker(void *unused);
void input_shutdown(void);

J *apps_action(const char *action,J *data);
J *system_status(void);
J *recovery_status(void);
J *media_status(void);
J *apps_config(void);
bool launch_app(const char *name);
char *check_url(const char *url);
void media_publish(const char *url);
int media_probe_main(void);
void media_configure(void);
void media_shutdown(void);
int lifecycle_run(void);
int http_start(unsigned port);
void http_stop(void);
const char *http_token(void);
int quiet_console(void);
#endif
