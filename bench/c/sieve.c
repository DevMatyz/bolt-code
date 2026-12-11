#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    const size_t n = 100000000;
    bool *composite = calloc(n + 1, sizeof *composite);
    int64_t count = 0;
    for (size_t i = 2; i <= n; i++) {
        if (!composite[i]) {
            count++;
            for (size_t j = i * i; j <= n; j += i) composite[j] = true;
        }
    }
    printf("%lld\n", (long long)count);
    return 0;
}
