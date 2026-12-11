#include <stdint.h>
#include <stdio.h>

int main(void) {
    const int size = 4000;
    int64_t inside = 0;
    for (int py = 0; py < size; py++) {
        double ci = 2.0 * (double)py / (double)size - 1.0;
        for (int px = 0; px < size; px++) {
            double cr = 2.0 * (double)px / (double)size - 1.5;
            double zr = 0.0, zi = 0.0;
            int i = 0;
            while (i < 100 && zr * zr + zi * zi <= 4.0) {
                double t = zr * zr - zi * zi + cr;
                zi = 2.0 * zr * zi + ci;
                zr = t;
                i++;
            }
            if (i == 100) inside++;
        }
    }
    printf("%lld\n", (long long)inside);
    return 0;
}
