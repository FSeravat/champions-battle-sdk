#include <opencv2/core.hpp>
#include <opencv2/imgproc.hpp>

#include <array>
#include <cstdio>
#include <stdexcept>

#if defined(_WIN32) && (!defined(_M_X64) || !defined(_DLL))
#error Expected x64 and the dynamic MSVC runtime
#endif

namespace {
void check(bool condition, const char *message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void expectRejected(const cv::Mat &input, int code, const char *name) {
    cv::Mat output;
    try {
        cv::cvtColor(input, output, cv::COLOR_BGR2GRAY);
    } catch (const cv::Exception &error) {
        check(error.code == code && output.empty(), name);
        std::printf("%s rejected (%d)\n", name, code);
        return;
    }
    throw std::runtime_error(name);
}

void checkPixels() {
    // Two rows of BGR with a sentinel byte after each row.
    std::array<unsigned char, 14> pixels{0, 0, 255, 0, 255, 0, 42, 255, 0, 0, 255, 255, 255, 43};
    const auto original = pixels;
    const cv::Mat frame(2, 2, CV_8UC3, pixels.data(), 7);
    cv::Mat gray;
    cv::cvtColor(frame, gray, cv::COLOR_BGR2GRAY);
    const cv::Mat expected = (cv::Mat_<unsigned char>(2, 2) << 76, 150, 29, 255);
    check(cv::norm(gray, expected, cv::NORM_INF) == 0, "BGR conversion or stride");

    const auto column = gray(cv::Rect(1, 0, 1, 2));
    cv::Mat enlarged;
    cv::resize(column, enlarged, {2, 2}, 0, 0, cv::INTER_NEAREST);
    cv::Mat mask;
    cv::threshold(enlarged, mask, 150, 255, cv::THRESH_BINARY);
    const cv::Mat binary = (cv::Mat_<unsigned char>(2, 2) << 0, 0, 255, 255);
    check(cv::norm(mask, binary, cv::NORM_INF) == 0, "ROI, resize or threshold boundary");

    cv::Mat scores;
    cv::matchTemplate(gray, column, scores, cv::TM_SQDIFF);
    check(scores.rows == 1 && scores.cols == 2 && scores.at<float>(0, 0) > 1 &&
              scores.at<float>(0, 1) < 0.1F,
          "template location");
    check(pixels == original, "borrowed input modified");
}
} // namespace

int main() {
    try {
        cv::setNumThreads(1);
        check(cv::getNumThreads() == 1, "worker limit");
        checkPixels();
        expectRejected({}, cv::Error::StsAssert, "empty");
        expectRejected(cv::Mat::zeros(1, 1, CV_8UC1), cv::Error::BadNumChannels, "channels");
        checkPixels();
        std::puts("OpenCV " CV_VERSION " pixel and recovery checks passed");
        return 0;
    } catch (const std::exception &error) {
        std::fprintf(stderr, "probe failed: %s\n", error.what());
        return 1;
    }
}
