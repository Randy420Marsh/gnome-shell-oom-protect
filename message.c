/* Fixes the "Application Stopped - Device memory is nearly full" message of GNOME (gsd-housekeeping).
 *
 * gsd-housekeeping marks its messages as "transient" (deleted as soon as they leave the screen) and "critical" (on the screen until
 * they are closed, which also deletes them from the notification list), and it sends the same message again for every status change of the stopped program.
 * This library is loaded into gsd-housekeeping only. It leaves out "transient", turns "critical" into "normal" (a few seconds on the
 * screen, then in the list), and skips a message with the same text as the one before if that was less than 10 seconds ago.
 *
 * Build: gcc -O2 -Wall -shared -fPIC message.c -o message.so -ldl      (needs no other development packages)
 *
 * SPDX-License-Identifier: MIT
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

/* From GLib, which gsd-housekeeping has already loaded. */
extern void *g_variant_ref_sink (void *value);
extern void g_variant_unref (void *value);
extern void g_object_get (void *object, const char *first_property, ...);
extern void g_free (void *memory);

static void __attribute__ ((constructor))
setup (void)
{
    unsetenv ("LD_PRELOAD");        /* programs started from here do not need this library */
}

void
notify_notification_set_hint (void *notification, const char *key, void *value)
{
    static void (*real) (void *, const char *, void *);

    if (strcmp (key, "transient") == 0 && value != NULL)
    {
        g_variant_unref (g_variant_ref_sink (value));       /* the real function would have taken it over */
        return;
    }
    if (real == NULL)
    {
        real = (void (*) (void *, const char *, void *)) dlsym (RTLD_NEXT, "notify_notification_set_hint");
    }
    real (notification, key, value);
}

void
notify_notification_set_urgency (void *notification, int urgency)
{
    static void (*real) (void *, int);

    if (real == NULL)
    {
        real = (void (*) (void *, int)) dlsym (RTLD_NEXT, "notify_notification_set_urgency");
    }
    real (notification, urgency > 1 ? 1 : urgency);         /* 0 low, 1 normal, 2 critical */
}

int
notify_notification_show (void *notification, void **error)
{
    static int (*real) (void *, void **);
    static char *last;
    static struct timespec last_time;
    struct timespec now;
    char *title = NULL, *body = NULL, *text;
    size_t size;

    if (real == NULL)
    {
        real = (int (*) (void *, void **)) dlsym (RTLD_NEXT, "notify_notification_show");
    }
    g_object_get (notification, "summary", &title, "body", &body, NULL);
    size = (title ? strlen (title) : 0) + (body ? strlen (body) : 0) + 2;
    text = malloc (size);
    if (text != NULL)
    {
        strcpy (text, title ? title : "");
        strcat (text, "\n");
        strcat (text, body ? body : "");
    }
    g_free (title);
    g_free (body);

    clock_gettime (CLOCK_MONOTONIC, &now);
    if (text != NULL && last != NULL && strcmp (text, last) == 0 && now.tv_sec - last_time.tv_sec < 10)
    {
        free (text);
        return 1;
    }
    free (last);
    last = text;
    last_time = now;
    return real (notification, error);
}
