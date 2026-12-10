/* A narrow ABI for a single CPU handwriting session per Android process. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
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

Reader *heocr_hw_open(const char *path, char *error, size_t size) {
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
        || failed(api, api->SetIntraOpNumThreads(options, 1), error, size)
        || failed(api, api->SetInterOpNumThreads(options, 1), error, size)
        || failed(api, api->SetSessionGraphOptimizationLevel(options, ORT_DISABLE_ALL), error, size)
        || failed(api, api->CreateSession(reader->env, path, options, &reader->session), error, size)
        || failed(api, api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &reader->memory), error, size);
    if (options) api->ReleaseSessionOptions(options);
    if (bad) {
        heocr_hw_close(reader);
        return NULL;
    }
    return reader;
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
