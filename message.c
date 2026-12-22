/* Improves the "Application Stopped - Device memory is nearly full" message of GNOME (gsd-housekeeping).
 *
 * gsd-housekeeping sends the message again for every status change of the stopped program, usually does not say which program it was,
 * and marks it as "critical" (on the screen until it is closed, which also deletes it from the notification list) and "transient"
 * (deleted as soon as it leaves the screen).
 *
 * This library is loaded into gsd-housekeeping only. It
 *  - notes which systemd unit gsd-housekeeping is looking at, and lets describe.py write the text for it
 *  - shows only one message per unit within 10 seconds
 *  - leaves out "transient" and turns "critical" into "normal": a few seconds on the screen, then in the list
 *
 * Build: gcc -O2 -Wall -shared -fPIC message.c -o message.so -ldl      (needs no other development packages)
 *
 * SPDX-License-Identifier: MIT
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

/* From GLib, which gsd-housekeeping has already loaded. */
extern void *g_variant_ref_sink (void *value);
extern void g_variant_unref (void *value);
extern void g_free (void *memory);
extern int g_spawn_sync (const char *folder, char **arguments, char **environment, int flags, void *setup, void *setup_data,
                         char **output, char **errors, int *status, void **error);
#define SPAWN_SEARCH_PATH 4
#define SPAWN_NO_ERRORS 16

typedef void (*Changed) (void *bus, const char *sender, const char *path, const char *interface, const char *signal, void *values,
                         void *data);
typedef struct { Changed callback; void *data; } Watch;

/* Everything below is only used on the main thread. */
static char unit[512];              /* the unit gsd-housekeeping is being told about right now, otherwise empty */
static char last_unit[512];
static time_t last_time;
static int repeated;                /* the message being made now has already been shown */

#define REAL(name) \
    static __typeof__ (name) *real; \
    if (real == NULL) real = (__typeof__ (name) *) dlsym (RTLD_NEXT, #name)

static void __attribute__ ((constructor))
setup (void)
{
    unsetenv ("LD_PRELOAD");        /* programs started from here do not need this library */
}

/* ".../unit/run_2dp1_2eservice" is the unit "run-p1.service" */
static void
read_unit (const char *path)
{
    const char *from = strrchr (path, '/');
    size_t used = 0;
    unsigned int code;

    for (from = from ? from + 1 : path; *from != '\0' && used < sizeof unit - 1; from++)
    {
        if (*from == '_' && sscanf (from + 1, "%2x", &code) == 1 && code != 0)
        {
            unit[used++] = (char) code;
            from += 2;
        }
        else
        {
            unit[used++] = *from;
        }
    }
    unit[used] = '\0';
}

static void
unit_changed (void *bus, const char *sender, const char *path, const char *interface, const char *signal, void *values, void *data)
{
    Watch *watch = data;

    read_unit (path);
    watch->callback (bus, sender, path, interface, signal, values, watch->data);
    unit[0] = '\0';
}

unsigned int
g_dbus_connection_signal_subscribe (void *bus, const char *sender, const char *interface, const char *member, const char *path,
                                    const char *arg0, int flags, Changed callback, void *data, void (*free_data) (void *))
{
    REAL (g_dbus_connection_signal_subscribe);

    if (arg0 != NULL && free_data == NULL
        && (strcmp (arg0, "org.freedesktop.systemd1.Service") == 0 || strcmp (arg0, "org.freedesktop.systemd1.Scope") == 0))
    {
        Watch *watch = malloc (sizeof *watch);      /* kept until the program ends: there are only two */

        if (watch != NULL)
        {
            watch->callback = callback;
            watch->data = data;
            callback = unit_changed;
            data = watch;
        }
    }
    return real (bus, sender, interface, member, path, arg0, flags, callback, data, free_data);
}

/* Asks describe.py, which is next to this library. The result must be freed; NULL if there is none. */
static char *
describe (const char *title)
{
    Dl_info here;
    char script[4096], *output = NULL;
    const char *slash;
    int status = -1;

    if (!dladdr ((void *) describe, &here) || (slash = strrchr (here.dli_fname, '/')) == NULL)
    {
        return NULL;
    }
    snprintf (script, sizeof script, "%.*s/describe.py", (int) (slash - here.dli_fname), here.dli_fname);

    char *arguments[] = { "timeout", "3", "python3", "-I", script, unit, (char *) title, NULL };
    if (!g_spawn_sync (NULL, arguments, NULL, SPAWN_SEARCH_PATH | SPAWN_NO_ERRORS, NULL, NULL, &output, NULL, &status, NULL)
        || status != 0 || output == NULL || strchr (output, '\n') == NULL)
    {
        g_free (output);
        return NULL;
    }
    return output;
}

void *
notify_notification_new (const char *title, const char *body, const char *icon)
{
    struct timespec now;
    char *better, *end;
    void *notification;

    REAL (notify_notification_new);

    repeated = 0;
    if (unit[0] == '\0')            /* another message, for example about disk space */
    {
        return real (title, body, icon);
    }
    clock_gettime (CLOCK_BOOTTIME, &now);
    if (strcmp (unit, last_unit) == 0 && now.tv_sec - last_time < 10)
    {
        repeated = 1;
        return real (title, body, icon);
    }
    better = describe (title);
    if (better != NULL)
    {
        end = strchr (better, '\n');
        *end = '\0';
        title = better;
        body = end + 1;
    }
    notification = real (title, body, icon);
    g_free (better);
    strcpy (last_unit, unit);
    clock_gettime (CLOCK_BOOTTIME, &now);
    last_time = now.tv_sec;
    return notification;
}

int
notify_notification_show (void *notification, void **error)
{
    REAL (notify_notification_show);

    if (repeated)
    {
        repeated = 0;
        return 1;
    }
    return real (notification, error);
}

void
notify_notification_set_hint (void *notification, const char *key, void *value)
{
    REAL (notify_notification_set_hint);

    if (strcmp (key, "transient") == 0 && value != NULL)
    {
        g_variant_unref (g_variant_ref_sink (value));       /* the real function would have taken it over */
        return;
    }
    real (notification, key, value);
}

void
notify_notification_set_urgency (void *notification, int urgency)
{
    REAL (notify_notification_set_urgency);

    real (notification, urgency > 1 ? 1 : urgency);         /* 0 low, 1 normal, 2 critical */
}
