#include "ort_probe.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {
using namespace probe;
constexpr size_t area = 48 * 320;
constexpr size_t cases = 20;
constexpr size_t classes = 6625;

std::vector<std::string> alphabet(Ort::Session &session, OrtAllocator *allocator) {
    auto keys = session.GetModelMetadata().LookupCustomMetadataMapAllocated("character", allocator);
    if (!keys) {
        throw std::runtime_error("missing character metadata");
    }
    std::istringstream lines(keys.get());
    std::vector<std::string> symbols{""}; // CTC blank
    for (std::string symbol; std::getline(lines, symbol);) {
        if (symbol.empty() || symbol.find_first_of("\r\t") != std::string::npos) {
            throw std::runtime_error("invalid character metadata");
        }
        symbols.push_back(symbol);
    }
    symbols.emplace_back(" ");
    if (symbols.size() != classes) {
        throw std::runtime_error("wrong alphabet size");
    }
    return symbols;
}

std::string decode(const Ort::Value &output, const std::vector<std::string> &symbols) {
    const auto info = output.GetTensorTypeAndShapeInfo();
    const auto shape = info.GetShape();
    if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT || shape.size() != 3 ||
        shape[0] != 1 || shape[1] <= 0 || shape[1] > 320 || shape[2] != classes) {
        throw std::runtime_error("invalid recognition output");
    }
    auto row = output.GetTensorData<float>();
    std::string text;
    double sum = 0;
    size_t previous = 0;
    size_t count = 0;
    for (int64_t t = 0; t < shape[1]; ++t, row += classes) {
        if (!std::all_of(row, row + classes, [](float p) { return p >= 0 && p <= 1; })) {
            throw std::runtime_error("invalid probability");
        }
        const auto id = static_cast<size_t>(std::max_element(row, row + classes) - row);
        if (id != 0 && id != previous) {
            text += symbols.at(id);
            sum += row[id];
            ++count;
        }
        previous = id;
    }
    std::ostringstream result;
    result << "\"raw\":" << std::quoted(text) << ",\"confidence\":";
    if (count) {
        result << std::setprecision(9) << sum / count;
    } else {
        result << "null";
    }
    return result.str();
}

void measure(const std::string &candidate) {
    if (Ort::GetVersionString() != "1.22.0") {
        throw std::runtime_error("expected ONNX Runtime 1.22.0");
    }
    const std::filesystem::path path(candidate + ".onnx");
    const auto size = std::filesystem::file_size(path);
    if (size != (candidate == "v3" ? 10690752 : 10857958)) {
        throw std::runtime_error("unexpected model size");
    }
    std::ifstream source("crops.bin", std::ios::binary);
    std::vector<unsigned char> crops(area * cases);
    if (!source.read(reinterpret_cast<char *>(crops.data()), crops.size()) ||
        source.peek() != EOF) {
        throw std::runtime_error("expected 20 grayscale 320x48 crops");
    }

    const auto start = Clock::now();
    Ort::Env env(ORT_LOGGING_LEVEL_FATAL, "ocr");
    env.DisableTelemetryEvents();
    Ort::SessionOptions options;
    options.SetIntraOpNumThreads(1).SetInterOpNumThreads(1);
    options.SetExecutionMode(ExecutionMode::ORT_SEQUENTIAL);
    options.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_ENABLE_ALL);
    Ort::Session session(env, path.c_str(), options);
    const auto init = elapsed(start);
    Ort::AllocatorWithDefaultOptions allocator;
    const auto symbols = alphabet(session, allocator);
    auto input = session.GetInputNameAllocated(0, allocator);
    auto output = session.GetOutputNameAllocated(0, allocator);
    const char *inputs[] = {input.get()};
    const char *outputs[] = {output.get()};
    auto cpu = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    std::vector<float> pixels(area * 3);
    constexpr std::array<int64_t, 4> shape{1, 3, 48, 320};
    auto tensor = Ort::Value::CreateTensor<float>(cpu, pixels.data(), pixels.size(), shape.data(),
                                                  shape.size());
    Ort::RunOptions run;
    const auto infer = [&](size_t index, int64_t &ns) {
        for (size_t i = 0; i < pixels.size(); ++i) {
            pixels[i] = crops.at(index * area + i % area) / 127.5F - 1;
        }
        const auto before = Clock::now();
        auto values = session.Run(run, inputs, &tensor, 1, outputs, 1);
        ns = elapsed(before);
        return decode(values.at(0), symbols);
    };

    int64_t ns = 0;
    const auto first = infer(0, ns);
    std::ostringstream report;
    report << "{\"target\":\"" << target << "\",\"runtime\":\"" << Ort::GetVersionString()
           << "\",\"candidate\":\"" << candidate << "\",\"model_bytes\":" << size
           << ",\"init_ns\":" << init << ",\"first_ns\":" << ns << ",\"warm\":[";
    for (size_t i = 0; i < cases; ++i) {
        const auto observation = infer(i, ns);
        if (i == 0 && observation != first) {
            throw std::runtime_error("unstable first observation");
        }
        report << (i ? "," : "") << "{\"ns\":" << ns << "," << observation << "}";
    }
    report << "],\"peak_bytes\":" << peak_bytes() << "}";
    run.SetTerminate();
    expect_error([&] { infer(0, ns); }, ORT_FAIL, "ignored cancellation");
    run.UnsetTerminate();
    if (infer(0, ns) != first) {
        throw std::runtime_error("recovery mismatch");
    }
    std::cout << report.str() << '\n';
}
} // namespace

int main(int argc, char **argv) {
    try {
        if (argc != 2 || (std::string(argv[1]) != "v3" && std::string(argv[1]) != "v4")) {
            throw std::runtime_error("expected v3 or v4");
        }
        measure(argv[1]);
    } catch (const std::exception &error) {
        std::cerr << "ocr-probe: " << error.what() << '\n';
        return 1;
    }
}
