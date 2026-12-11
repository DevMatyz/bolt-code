// C's standard library has no hash map. This is a typical hand-written one: open addressing with linear
// probing, power-of-two capacity, grown at 50% load, and a strong 64-bit mixing hash.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { int64_t key, val; } entry;
typedef struct { entry *e; uint8_t *used; size_t cap, len; } map;

static inline uint64_t mix(uint64_t x) {
    x ^= x >> 33; x *= 0xff51afd7ed558ccdULL;
    x ^= x >> 33; x *= 0xc4ceb9fe1a85ec53ULL;
    x ^= x >> 33;
    return x;
}

static void map_init(map *m, size_t cap) {
    m->cap = cap;
    m->len = 0;
    m->e = malloc(cap * sizeof *m->e);
    m->used = calloc(cap, 1);
}

static void map_put(map *m, int64_t k, int64_t v);

static void map_grow(map *m) {
    map old = *m;
    map_init(m, old.cap * 2);
    for (size_t i = 0; i < old.cap; i++)
        if (old.used[i]) map_put(m, old.e[i].key, old.e[i].val);
    free(old.e);
    free(old.used);
}

static void map_put(map *m, int64_t k, int64_t v) {
    if ((m->len + 1) * 2 > m->cap) map_grow(m);
    size_t i = mix((uint64_t)k) & (m->cap - 1);
    while (m->used[i]) {
        if (m->e[i].key == k) { m->e[i].val = v; return; }
        i = (i + 1) & (m->cap - 1);
    }
    m->used[i] = 1;
    m->e[i].key = k;
    m->e[i].val = v;
    m->len++;
}

static int64_t *map_get(map *m, int64_t k) {
    size_t i = mix((uint64_t)k) & (m->cap - 1);
    while (m->used[i]) {
        if (m->e[i].key == k) return &m->e[i].val;
        i = (i + 1) & (m->cap - 1);
    }
    return NULL;
}

int main(void) {
    map m;
    map_init(&m, 16);
    const int64_t n = 5000000;
    for (int64_t i = 0; i < n; i++) map_put(&m, i * 7919 % 10000019, i);
    int64_t hits = 0;
    for (int64_t i = 0; i < 2 * n; i++) {
        int64_t *v = map_get(&m, i);
        if (v) hits += *v % 3;
    }
    printf("%zu %lld\n", m.len, (long long)hits);
    return 0;
}
