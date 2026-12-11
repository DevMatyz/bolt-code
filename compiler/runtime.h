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

/* ---------- string memory ----------
   Strings are immutable and never freed individually, so they live in a per-thread bump-pointer
   arena (allocation is a pointer increment). Big strings get their own buffer with spare capacity.
   Arena strings carry no NUL terminator (Bolt never needs one), so a string built right after another
   is adjacent to it in memory: `a + b` on adjacent strings is free, and appending to the most
   recently built string extends it in place. Together these make `s += x` O(len(x)). */
#define BT_ARENA_CHUNK (1 << 20)
#define BT_BIG (1 << 16)
static _Thread_local char *bt_arena_p = NULL, *bt_arena_end = NULL;
static _Thread_local char *bt_big_ptr = NULL;
static _Thread_local size_t bt_big_used = 0, bt_big_cap = 0;
static char *bt_salloc(size_t n) {
    if (n > BT_BIG) {
        size_t cap = n + n / 2;
        char *p = bt_alloc(cap);
        bt_big_ptr = p; bt_big_cap = cap; bt_big_used = n;
        return p;
    }
    if (__builtin_expect((size_t)(bt_arena_end - bt_arena_p) < n, 0)) {
        bt_arena_p = bt_alloc(BT_ARENA_CHUNK); bt_arena_end = bt_arena_p + BT_ARENA_CHUNK;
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
static _Thread_local int bt_capping;
static _Thread_local bt_str bt_capstr;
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
static bt_str bt_str_dup_buf(const char *b, int n) {
    char *p = bt_salloc((size_t)n); memcpy(p, b, (size_t)n);
    return (bt_str){p, n};
}
static bt_str bt_to_str_u(uint64_t u) { char b[24]; char *p = bt_utoa(b + 24, u); return bt_str_dup_buf(p, (int)(b + 24 - p)); }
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
static bt_str bt_strcat_n(int n, const bt_str *parts) {        /* one allocation for the whole result */
    int64_t total = 0;
    for (int i = 0; i < n; i++) total += parts[i].len;
    char *p = bt_salloc((size_t)total); int64_t o = 0;
    for (int i = 0; i < n; i++) { memcpy(p + o, parts[i].ptr, (size_t)parts[i].len); o += parts[i].len; }
    return (bt_str){p, total};
}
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
#if defined(_WIN32)
    size_t cap = 256, n = 0; char *line = bt_alloc(cap);
    for (;;) {
        if (!fgets(line + n, (int)(cap - n), stdin)) break;
        n += strlen(line + n);
        if (n > 0 && line[n - 1] == '\n') break;
        if (n + 1 >= cap) { cap *= 2; line = realloc(line, cap); if (!line) exit(102); }
    }
    if (n == 0 && (feof(stdin) || ferror(stdin))) { free(line); bt_eof_flag = true; return (bt_str){"", 0}; }
#else
    char *line = NULL; size_t cap = 0;
    ssize_t r = getline(&line, &cap, stdin);
    if (r < 0) { free(line); bt_eof_flag = true; return (bt_str){"", 0}; }
    size_t n = (size_t)r;
#endif
    while (n > 0 && (line[n-1] == '\n' || line[n-1] == '\r')) line[--n] = 0;
    return (bt_str){line, (int64_t)n};
}
static bt_str bt_read_file(bt_str path, int line) {
    char *c = bt_tmp_cstr(path); FILE *f = fopen(c, "rb"); free(c);
    if (!f) bt_panic_at("read_file: cannot open file", line);
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    char *p = bt_alloc((size_t)n + 1);
    size_t got = fread(p, 1, (size_t)n, f); fclose(f); p[got] = 0;
    return (bt_str){p, (int64_t)got};
}
static void bt_write_file(bt_str path, bt_str data, int line) {
    char *c = bt_tmp_cstr(path); FILE *f = fopen(c, "wb"); free(c);
    if (!f) bt_panic_at("write_file: cannot open file", line);
    fwrite(data.ptr, 1, (size_t)data.len, f); fclose(f);
}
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
    Sleep((DWORD)ms);
#else
    struct timespec ts = { (time_t)(ms / 1000), (long)(ms % 1000) * 1000000L };
    while (nanosleep(&ts, &ts) != 0) {}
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
    int st = system(c); free(c);
    return st < 0 ? -1 : bt_exit_code(st);
}
/* shell_output(cmd): run a command and return what it printed to standard output. */
static bt_str bt_shell_output(bt_str cmd) {
    char *c = bt_tmp_cstr(cmd); fflush(stdout);
    FILE *f = popen(c, "r"); free(c);
    if (!f) return (bt_str){"", 0};
    size_t cap = 4096, n = 0; char *p = bt_alloc(cap); size_t r;
    while ((r = fread(p + n, 1, cap - n, f)) > 0) {
        n += r;
        if (n == cap) { cap *= 2; p = realloc(p, cap); if (!p) exit(102); }
    }
    pclose(f);
    return (bt_str){p, (int64_t)n};
}

/* ---------- TCP sockets: handles are small integers, -1 means failure ---------- */
static void bt_net_init(void) {
    static int done;
    if (done) return;
    done = 1;
#if defined(_WIN32)
    WSADATA w; WSAStartup(MAKEWORD(2, 2), &w);
#else
    signal(SIGPIPE, SIG_IGN);          /* a closed peer makes send() fail instead of killing the program */
#endif
}
static int64_t bt_tcp_connect(bt_str host, int64_t port) {
    bt_net_init();
    char *h = bt_tmp_cstr(host), ps[16]; snprintf(ps, sizeof ps, "%d", (int)port);
    struct addrinfo hints, *res = NULL, *a;
    memset(&hints, 0, sizeof hints); hints.ai_family = AF_UNSPEC; hints.ai_socktype = SOCK_STREAM;
    int rc = getaddrinfo(h, ps, &hints, &res); free(h);
    if (rc != 0) return -1;
    bt_sock_t s = BT_BAD_SOCK;
    for (a = res; a; a = a->ai_next) {
        s = socket(a->ai_family, a->ai_socktype, a->ai_protocol);
        if (s == BT_BAD_SOCK) continue;
        if (connect(s, a->ai_addr, (int)a->ai_addrlen) == 0) break;
        bt_sock_close(s); s = BT_BAD_SOCK;
    }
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
    bt_sock_t c = accept((bt_sock_t)server, NULL, NULL);
    return c == BT_BAD_SOCK ? -1 : (int64_t)c;
}
static int64_t bt_tcp_send(int64_t sock, bt_str data) {
    int64_t sent = 0;
    while (sent < data.len) {
        int64_t chunk = data.len - sent > (1 << 30) ? (1 << 30) : data.len - sent;
        int r = (int)send((bt_sock_t)sock, data.ptr + sent, (int)chunk, 0);
        if (r <= 0) return sent ? sent : -1;
        sent += r;
    }
    return sent;
}
static bt_str bt_tcp_recv(int64_t sock, int64_t max) {
    if (max <= 0) max = 65536;
    char *p = bt_alloc((size_t)max);
    int r = (int)recv((bt_sock_t)sock, p, (int)(max > (1 << 30) ? (1 << 30) : max), 0);
    if (r <= 0) { free(p); return (bt_str){"", 0}; }
    return (bt_str){p, r};
}
static void bt_tcp_close(int64_t sock) { if (sock >= 0) bt_sock_close((bt_sock_t)sock); }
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
    uint8_t *c = (uint8_t *)malloc((size_t)cap + 8);
    if (!c) { fprintf(stderr, "out of memory\n"); exit(102); }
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
    if (bt_pool.nthreads) return bt_pool.nthreads;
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
    bt_pool.nthreads = (int)n;
    return bt_pool.nthreads;
}
/* Runs fn over [lo, hi) split into chunks across all threads; returns when every chunk is done. */
static void bt_par_run_chunk(bt_par_body fn, void *ctx, int64_t lo, int64_t hi, int64_t chunk) {
    if (hi <= lo) return;
    if (bt_in_par || hi - lo == 1) { fn(ctx, lo, hi, bt_tid); return; }   /* nested: run inline */
    int T = bt_par_threads();
    if (T == 1) { fn(ctx, lo, hi, 0); return; }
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
}
static inline void bt_par_run(bt_par_body fn, void *ctx, int64_t lo, int64_t hi) {
    bt_par_run_chunk(fn, ctx, lo, hi, 0);
}
