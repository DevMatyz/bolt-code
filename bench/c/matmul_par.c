// Each thread multiplies one block of rows, like the Rust version.
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

enum { N = 1000 };
static double *a, *b, *c;
static long rows;

static void print_f64(double x) {
    char buf[64];
    for (int p = 1; p <= 17; p++) {
        snprintf(buf, sizeof buf, "%.*g", p, x);
        if (strtod(buf, NULL) == x) break;
    }
    printf("%s\n", buf);
}

static void *worker(void *arg) {
    long lo = (long)arg * rows, hi = lo + rows < N ? lo + rows : N;
    for (long i = lo; i < hi; i++)
        for (long k = 0; k < N; k++) {
            double aik = a[i * N + k];
            for (long j = 0; j < N; j++) c[i * N + j] += aik * b[k * N + j];
        }
    return NULL;
}

int main(void) {
    a = calloc((size_t)N * N, sizeof *a);
    b = calloc((size_t)N * N, sizeof *b);
    c = calloc((size_t)N * N, sizeof *c);
    for (long i = 0; i < (long)N * N; i++) {
        a[i] = (double)(i % 7) * 0.5;
        b[i] = (double)(i % 11) * 0.25;
    }
    long t = sysconf(_SC_NPROCESSORS_ONLN);
    if (t < 1) t = 1;
    if (t > 256) t = 256;
    rows = (N + t - 1) / t;
    pthread_t th[256];
    for (long k = 0; k < t; k++) pthread_create(&th[k], NULL, worker, (void *)k);
    for (long k = 0; k < t; k++) pthread_join(th[k], NULL);
    double s = 0.0;
    for (long i = 0; i < (long)N * N; i++) s += c[i];
    print_f64(s);
    return 0;
}
