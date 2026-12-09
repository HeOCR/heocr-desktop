// Load each .ort model with the reduced onnxruntime; run the handwriting model on a 64x512 and a 64x1024 line.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "onnxruntime_c_api.h"
static const OrtApi* g;
static int check(OrtStatus* s, const char* what) {
  if (!s) return 0;
  fprintf(stderr, "%s: %s\n", what, g->GetErrorMessage(s)); g->ReleaseStatus(s); return 1;
}
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
int main(int argc, char** argv) {
  g = OrtGetApiBase()->GetApi(ORT_API_VERSION);
  OrtEnv* env; if (check(g->CreateEnv(ORT_LOGGING_LEVEL_WARNING, "probe", &env), "env")) return 2;
  int bad = 0;
  for (int i = 1; i < argc; i++) {
    OrtSessionOptions* o; g->CreateSessionOptions(&o); g->SetIntraOpNumThreads(o, 1);
    OrtSession* s; double t0 = now();
    if (check(g->CreateSession(env, argv[i], o, &s), argv[i])) { bad++; continue; }
    printf("loaded %s in %.2f s\n", argv[i], now() - t0);
    if (strstr(argv[i], "handwriting")) {
      OrtMemoryInfo* mi; g->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &mi);
      for (int w = 512; w <= 1024; w *= 2) {
        int64_t shape[4] = {1, 1, 64, w}; size_t n = 64 * (size_t)w; float* x = malloc(n * sizeof(float));
        for (size_t k = 0; k < n; k++) x[k] = (float)(k % 255) / 255.0f;
        OrtValue* in; check(g->CreateTensorWithDataAsOrtValue(mi, x, n * sizeof(float), shape, 4, ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &in), "tensor");
        const char* inn[] = {"pixels"}; OrtAllocator* al; g->GetAllocatorWithDefaultOptions(&al);
        char* outn; g->SessionGetOutputName(s, 0, al, &outn); const char* outs[] = {outn};
        double best = 1e9;
        for (int r = 0; r < 6; r++) {
          OrtValue* out = NULL; double a = now();
          if (check(g->Run(s, NULL, inn, (const OrtValue* const*)&in, 1, outs, 1, &out), "run")) { bad++; break; }
          double d = now() - a; if (r && d < best) best = d; g->ReleaseValue(out);
        }
        printf("handwriting 64x%d best-of-5 1-thread %.3f s\n", w, best);
        g->ReleaseValue(in); free(x);
      }
    }
    g->ReleaseSession(s); g->ReleaseSessionOptions(o);
  }
  printf(bad ? "PROBE-FAIL %d\n" : "PROBE-OK\n", bad);
  return bad != 0;
}
