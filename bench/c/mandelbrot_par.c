// Dynamic work-sharing over the rows with per-thread counts, like Bolt's `par for` and the Rust version.
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

enum { SIZE = 4000 };
static atomic_long next_row;
static long chunk;

static void *worker(void *out) {
    int64_t cnt = 0;
    for (;;) {
        long st = atomic_fetch_add_explicit(&next_row, chunk, memory_order_relaxed);
        if (st >= SIZE) break;
        long hi = st + chunk < SIZE ? st + chunk : SIZE;
        for (long py = st; py < hi; py++) {
            double ci = 2.0 * (double)py / (double)SIZE - 1.0;
            for (int px = 0; px < SIZE; px++) {
                double cr = 2.0 * (double)px / (double)SIZE - 1.5;
                double zr = 0.0, zi = 0.0;
                int i = 0;
                while (i < 100 && zr * zr + zi * zi <= 4.0) {
                    double t = zr * zr - zi * zi + cr;
                    zi = 2.0 * zr * zi + ci;
                    zr = t;
                    i++;
                }
                if (i == 100) cnt++;
            }
        }
    }
    *(int64_t *)out = cnt;
    return NULL;
}

int main(void) {
    long t = sysconf(_SC_NPROCESSORS_ONLN);
    if (t < 1) t = 1;
    if (t > 256) t = 256;
    chunk = SIZE / (t * 8) > 1 ? SIZE / (t * 8) : 1;
    pthread_t th[256];
    int64_t res[256];
    for (long k = 0; k < t; k++) pthread_create(&th[k], NULL, worker, &res[k]);
    int64_t inside = 0;
    for (long k = 0; k < t; k++) {
        pthread_join(th[k], NULL);
        inside += res[k];
    }
    printf("%lld\n", (long long)inside);
    return 0;
}
