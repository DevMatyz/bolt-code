/* Bolt runtime prelude - included at the top of every generated C file. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <inttypes.h>
#include <stdatomic.h>
#include <sys/stat.h>
#if defined(_WIN32)
/* Windows: threads, clocks and sockets come from the Win32 API, so no pthreads or POSIX layer is needed.
   Works with zig cc, clang (MSVC or MinGW target) and MinGW gcc. */
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
typedef SRWLOCK bt_mutex_t;
typedef CONDITION_VARIABLE bt_cond_t;
#define BT_MUTEX_INIT SRWLOCK_INIT
#define BT_COND_INIT CONDITION_VARIABLE_INIT
static inline void bt_mutex_lock(bt_mutex_t *m) { AcquireSRWLockExclusive(m); }
static inline void bt_mutex_unlock(bt_mutex_t *m) { ReleaseSRWLockExclusive(m); }
static inline void bt_cond_wait(bt_cond_t *c, bt_mutex_t *m) { SleepConditionVariableSRW(c, m, INFINITE, 0); }
static inline void bt_cond_broadcast(bt_cond_t *c) { WakeAllConditionVariable(c); }
typedef SOCKET bt_sock_t;
#define BT_BAD_SOCK INVALID_SOCKET
#define bt_sock_close closesocket
#define popen _popen
#define pclose _pclose
#define strncasecmp _strnicmp
#else
#include <pthread.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <netdb.h>
#include <signal.h>
#include <poll.h>
#include <errno.h>
#include <strings.h>
typedef pthread_mutex_t bt_mutex_t;
typedef pthread_cond_t bt_cond_t;
#define BT_MUTEX_INIT PTHREAD_MUTEX_INITIALIZER
#define BT_COND_INIT PTHREAD_COND_INITIALIZER
#define bt_mutex_lock pthread_mutex_lock
#define bt_mutex_unlock pthread_mutex_unlock
#define bt_cond_wait pthread_cond_wait
#define bt_cond_broadcast pthread_cond_broadcast
typedef int bt_sock_t;
#define BT_BAD_SOCK (-1)
#define bt_sock_close close
#endif

/* Fully unroll a loop whose trip count the Bolt compiler proved small and constant. */
#if defined(__clang__)
#define BT_UNROLL _Pragma("clang loop unroll(full)")
#elif defined(__GNUC__)
#define BT_UNROLL _Pragma("GCC unroll 16")
#else
#define BT_UNROLL
#endif

/* ---------- SIMD across loop iterations ----------
   The compiler turns `for` loops whose body runs a data-dependent `while` loop into code that runs
   BT_VW iterations at once, one per vector lane. Each lane does exactly the scalar operations, in the
   same order; a lane that has left a loop keeps its values (blend with a mask), so results are
   bit-identical to the scalar loop. Masks are vectors of all-ones (true) or zero (false) lanes. */
#ifdef __has_builtin
#define BT_HAS_BUILTIN(x) __has_builtin(x)
#else
#define BT_HAS_BUILTIN(x) 0
#endif
#if defined(__clang__)
#define BT_VW 16
#define BT_LANES ((bt_vl){0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15})
#else   /* gcc generates poor code for 16-lane vectors of 64-bit values */
#define BT_VW 8
#define BT_LANES ((bt_vl){0, 1, 2, 3, 4, 5, 6, 7})
#endif
typedef double bt_vd __attribute__((vector_size(BT_VW * 8)));
typedef int64_t bt_vl __attribute__((vector_size(BT_VW * 8)));
#define BT_VMASK(b) ((bt_vl){0} - (int64_t)(b))
#define BT_SELD(m, a, b) ((bt_vd)(((bt_vl)(a) & (m)) | ((bt_vl)(b) & ~(m))))
#define BT_SELL(m, a, b) (((a) & (m)) | ((b) & ~(m)))
static inline bt_vd bt_vsplat_d(double x) { bt_vd v; for (int l = 0; l < BT_VW; l++) v[l] = x; return v; }
static inline bt_vl bt_vsplat_l(int64_t x) { bt_vl v; for (int l = 0; l < BT_VW; l++) v[l] = x; return v; }
static inline int bt_vany(bt_vl m) {
#if BT_HAS_BUILTIN(__builtin_reduce_or)
    return __builtin_reduce_or(m) != 0;
#else
    int64_t r = 0;
    for (int l = 0; l < BT_VW; l++) r |= m[l];
    return r != 0;
#endif
}
static inline int64_t bt_vhsum(bt_vl v) {
#if BT_HAS_BUILTIN(__builtin_reduce_add)
    return __builtin_reduce_add(v);
#else
    int64_t r = 0;
    for (int l = 0; l < BT_VW; l++) r += v[l];
    return r;
#endif
}
static inline int64_t bt_vhmax(bt_vl v) {
#if BT_HAS_BUILTIN(__builtin_reduce_max)
    return __builtin_reduce_max(v);
#else
    int64_t r = v[0];
    for (int l = 1; l < BT_VW; l++) if (v[l] > r) r = v[l];
    return r;
#endif
}
static inline int64_t bt_vhmin(bt_vl v) {
#if BT_HAS_BUILTIN(__builtin_reduce_min)
    return __builtin_reduce_min(v);
#else
    int64_t r = v[0];
    for (int l = 1; l < BT_VW; l++) if (v[l] < r) r = v[l];
    return r;
#endif
}
/* a constant in every lane, written as a literal so the C compiler sees it (division by a constant
   becomes multiplies and shifts) */
#if BT_VW == 16
#define BT_VCL(x) ((bt_vl){x, x, x, x, x, x, x, x, x, x, x, x, x, x, x, x})
#else
#define BT_VCL(x) ((bt_vl){x, x, x, x, x, x, x, x})
#endif
static inline bt_vd bt_vsqrt(bt_vd x) {
#if BT_HAS_BUILTIN(__builtin_elementwise_sqrt)
    return __builtin_elementwise_sqrt(x);
#else
    for (int l = 0; l < BT_VW; l++) x[l] = sqrt(x[l]);
    return x;
#endif
}
#define BT_VFABS(x) ((bt_vd)((bt_vl)(x) & (int64_t)0x7fffffffffffffffLL))
/* Unroll-and-jam in --safe mode: the range of an index over a whole loop nest, without overflow. */
static inline __int128 bt_min128(__int128 a, __int128 b) { return a < b ? a : b; }
static inline __int128 bt_max128(__int128 a, __int128 b) { return a > b ? a : b; }

typedef struct { const char *ptr; int64_t len; } bt_str;

static int bt_argc;
static char **bt_argv;

/* ---------- panics ---------- */
__attribute__((noreturn, cold, noinline))
static void bt_panic_at(const char *msg, int line) {
    fflush(stdout);
    fprintf(stderr, "panic (line %d): %s\n", line, msg);
    exit(101);
}
__attribute__((noreturn, cold, noinline))
static void bt_panic_str(bt_str msg, int line) {
    fflush(stdout);
    fprintf(stderr, "panic (line %d): %.*s\n", line, (int)msg.len, msg.ptr);
    exit(101);
}
__attribute__((noreturn, cold, noinline))
static void bt_oob(int64_t i, int64_t n, int line) {
    fflush(stdout);
    fprintf(stderr, "panic (line %d): index out of bounds: index is %" PRId64 " but length is %" PRId64 "\n", line, i, n);
    exit(101);
}
static inline int64_t bt_chk(int64_t i, int64_t n, int line) {
    if (__builtin_expect((uint64_t)i >= (uint64_t)n, 0)) bt_oob(i, n, line);
    return i;
}
static inline int64_t bt_divchk(int64_t d, int line) {
    if (__builtin_expect(d == 0, 0)) bt_panic_at("division by zero", line);
    return d;
}
static void *bt_alloc(size_t n) {
    void *p = malloc(n ? n : 1);
    if (!p) { fprintf(stderr, "out of memory\n"); exit(102); }
    return p;
}
static void *bt_zalloc(size_t n, size_t sz) {
    void *p = calloc(n ? n : 1, sz);
    if (!p) { fprintf(stderr, "out of memory\n"); exit(102); }
    return p;
}

/* ---------- clock (used by the collector and by clock_ns) ---------- */
static int64_t bt_clock_ns(void) {
#if defined(_WIN32)
    static LARGE_INTEGER f; LARGE_INTEGER c;
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (int64_t)((double)c.QuadPart * (1e9 / (double)f.QuadPart));
#else
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
#endif
}

/* per-thread string state, declared here because the collector treats it as a root (see string memory below) */
static _Thread_local char *bt_arena_p = NULL, *bt_arena_end = NULL;
static _Thread_local char *bt_big_ptr = NULL;
static _Thread_local size_t bt_big_used = 0, bt_big_cap = 0;
static _Thread_local int bt_capping;
static _Thread_local bt_str bt_capstr;

/* ---------- garbage collector ----------
   Mark and sweep, conservative and non-moving. Every array, map, string buffer, channel and thread record is a
   malloc'd block with a 16-byte header that points to its record in a table. A collection stops every thread
   (each one pauses the next time it allocates, and a thread blocked in a system call, a channel or a join counts
   as stopped), treats every word on the threads' stacks as a possible pointer, marks what those words reach,
   following the blocks that can hold pointers, and frees the rest. Blocks that hold no pointers (string bytes,
   arrays of numbers) are never scanned. Nothing ever moves, so C code and interior pointers (a substring, an
   element's address) stay valid. A collection starts when the program has allocated as much again as was live
   after the last one (at least BT_GC_MIN). BOLT_GC=off turns collection off; BOLT_GC_LOG=1 reports each one. */
#include <setjmp.h>
#if defined(_WIN32)
static inline void bt_mutex_init(bt_mutex_t *m) { InitializeSRWLock(m); }
static inline void bt_cond_init(bt_cond_t *c) { InitializeConditionVariable(c); }
static inline int bt_mutex_trylock(bt_mutex_t *m) { return TryAcquireSRWLockExclusive(m) != 0; }
static inline void bt_cond_timedwait_ms(bt_cond_t *c, bt_mutex_t *m, int64_t ms) {
    SleepConditionVariableSRW(c, m, (DWORD)(ms < 0 ? 0 : ms), 0);
}
#else
static inline void bt_mutex_init(bt_mutex_t *m) { pthread_mutex_init(m, NULL); }
static inline void bt_cond_init(bt_cond_t *c) { pthread_cond_init(c, NULL); }
static inline int bt_mutex_trylock(bt_mutex_t *m) { return pthread_mutex_trylock(m) == 0; }
static inline void bt_cond_timedwait_ms(bt_cond_t *c, bt_mutex_t *m, int64_t ms) {
    struct timespec ts; clock_gettime(CLOCK_REALTIME, &ts);
    if (ms < 0) ms = 0;
    ts.tv_sec += (time_t)(ms / 1000); ts.tv_nsec += (long)(ms % 1000) * 1000000L;
    if (ts.tv_nsec >= 1000000000L) { ts.tv_sec++; ts.tv_nsec -= 1000000000L; }
    pthread_cond_timedwait(c, m, &ts);
}
#endif

#define BT_GC_HDR 16                          /* header before every block: its record (keeps 16-byte alignment) */
#define BT_GC_BLKN 1024                       /* records per table block */
#define BT_GC_ATOMIC (1ULL << 63)             /* the block holds no pointers: never scanned */
#define BT_GC_MARK (1ULL << 62)
#define BT_GC_SIZE(x) ((x) & ((1ULL << 56) - 1))
#define BT_GC_MIN bt_gc_min                   /* never collect before this much has been allocated */
#define BT_GC_FLUSH bt_gc_flush               /* threads report what they allocated in steps of this size */
static int64_t bt_gc_min = (int64_t)32 << 20, bt_gc_flush = (int64_t)1 << 18;   /* BOLT_GC_MIN sets both */
typedef struct { char *blk; uint64_t sz; } bt_gc_rec;     /* blk is NULL once the block was freed with free() */
typedef struct bt_gc_blk { struct bt_gc_blk *next; int64_t n; bt_gc_rec r[BT_GC_BLKN]; } bt_gc_blk;
enum { BT_RUNNING, BT_PARKED, BT_NATIVE, BT_DEAD };
/* One context per thread that allocates. Mutators (the main thread and spawned threads) have their stacks scanned;
   par for workers don't, because no collection runs while a par for does. */
typedef struct bt_gctx {
    struct bt_gctx *next;
    bt_gc_blk *blocks;                        /* newest first; only the first has free records */
    int mutator, state;
    char *lo, *hi;                            /* the stack to scan: lo is where the thread stopped */
    char **arena_p, **big_ptr; bt_str *capstr;   /* the thread's string state (NULL once it has exited) */
    void *root;                               /* a spawned thread's record */
    int64_t since;                            /* bytes allocated and not yet reported */
} bt_gctx;
static _Thread_local bt_gctx *bt_me;
static struct {
    bt_mutex_t mu; bt_cond_t cv;
    bt_gctx *ctxs, *orphans;                  /* orphans: records of threads that have exited */
    _Atomic int req;                          /* a collection is waiting for threads to stop */
    _Atomic int inhibit;                      /* par for loops running */
    _Atomic int nmut;                         /* mutator threads alive */
    int active, off, log, stress;
    _Atomic int64_t since, freed, limit;
    int64_t live, count;
    uintptr_t *st; bt_gc_rec **rs; size_t n; uintptr_t lo, hi;   /* during a collection: blocks by address */
    uintptr_t clo, chi; bt_gc_rec *crec;                         /* the block found last (pointers cluster) */
    void *sorted, *scratch;                                      /* bt_gc_sort's result and spare buffer */
    bt_gc_rec **stack; size_t sp, scap;                          /* the mark stack */
} bt_gc = { .mu = BT_MUTEX_INIT, .cv = BT_COND_INIT, .nmut = 1, .limit = (int64_t)32 << 20 };

__attribute__((noinline)) static char *bt_stack_here(void) { return (char *)__builtin_frame_address(0); }
static bt_gctx *bt_gc_ctx_add(int mutator, int state, void *root) {
    bt_gctx *g = calloc(1, sizeof *g);
    if (!g) { fprintf(stderr, "out of memory\n"); exit(102); }
    g->mutator = mutator; g->state = state; g->root = root;
    bt_mutex_lock(&bt_gc.mu);
    g->next = bt_gc.ctxs; bt_gc.ctxs = g;
    bt_mutex_unlock(&bt_gc.mu);
    return g;
}
static void bt_gc_own(bt_gctx *g) {           /* the calling thread's string state becomes g's roots */
    g->arena_p = &bt_arena_p; g->big_ptr = &bt_big_ptr; g->capstr = &bt_capstr;
    bt_me = g;
}
static bt_gctx *bt_gc_me_slow(void) { bt_gctx *g = bt_gc_ctx_add(0, BT_RUNNING, NULL); bt_gc_own(g); return g; }
static inline bt_gctx *bt_gc_me(void) { bt_gctx *g = bt_me; return __builtin_expect(g != NULL, 1) ? g : bt_gc_me_slow(); }
static void bt_gc_init(void *stack_base) {
    const char *e = getenv("BOLT_GC");
    bt_gc.off = e && (!strcmp(e, "off") || !strcmp(e, "0"));
    e = getenv("BOLT_GC_LOG");
    bt_gc.log = e && *e && strcmp(e, "0");
    e = getenv("BOLT_GC_STRESS");               /* testing: collect every BOLT_GC_MIN bytes, however big the heap */
    bt_gc.stress = e && *e && strcmp(e, "0");
    e = getenv("BOLT_GC_MIN");                  /* bytes; small values make collections frequent (for testing) */
    if (e && atoll(e) > 0) {
        bt_gc_min = atoll(e);
        bt_gc_flush = bt_gc_min / 8 > 64 ? bt_gc_min / 8 : 64;
        atomic_store(&bt_gc.limit, bt_gc_min);
    }
    bt_gc.orphans = bt_gc_ctx_add(0, BT_RUNNING, NULL);
    bt_gctx *g = bt_gc_ctx_add(1, BT_RUNNING, NULL);
    g->hi = (char *)stack_base + 2 * sizeof(void *);
    bt_gc_own(g);
}
static bt_gc_blk *bt_gc_newblk(bt_gctx *g) {
    bt_gc_blk *b = malloc(sizeof *b);
    if (!b) { fprintf(stderr, "out of memory\n"); exit(102); }
    b->n = 0; b->next = g->blocks; g->blocks = b;
    return b;
}
static inline bt_gc_rec *bt_gc_rec_new(bt_gctx *g) {
    bt_gc_blk *b = g->blocks;
    if (__builtin_expect(!b || b->n == BT_GC_BLKN, 0)) b = bt_gc_newblk(g);
    return &b->r[b->n++];
}
static void bt_gc_collect(int forced);
static void bt_gc_park(void);
static void bt_gc_slow(bt_gctx *g) {
    if (g->since >= BT_GC_FLUSH) {
        int64_t s = atomic_fetch_add_explicit(&bt_gc.since, g->since, memory_order_relaxed) + g->since;
        g->since = 0;
        if (s >= atomic_load_explicit(&bt_gc.limit, memory_order_relaxed)) bt_gc_collect(0);
    }
    if (atomic_load_explicit(&bt_gc.req, memory_order_acquire)) bt_gc_park();
}
static inline void bt_gc_account(bt_gctx *g, int64_t n) {
    g->since += n;
    if (__builtin_expect(g->since >= BT_GC_FLUSH || atomic_load_explicit(&bt_gc.req, memory_order_relaxed), 0))
        bt_gc_slow(g);
}
__attribute__((noinline, cold)) static void *bt_gc_retry(size_t n, int zero) {   /* malloc failed: collect, retry */
    bt_gc_collect(1);
    void *b = zero ? calloc(1, n) : malloc(n);
    if (!b) { fprintf(stderr, "out of memory\n"); exit(102); }
    return b;
}
static inline void *bt_gc_new(size_t n, int atomic, int zero) {
    bt_gctx *g = bt_gc_me();
    bt_gc_account(g, (int64_t)n);              /* may collect: before the new block exists */
    char *b = zero ? calloc(1, BT_GC_HDR + n) : malloc(BT_GC_HDR + n);
    if (__builtin_expect(!b, 0)) b = bt_gc_retry(BT_GC_HDR + n, zero);
    bt_gc_rec *r = bt_gc_rec_new(g);
    r->blk = b; r->sz = (uint64_t)n | (atomic ? BT_GC_ATOMIC : 0);
    *(bt_gc_rec **)b = r;
    return b + BT_GC_HDR;
}
/* atomic: the block will never hold a pointer to another block */
static void *bt_gc_alloc(size_t n, int atomic) { return bt_gc_new(n, atomic, 0); }
static void *bt_gc_zalloc(size_t n, int atomic) { return bt_gc_new(n, atomic, 1); }
static void *bt_gc_realloc(void *p, size_t n) {
    bt_gc_rec *r = *(bt_gc_rec **)((char *)p - BT_GC_HDR);
    int64_t grow = (int64_t)n - (int64_t)BT_GC_SIZE(r->sz);
    if (grow > 0) bt_gc_account(bt_gc_me(), grow);   /* may collect, which can move records: look again */
    r = *(bt_gc_rec **)((char *)p - BT_GC_HDR);
    char *b = realloc((char *)p - BT_GC_HDR, BT_GC_HDR + n);
    if (!b) { fprintf(stderr, "out of memory\n"); exit(102); }
    r->blk = b; r->sz = (uint64_t)n | (r->sz & BT_GC_ATOMIC);
    return b + BT_GC_HDR;
}
/* free(x) in Bolt: give a block back now instead of at the next collection */
static void bt_gc_free(void *p) {
    if (!p) return;
    char *b = (char *)p - BT_GC_HDR;
    bt_gc_rec *r = *(bt_gc_rec **)b;
    atomic_fetch_add_explicit(&bt_gc.freed, (int64_t)BT_GC_SIZE(r->sz), memory_order_relaxed);
    r->blk = NULL;
    free(b);
}

/* ---- stopping the world ---- */
static void bt_gc_park(void) {                 /* called by a thread that sees a collection waiting for it */
    bt_gctx *g = bt_me;
    if (!g || !g->mutator) return;
    jmp_buf regs; setjmp(regs);                 /* registers go on the stack, where the collector looks */
    bt_mutex_lock(&bt_gc.mu);
    if (bt_gc.active) {
        g->lo = bt_stack_here(); g->state = BT_PARKED;
        bt_cond_broadcast(&bt_gc.cv);
        while (bt_gc.active) bt_cond_wait(&bt_gc.cv, &bt_gc.mu);
        g->state = BT_RUNNING;
    }
    bt_mutex_unlock(&bt_gc.mu);
}
/* Around a call that can block (I/O, sleeping, waiting for another thread): the thread counts as stopped while it
   waits, so it never holds up a collection. The code inside must not allocate. */
__attribute__((noinline)) static int bt_gc_native_begin(void) {
    bt_gctx *g = bt_me;
    if (atomic_load_explicit(&bt_gc.nmut, memory_order_acquire) <= 1 || !g || !g->mutator) return 0;
    bt_mutex_lock(&bt_gc.mu);
    g->lo = (char *)__builtin_frame_address(0); g->state = BT_NATIVE;
    bt_cond_broadcast(&bt_gc.cv);
    bt_mutex_unlock(&bt_gc.mu);
    return 1;
}
static void bt_gc_native_end(int on) {
    if (!on) return;
    bt_mutex_lock(&bt_gc.mu);
    while (bt_gc.active) bt_cond_wait(&bt_gc.cv, &bt_gc.mu);
    bt_me->state = BT_RUNNING;
    bt_mutex_unlock(&bt_gc.mu);
}
#define BT_BLOCKING(...) do { jmp_buf bt_regs_; setjmp(bt_regs_); int bt_on_ = bt_gc_native_begin(); \
                              __VA_ARGS__; bt_gc_native_end(bt_on_); } while (0)
/* par for: no collection while one runs (its workers aren't stopped or scanned) */
static void bt_gc_par_begin(void) {
    for (;;) {
        bt_mutex_lock(&bt_gc.mu);
        if (!bt_gc.active) {
            atomic_fetch_add_explicit(&bt_gc.inhibit, 1, memory_order_acq_rel);
            bt_mutex_unlock(&bt_gc.mu);
            return;
        }
        bt_mutex_unlock(&bt_gc.mu);
        bt_gc_park();
    }
}
static void bt_gc_par_end(void) { atomic_fetch_sub_explicit(&bt_gc.inhibit, 1, memory_order_acq_rel); }

/* ---- marking ---- */
#if defined(__clang__) || (defined(__GNUC__) && __GNUC__ >= 8)
#define BT_NO_ASAN __attribute__((no_sanitize("address")))
#else
#define BT_NO_ASAN
#endif
BT_NO_ASAN static inline void bt_gc_mark(uintptr_t w) {
    if (w < bt_gc.lo || w > bt_gc.hi) return;
    if (w >= bt_gc.clo && w <= bt_gc.chi) return;        /* the block found last: already marked */
    size_t a = 0, b = bt_gc.n;                  /* the last block starting at or before w */
    while (b - a > 1) { size_t m = (a + b) >> 1; if (bt_gc.st[m] <= w) a = m; else b = m; }
    bt_gc_rec *r = bt_gc.rs[a];
    /* a pointer anywhere inside the block, or just past its end (the end of a loop over it), keeps it */
    uintptr_t end = bt_gc.st[a] + BT_GC_HDR + BT_GC_SIZE(r->sz);
    if (w < bt_gc.st[a] || w > end) return;
    bt_gc.clo = bt_gc.st[a]; bt_gc.chi = end;
    if (r->sz & BT_GC_MARK) return;
    r->sz |= BT_GC_MARK;
    if (r->sz & BT_GC_ATOMIC) return;
    if (bt_gc.sp == bt_gc.scap) {
        bt_gc.scap = bt_gc.scap ? bt_gc.scap * 2 : 4096;
        bt_gc.stack = realloc(bt_gc.stack, bt_gc.scap * sizeof *bt_gc.stack);
        if (!bt_gc.stack) { fprintf(stderr, "out of memory\n"); exit(102); }
    }
    bt_gc.stack[bt_gc.sp++] = r;
}
BT_NO_ASAN static void bt_gc_scan(const char *lo, const char *hi) {
    uintptr_t a = ((uintptr_t)lo + sizeof(void *) - 1) & ~(uintptr_t)(sizeof(void *) - 1);
    for (; a + sizeof(void *) <= (uintptr_t)hi; a += sizeof(void *)) bt_gc_mark(*(const uintptr_t *)a);
}
/* Sorts records by block address. They arrive as long ascending runs (malloc hands out rising addresses, and each
   table block holds records in allocation order), so a natural merge sort, which merges neighbouring runs,
   takes a few linear passes. */
typedef struct { uintptr_t k; bt_gc_rec *r; } bt_gc_ent;
static void bt_gc_sort(bt_gc_ent *a, size_t n) {
    if (n < 2) return;
    size_t *runs = malloc((n + 1) * sizeof *runs), nr = 0;   /* start of each ascending run, then n */
    bt_gc_ent *tmp = malloc(n * sizeof *tmp);
    if (!runs || !tmp) { fprintf(stderr, "out of memory\n"); exit(102); }
    runs[nr++] = 0;
    for (size_t i = 1; i < n; i++) if (a[i].k < a[i - 1].k) runs[nr++] = i;
    runs[nr] = n;
    while (nr > 1) {                           /* merge neighbouring runs until one is left */
        size_t w = 0, r = 0;
        for (; r + 1 < nr; r += 2) {
            size_t lo = runs[r], mid = runs[r + 1], hi = runs[r + 2], x = lo, y = mid, o = lo;
            while (x < mid && y < hi) tmp[o++] = a[y].k < a[x].k ? a[y++] : a[x++];
            while (x < mid) tmp[o++] = a[x++];
            while (y < hi) tmp[o++] = a[y++];
            runs[w++] = lo;
        }
        if (r < nr) { memcpy(tmp + runs[r], a + runs[r], (n - runs[r]) * sizeof *a); runs[w++] = runs[r]; }
        runs[w] = n; nr = w;
        bt_gc_ent *t = a; a = tmp; tmp = t;
    }
    free(runs);
    bt_gc.sorted = a; bt_gc.scratch = tmp;
}
/* Sweep one context: free unmarked blocks, keep the rest packed at the front of its table. A context whose thread
   has exited hands its survivors to the orphans. Returns the bytes kept. */
static int64_t bt_gc_sweep(bt_gctx *g, int64_t *freed) {
    int dead = g->state == BT_DEAD;
    bt_gctx *dst = dead ? bt_gc.orphans : g;
    size_t nb = 0;
    for (bt_gc_blk *b = g->blocks; b; b = b->next) nb++;
    bt_gc_blk **bl = malloc((nb ? nb : 1) * sizeof *bl), *b;
    if (!bl) { fprintf(stderr, "out of memory\n"); exit(102); }
    nb = 0;
    for (b = g->blocks; b; b = b->next) bl[nb++] = b;
    size_t wb = 0; int64_t wi = 0, kept = 0, nkept = 0;
    for (size_t i = nb; i-- > 0;) {             /* oldest block first */
        b = bl[i];
        for (int64_t j = 0; j < b->n; j++) {
            bt_gc_rec r = b->r[j];
            if (!r.blk) continue;
            if (!(r.sz & BT_GC_MARK)) { *freed += (int64_t)BT_GC_SIZE(r.sz); free(r.blk); continue; }
            r.sz &= ~BT_GC_MARK;
            kept += (int64_t)BT_GC_SIZE(r.sz); nkept++;
            bt_gc_rec *to;
            if (dead) to = bt_gc_rec_new(dst);
            else {
                if (wi == BT_GC_BLKN) { wb++; wi = 0; }
                to = &bl[nb - 1 - wb]->r[wi++];
            }
            *to = r;
            *(bt_gc_rec **)r.blk = to;
        }
    }
    if (dead) {
        for (size_t i = 0; i < nb; i++) free(bl[i]);
        g->blocks = NULL;
    } else {
        /* blocks oldest-first are bl[nb-1], bl[nb-2], ...; the first wb+1 of them hold the survivors */
        size_t used = nkept ? wb + 1 : 0;
        g->blocks = NULL;
        for (size_t k = 0; k < used; k++) {    /* relink, newest (the partly full one) first */
            b = bl[nb - 1 - k];
            b->n = k == wb ? wi : BT_GC_BLKN;
            b->next = g->blocks; g->blocks = b;
        }
        for (size_t k = used; k < nb; k++) free(bl[nb - 1 - k]);
    }
    free(bl);
    return kept;
}
static void bt_gc_run(bt_gctx *self) {
    int64_t t0 = bt_clock_ns();
    /* every block, sorted by address, so a word can be looked up by binary search */
    size_t n = 0;
    for (bt_gctx *g = bt_gc.ctxs; g; g = g->next)
        for (bt_gc_blk *b = g->blocks; b; b = b->next) n += (size_t)b->n;
    bt_gc.rs = malloc((n ? n : 1) * sizeof *bt_gc.rs);
    bt_gc.st = malloc((n ? n : 1) * sizeof *bt_gc.st);
    bt_gc_ent *ents = malloc((n ? n : 1) * sizeof *ents);
    if (!bt_gc.rs || !bt_gc.st || !ents) { fprintf(stderr, "out of memory\n"); exit(102); }
    n = 0;
    for (bt_gctx *g = bt_gc.ctxs; g; g = g->next) {
        size_t nb = 0;                          /* table blocks oldest first, to keep the runs long */
        for (bt_gc_blk *b = g->blocks; b; b = b->next) nb++;
        bt_gc_blk **bl = malloc((nb ? nb : 1) * sizeof *bl);
        if (!bl) { fprintf(stderr, "out of memory\n"); exit(102); }
        nb = 0;
        for (bt_gc_blk *b = g->blocks; b; b = b->next) bl[nb++] = b;
        while (nb-- > 0)
            for (int64_t j = 0; j < bl[nb]->n; j++)
                if (bl[nb]->r[j].blk) { ents[n].k = (uintptr_t)bl[nb]->r[j].blk; ents[n].r = &bl[nb]->r[j]; n++; }
        free(bl);
    }
    bt_gc.sorted = ents; bt_gc.scratch = NULL;
    bt_gc_sort(ents, n);
    bt_gc_ent *se = bt_gc.sorted;
    for (size_t i = 0; i < n; i++) { bt_gc.st[i] = se[i].k; bt_gc.rs[i] = se[i].r; }
    free(bt_gc.sorted); free(bt_gc.scratch);
    bt_gc.n = n;
    bt_gc.clo = 1; bt_gc.chi = 0;
    int64_t t1 = bt_clock_ns();
    bt_gc.lo = n ? bt_gc.st[0] : 1;
    bt_gc.hi = n ? bt_gc.st[n - 1] + BT_GC_HDR + BT_GC_SIZE(bt_gc.rs[n - 1]->sz) : 0;
    /* roots: stacks of the mutator threads, every thread's current string buffers, spawned threads' records */
    for (bt_gctx *g = bt_gc.ctxs; g; g = g->next) {
        g->since = 0;
        if (g->state == BT_DEAD) continue;
        if (g->mutator && g->hi && g->lo && (g == self || g->state != BT_RUNNING)) bt_gc_scan(g->lo, g->hi);
        if (g->arena_p) {
            bt_gc_mark((uintptr_t)*g->arena_p); bt_gc_mark((uintptr_t)*g->arena_p - 1);
            bt_gc_mark((uintptr_t)*g->big_ptr); bt_gc_mark((uintptr_t)g->capstr->ptr);
        }
        bt_gc_mark((uintptr_t)g->root);
    }
    while (bt_gc.sp) {
        bt_gc_rec *r = bt_gc.stack[--bt_gc.sp];
        bt_gc_scan(r->blk + BT_GC_HDR, r->blk + BT_GC_HDR + BT_GC_SIZE(r->sz));
    }
    free(bt_gc.rs); free(bt_gc.st); bt_gc.rs = NULL; bt_gc.st = NULL;
    int64_t t2 = bt_clock_ns();
    /* sweep; contexts of exited threads are emptied into the orphans (swept first, so what moves there now
       isn't swept twice) and removed */
    int64_t live = 0, freed = 0;
    live += bt_gc_sweep(bt_gc.orphans, &freed);
    for (bt_gctx **pg = &bt_gc.ctxs; *pg;) {
        bt_gctx *g = *pg;
        if (g == bt_gc.orphans) { pg = &g->next; continue; }
        live += bt_gc_sweep(g, &freed);
        if (g->state == BT_DEAD) { *pg = g->next; free(g); } else pg = &g->next;
    }
    bt_gc.live = live; bt_gc.count++;
    atomic_store(&bt_gc.since, 0); atomic_store(&bt_gc.freed, 0);
    atomic_store(&bt_gc.limit, live > BT_GC_MIN && !bt_gc.stress ? live : BT_GC_MIN);
    if (bt_gc.log)
        fprintf(stderr, "gc %" PRId64 ": %.1f MB live, %.1f MB freed, %.2f ms (%zu blocks: index %.2f, mark %.2f, "
                "sweep %.2f)\n", bt_gc.count, live / 1048576.0, freed / 1048576.0, (bt_clock_ns() - t0) / 1e6, n,
                (t1 - t0) / 1e6, (t2 - t1) / 1e6, (bt_clock_ns() - t2) / 1e6);
}
static void bt_gc_later(void) {                 /* couldn't collect now: try again after a little more allocation */
    int64_t l = atomic_load(&bt_gc.limit), s = atomic_load(&bt_gc.since);
    atomic_store(&bt_gc.limit, s + (l / 4 > BT_GC_MIN / 4 ? l / 4 : BT_GC_MIN / 4));
}
/* forced: gc() or out of memory. Returns after collecting, or without collecting if another thread kept running
   (it gets another chance soon) or a par for is running. */
static void bt_gc_collect(int forced) {
    bt_gctx *g = bt_gc_me();
    if (bt_gc.off || !g->mutator) return;
    if (atomic_load(&bt_gc.inhibit)) { bt_gc_later(); return; }
    jmp_buf regs; setjmp(regs);                 /* this thread's registers, on its stack */
    bt_mutex_lock(&bt_gc.mu);
    if (bt_gc.active) { bt_mutex_unlock(&bt_gc.mu); bt_gc_park(); return; }   /* another thread is collecting */
    if (atomic_load(&bt_gc.inhibit)) { bt_mutex_unlock(&bt_gc.mu); bt_gc_later(); return; }
    bt_gc.active = 1;
    atomic_store_explicit(&bt_gc.req, 1, memory_order_release);
    g->lo = bt_stack_here();
    int64_t t0 = bt_clock_ns();
    for (;;) {                                  /* wait for the other threads to stop */
        int running = 0;
        for (bt_gctx *c = bt_gc.ctxs; c; c = c->next) running += c != g && c->mutator && c->state == BT_RUNNING;
        if (!running) break;
        if (bt_clock_ns() - t0 > (forced ? 1000000000LL : 5000000LL)) {   /* one is busy without allocating */
            if (bt_gc.log) fprintf(stderr, "gc: postponed, %d thread(s) didn't stop in time\n", running);
            bt_gc.active = 0;
            atomic_store(&bt_gc.req, 0);
            bt_cond_broadcast(&bt_gc.cv);
            bt_mutex_unlock(&bt_gc.mu);
            bt_gc_later();
            return;
        }
        bt_cond_timedwait_ms(&bt_gc.cv, &bt_gc.mu, 2);
    }
    bt_gc_run(g);
    bt_gc.active = 0;
    atomic_store(&bt_gc.req, 0);
    bt_cond_broadcast(&bt_gc.cv);
    bt_mutex_unlock(&bt_gc.mu);
}
/* heap_size(): bytes in blocks right now, garbage not yet collected included */
static int64_t bt_gc_heap_size(void) {
    bt_gctx *g = bt_gc_me();
    return bt_gc.live + atomic_load(&bt_gc.since) + g->since - atomic_load(&bt_gc.freed);
}

/* ---------- string memory ----------
   Strings are immutable, so they live in a per-thread bump-pointer arena (allocation is a pointer increment);
   the collector frees a 1 MB arena chunk once no string in it is reachable. Big strings get their own buffer with spare capacity.
   Arena strings carry no NUL terminator (Bolt never needs one), so a string built right after another
   is adjacent to it in memory: `a + b` on adjacent strings is free, and appending to the most
   recently built string extends it in place. Together these make `s += x` O(len(x)). */
#define BT_ARENA_CHUNK (1 << 20)
#define BT_BIG (1 << 16)
static char *bt_salloc(size_t n) {
    if (n > BT_BIG) {
        size_t cap = n + n / 2;
        char *p = bt_gc_alloc(cap, 1);
        bt_big_ptr = p; bt_big_cap = cap; bt_big_used = n;
        return p;
    }
    if (__builtin_expect((size_t)(bt_arena_end - bt_arena_p) < n, 0)) {
        bt_arena_p = bt_gc_alloc(BT_ARENA_CHUNK, 1); bt_arena_end = bt_arena_p + BT_ARENA_CHUNK;
    }
    char *r = bt_arena_p; bt_arena_p += n; return r;
}

/* ---------- integer formatting (two digits per step) ---------- */
static const char bt_digits2[201] =
    "00010203040506070809101112131415161718192021222324252627282930313233343536373839"
    "40414243444546474849505152535455565758596061626364656667686970717273747576777879"
    "8081828384858687888990919293949596979899";
static inline char *bt_utoa(char *end, uint64_t u) {   /* writes backwards, returns the start */
    while (u >= 100) { unsigned r = (unsigned)(u % 100); u /= 100; end -= 2; memcpy(end, bt_digits2 + 2 * r, 2); }
    if (u >= 10) { end -= 2; memcpy(end, bt_digits2 + 2 * u, 2); } else *--end = (char)('0' + u);
    return end;
}
static inline char *bt_itoa(char *end, int64_t x) {
    char *p = bt_utoa(end, x < 0 ? -(uint64_t)x : (uint64_t)x);
    if (x < 0) *--p = '-';
    return p;
}

/* ---------- printing ----------
   Everything printed goes through bt_out / bt_putc. to_str() and f-strings "capture" printing: while
   bt_capping is set, output is appended to the string bt_capstr instead of going to stdout. */
static bt_str bt_str_concat(bt_str a, bt_str b);
static char *bt_salloc(size_t n);
static void bt_cap_append(const char *p, size_t n) {   /* p may be a stack buffer: always copy */
    if (n == 0) return;
    if (bt_capstr.len == 0) {
        char *q = bt_salloc(n); memcpy(q, p, n); bt_capstr = (bt_str){q, (int64_t)n};
    } else bt_capstr = bt_str_concat(bt_capstr, (bt_str){p, (int64_t)n});
}
static inline void bt_out(const char *p, size_t n) {
    if (__builtin_expect(bt_capping, 0)) bt_cap_append(p, n);
    else fwrite(p, 1, n, stdout);
}
static inline void bt_putc(char c) {
    if (__builtin_expect(bt_capping, 0)) bt_out(&c, 1);
    else putchar(c);
}
typedef struct { int on; bt_str s; } bt_capstate;
static inline bt_capstate bt_cap_begin(void) {
    bt_capstate old = {bt_capping, bt_capstr};
    bt_capping = 1; bt_capstr = (bt_str){"", 0};
    return old;
}
static inline bt_str bt_cap_end(bt_capstate old) {
    bt_str s = bt_capstr; bt_capping = old.on; bt_capstr = old.s; return s;
}
static void bt_pi(int64_t x) { char b[24]; char *p = bt_itoa(b + 24, x); bt_out(p, (size_t)(b + 24 - p)); }
static void bt_pu(uint64_t u) { char b[24]; char *p = bt_utoa(b + 24, u); bt_out(p, (size_t)(b + 24 - p)); }
static int bt_fmt_f64(char *b, size_t cap, double x) {
    if (isnan(x)) return snprintf(b, cap, "NaN");
    if (isinf(x)) return snprintf(b, cap, x < 0 ? "-inf" : "inf");
    int n = 0;
    for (int p = 1; p <= 17; p++) {           /* shortest round-trip repr */
        n = snprintf(b, cap, "%.*g", p, x);
        if (strtod(b, NULL) == x) break;
    }
    if (!strpbrk(b, ".en")) { b[n++] = '.'; b[n++] = '0'; b[n] = 0; }
    return n;
}
static int bt_fmt_f32(char *b, size_t cap, float x) {
    if (isnan(x)) return snprintf(b, cap, "NaN");
    if (isinf(x)) return snprintf(b, cap, x < 0 ? "-inf" : "inf");
    int n = 0;
    for (int p = 1; p <= 9; p++) {
        n = snprintf(b, cap, "%.*g", p, (double)x);
        if (strtof(b, NULL) == x) break;
    }
    if (!strpbrk(b, ".en")) { b[n++] = '.'; b[n++] = '0'; b[n] = 0; }
    return n;
}
static void bt_pf64(double x) { char b[64]; int n = bt_fmt_f64(b, 60, x); bt_out(b, (size_t)n); }
static void bt_pf32(float x)  { char b[64]; int n = bt_fmt_f32(b, 60, x); bt_out(b, (size_t)n); }
static void bt_pb(bool x)     { if (x) bt_out("true", 4); else bt_out("false", 5); }
static void bt_ps(bt_str s)   { bt_out(s.ptr, (size_t)s.len); }
static void bt_pc(const char *s) { bt_out(s, strlen(s)); }

/* ---------- strings ---------- */
static inline bool bt_str_eq(bt_str a, bt_str b) {
    return a.len == b.len && (a.ptr == b.ptr || memcmp(a.ptr, b.ptr, (size_t)a.len) == 0);
}
static int bt_str_cmp(bt_str a, bt_str b) {
    int64_t n = a.len < b.len ? a.len : b.len;
    int c = memcmp(a.ptr, b.ptr, (size_t)n);
    if (c) return c;
    return a.len < b.len ? -1 : a.len > b.len;
}
static bt_str bt_str_concat(bt_str a, bt_str b) {
    size_t n = (size_t)(a.len + b.len);
    char *end = (char *)a.ptr + a.len;              /* one past a's last byte */
    if (b.len == 0) return a;
    if (a.len == 0) return b;
    if (b.ptr == end) return (bt_str){a.ptr, (int64_t)n};   /* already adjacent: nothing to copy */
    /* a is the newest arena string: append in place (no existing string's bytes change) */
    if (end == bt_arena_p && (size_t)(bt_arena_end - bt_arena_p) >= (size_t)b.len) {
        memcpy(end, b.ptr, (size_t)b.len); bt_arena_p = end + b.len;
        return (bt_str){a.ptr, (int64_t)n};
    }
    /* a is the newest big string and its buffer has room */
    if (a.ptr == bt_big_ptr && (size_t)a.len == bt_big_used && n <= bt_big_cap) {
        memcpy(end, b.ptr, (size_t)b.len); bt_big_used = n;
        return (bt_str){a.ptr, (int64_t)n};
    }
    char *p = bt_salloc(n);
    memcpy(p, a.ptr, (size_t)a.len); memcpy(p + a.len, b.ptr, (size_t)b.len);
    return (bt_str){p, (int64_t)n};
}
static bt_str bt_substr(bt_str s, int64_t a, int64_t b, int line) {
    if (a < 0 || b < a || b > s.len) bt_panic_at("substr: range out of bounds", line);
    return (bt_str){s.ptr + a, b - a};
}
static bt_str bt_cstr(const char *c) { return (bt_str){c, (int64_t)strlen(c)}; }
static bt_str bt_str_from(const char *b, size_t n) {   /* a collected copy of n bytes */
    char *p = bt_salloc(n); memcpy(p, b, n);
    return (bt_str){p, (int64_t)n};
}
static bt_str bt_str_dup_buf(const char *b, int n) {
    char *p = bt_salloc((size_t)n); memcpy(p, b, (size_t)n);
    return (bt_str){p, n};
}
static bt_str bt_to_str_u(uint64_t u) { char b[24]; char *p = bt_utoa(b + 24, u); return bt_str_dup_buf(p, (int)(b + 24 - p)); }
/* an integer's digits in a caller's 24-byte buffer (for fused concatenations) */
static inline bt_str bt_itoa_s(int64_t x, char *b) { char *p = bt_itoa(b + 24, x); return (bt_str){p, (int64_t)(b + 24 - p)}; }
static inline bt_str bt_utoa_s(uint64_t x, char *b) { char *p = bt_utoa(b + 24, x); return (bt_str){p, (int64_t)(b + 24 - p)}; }
/* a + b + c + ...: one allocation (or an in-place append to the newest string) and one copy per part */
static bt_str bt_str_catn(const bt_str *p, int n) {
    size_t tot = 0;
    for (int i = 0; i < n; i++) tot += (size_t)p[i].len;
    if (tot == 0) return (bt_str){"", 0};
    bt_str a = p[0];
    if ((size_t)a.len == tot) return a;
    char *end = (char *)a.ptr + a.len, *base, *dst;
    int i = 0;
    size_t rest = tot - (size_t)a.len;
    if (a.len && end == bt_arena_p && (size_t)(bt_arena_end - bt_arena_p) >= rest) {
        base = (char *)a.ptr; dst = end; bt_arena_p = end + rest; i = 1;        /* extend the newest string */
    } else if (a.len && a.ptr == bt_big_ptr && (size_t)a.len == bt_big_used && tot <= bt_big_cap) {
        base = (char *)a.ptr; dst = end; bt_big_used = tot; i = 1;
    } else {
        base = dst = bt_salloc(tot);
    }
    for (; i < n; i++) { memcpy(dst, p[i].ptr, (size_t)p[i].len); dst += p[i].len; }
    return (bt_str){base, (int64_t)tot};
}
static bt_str bt_to_str_i(int64_t x) { char b[24]; char *p = bt_itoa(b + 24, x); return bt_str_dup_buf(p, (int)(b + 24 - p)); }
static bt_str bt_to_str_f64(double x) { char b[64]; int n = bt_fmt_f64(b, 60, x); return bt_str_dup_buf(b, n); }
static bt_str bt_to_str_f32(float x) { char b[64]; int n = bt_fmt_f32(b, 60, x); return bt_str_dup_buf(b, n); }
static bt_str bt_to_str_b(bool x) { return x ? (bt_str){"true", 4} : (bt_str){"false", 5}; }
static bt_str bt_chr(int64_t c) { char b[1] = {(char)c}; return bt_str_dup_buf(b, 1); }
static char *bt_tmp_cstr(bt_str s) {
    char *p = bt_alloc((size_t)s.len + 1); memcpy(p, s.ptr, (size_t)s.len); p[s.len] = 0; return p;
}
static int64_t bt_parse_i64(bt_str s, int line) {
    char *c = bt_tmp_cstr(s), *end; int64_t v = strtoll(c, &end, 10);
    while (*end == ' ' || *end == '\n' || *end == '\r' || *end == '\t') end++;
    if (s.len == 0 || *end) { free(c); bt_panic_at("parse_i64: invalid integer", line); }
    free(c); return v;
}
static double bt_parse_f64(bt_str s, int line) {
    char *c = bt_tmp_cstr(s), *end; double v = strtod(c, &end);
    while (*end == ' ' || *end == '\n' || *end == '\r' || *end == '\t') end++;
    if (s.len == 0 || *end) { free(c); bt_panic_at("parse_f64: invalid number", line); }
    free(c); return v;
}
static int64_t bt_str_find(bt_str s, bt_str sub) {
    if (sub.len == 0) return 0;
    for (int64_t i = 0; i + sub.len <= s.len; i++)
        if (memcmp(s.ptr + i, sub.ptr, (size_t)sub.len) == 0) return i;
    return -1;
}
static bt_str bt_trim(bt_str s) {
    int64_t a = 0, b = s.len;
    while (a < b && (s.ptr[a] == ' ' || s.ptr[a] == '\t' || s.ptr[a] == '\n' || s.ptr[a] == '\r')) a++;
    while (b > a && (s.ptr[b-1] == ' ' || s.ptr[b-1] == '\t' || s.ptr[b-1] == '\n' || s.ptr[b-1] == '\r')) b--;
    return (bt_str){s.ptr + a, b - a};
}
static bool bt_starts_with(bt_str s, bt_str p) { return s.len >= p.len && memcmp(s.ptr, p.ptr, (size_t)p.len) == 0; }
static bool bt_ends_with(bt_str s, bt_str p) { return s.len >= p.len && memcmp(s.ptr + s.len - p.len, p.ptr, (size_t)p.len) == 0; }
static bt_str bt_upper(bt_str s) { char *p = bt_salloc((size_t)s.len); for (int64_t i = 0; i < s.len; i++) { char c = s.ptr[i]; p[i] = (c >= 'a' && c <= 'z') ? c - 32 : c; } return (bt_str){p, s.len}; }
static bt_str bt_lower(bt_str s) { char *p = bt_salloc((size_t)s.len); for (int64_t i = 0; i < s.len; i++) { char c = s.ptr[i]; p[i] = (c >= 'A' && c <= 'Z') ? c + 32 : c; } return (bt_str){p, s.len}; }
static bt_str bt_repeat(bt_str s, int64_t n) {
    if (n < 0) n = 0;
    char *p = bt_salloc((size_t)(s.len * n));
    for (int64_t i = 0; i < n; i++) memcpy(p + i * s.len, s.ptr, (size_t)s.len);
    return (bt_str){p, s.len * n};
}

/* ---------- f-string formatting ---------- */
static bt_str bt_fmt_float(double x, int prec, char conv) {   /* conv: 'f' fixed or 'e' exponent */
    if (isnan(x)) return (bt_str){"NaN", 3};
    if (isinf(x)) return x < 0 ? (bt_str){"-inf", 4} : (bt_str){"inf", 3};
    if (prec > 100) prec = 100;
    char fmt[8] = {'%', '.', '*', conv, 0};
    int n = snprintf(NULL, 0, fmt, prec, x);
    char *p = bt_salloc((size_t)n + 1);
    snprintf(p, (size_t)n + 1, fmt, prec, x);
    bt_arena_p -= (p + n + 1 == bt_arena_p);                 /* give back the NUL byte if we can */
    return (bt_str){p, n};
}
static bt_str bt_fmt_radix(uint64_t u, int base, bool upper) {
    char b[64]; char *e = b + 64, *p = e;
    const char *dig = upper ? "0123456789ABCDEF" : "0123456789abcdef";
    do { *--p = dig[u % (unsigned)base]; u /= (unsigned)base; } while (u);
    return bt_str_dup_buf(p, (int)(e - p));
}
static bt_str bt_pad(bt_str s, int64_t width, char align, char fill, bool zero) {
    if (s.len >= width) return s;
    int64_t pad = width - s.len, left = align == '<' ? 0 : align == '^' ? pad / 2 : pad;
    char *p = bt_salloc((size_t)width);
    if (zero) {                                                /* 0-padding goes after the sign */
        int64_t sign = s.len > 0 && (s.ptr[0] == '-' || s.ptr[0] == '+');
        memcpy(p, s.ptr, (size_t)sign); memset(p + sign, '0', (size_t)pad);
        memcpy(p + sign + pad, s.ptr + sign, (size_t)(s.len - sign));
        return (bt_str){p, width};
    }
    memset(p, fill, (size_t)left); memcpy(p + left, s.ptr, (size_t)s.len);
    memset(p + left + s.len, fill, (size_t)(pad - left));
    return (bt_str){p, width};
}

/* ---------- io / os ---------- */
static bool bt_eof_flag = false;
static bt_str bt_read_line(void) {
    char *line = NULL; size_t n = 0; int eof = 0;
#if defined(_WIN32)
    BT_BLOCKING({
        size_t cap = 256; line = bt_alloc(cap);
        for (;;) {
            if (!fgets(line + n, (int)(cap - n), stdin)) break;
            n += strlen(line + n);
            if (n > 0 && line[n - 1] == '\n') break;
            if (n + 1 >= cap) { cap *= 2; line = realloc(line, cap); if (!line) exit(102); }
        }
        eof = n == 0 && (feof(stdin) || ferror(stdin));
    });
#else
    BT_BLOCKING({
        size_t cap = 0;
        ssize_t r = getline(&line, &cap, stdin);
        eof = r < 0; n = r < 0 ? 0 : (size_t)r;
    });
#endif
    if (eof) { free(line); bt_eof_flag = true; return (bt_str){"", 0}; }
    while (n > 0 && (line[n-1] == '\n' || line[n-1] == '\r')) n--;
    bt_str s = bt_str_from(line, n);
    free(line);
    return s;
}
static bt_str bt_read_file(bt_str path, int line) {
    char *c = bt_tmp_cstr(path); FILE *f = fopen(c, "rb"); free(c);
    if (!f) bt_panic_at("read_file: cannot open file", line);
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    char *p = bt_gc_alloc((size_t)n + 1, 1);
    size_t got = fread(p, 1, (size_t)n, f); fclose(f); p[got] = 0;
    return (bt_str){p, (int64_t)got};
}
static void bt_write_file(bt_str path, bt_str data, int line) {
    char *c = bt_tmp_cstr(path); FILE *f = fopen(c, "wb"); free(c);
    if (!f) bt_panic_at("write_file: cannot open file", line);
    fwrite(data.ptr, 1, (size_t)data.len, f); fclose(f);
}
static int64_t bt_time_unix(void) { return (int64_t)time(NULL); }
static bt_str bt_os_name(void) {
#if defined(_WIN32)
    return (bt_str){"windows", 7};
#elif defined(__APPLE__)
    return (bt_str){"macos", 5};
#elif defined(__linux__)
    return (bt_str){"linux", 5};
#else
    return (bt_str){"unix", 4};
#endif
}
static void bt_sleep_ms(int64_t ms) {
    if (ms <= 0) return;
#if defined(_WIN32)
    BT_BLOCKING(Sleep((DWORD)ms));
#else
    struct timespec ts = { (time_t)(ms / 1000), (long)(ms % 1000) * 1000000L };
    BT_BLOCKING(while (nanosleep(&ts, &ts) != 0) {});
#endif
}
static bt_str bt_getenv(bt_str name) {
    char *c = bt_tmp_cstr(name); const char *v = getenv(c); free(c);
    return v ? bt_str_dup_buf(v, (int)strlen(v)) : (bt_str){"", 0};
}
static bool bt_file_exists(bt_str path) {
    char *c = bt_tmp_cstr(path); struct stat st; int r = stat(c, &st); free(c);
    return r == 0;
}
static bool bt_remove_file(bt_str path) {
    char *c = bt_tmp_cstr(path); int r = remove(c); free(c);
    return r == 0;
}
static int bt_exit_code(int st) {
#if defined(_WIN32)
    return st;
#else
    return WIFEXITED(st) ? WEXITSTATUS(st) : 128 + (WIFSIGNALED(st) ? WTERMSIG(st) : 0);
#endif
}
/* shell(cmd): run a command through the system shell (sh, or cmd.exe on Windows); returns its exit code. */
static int64_t bt_shell(bt_str cmd) {
    char *c = bt_tmp_cstr(cmd); fflush(stdout); fflush(stderr);
    int st;
    BT_BLOCKING(st = system(c));
    free(c);
    return st < 0 ? -1 : bt_exit_code(st);
}
/* shell_output(cmd): run a command and return what it printed to standard output. */
static bt_str bt_shell_output(bt_str cmd) {
    char *c = bt_tmp_cstr(cmd); fflush(stdout);
    FILE *f;
    BT_BLOCKING(f = popen(c, "r"));
    free(c);
    if (!f) return (bt_str){"", 0};
    size_t cap = 4096, n = 0; char *p = bt_alloc(cap); size_t r;
    BT_BLOCKING({
        while ((r = fread(p + n, 1, cap - n, f)) > 0) {
            n += r;
            if (n == cap) { cap *= 2; p = realloc(p, cap); if (!p) exit(102); }
        }
        pclose(f);
    });
    bt_str s = bt_str_from(p, n);
    free(p);
    return s;
}

/* ---------- networking: TCP, TLS and WebSockets ----------
   Every connection is an i64 handle: the socket's number. Sockets that need more than a plain fd (TLS, or a
   WebSocket's framing state) also get an entry in a small table, keyed by that number, so tcp_send / tcp_recv /
   tcp_close work on plain and encrypted connections alike. -1 means failure. */
static bt_mutex_t bt_once_mu = BT_MUTEX_INIT;
static void bt_net_init(void) {
    static _Atomic int done;
    if (atomic_load(&done)) return;
    bt_mutex_lock(&bt_once_mu);
    if (atomic_load(&done)) { bt_mutex_unlock(&bt_once_mu); return; }
    atomic_store(&done, 1);
    bt_mutex_unlock(&bt_once_mu);
#if defined(_WIN32)
    WSADATA w; WSAStartup(MAKEWORD(2, 2), &w);
#else
    signal(SIGPIPE, SIG_IGN);          /* a closed peer makes send() fail instead of killing the program */
#endif
}

/* TLS comes from OpenSSL (1.1 or 3), loaded the first time a program opens an encrypted connection, so programs
   that never do don't depend on it and building needs no OpenSSL headers. */
typedef struct {
    int ok;
    void *ctx;
    int (*init_ssl)(uint64_t, const void *);
    const void *(*client_method)(void);
    void *(*ctx_new)(const void *);
    int (*ctx_default_paths)(void *);
    int (*ctx_load_locations)(void *, const char *, const char *);
    void (*ctx_set_verify)(void *, int, void *);
    void *(*ssl_new)(void *);
    int (*set_fd)(void *, int);
    long (*ctrl)(void *, int, long, void *);
    int (*set1_host)(void *, const char *);
    int (*connect)(void *);
    int (*read)(void *, void *, int);
    int (*write)(void *, const void *, int);
    int (*pending)(const void *);
    int (*shutdown)(void *);
    void (*free_ssl)(void *);
    long (*verify_result)(const void *);
} bt_ssl_api;
static bt_ssl_api bt_ssl;
static char bt_tls_error[256] = "";

#if defined(_WIN32)
typedef HMODULE bt_lib_t;
static bt_lib_t bt_lib_open(const char *p) { return LoadLibraryExA(p, NULL, strchr(p, '\\') ? LOAD_WITH_ALTERED_SEARCH_PATH : 0); }
static void *bt_lib_sym(bt_lib_t l, const char *n) { return (void *)GetProcAddress(l, n); }
#else
#include <dlfcn.h>
typedef void *bt_lib_t;
static bt_lib_t bt_lib_open(const char *p) { return dlopen(p, RTLD_NOW | RTLD_GLOBAL); }
static void *bt_lib_sym(bt_lib_t l, const char *n) { return dlsym(l, n); }
#endif

#if defined(_WIN32)
#include <wincrypt.h>
/* copy the Windows "ROOT" certificate store into OpenSSL's trust store (crypt32 and libcrypto are loaded at
   run time like libssl, so programs that never use TLS link neither) */
static void bt_ssl_win_roots(bt_lib_t ssl_lib, void *ctx) {
    void *(*get_store)(void *) = (void *(*)(void *))bt_lib_sym(ssl_lib, "SSL_CTX_get_cert_store");
    const char *cryptos[] = { "libcrypto-3-x64.dll", "libcrypto-1_1-x64.dll", "msys-crypto-3.dll", "libcrypto-3.dll",
                              "libcrypto-1_1.dll" };
    HMODULE crypto = NULL;
    for (size_t i = 0; i < sizeof cryptos / sizeof *cryptos && !crypto; i++) crypto = GetModuleHandleA(cryptos[i]);
    HMODULE c32 = LoadLibraryA("crypt32.dll");
    if (!get_store || !crypto || !c32) return;
    void *(*d2i)(void **, const unsigned char **, long) = (void *(*)(void **, const unsigned char **, long))
        GetProcAddress(crypto, "d2i_X509");
    int (*add)(void *, void *) = (int (*)(void *, void *))GetProcAddress(crypto, "X509_STORE_add_cert");
    void (*x509_free)(void *) = (void (*)(void *))GetProcAddress(crypto, "X509_free");
    HCERTSTORE (WINAPI *open_store)(HCRYPTPROV_LEGACY, LPCSTR) =
        (HCERTSTORE (WINAPI *)(HCRYPTPROV_LEGACY, LPCSTR))GetProcAddress(c32, "CertOpenSystemStoreA");
    PCCERT_CONTEXT (WINAPI *next)(HCERTSTORE, PCCERT_CONTEXT) =
        (PCCERT_CONTEXT (WINAPI *)(HCERTSTORE, PCCERT_CONTEXT))GetProcAddress(c32, "CertEnumCertificatesInStore");
    BOOL (WINAPI *close_store)(HCERTSTORE, DWORD) =
        (BOOL (WINAPI *)(HCERTSTORE, DWORD))GetProcAddress(c32, "CertCloseStore");
    void *store = get_store(ctx);
    if (!d2i || !add || !x509_free || !open_store || !next || !close_store || !store) return;
    const char *names[] = { "ROOT", "CA" };
    for (int k = 0; k < 2; k++) {
        HCERTSTORE h = open_store(0, names[k]);
        if (!h) continue;
        for (PCCERT_CONTEXT c = next(h, NULL); c; c = next(h, c)) {
            const unsigned char *der = c->pbCertEncoded;
            void *x = d2i(NULL, &der, (long)c->cbCertEncoded);
            if (x) { add(store, x); x509_free(x); }    /* duplicates are refused harmlessly */
        }
        close_store(h, 0);
    }
}
#endif

static int bt_ssl_load_now(void);
static int bt_ssl_load(void) {             /* once, even with several threads asking at the same time */
    static _Atomic int state;              /* 0 not tried, 1 loaded, 2 failed */
    int st = atomic_load(&state);
    if (st) return st == 1;
    bt_mutex_lock(&bt_once_mu);
    if (!(st = atomic_load(&state))) { st = bt_ssl_load_now() ? 1 : 2; atomic_store(&state, st); }
    bt_mutex_unlock(&bt_once_mu);
    return st == 1;
}
static int bt_ssl_load_now(void) {
    const char *env = getenv("BOLT_LIBSSL");
    const char *names[] = {
        env ? env : "",
#if defined(_WIN32)
        "libssl-3-x64.dll", "libssl-1_1-x64.dll",
        "C:\\Program Files\\Git\\mingw64\\bin\\libssl-3-x64.dll",
        "C:\\Program Files\\Git\\usr\\bin\\msys-ssl-3.dll",
        "C:\\Program Files\\OpenSSL-Win64\\bin\\libssl-3-x64.dll",
        "C:\\Program Files\\OpenSSL\\bin\\libssl-3-x64.dll",
        "C:\\Strawberry\\c\\bin\\libssl-3-x64.dll",
#elif defined(__APPLE__)
        "/opt/homebrew/opt/openssl@3/lib/libssl.3.dylib", "/usr/local/opt/openssl@3/lib/libssl.3.dylib",
        "/opt/homebrew/lib/libssl.3.dylib", "/usr/local/lib/libssl.3.dylib", "/opt/local/lib/libssl.3.dylib",
        "/opt/homebrew/opt/openssl@1.1/lib/libssl.1.1.dylib", "/usr/local/opt/openssl@1.1/lib/libssl.1.1.dylib",
#else
        "libssl.so.3", "libssl.so.1.1", "libssl.so",
#endif
    };
    bt_lib_t lib = 0;
    const char *found = NULL;
    for (size_t i = 0; i < sizeof names / sizeof *names && !lib; i++)
        if (names[i][0] && (lib = bt_lib_open(names[i]))) found = names[i];
    if (!lib) {
        snprintf(bt_tls_error, sizeof bt_tls_error, "OpenSSL was not found. %s",
#if defined(_WIN32)
                 "Install Git for Windows or OpenSSL (winget install ShiningLight.OpenSSL.Light), or set BOLT_LIBSSL "
                 "to the path of libssl-3-x64.dll"
#elif defined(__APPLE__)
                 "Install it with: brew install openssl@3 (or set BOLT_LIBSSL to libssl.3.dylib)"
#else
                 "Install it with your package manager, for example: sudo apt install libssl3"
#endif
        );
        return 0;
    }
    bt_ssl_api a;
    memset(&a, 0, sizeof a);
#define BT_SSYM(f, n) *(void **)&a.f = bt_lib_sym(lib, n)
    BT_SSYM(init_ssl, "OPENSSL_init_ssl");
    BT_SSYM(client_method, "TLS_client_method");
    BT_SSYM(ctx_new, "SSL_CTX_new");
    BT_SSYM(ctx_default_paths, "SSL_CTX_set_default_verify_paths");
    BT_SSYM(ctx_load_locations, "SSL_CTX_load_verify_locations");
    BT_SSYM(ctx_set_verify, "SSL_CTX_set_verify");
    BT_SSYM(ssl_new, "SSL_new");
    BT_SSYM(set_fd, "SSL_set_fd");
    BT_SSYM(ctrl, "SSL_ctrl");
    BT_SSYM(set1_host, "SSL_set1_host");
    BT_SSYM(connect, "SSL_connect");
    BT_SSYM(read, "SSL_read");
    BT_SSYM(write, "SSL_write");
    BT_SSYM(pending, "SSL_pending");
    BT_SSYM(shutdown, "SSL_shutdown");
    BT_SSYM(free_ssl, "SSL_free");
    BT_SSYM(verify_result, "SSL_get_verify_result");
#undef BT_SSYM
    if (!a.client_method || !a.ctx_new || !a.ssl_new || !a.set_fd || !a.ctrl || !a.connect || !a.read ||
        !a.write || !a.ctx_set_verify || !a.set1_host) {
        snprintf(bt_tls_error, sizeof bt_tls_error, "%s is too old: Bolt needs OpenSSL 1.1 or newer", found);
        return 0;
    }
    if (a.init_ssl) a.init_ssl(0, NULL);
    a.ctx = a.ctx_new(a.client_method());
    if (!a.ctx) { snprintf(bt_tls_error, sizeof bt_tls_error, "OpenSSL could not create a TLS context"); return 0; }
    a.ctx_set_verify(a.ctx, 1 /* SSL_VERIFY_PEER */, NULL);
    int have_ca = a.ctx_default_paths ? a.ctx_default_paths(a.ctx) : 0;
    const char *cafile = getenv("SSL_CERT_FILE");
    if (cafile && a.ctx_load_locations) a.ctx_load_locations(a.ctx, cafile, NULL);
#if defined(_WIN32)
    /* OpenSSL on Windows doesn't read the Windows certificate store: use the bundle shipped next to the DLL */
    if (!cafile && a.ctx_load_locations && found && strchr(found, '\\')) {
        char dir[1024]; snprintf(dir, sizeof dir, "%s", found);
        char *slash = strrchr(dir, '\\'); if (slash) *slash = 0;
        const char *rel[] = { "\\..\\etc\\ssl\\certs\\ca-bundle.crt", "\\..\\ssl\\certs\\ca-bundle.crt",
                              "\\..\\..\\usr\\ssl\\certs\\ca-bundle.crt", "\\cacert.pem", "\\..\\cacert.pem" };
        for (size_t i = 0; i < sizeof rel / sizeof *rel; i++) {
            char p[1200]; snprintf(p, sizeof p, "%s%s", dir, rel[i]);
            FILE *f = fopen(p, "rb");
            if (f) { fclose(f); a.ctx_load_locations(a.ctx, p, NULL); break; }
        }
    }
#endif
#if defined(_WIN32)
    /* and the certificates Windows itself trusts, so https works whichever OpenSSL build was found */
    if (!cafile) bt_ssl_win_roots(lib, a.ctx);
#endif
    (void)have_ca;
    a.ok = 1;
    bt_ssl = a;
    return 1;
}

/* connection table: TLS sessions and WebSocket state, keyed by socket number */
typedef struct {
    int64_t fd;
    void *ssl;
    int ws;                    /* 1 for a WebSocket */
    int ws_client;             /* a client masks the frames it sends */
    int ws_open;
    int close_code;            /* the code of the close frame received, 0 if none */
    char *rx; size_t rx_len, rx_cap;   /* bytes received but not yet returned (WebSockets) */
    char *msg; size_t msg_len, msg_cap; /* a fragmented message being put together */
} bt_conn;
static bt_conn **bt_conns;              /* each entry is its own allocation, so pointers stay valid while other
                                          threads open and close connections */
static _Atomic int bt_nconns;
static int bt_cap_conns;
static bt_mutex_t bt_conns_mu = BT_MUTEX_INIT;

static bt_conn *bt_conn_find(int64_t fd) {
    if (!atomic_load_explicit(&bt_nconns, memory_order_acquire)) return NULL;
    bt_mutex_lock(&bt_conns_mu);
    bt_conn *r = NULL;
    for (int i = 0; i < bt_nconns; i++) if (bt_conns[i]->fd == fd) { r = bt_conns[i]; break; }
    bt_mutex_unlock(&bt_conns_mu);
    return r;
}
static bt_conn *bt_conn_add(int64_t fd) {
    bt_conn *c = calloc(1, sizeof *c);
    if (!c) exit(102);
    c->fd = fd;
    bt_mutex_lock(&bt_conns_mu);
    if (bt_nconns == bt_cap_conns) {
        bt_cap_conns = bt_cap_conns ? bt_cap_conns * 2 : 16;
        bt_conns = realloc(bt_conns, (size_t)bt_cap_conns * sizeof *bt_conns);
        if (!bt_conns) exit(102);
    }
    bt_conns[bt_nconns] = c;
    atomic_fetch_add_explicit(&bt_nconns, 1, memory_order_release);
    bt_mutex_unlock(&bt_conns_mu);
    return c;
}
static void bt_conn_remove(int64_t fd) {
    bt_conn *c = NULL;
    bt_mutex_lock(&bt_conns_mu);
    for (int i = 0; i < bt_nconns; i++)
        if (bt_conns[i]->fd == fd) {
            c = bt_conns[i];
            bt_conns[i] = bt_conns[bt_nconns - 1];
            atomic_fetch_sub_explicit(&bt_nconns, 1, memory_order_release);
            break;
        }
    bt_mutex_unlock(&bt_conns_mu);
    if (!c) return;
    if (c->ssl) { bt_ssl.shutdown(c->ssl); bt_ssl.free_ssl(c->ssl); }
    free(c->rx); free(c->msg); free(c);
}

/* raw reads and writes, through TLS when the connection has it */
static int bt_raw_recv(int64_t fd, bt_conn *c, char *p, int n) {
    int r;
    if (c && c->ssl) BT_BLOCKING(r = bt_ssl.read(c->ssl, p, n));
    else BT_BLOCKING(r = (int)recv((bt_sock_t)fd, p, n, 0));
    return r;
}
static int64_t bt_raw_send(int64_t fd, bt_conn *c, const char *p, int64_t n) {
    int64_t sent = 0;
    while (sent < n) {
        int chunk = (int)(n - sent > (1 << 30) ? (1 << 30) : n - sent);
        int r;
        BT_BLOCKING(r = c && c->ssl ? bt_ssl.write(c->ssl, p + sent, chunk) : (int)send((bt_sock_t)fd, p + sent, chunk, 0));
        if (r <= 0) return sent ? sent : -1;
        sent += r;
    }
    return sent;
}
/* waits until the connection has data to read; timeout_ms < 0 waits forever. Returns 1 if readable. */
static int bt_wait_readable(int64_t fd, bt_conn *c, int64_t timeout_ms) {
    if (c && c->ssl && bt_ssl.pending && bt_ssl.pending(c->ssl) > 0) return 1;
    if (c && c->ws && c->rx_len > 0) return 1;
#if defined(_WIN32)
    WSAPOLLFD p = { (SOCKET)fd, POLLRDNORM, 0 };
    int r;
    BT_BLOCKING(r = WSAPoll(&p, 1, timeout_ms < 0 ? -1 : (int)(timeout_ms > 2000000000 ? 2000000000 : timeout_ms)));
#else
    struct pollfd p = { (int)fd, POLLIN, 0 };
    int r;
    BT_BLOCKING(do r = poll(&p, 1, timeout_ms < 0 ? -1 : (int)(timeout_ms > 2000000000 ? 2000000000 : timeout_ms));
                while (r < 0 && errno == EINTR));
#endif
    return r > 0;
}

static int64_t bt_tcp_connect(bt_str host, int64_t port) {
    bt_net_init();
    char *h = bt_tmp_cstr(host), ps[16]; snprintf(ps, sizeof ps, "%d", (int)port);
    struct addrinfo hints, *res = NULL, *a;
    memset(&hints, 0, sizeof hints); hints.ai_family = AF_UNSPEC; hints.ai_socktype = SOCK_STREAM;
    int rc;
    BT_BLOCKING(rc = getaddrinfo(h, ps, &hints, &res));
    free(h);
    if (rc != 0) return -1;
    bt_sock_t s = BT_BAD_SOCK;
    BT_BLOCKING(for (a = res; a; a = a->ai_next) {
        s = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (s == BT_BAD_SOCK) continue;
        if (connect(s, a->ai_addr, (int)a->ai_addrlen) == 0) break;
        bt_sock_close(s); s = BT_BAD_SOCK;
    });
    freeaddrinfo(res);
    if (s == BT_BAD_SOCK) return -1;
    int one = 1; setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof one);
    return (int64_t)s;
}
static int64_t bt_tcp_listen(int64_t port) {
    bt_net_init();
    bt_sock_t s = socket(AF_INET, SOCK_STREAM, 0);
    if (s == BT_BAD_SOCK) return -1;
    int one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, (const char *)&one, sizeof one);
    struct sockaddr_in a; memset(&a, 0, sizeof a);
    a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_ANY); a.sin_port = htons((unsigned short)port);
    if (bind(s, (struct sockaddr *)&a, sizeof a) != 0 || listen(s, 128) != 0) { bt_sock_close(s); return -1; }
    return (int64_t)s;
}
static int64_t bt_tcp_accept(int64_t server) {
    bt_sock_t c;
    BT_BLOCKING(c = accept((bt_sock_t)server, NULL, NULL));
    if (c == BT_BAD_SOCK) return -1;
    int one = 1; setsockopt(c, IPPROTO_TCP, TCP_NODELAY, (const char *)&one, sizeof one);
    return (int64_t)c;
}
static int64_t bt_tcp_send(int64_t sock, bt_str data) {
    return bt_raw_send(sock, bt_conn_find(sock), data.ptr, data.len);
}
static bt_str bt_tcp_recv(int64_t sock, int64_t max) {
    if (max <= 0) max = 65536;
    if (max > (1 << 30)) max = 1 << 30;
    char small[16384];
    char *p = max <= (int64_t)sizeof small ? small : bt_alloc((size_t)max);
    int r = bt_raw_recv(sock, bt_conn_find(sock), p, (int)max);
    bt_str s = r > 0 ? bt_str_from(p, (size_t)r) : (bt_str){"", 0};
    if (p != small) free(p);
    return s;
}
static bool bt_tcp_wait(int64_t sock, int64_t timeout_ms) { return bt_wait_readable(sock, bt_conn_find(sock), timeout_ms) != 0; }
static void bt_ws_close(int64_t ws);
static void bt_tcp_close(int64_t sock) {
    if (sock < 0) return;
    bt_conn *c = bt_conn_find(sock);
    if (c && c->ws && c->ws_open) { bt_ws_close(sock); return; }
    if (c) bt_conn_remove(sock);
    bt_sock_close((bt_sock_t)sock);
}

/* tls_connect(host, port): an encrypted connection with the server's certificate checked against `host`. */
static int64_t bt_tls_open(const char *host, int64_t port) {
    if (!bt_ssl_load()) { fprintf(stderr, "tls: %s\n", bt_tls_error); return -1; }
    int64_t fd = bt_tcp_connect((bt_str){host, (int64_t)strlen(host)}, port);
    if (fd < 0) return -1;
    void *ssl = bt_ssl.ssl_new(bt_ssl.ctx);
    if (!ssl) { bt_sock_close((bt_sock_t)fd); return -1; }
    bt_ssl.set_fd(ssl, (int)fd);
    bt_ssl.ctrl(ssl, 55 /* SSL_CTRL_SET_TLSEXT_HOSTNAME */, 0 /* name type: host_name */, (void *)host);
    bt_ssl.set1_host(ssl, host);
    int ok;
    BT_BLOCKING(ok = bt_ssl.connect(ssl));
    if (ok != 1) {
        long v = bt_ssl.verify_result ? bt_ssl.verify_result(ssl) : 0;
        if (v) fprintf(stderr, "tls: the certificate of %s could not be verified (error %ld)%s\n", host, v,
                       v == 20 ? "; set SSL_CERT_FILE to a CA bundle" : "");
        bt_ssl.free_ssl(ssl); bt_sock_close((bt_sock_t)fd);
        return -1;
    }
    bt_conn_add(fd)->ssl = ssl;
    return fd;
}
static bool bt_tls_available(void) { return bt_ssl_load() != 0; }
static int64_t bt_tls_connect(bt_str host, int64_t port) {
    char *h = bt_tmp_cstr(host);
    int64_t r = bt_tls_open(h, port);
    free(h);
    return r;
}

/* ---- SHA-1 and base64, for the WebSocket handshake ---- */
static void bt_sha1(const unsigned char *data, size_t len, unsigned char out[20]) {
    uint32_t h[5] = { 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0 };
    size_t total = ((len + 8) / 64 + 1) * 64;
    unsigned char *m = calloc(total, 1);
    if (!m) exit(102);
    memcpy(m, data, len); m[len] = 0x80;
    uint64_t bits = (uint64_t)len * 8;
    for (int i = 0; i < 8; i++) m[total - 1 - i] = (unsigned char)(bits >> (8 * i));
    for (size_t off = 0; off < total; off += 64) {
        uint32_t w[80];
        for (int i = 0; i < 16; i++)
            w[i] = (uint32_t)m[off + 4 * i] << 24 | (uint32_t)m[off + 4 * i + 1] << 16 |
                   (uint32_t)m[off + 4 * i + 2] << 8 | m[off + 4 * i + 3];
        for (int i = 16; i < 80; i++) { uint32_t x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]; w[i] = x << 1 | x >> 31; }
        uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4];
        for (int i = 0; i < 80; i++) {
            uint32_t f, k;
            if (i < 20) { f = (b & c) | (~b & d); k = 0x5A827999; }
            else if (i < 40) { f = b ^ c ^ d; k = 0x6ED9EBA1; }
            else if (i < 60) { f = (b & c) | (b & d) | (c & d); k = 0x8F1BBCDC; }
            else { f = b ^ c ^ d; k = 0xCA62C1D6; }
            uint32_t t = (a << 5 | a >> 27) + f + e + k + w[i];
            e = d; d = c; c = b << 30 | b >> 2; b = a; a = t;
        }
        h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e;
    }
    free(m);
    for (int i = 0; i < 5; i++) for (int j = 0; j < 4; j++) out[4 * i + j] = (unsigned char)(h[i] >> (24 - 8 * j));
}
static void bt_base64(const unsigned char *in, size_t n, char *out) {
    static const char t[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    size_t o = 0;
    for (size_t i = 0; i < n; i += 3) {
        uint32_t v = (uint32_t)in[i] << 16 | (i + 1 < n ? (uint32_t)in[i + 1] << 8 : 0) | (i + 2 < n ? in[i + 2] : 0);
        out[o++] = t[v >> 18 & 63]; out[o++] = t[v >> 12 & 63];
        out[o++] = i + 1 < n ? t[v >> 6 & 63] : '=';
        out[o++] = i + 2 < n ? t[v & 63] : '=';
    }
    out[o] = 0;
}
static void bt_ws_accept_key(const char *key, size_t klen, char out[32]) {
    char buf[128]; unsigned char d[20];
    if (klen > 60) klen = 60;
    memcpy(buf, key, klen); memcpy(buf + klen, "258EAFA5-E914-47DA-95CA-C5AB0DC85B11", 36);
    bt_sha1((const unsigned char *)buf, klen + 36, d);
    bt_base64(d, 20, out);
}
static uint64_t bt_ws_rand(void) {           /* frame masks and handshake keys; masking needn't be secret */
    static _Thread_local uint64_t s;
    if (!s) s = (uint64_t)bt_clock_ns() ^ (uint64_t)(uintptr_t)&s ^ 0x9E3779B97F4A7C15ULL;
    s ^= s >> 12; s ^= s << 25; s ^= s >> 27;
    return s * 0x2545F4914F6CDD1DULL;
}

/* ---- WebSockets (RFC 6455) ---- */
static int bt_ws_send_frame(int64_t fd, bt_conn *c, int op, const char *p, int64_t n) {
    char h[14]; int hl = 0;
    h[hl++] = (char)(0x80 | op);
    int mask = c->ws_client ? 0x80 : 0;
    if (n < 126) h[hl++] = (char)(mask | n);
    else if (n < 65536) { h[hl++] = (char)(mask | 126); h[hl++] = (char)(n >> 8); h[hl++] = (char)n; }
    else { h[hl++] = (char)(mask | 127); for (int i = 7; i >= 0; i--) h[hl++] = (char)(n >> (8 * i)); }
    char *f = bt_alloc((size_t)(hl + 4 + n));
    memcpy(f, h, (size_t)hl);
    if (mask) {
        uint32_t k = (uint32_t)bt_ws_rand();
        unsigned char km[4] = { (unsigned char)k, (unsigned char)(k >> 8), (unsigned char)(k >> 16), (unsigned char)(k >> 24) };
        memcpy(f + hl, km, 4); hl += 4;
        for (int64_t i = 0; i < n; i++) f[hl + i] = (char)(p[i] ^ km[i & 3]);
    } else memcpy(f + hl, p, (size_t)n);
    int ok = bt_raw_send(fd, c, f, hl + n) == hl + n;
    free(f);
    return ok;
}
static void bt_ws_append(char **buf, size_t *len, size_t *cap, const char *p, size_t n) {
    if (*len + n > *cap) {
        *cap = (*len + n) * 2 + 256;
        *buf = realloc(*buf, *cap);
        if (!*buf) exit(102);
    }
    memcpy(*buf + *len, p, n); *len += n;
}
static void bt_ws_lost(int64_t fd, bt_conn *c) { c->ws_open = 0; (void)fd; }

/* ws_recv: the next text or binary message. Answers pings and close frames itself. Returns "" on timeout or when
   the connection has closed (ws_is_open tells which). */
static bt_str bt_ws_recv(int64_t fd, int64_t timeout_ms) {
    bt_conn *c = bt_conn_find(fd);
    if (!c || !c->ws || !c->ws_open) return (bt_str){"", 0};
    int64_t deadline = timeout_ms < 0 ? -1 : bt_clock_ns() / 1000000 + timeout_ms;
    for (;;) {
        /* a complete frame in the buffer? */
        if (c->rx_len >= 2) {
            unsigned char *b = (unsigned char *)c->rx;
            int fin = b[0] & 0x80, op = b[0] & 15, masked = b[1] & 0x80;
            uint64_t n = b[1] & 127; size_t hl = 2;
            if (n == 126) { if (c->rx_len < 4) goto need; n = (uint64_t)b[2] << 8 | b[3]; hl = 4; }
            else if (n == 127) {
                if (c->rx_len < 10) goto need;
                n = 0; for (int i = 0; i < 8; i++) n = n << 8 | b[2 + i];
                hl = 10;
            }
            if (n > ((uint64_t)1 << 40)) { bt_ws_lost(fd, c); return (bt_str){"", 0}; }
            size_t mk = hl; if (masked) hl += 4;
            if (c->rx_len < hl + n) goto need;
            char *p = c->rx + hl;
            if (masked) for (uint64_t i = 0; i < n; i++) p[i] ^= (char)b[mk + (i & 3)];
            bt_str result = {"", -1};
            if (op == 8) {                               /* close: answer it, then report the end */
                c->close_code = n >= 2 ? ((unsigned char)p[0] << 8 | (unsigned char)p[1]) : 1005;
                if (c->ws_open) bt_ws_send_frame(fd, c, 8, p, n >= 2 ? 2 : 0);
                c->ws_open = 0;
                result.len = 0;
            } else if (op == 9) {                        /* ping */
                bt_ws_send_frame(fd, c, 10, p, (int64_t)n);
            } else if (op == 10) {                       /* pong: nothing to do */
            } else if (op == 1 || op == 2 || op == 0) {
                if (op != 0) c->msg_len = 0;
                bt_ws_append(&c->msg, &c->msg_len, &c->msg_cap, p, n);
                if (fin) {
                    result = bt_str_from(c->msg, c->msg_len);
                    c->msg_len = 0;
                }
            }
            memmove(c->rx, c->rx + hl + n, c->rx_len - hl - n);
            c->rx_len -= hl + n;
            if (result.len >= 0) return result;
            continue;
        }
    need:;
        int64_t left = -1;
        if (deadline >= 0) { left = deadline - bt_clock_ns() / 1000000; if (left < 0) left = 0; }
        int ready = (c->ssl && bt_ssl.pending(c->ssl) > 0) || bt_wait_readable(fd, NULL, left);
        if (!ready) return (bt_str){"", 0};                 /* timed out */
        char tmp[16384];
        int r = bt_raw_recv(fd, c, tmp, sizeof tmp);
        if (r <= 0) { bt_ws_lost(fd, c); return (bt_str){"", 0}; }
        bt_ws_append(&c->rx, &c->rx_len, &c->rx_cap, tmp, (size_t)r);
    }
}
static bool bt_ws_send(int64_t fd, bt_str text) {
    bt_conn *c = bt_conn_find(fd);
    if (!c || !c->ws || !c->ws_open) return false;
    if (!bt_ws_send_frame(fd, c, 1, text.ptr, text.len)) { bt_ws_lost(fd, c); return false; }
    return true;
}
static int64_t bt_ws_close_code(int64_t fd) { bt_conn *c = bt_conn_find(fd); return c ? c->close_code : 0; }
static bool bt_ws_is_open(int64_t fd) { bt_conn *c = bt_conn_find(fd); return c && c->ws && c->ws_open; }
static void bt_ws_close(int64_t fd) {
    bt_conn *c = bt_conn_find(fd);
    if (!c) return;
    if (c->ws && c->ws_open) {
        c->ws_open = 0;
        bt_ws_send_frame(fd, c, 8, "\x03\xe8", 2);         /* 1000: normal closure */
    }
    bt_conn_remove(fd);
    bt_sock_close((bt_sock_t)fd);
}

/* ws_connect("wss://host[:port]/path") */
static int64_t bt_ws_connect(bt_str url) {
    char *u = bt_tmp_cstr(url);
    int tls;
    const char *rest;
    if (!strncmp(u, "wss://", 6)) { tls = 1; rest = u + 6; }
    else if (!strncmp(u, "ws://", 5)) { tls = 0; rest = u + 5; }
    else { free(u); fprintf(stderr, "ws_connect: the URL must start with ws:// or wss://\n"); return -1; }
    const char *slash = strchr(rest, '/'), *q = strchr(rest, '?');
    if (!slash || (q && q < slash)) slash = q;
    size_t hostlen = slash ? (size_t)(slash - rest) : strlen(rest);
    char host[256];
    if (hostlen == 0 || hostlen >= sizeof host) { free(u); return -1; }
    memcpy(host, rest, hostlen); host[hostlen] = 0;
    int64_t port = tls ? 443 : 80;
    char *colon = strrchr(host, ':');
    if (colon && !strchr(colon, ']')) { port = atol(colon + 1); *colon = 0; }
    char path[2048];
    snprintf(path, sizeof path, "%s%s", slash && *slash == '?' ? "/" : "", slash ? slash : "/");
    free(u);
    bt_net_init();
    int64_t fd = tls ? bt_tls_open(host, port) : bt_tcp_connect((bt_str){host, (int64_t)strlen(host)}, port);
    if (fd < 0) return -1;
    bt_conn *c = bt_conn_find(fd);
    if (!c) c = bt_conn_add(fd);
    unsigned char kr[16]; uint64_t r1 = bt_ws_rand(), r2 = bt_ws_rand();
    memcpy(kr, &r1, 8); memcpy(kr + 8, &r2, 8);
    char key[32], want[32];
    bt_base64(kr, 16, key);
    bt_ws_accept_key(key, strlen(key), want);
    char req[3000];
    int n = snprintf(req, sizeof req,
                     "GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nUser-Agent: bolt\r\n\r\n", path, host, key);
    if (bt_raw_send(fd, c, req, n) != n) { bt_tcp_close(fd); return -1; }
    /* read the response headers; whatever follows them already belongs to the WebSocket */
    char *buf = NULL; size_t len = 0, cap = 0; char *end = NULL;
    while (!end) {
        if (!bt_wait_readable(fd, c, 15000)) break;
        char tmp[4096];
        int r = bt_raw_recv(fd, c, tmp, sizeof tmp);
        if (r <= 0) break;
        bt_ws_append(&buf, &len, &cap, tmp, (size_t)r);
        bt_ws_append(&buf, &len, &cap, "", 1); len--;
        end = strstr(buf, "\r\n\r\n");
        if (len > 65536) break;
    }
    int ok = end && (!strncmp(buf, "HTTP/1.1 101", 12) || !strncmp(buf, "HTTP/1.0 101", 12));
    if (ok) {                                   /* check Sec-WebSocket-Accept */
        int seen = 0;
        for (char *line = strstr(buf, "\r\n"); line && line < end; line = strstr(line + 2, "\r\n")) {
            char *l = line + 2;
            if (!strncasecmp(l, "Sec-WebSocket-Accept:", 21)) {
                l += 21; while (*l == ' ') l++;
                seen = !strncmp(l, want, strlen(want));
            }
        }
        ok = seen;
    }
    if (!ok) {
        if (end) { *end = 0; fprintf(stderr, "ws_connect: the server refused the WebSocket: %.200s\n", buf); }
        free(buf); bt_tcp_close(fd);
        return -1;
    }
    c = bt_conn_find(fd);
    c->ws = 1; c->ws_client = 1; c->ws_open = 1;
    size_t used = (size_t)(end + 4 - buf);
    if (len > used) bt_ws_append(&c->rx, &c->rx_len, &c->rx_cap, end + 4, len - used);
    free(buf);
    return fd;
}

/* ws_accept(conn, request): turn an accepted TCP connection whose HTTP request was read into a WebSocket. */
static int64_t bt_ws_accept(int64_t fd, bt_str req) {
    const char *k = NULL; size_t kl = 0;
    for (int64_t i = 0; i + 18 < req.len; i++)
        if ((req.ptr[i] == '\n') && !strncasecmp(req.ptr + i + 1, "Sec-WebSocket-Key:", 18)) {
            k = req.ptr + i + 19;
            while (k < req.ptr + req.len && *k == ' ') k++;
            const char *e = k;
            while (e < req.ptr + req.len && *e != '\r' && *e != '\n') e++;
            kl = (size_t)(e - k);
            break;
        }
    if (!k || kl == 0) {
        const char *bad = "HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n";
        bt_raw_send(fd, bt_conn_find(fd), bad, (int64_t)strlen(bad));
        return -1;
    }
    char acc[32], resp[256];
    bt_ws_accept_key(k, kl, acc);
    int n = snprintf(resp, sizeof resp, "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                     "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n", acc);
    bt_conn *c = bt_conn_find(fd);
    if (!c) c = bt_conn_add(fd);
    if (bt_raw_send(fd, c, resp, n) != n) return -1;
    c = bt_conn_find(fd);
    c->ws = 1; c->ws_client = 0; c->ws_open = 1;
    return fd;
}
static _Thread_local uint64_t bt_rng = 0x9E3779B97F4A7C15ULL;
static inline uint64_t bt_rand(void) {           /* xorshift64* */
    bt_rng ^= bt_rng >> 12; bt_rng ^= bt_rng << 25; bt_rng ^= bt_rng >> 27;
    return bt_rng * 0x2545F4914F6CDD1DULL;
}
static inline double bt_rand_f64(void) { return (double)(bt_rand() >> 11) * (1.0 / 9007199254740992.0); }
static inline void bt_seed(uint64_t s) { bt_rng = s ? s : 0x9E3779B97F4A7C15ULL; }

/* ---------- hashing ---------- */
static inline uint64_t bt_hash_u64(uint64_t x) {
    x ^= x >> 30; x *= 0xbf58476d1ce4e5b9ULL; x ^= x >> 27; x *= 0x94d049bb133111ebULL; x ^= x >> 31;
    return x;
}
static inline uint64_t bt_hash_str(bt_str s) {          /* 8 bytes per step */
    const unsigned char *p = (const unsigned char *)s.ptr; int64_t n = s.len;
    uint64_t h = 0x9E3779B97F4A7C15ULL ^ (uint64_t)n, w;
    while (n >= 8) { memcpy(&w, p, 8); h = (h ^ w) * 0xbf58476d1ce4e5b9ULL; h ^= h >> 31; p += 8; n -= 8; }
    w = 0;
    if (n >= 4) { uint32_t x, y; memcpy(&x, p, 4); memcpy(&y, p + n - 4, 4); w = ((uint64_t)x << 32) | y; }
    else if (n > 0) w = ((uint64_t)p[0] << 16) | ((uint64_t)p[n >> 1] << 8) | p[n - 1];
    return bt_hash_u64(h ^ w);
}
/* ---------- hash map control bytes ----------
   A map keeps one control byte per slot: BT_CEMPTY, BT_CDEL (a deleted entry), or 7 bits of the key's
   hash (0..127) for a full slot. A probe looks at 8 control bytes at once (one 64-bit word), so a lookup
   compares keys only where those 7 bits match and stops at the first group with an empty slot. The
   control array has 8 extra bytes at the end that mirror the first 8, so a group may start anywhere. */
#define BT_CEMPTY 0x80
#define BT_CDEL 0xFE
#define BT_LO8 0x0101010101010101ULL
#define BT_HI8 0x8080808080808080ULL
static inline uint64_t bt_grp(const uint8_t *c) {
    uint64_t g; memcpy(&g, c, 8);
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_BIG_ENDIAN__
    g = __builtin_bswap64(g);                     /* byte k of the group is always bits 8k..8k+7 */
#endif
    return g;
}
/* candidate slots whose 7 hash bits equal h7 (may include a few false matches; keys are compared) */
static inline uint64_t bt_grp_match(uint64_t g, uint64_t h7) {
    uint64_t x = g ^ (BT_LO8 * h7); return (x - BT_LO8) & ~x & BT_HI8;
}
static inline uint64_t bt_grp_empty(uint64_t g) { return g & ~(g << 6) & BT_HI8; }   /* exactly the 0x80 bytes */
static inline uint64_t bt_grp_free(uint64_t g) { return g & BT_HI8; }               /* empty or deleted */
static inline uint64_t bt_grp_first(uint64_t bits) { return (uint64_t)__builtin_ctzll(bits) >> 3; }
static inline void bt_ctrl_set(uint8_t *c, int64_t cap, uint64_t i, uint8_t v) {
    c[i] = v; if (i < 8) c[cap + (int64_t)i] = v;
}
static inline uint8_t *bt_ctrl_new(int64_t cap) {
    uint8_t *c = (uint8_t *)bt_gc_alloc((size_t)cap + 8, 1);
    memset(c, BT_CEMPTY, (size_t)cap + 8); return c;
}
static inline uint64_t bt_ctrl_free_slot(const uint8_t *c, int64_t cap, uint64_t h) {
    uint64_t mask = (uint64_t)cap - 1, i = h & mask, f;
    while (!(f = bt_grp_free(bt_grp(c + i)))) i = (i + 8) & mask;
    return (i + bt_grp_first(f)) & mask;
}

/* order-preserving float -> integer key (used by radix sort) */
static inline uint64_t bt_fkey(double d) {
    uint64_t u; memcpy(&u, &d, 8); return (u >> 63) ? ~u : (u | 0x8000000000000000ULL);
}

/* ---------- parallelism: a persistent thread pool for `par for` ---------- */
#define BT_MAXT 64
typedef void (*bt_par_body)(void *ctx, int64_t lo, int64_t hi, int tid);
static struct {
    int nthreads;                          /* total, including the main thread */
    bt_mutex_t mu; bt_cond_t cv;
    _Atomic uint64_t gen;                  /* bumped once per job */
    bt_par_body fn; void *ctx; int64_t hi, chunk;
    _Atomic int64_t next;                  /* next unclaimed iteration */
    _Atomic int pending;                   /* workers still busy with the current job */
} bt_pool = { 0, BT_MUTEX_INIT, BT_COND_INIT };
static _Thread_local int bt_in_par = 0, bt_tid = 0;

static inline void bt_cpu_relax(void) {
#if defined(__x86_64__) || defined(__i386__)
    __builtin_ia32_pause();
#elif defined(__aarch64__)
    __asm__ __volatile__("yield");
#endif
}
static void bt_par_work(int tid) {
    bt_par_body fn = bt_pool.fn; void *ctx = bt_pool.ctx; int64_t hi = bt_pool.hi, ch = bt_pool.chunk;
    for (;;) {
        int64_t s = atomic_fetch_add_explicit(&bt_pool.next, ch, memory_order_relaxed);
        if (s >= hi) break;
        fn(ctx, s, hi - s > ch ? s + ch : hi, tid);
    }
}
static void *bt_worker(void *arg) {
    int tid = (int)(intptr_t)arg;
    bt_tid = tid; bt_in_par = 1;
    bt_rng = 0x9E3779B97F4A7C15ULL ^ ((uint64_t)tid * 0xD1B54A32D192ED03ULL);
    uint64_t seen = 0;
    for (;;) {
        uint64_t g; int spins = 0;
        while ((g = atomic_load_explicit(&bt_pool.gen, memory_order_acquire)) == seen) {
            if (++spins < 4000) { bt_cpu_relax(); continue; }
            bt_mutex_lock(&bt_pool.mu);
            while (atomic_load_explicit(&bt_pool.gen, memory_order_acquire) == seen)
                bt_cond_wait(&bt_pool.cv, &bt_pool.mu);
            bt_mutex_unlock(&bt_pool.mu);
        }
        seen = g;
        bt_par_work(tid);
        atomic_fetch_sub_explicit(&bt_pool.pending, 1, memory_order_acq_rel);
    }
    return NULL;
}
#if defined(_WIN32)
static DWORD WINAPI bt_worker_win(LPVOID arg) { bt_worker(arg); return 0; }
#endif
static int bt_par_threads(void) {
    static bt_mutex_t mu = BT_MUTEX_INIT;
    if (atomic_load_explicit((_Atomic int *)&bt_pool.nthreads, memory_order_acquire)) return bt_pool.nthreads;
    bt_mutex_lock(&mu);
    if (bt_pool.nthreads) { bt_mutex_unlock(&mu); return bt_pool.nthreads; }
    long n = 0;
    const char *e = getenv("BOLT_THREADS");
    if (e && *e) n = atol(e);
#if defined(_WIN32)
    if (n <= 0) n = (long)GetActiveProcessorCount(ALL_PROCESSOR_GROUPS);
#else
    if (n <= 0) n = sysconf(_SC_NPROCESSORS_ONLN);
#endif
    if (n < 1) n = 1;
    if (n > BT_MAXT) n = BT_MAXT;
    for (long t = 1; t < n; t++) {
#if defined(_WIN32)
        HANDLE th = CreateThread(NULL, 64 << 20, bt_worker_win, (void *)(intptr_t)t,
                                 STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
        if (!th) { n = t; break; }
        CloseHandle(th);
#else
        pthread_t th; pthread_attr_t at; pthread_attr_init(&at);
        pthread_attr_setstacksize(&at, 64 << 20);
        if (pthread_create(&th, &at, bt_worker, (void *)(intptr_t)t) != 0) { n = t; break; }
        pthread_detach(th);
#endif
    }
    atomic_store_explicit((_Atomic int *)&bt_pool.nthreads, (int)n, memory_order_release);
    bt_mutex_unlock(&mu);
    return (int)n;
}
static _Atomic int bt_pool_busy;           /* a par for is using the pool (several threads may run par for) */
/* Runs fn over [lo, hi) split into chunks across all threads; returns when every chunk is done. */
static void bt_par_run_chunk(bt_par_body fn, void *ctx, int64_t lo, int64_t hi, int64_t chunk) {
    if (hi <= lo) return;
    if (bt_in_par || hi - lo == 1) { fn(ctx, lo, hi, bt_tid); return; }   /* nested: run inline */
    int T = bt_par_threads();
    if (T == 1) { fn(ctx, lo, hi, 0); return; }
    int idle = 0;
    if (!atomic_compare_exchange_strong(&bt_pool_busy, &idle, 1)) {   /* another thread's par for has the pool */
        bt_in_par = 1; fn(ctx, lo, hi, bt_tid); bt_in_par = 0;
        return;
    }
    bt_gc_par_begin();
    if (chunk <= 0) { chunk = (hi - lo) / ((int64_t)T * 8); if (chunk < 1) chunk = 1; }
    bt_pool.fn = fn; bt_pool.ctx = ctx; bt_pool.hi = hi; bt_pool.chunk = chunk;
    atomic_store_explicit(&bt_pool.next, lo, memory_order_relaxed);
    atomic_store_explicit(&bt_pool.pending, T - 1, memory_order_relaxed);
    bt_mutex_lock(&bt_pool.mu);
    atomic_fetch_add_explicit(&bt_pool.gen, 1, memory_order_release);
    bt_cond_broadcast(&bt_pool.cv);
    bt_mutex_unlock(&bt_pool.mu);
    bt_in_par = 1;
    bt_par_work(0);
    bt_in_par = 0;
    while (atomic_load_explicit(&bt_pool.pending, memory_order_acquire) > 0) bt_cpu_relax();
    bt_gc_par_end();
    atomic_store(&bt_pool_busy, 0);
}
static inline void bt_par_run(bt_par_body fn, void *ctx, int64_t lo, int64_t hi) {
    bt_par_run_chunk(fn, ctx, lo, hi, 0);
}

/* ---------- threads: spawn, join, channels, mutexes ----------
   `spawn f(x)` runs f on a new thread. The compiler makes a record per spawn site whose first member is a
   bt_thread_s, followed by the arguments and the result; the record is a collected block, kept alive by the
   thread while it runs and by any handle to it afterwards. */
typedef struct bt_thread_s {
    void (*run)(struct bt_thread_s *);
    bt_gctx *ctx;
    bt_mutex_t mu; bt_cond_t cv;
    int done;
    void *ret;                             /* where run() stores the result */
} bt_thread_s;
__attribute__((noinline)) static void bt_thread_main(bt_thread_s *t) {
    bt_gctx *g = t->ctx;
    bt_mutex_lock(&bt_gc.mu);
    while (bt_gc.active) bt_cond_wait(&bt_gc.cv, &bt_gc.mu);
    bt_gc_own(g);
    g->hi = (char *)__builtin_frame_address(0) + 2 * sizeof(void *);
    g->state = BT_RUNNING;
    bt_mutex_unlock(&bt_gc.mu);
    bt_rng = 0x9E3779B97F4A7C15ULL ^ ((uint64_t)(uintptr_t)t * 0xD1B54A32D192ED03ULL) ^ (uint64_t)bt_clock_ns();
    t->run(t);
    bt_mutex_lock(&t->mu);
    t->done = 1;
    bt_cond_broadcast(&t->cv);
    bt_mutex_unlock(&t->mu);
    bt_mutex_lock(&bt_gc.mu);              /* from here on the thread touches nothing the collector owns */
    g->state = BT_DEAD; g->arena_p = NULL; g->big_ptr = NULL; g->capstr = NULL; g->root = NULL;
    atomic_fetch_sub_explicit(&bt_gc.nmut, 1, memory_order_acq_rel);
    bt_cond_broadcast(&bt_gc.cv);
    bt_mutex_unlock(&bt_gc.mu);
}
#if defined(_WIN32)
static DWORD WINAPI bt_thread_entry(LPVOID p) { bt_thread_main(p); return 0; }
#else
static void *bt_thread_entry(void *p) { bt_thread_main(p); return NULL; }
#endif
static void bt_thread_start(bt_thread_s *t, void (*run)(bt_thread_s *), int line) {
    t->run = run;
    bt_mutex_init(&t->mu); bt_cond_init(&t->cv);
    /* registered before it exists, as stopped with no stack yet, so a collection never waits for it or misses it */
    atomic_fetch_add_explicit(&bt_gc.nmut, 1, memory_order_acq_rel);
    t->ctx = bt_gc_ctx_add(1, BT_NATIVE, t);
#if defined(_WIN32)
    HANDLE th = CreateThread(NULL, 16 << 20, bt_thread_entry, t, STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
    int ok = th != NULL;
    if (ok) CloseHandle(th);
#else
    pthread_t th; pthread_attr_t at; pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 16 << 20);
    pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
    int ok = pthread_create(&th, &at, bt_thread_entry, t) == 0;
    pthread_attr_destroy(&at);
#endif
    if (!ok) bt_panic_at("spawn: the system refused to start another thread", line);
}
static void bt_thread_join(bt_thread_s *t, int line) {
    if (!t) bt_panic_at("join: this thread was never started", line);
    bt_mutex_lock(&t->mu);
    int done = t->done;
    bt_mutex_unlock(&t->mu);
    if (done) return;
    if (t->ctx == bt_me) bt_panic_at("join: a thread can't wait for itself", line);
    BT_BLOCKING({
        bt_mutex_lock(&t->mu);
        while (!t->done) bt_cond_wait(&t->cv, &t->mu);
        bt_mutex_unlock(&t->mu);
    });
}
static bool bt_thread_done(bt_thread_s *t) {
    if (!t) return false;
    bt_mutex_lock(&t->mu);
    int done = t->done;
    bt_mutex_unlock(&t->mu);
    return done;
}

/* A channel is a queue of values of one type, safe to use from any number of threads. cap > 0: send waits while
   cap values are queued; cap <= 0: no limit. */
typedef struct bt_chan_s {
    bt_mutex_t mu; bt_cond_t cv;
    char *buf;                             /* a ring of bufcap values */
    int64_t esz, cap, bufcap, head, len;
    int closed, atomic;
} bt_chan_s;
static bt_chan_s *bt_chan_new(int64_t esz, int64_t cap, int atomic) {
    bt_chan_s *c = bt_gc_zalloc(sizeof *c, 0);
    bt_mutex_init(&c->mu); bt_cond_init(&c->cv);
    c->esz = esz; c->cap = cap > 0 ? cap : 0; c->atomic = atomic;
    int64_t n = cap > 0 ? cap : 16;
    char *b = bt_gc_zalloc((size_t)(n * esz), atomic);
    c->buf = b; c->bufcap = n;
    return c;
}
#define BT_CHAN_CHECK(c, what) if (!(c)) bt_panic_at(what ": the channel was never made (use channel())", line)
static void bt_chan_send(bt_chan_s *c, const void *v, int line) {
    BT_CHAN_CHECK(c, "send");
    bt_mutex_lock(&c->mu);
    for (;;) {
        if (c->closed) { bt_mutex_unlock(&c->mu); bt_panic_at("send on a closed channel", line); }
        if (c->len < c->bufcap) break;
        if (c->cap > 0) {                  /* full: wait for a receiver */
            bt_mutex_unlock(&c->mu);
            BT_BLOCKING({
                bt_mutex_lock(&c->mu);
                while (!c->closed && c->len >= c->bufcap) bt_cond_wait(&c->cv, &c->mu);
                bt_mutex_unlock(&c->mu);
            });
            bt_mutex_lock(&c->mu);
            continue;
        }
        int64_t nc = c->bufcap * 2;         /* no limit: a bigger ring, allocated without holding the lock */
        bt_mutex_unlock(&c->mu);
        char *nb = bt_gc_zalloc((size_t)(nc * c->esz), c->atomic);
        bt_mutex_lock(&c->mu);
        if (c->len == c->bufcap && c->bufcap < nc) {
            for (int64_t i = 0; i < c->len; i++)
                memcpy(nb + i * c->esz, c->buf + ((c->head + i) % c->bufcap) * c->esz, (size_t)c->esz);
            c->buf = nb; c->head = 0; c->bufcap = nc;
        }
    }
    memcpy(c->buf + ((c->head + c->len) % c->bufcap) * c->esz, v, (size_t)c->esz);
    c->len++;
    bt_cond_broadcast(&c->cv);
    bt_mutex_unlock(&c->mu);
}
/* waits for a value; 0 once the channel is closed and empty */
static int bt_chan_recv(bt_chan_s *c, void *out, int line) {
    BT_CHAN_CHECK(c, "recv");
    bt_mutex_lock(&c->mu);
    while (c->len == 0 && !c->closed) {
        bt_mutex_unlock(&c->mu);
        BT_BLOCKING({
            bt_mutex_lock(&c->mu);
            while (c->len == 0 && !c->closed) bt_cond_wait(&c->cv, &c->mu);
            bt_mutex_unlock(&c->mu);
        });
        bt_mutex_lock(&c->mu);
    }
    if (c->len == 0) { bt_mutex_unlock(&c->mu); return 0; }
    char *slot = c->buf + c->head * c->esz;
    memcpy(out, slot, (size_t)c->esz);
    memset(slot, 0, (size_t)c->esz);        /* the queue no longer keeps the value alive */
    c->head = (c->head + 1) % c->bufcap; c->len--;
    bt_cond_broadcast(&c->cv);
    bt_mutex_unlock(&c->mu);
    return 1;
}
/* ready(c, ms): true when a value is waiting (recv won't block); false after ms milliseconds, or when the channel
   is closed and empty. ms < 0 waits as long as it takes. */
static bool bt_chan_ready(bt_chan_s *c, int64_t ms, int line) {
    BT_CHAN_CHECK(c, "ready");
    int64_t deadline = ms < 0 ? -1 : bt_clock_ns() + ms * 1000000;
    bool r;
    BT_BLOCKING({
        bt_mutex_lock(&c->mu);
        while (c->len == 0 && !c->closed) {
            if (deadline < 0) { bt_cond_wait(&c->cv, &c->mu); continue; }
            int64_t left = deadline - bt_clock_ns();
            if (left <= 0) break;
            bt_cond_timedwait_ms(&c->cv, &c->mu, (left + 999999) / 1000000);
        }
        r = c->len > 0;
        bt_mutex_unlock(&c->mu);
    });
    return r;
}
static void bt_chan_close(bt_chan_s *c, int line) {
    BT_CHAN_CHECK(c, "close");
    bt_mutex_lock(&c->mu);
    c->closed = 1;
    bt_cond_broadcast(&c->cv);
    bt_mutex_unlock(&c->mu);
}
static int64_t bt_chan_len(bt_chan_s *c) {
    if (!c) return 0;
    bt_mutex_lock(&c->mu);
    int64_t n = c->len;
    bt_mutex_unlock(&c->mu);
    return n;
}

/* mutex(): a lock to share data between threads */
typedef struct bt_mtx_s { bt_mutex_t m; } bt_mtx_s;
typedef bt_mtx_s *bt_mtx;
static bt_mtx bt_mtx_new(void) { bt_mtx m = bt_gc_alloc(sizeof *m, 1); bt_mutex_init(&m->m); return m; }
static void bt_mtx_lock(bt_mtx m, int line) {
    if (!m) bt_panic_at("lock: the mutex was never made (use mutex())", line);
    if (bt_mutex_trylock(&m->m)) return;
    BT_BLOCKING(bt_mutex_lock(&m->m));
}
static void bt_mtx_unlock(bt_mtx m, int line) {
    if (!m) bt_panic_at("unlock: the mutex was never made (use mutex())", line);
    bt_mutex_unlock(&m->m);
}

/* println from several threads: one line at a time */
static _Thread_local int bt_out_held;
static inline void bt_out_lock(void) {
    if (atomic_load_explicit(&bt_gc.nmut, memory_order_relaxed) > 1) {
#if defined(_WIN32)
        _lock_file(stdout);
#else
        flockfile(stdout);
#endif
        bt_out_held++;
    }
}
static inline void bt_out_unlock(void) {
    if (bt_out_held) {
        bt_out_held--;
#if defined(_WIN32)
        _unlock_file(stdout);
#else
        funlockfile(stdout);
#endif
    }
}
