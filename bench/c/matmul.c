#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void print_f64(double x) {  // shortest text that reads back as x, as Rust and Bolt print it
    char buf[64];
    for (int p = 1; p <= 17; p++) {
        snprintf(buf, sizeof buf, "%.*g", p, x);
        if (strtod(buf, NULL) == x) break;
    }
    printf("%s\n", buf);
}

int main(void) {
    const size_t n = 1000;
    double *a = calloc(n * n, sizeof *a), *b = calloc(n * n, sizeof *b), *c = calloc(n * n, sizeof *c);
    for (size_t i = 0; i < n * n; i++) {
        a[i] = (double)(i % 7) * 0.5;
        b[i] = (double)(i % 11) * 0.25;
    }
    for (size_t i = 0; i < n; i++)
        for (size_t k = 0; k < n; k++) {
            double aik = a[i * n + k];
            for (size_t j = 0; j < n; j++) c[i * n + j] += aik * b[k * n + j];
        }
    double s = 0.0;
    for (size_t i = 0; i < n * n; i++) s += c[i];
    print_f64(s);
    return 0;
}
