// The C standard library's sort is qsort.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static uint64_t s = 42;
static uint64_t rnd(void) {
    s ^= s >> 12;
    s ^= s << 25;
    s ^= s >> 27;
    return s * 0x2545F4914F6CDD1DULL;
}

static int cmp_i64(const void *a, const void *b) {
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

int main(void) {
    const size_t n = 20000000;
    int64_t *xs = calloc(n, sizeof *xs);
    for (size_t i = 0; i < n; i++) xs[i] = (int64_t)(rnd() % 1000000000);
    qsort(xs, n, sizeof *xs, cmp_i64);
    int ok = 1;
    for (size_t i = 1; i < n; i++)
        if (xs[i - 1] > xs[i]) ok = 0;
    printf("%s %lld %lld\n", ok ? "true" : "false", (long long)xs[0], (long long)xs[n / 2]);
    return 0;
}
