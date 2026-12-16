/* Exercise the released handwriting bridge, including its ORT session options.
 * Consume three preprocessed views per line. Report timings only, never pixels or text. */
#include <dlfcn.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef struct Reader Reader;
typedef Reader *(*OpenReader)(const char *, char *, size_t);
typedef int (*RunReader)(Reader *, float *, int, float *, char *, size_t);
typedef void (*CloseReader)(Reader *);

enum { HEIGHT = 64, MAX_WIDTH = 2048, CLASSES = 55, VIEWS = 3 };
static float pixels[HEIGHT * MAX_WIDTH], scores[MAX_WIDTH / 4 * CLASSES];

static double milliseconds(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) exit(2);
    return 1000.0 * t.tv_sec + t.tv_nsec / 1e6;
}

static int bench(Reader *reader, RunReader run, FILE *in, int passes) {
    char error[512] = {0};
    for (int pass = 0; pass <= passes; ++pass) {
        rewind(in);
        unsigned lines = 0;
        while (1) {
            int first = fgetc(in);
            if (first == EOF) break;
            if (ungetc(first, in) == EOF) return 2;
            double elapsed = 0;
            uint32_t base = 0;
            for (int view = 0; view < VIEWS; ++view) {
                uint32_t width;
                if (fread(&width, sizeof width, 1, in) != 1 || width < 4 ||
                    width > MAX_WIDTH || width % 4 != 0 ||
                    fread(pixels, sizeof(float), HEIGHT * width, in) != HEIGHT * width) {
                    fprintf(stderr, "Invalid or incomplete fixture\n");
                    return 2;
                }
                if (view == 0) base = width;
                double start = milliseconds();
                int failed = run(reader, pixels, (int)width, scores, error, sizeof error);
                elapsed += milliseconds() - start;
                if (failed) {
                    fprintf(stderr, "Bridge inference failed: %s\n", error);
                    return 3;
                }
                for (uint32_t i = 0; i < width / 4 * CLASSES; ++i) {
                    if (!isfinite(scores[i])) {
                        fprintf(stderr, "Nonfinite CTC result\n");
                        return 3;
                    }
                }
            }
            if (pass) printf("%u %.6f\n", base, elapsed);
            ++lines;
        }
        if (ferror(in) || !lines) return 2;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    int passes = atoi(argv[3]);
    if (passes < 1 || passes > 100) return 2;
    /* Load the runtime first, as in heocr_mobile.handwriting.MobileReader. */
    if (!dlopen("./libonnxruntime.so", RTLD_NOW | RTLD_GLOBAL)) {
        fprintf(stderr, "%s\n", dlerror());
        return 3;
    }
    void *bridge = dlopen("./libheocr_handwriting.so", RTLD_NOW);
    if (!bridge) {
        fprintf(stderr, "%s\n", dlerror());
        return 3;
    }
    OpenReader open_reader = (OpenReader)dlsym(bridge, "heocr_hw_open");
    RunReader run = (RunReader)dlsym(bridge, "heocr_hw_run");
    CloseReader close_reader = (CloseReader)dlsym(bridge, "heocr_hw_close");
    if (!open_reader || !run || !close_reader) return 3;
    char error[512] = {0};
    Reader *reader = open_reader(argv[1], error, sizeof error);
    if (!reader) {
        fprintf(stderr, "Cannot open reader: %s\n", error);
        return 3;
    }
    FILE *in = fopen(argv[2], "rb");
    int status = in ? bench(reader, run, in, passes) : 2;
    if (in) fclose(in);
    close_reader(reader);
    return status;
}
