// String building, formatting, hashing by string key, splitting, the way C does it: snprintf into
// buffers, a growable buffer for the CSV, an in-place scan to split it, and a hand-written hash map
// (C's standard library has none): open addressing, FNV-1a hash, stored hashes, grown at 50% load.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { char *key; size_t len; uint64_t hash; int64_t val; } entry;
typedef struct { entry *e; size_t cap, count; } map;

static uint64_t fnv1a(const char *s, size_t n) {
    uint64_t h = 0xcbf29ce484222325ULL;
    for (size_t i = 0; i < n; i++) { h ^= (unsigned char)s[i]; h *= 0x100000001b3ULL; }
    return h;
}

static entry *find(map *m, const char *k, size_t n, uint64_t h) {
    size_t i = h & (m->cap - 1);
    while (m->e[i].key) {
        if (m->e[i].hash == h && m->e[i].len == n && memcmp(m->e[i].key, k, n) == 0) return &m->e[i];
        i = (i + 1) & (m->cap - 1);
    }
    return &m->e[i];
}

static void grow(map *m) {
    entry *old = m->e;
    size_t oc = m->cap;
    m->cap *= 2;
    m->e = calloc(m->cap, sizeof *m->e);
    for (size_t i = 0; i < oc; i++)
        if (old[i].key) *find(m, old[i].key, old[i].len, old[i].hash) = old[i];
    free(old);
}

static int64_t *slot(map *m, const char *k, size_t n) {    // counts[key], inserting 0 if missing
    if ((m->count + 1) * 2 > m->cap) grow(m);
    uint64_t h = fnv1a(k, n);
    entry *e = find(m, k, n, h);
    if (!e->key) {
        e->key = memcpy(malloc(n), k, n);
        e->len = n;
        e->hash = h;
        e->val = 0;
        m->count++;
    }
    return &e->val;
}

int main(void) {
    map counts = {calloc(16, sizeof(entry)), 16, 0};
    int64_t total_len = 0;
    char key[64];
    for (int64_t i = 0; i < 3000000; i++) {
        int n = snprintf(key, sizeof key, "user_%lld_%lld", (long long)(i % 50000), (long long)(i % 7));
        *slot(&counts, key, (size_t)n) += 1;
        total_len += n;
    }
    size_t cap = 16, len = 0;
    char *csv = malloc(cap);
    for (int64_t i = 0; i < 200000; i++) {
        if (len + 32 > cap) { cap *= 2; csv = realloc(csv, cap); }
        len += (size_t)snprintf(csv + len, cap - len, "%lld,", (long long)(i * 3));
    }
    int64_t fields = 0, digits = 0;
    const char *p = csv, *end = csv + len;
    for (;;) {
        const char *c = memchr(p, ',', (size_t)(end - p));
        const char *stop = c ? c : end;
        fields++;
        digits += stop - p;
        if (!c) break;
        p = c + 1;
    }
    printf("%zu %lld %lld %lld %lld\n", counts.count, (long long)total_len,
           (long long)*slot(&counts, "user_42_0", 9), (long long)fields, (long long)digits);
    return 0;
}
