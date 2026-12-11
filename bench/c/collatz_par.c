// Longest Collatz chain below 10 million, dynamic work-sharing like Bolt's `par for` and the Rust version.
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

enum { N = 10000000 };
static atomic_long next_i = 1;
static long chunk;
struct result { int64_t best, total; };

static int64_t steps(int64_t n) {
    int64_t s = 0;
    while (n != 1) {
        if (n % 2 == 0) n = n / 2; else n = 3 * n + 1;
        s++;
    }
    return s;
}

static void *worker(void *out) {
    struct result r = {0, 0};
    for (;;) {
        long st = atomic_fetch_add_explicit(&next_i, chunk, memory_order_relaxed);
        if (st >= N) break;
        long hi = st + chunk < N ? st + chunk : N;
        for (long i = st; i < hi; i++) {
            int64_t s = steps(i);
            if (s > r.best) r.best = s;
            r.total += s;
        }
    }
    *(struct result *)out = r;
    return NULL;
}

int main(void) {
    long t = sysconf(_SC_NPROCESSORS_ONLN);
    if (t < 1) t = 1;
    if (t > 256) t = 256;
    chunk = N / (t * 8) > 1 ? N / (t * 8) : 1;
    pthread_t th[256];
    struct result res[256];
    for (long k = 0; k < t; k++) pthread_create(&th[k], NULL, worker, &res[k]);
    int64_t best = 0, total = 0;
    for (long k = 0; k < t; k++) {
        pthread_join(th[k], NULL);
        if (res[k].best > best) best = res[k].best;
        total += res[k].total;
    }
    printf("%lld %lld\n", (long long)best, (long long)total);
    return 0;
}
