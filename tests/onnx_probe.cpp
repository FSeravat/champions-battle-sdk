#include "fixture.hpp"
#include "ort_probe.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
using namespace probe;
using Pixels = std::array<float, std::size_t{32} * 128>;
using Shape = std::array<int64_t, 4>;

void measure() {
    if (Ort::GetVersionString() != "1.22.0") {
        throw std::runtime_error("expected ONNX Runtime 1.22.0");
    }
    Pixels pixels{};
    for (size_t i = 0; i < pixels.size(); ++i) {
        pixels[i] = static_cast<float>((i % 128 / 4 + i / 128 / 8) % 2);
    }

    const auto start = Clock::now();
    Ort::Env env(ORT_LOGGING_LEVEL_FATAL, "probe");
    env.DisableTelemetryEvents();
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(1).SetInterOpNumThreads(1);
    options.SetExecutionMode(ExecutionMode::ORT_SEQUENTIAL);
    options.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_DISABLE_ALL);
    Ort::Session session(env, model, sizeof(model), options);
    const auto init = elapsed(start);

    auto cpu = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    const auto tensor = [&](const Shape &shape) {
        return Ort::Value::CreateTensor<float>(cpu, pixels.data(), pixels.size(), shape.data(),
                                               shape.size());
    };
    const auto image = tensor({1, 1, 32, 128});
    Ort::RunOptions run;
    const char *inputs[] = {"image"};
    const char *outputs[] = {"probabilities"};
    std::array<float, 3> result{};
    const auto infer = [&](const Ort::Value &input) {
        const auto before = Clock::now();
        auto values = session.Run(run, inputs, &input, 1, outputs, 1);
        const auto ns = elapsed(before);
        const auto info = values.at(0).GetTensorTypeAndShapeInfo();
        if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT ||
            info.GetShape() != std::vector<int64_t>{1, 3}) {
            throw std::runtime_error("unexpected output type or shape");
        }
        std::copy_n(values.front().GetTensorData<float>(), result.size(), result.begin());
        for (size_t i = 0; i < result.size(); ++i) {
            if (!std::isfinite(result[i]) || std::abs(result[i] - expected[i]) > 1e-5) {
                throw std::runtime_error("reference mismatch");
            }
        }
        return ns;
    };

    const auto first = infer(image);
    std::array<int64_t, 50> samples{};
    for (auto &sample : samples) {
        sample = infer(image);
    }
    const auto peak = peak_bytes();

    // Exercise errors after sampling, then prove that the original session can run again.
    expect_error([&] { Ort::Session bad(env, model, 1, options); }, ORT_INVALID_PROTOBUF,
                 "accepted truncated model");
    expect_error([&] { infer(tensor({1, 1, 0, 128})); }, ORT_INVALID_ARGUMENT,
                 "accepted empty input");
    expect_error([&] { infer(tensor({1, 1, 128, 32})); }, ORT_INVALID_ARGUMENT,
                 "accepted transposed input");
    expect_error([&] { infer(tensor({1, 1, 32, 129})); }, ORT_INVALID_ARGUMENT,
                 "accepted undersized buffer");
    run.SetTerminate();
    expect_error([&] { infer(image); }, ORT_FAIL, "ignored cancellation");
    run.UnsetTerminate();
    infer(image);

    std::cout << std::setprecision(9) << "{\"target\":\"" << target << "\",\"runtime\":\""
              << Ort::GetVersionString() << "\",\"model_sha256\":\"" << model_sha256
              << "\",\"model_bytes\":" << sizeof(model) << ",\"init_ns\":" << init
              << ",\"first_ns\":" << first << ",\"peak_bytes\":" << peak << ",\"output\":["
              << result[0] << ',' << result[1] << ',' << result[2] << "],\"warm_ns\":[";
    for (size_t i = 0; i < samples.size(); ++i) {
        std::cout << (i ? "," : "") << samples[i];
    }
    std::cout << "]}\n";
}
} // namespace

int main() {
    try {
        measure();
    } catch (const std::exception &error) {
        std::cerr << "onnx-probe: " << error.what() << '\n';
        return 1;
    }
}
