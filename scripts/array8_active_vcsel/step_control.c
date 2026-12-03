/* ngspice's public synchronization callback limits only the maximum time step.
 * During the wake interval the netlist chooses the cap. All frame data points
 * after the boundary use the original explicit UI/40 upper step limit. */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <ngspice/sharedspice.h>

struct limits { double start, fine; unsigned long calls; };

static int message(char *text, int id, void *p) {
    (void)id; (void)p;
    puts(text);
    return 0;
}

static int ended(int status, bool now, bool quit, int id, void *p) {
    (void)now; (void)quit; (void)id;
    struct limits *limits = p;
    printf("sync callbacks: %lu, controlled exit code %d\n", limits->calls, status);
    return 0;
}

static int timestep(double time, double *dt, double old, int redo, int id, int location, void *p) {
    (void)old; (void)redo; (void)id; (void)location;
    struct limits *limits = p;
    limits->calls++;
    if (time >= limits->start - limits->fine && *dt > limits->fine)
        *dt = limits->fine;
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 3) { fprintf(stderr, "usage: step-control first_data_s dtmax_s\n"); return 2; }
    struct limits limits = { strtod(argv[1], NULL), strtod(argv[2], NULL), 0 };
    if (!(limits.start >= 0 && limits.fine > 0)) return 2;
    int id=0;
    ngSpice_Init(message, NULL, ended, NULL, NULL, NULL, &limits);
    ngSpice_Init_Sync(NULL, NULL, timestep, &id, &limits);
    ngSpice_Command("source bench.spice");
    printf("SYNCHRONIZED %lu\n", limits.calls);
    return limits.calls ? 0 : 1;
}
