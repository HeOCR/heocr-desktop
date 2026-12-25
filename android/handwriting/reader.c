/* A narrow ABI for small CPU ONNX Runtime sessions in a mobile process (handwriting reader, scan-table detector). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include "onnxruntime_c_api.h"

typedef struct {
    const OrtApi *api;
    OrtEnv *env;
    OrtSession *session;
    OrtMemoryInfo *memory;
} Reader;

static int failed(const OrtApi *api, OrtStatus *status, char *error, size_t size) {
    if (!status) return 0;
    if (size) snprintf(error, size, "%s", api->GetErrorMessage(status));
    api->ReleaseStatus(status);
    return 1;
}

void heocr_hw_close(Reader *reader) {
    if (!reader) return;
    const OrtApi *api = reader->api;
    if (reader->memory) api->ReleaseMemoryInfo(reader->memory);
    if (reader->session) api->ReleaseSession(reader->session);
    if (reader->env) api->ReleaseEnv(reader->env);
    free(reader);
}

static Reader *open_session(const char *path, int threads, char *error, size_t size) {
    const OrtApi *api = OrtGetApiBase()->GetApi(ORT_API_VERSION);
    if (!api) {
        if (size) snprintf(error, size, "Unsupported ONNX Runtime ABI");
        return NULL;
    }
    Reader *reader = calloc(1, sizeof(*reader));
    if (!reader) return NULL;
    reader->api = api;
    OrtSessionOptions *options = NULL;
    int bad = failed(api, api->CreateEnv(ORT_LOGGING_LEVEL_ERROR, "heocr-handwriting", &reader->env), error, size)
        || failed(api, api->CreateSessionOptions(&options), error, size)
        || failed(api, api->SetIntraOpNumThreads(options, threads), error, size)
        || failed(api, api->AddSessionConfigEntry(options, "session.intra_op.allow_spinning", "0"), error, size)
        || failed(api, api->SetInterOpNumThreads(options, 1), error, size)
        || failed(api, api->SetSessionGraphOptimizationLevel(options, ORT_DISABLE_ALL), error, size)
        /* No arena: it keeps the largest page's and every new line width's memory until the session closes. */
        || failed(api, api->DisableCpuMemArena(options), error, size)
        || failed(api, api->CreateSession(reader->env, path, options, &reader->session), error, size)
        || failed(api, api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &reader->memory), error, size);
    if (options) api->ReleaseSessionOptions(options);
    if (bad) {
        heocr_hw_close(reader);
        return NULL;
    }
    return reader;
}

/* One thread: the line readers' scores, and so now and then a letter, change with the number of threads. */
Reader *heocr_hw_open(const char *path, char *error, size_t size) {
    return open_session(path, 1, error, size);
}

/* For a network whose output is the same with any number of threads (the page segmenter): half the phone's cores, at most four. */
Reader *heocr_ort_open_threaded(const char *path, char *error, size_t size) {
    long half = sysconf(_SC_NPROCESSORS_CONF) / 2;
    return open_session(path, half < 1 ? 1 : half > 4 ? 4 : (int)half, error, size);
}

int heocr_hw_run(Reader *reader, float *pixels, int width, float *scores, char *error, size_t size) {
    if (!reader || width < 4 || width > 2048) return 1;
    const OrtApi *api = reader->api;
    const int64_t input_shape[] = {1, 1, 64, width};
    const int64_t output_shape[] = {1, width / 4, 55};
    const char *input_names[] = {"pixels"};
    const char *output_names[] = {"logprobs"};
    OrtValue *input = NULL;
    OrtValue *output = NULL;
    int bad = failed(api, api->CreateTensorWithDataAsOrtValue(reader->memory, pixels,
                    64 * (size_t)width * sizeof(float), input_shape, 4,
                    ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &input), error, size)
        || failed(api, api->CreateTensorWithDataAsOrtValue(reader->memory, scores,
                    55 * (size_t)(width / 4) * sizeof(float), output_shape, 3,
                    ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &output), error, size);
    if (!bad) {
        const OrtValue *inputs[] = {input};
        bad = failed(api, api->Run(reader->session, NULL, input_names, inputs, 1, output_names, 1, &output), error, size);
    }
    if (input) api->ReleaseValue(input);
    if (output) api->ReleaseValue(output);
    return bad;
}

#define HEOCR_MAX_TENSORS 4
#define HEOCR_MAX_RANK 4
#define HEOCR_MAX_ELEMENTS (64 * 1024 * 1024)

static size_t elements(const int64_t *shape, int rank) {
    size_t count = 1;
    for (int i = 0; i < rank; i++) {
        if (shape[i] < 1 || shape[i] > HEOCR_MAX_ELEMENTS || count > HEOCR_MAX_ELEMENTS / (size_t)shape[i]) return 0;
        count *= (size_t)shape[i];
    }
    return count;
}

/* Run float32 tensors through a session opened with heocr_hw_open or heocr_ort_open_threaded. The caller owns every buffer and gives each
   output's shape. Shapes are packed one after another; ranks give each tensor's share. */
int heocr_ort_run(Reader *reader, int n_in, const char **in_names, float **in_data, const int64_t *in_shapes,
                  const int *in_ranks, int n_out, const char **out_names, float **out_data,
                  const int64_t *out_shapes, const int *out_ranks, char *error, size_t size) {
    if (!reader || n_in < 1 || n_in > HEOCR_MAX_TENSORS || n_out < 1 || n_out > HEOCR_MAX_TENSORS) return 1;
    const OrtApi *api = reader->api;
    OrtValue *inputs[HEOCR_MAX_TENSORS] = {0};
    OrtValue *outputs[HEOCR_MAX_TENSORS] = {0};
    int bad = 0;
    const int64_t *shape = in_shapes;
    for (int i = 0; i < n_in && !bad; i++) {
        size_t count = in_ranks[i] >= 1 && in_ranks[i] <= HEOCR_MAX_RANK ? elements(shape, in_ranks[i]) : 0;
        bad = !count || failed(api, api->CreateTensorWithDataAsOrtValue(reader->memory, in_data[i],
                  count * sizeof(float), shape, in_ranks[i], ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &inputs[i]),
                  error, size);
        shape += in_ranks[i] > 0 ? in_ranks[i] : 0;
    }
    shape = out_shapes;
    for (int i = 0; i < n_out && !bad; i++) {
        size_t count = out_ranks[i] >= 1 && out_ranks[i] <= HEOCR_MAX_RANK ? elements(shape, out_ranks[i]) : 0;
        bad = !count || failed(api, api->CreateTensorWithDataAsOrtValue(reader->memory, out_data[i],
                  count * sizeof(float), shape, out_ranks[i], ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &outputs[i]),
                  error, size);
        shape += out_ranks[i] > 0 ? out_ranks[i] : 0;
    }
    if (!bad) {
        bad = failed(api, api->Run(reader->session, NULL, in_names, (const OrtValue *const *)inputs, (size_t)n_in,
                                   out_names, (size_t)n_out, outputs), error, size);
    } else if (size && !error[0]) {
        snprintf(error, size, "Invalid tensor shape");
    }
    for (int i = 0; i < HEOCR_MAX_TENSORS; i++) {
        if (inputs[i]) api->ReleaseValue(inputs[i]);
        if (outputs[i]) api->ReleaseValue(outputs[i]);
    }
    return bad;
}
