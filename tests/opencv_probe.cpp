#include <opencv2/imgproc.hpp>

#include <iostream>
#include <string>

namespace {

bool reject_oversized_template(int image_rows, int image_cols, int template_rows,
                               int template_cols) {
    return template_rows > image_rows || template_cols > image_cols || image_rows < 1 ||
           image_cols < 1;
}

int observe_opencv_oversized() {
    cv::Mat image(2, 2, CV_8UC3, cv::Scalar(1, 2, 3));
    cv::Mat templ(8, 8, CV_8UC3, cv::Scalar(1, 2, 3));
    cv::Mat scores;
    try {
        cv::matchTemplate(image, templ, scores, cv::TM_SQDIFF);
    } catch (const cv::Exception &) {
        std::cout << "opencv-oversized threw\n";
        return 0;
    }
    std::cout << "opencv-oversized no-throw " << scores.cols << "x" << scores.rows << "\n";
    return 0;
}

} // namespace

int main(int argc, char **argv) {
    if (argc > 1 && std::string(argv[1]) == "--observe-opencv-oversized") {
        return observe_opencv_oversized();
    }
    cv::setNumThreads(1);
    cv::Mat empty;
    if (!empty.empty() || !reject_oversized_template(2, 2, 8, 8) ||
        reject_oversized_template(8, 8, 2, 2)) {
        return 2;
    }
    try {
        cv::Mat ignored;
        cv::cvtColor(empty, ignored, cv::COLOR_BGR2RGB);
        return 3;
    } catch (const cv::Exception &) {
    }

    cv::Mat bgr(8, 8, CV_8UC3, cv::Scalar(10, 20, 30));
    cv::Mat rgb;
    cv::Mat rgba;
    cv::Mat yuv;
    cv::cvtColor(bgr, rgb, cv::COLOR_BGR2RGB);
    cv::cvtColor(bgr, rgba, cv::COLOR_BGR2RGBA);
    cv::cvtColor(bgr, yuv, cv::COLOR_BGR2YUV);
    cv::Mat yuv_bgr;
    cv::cvtColor(yuv, yuv_bgr, cv::COLOR_YUV2BGR);
    if (rgb.at<cv::Vec3b>(0, 0) != cv::Vec3b(30, 20, 10) || rgba.channels() != 4 ||
        yuv_bgr.channels() != 3) {
        return 4;
    }

    cv::Mat templ(2, 2, CV_8UC3, cv::Scalar(10, 20, 30));
    cv::Mat scores;
    cv::matchTemplate(bgr, templ, scores, cv::TM_SQDIFF);
    double min_score = 1;
    cv::minMaxLoc(scores, &min_score, nullptr);
    cv::Mat resized;
    cv::resize(bgr, resized, cv::Size(4, 4), 0, 0, cv::INTER_LINEAR);
    if (scores.empty() || min_score != 0.0 || resized.rows != 4 || resized.cols != 4) {
        return 5;
    }
    std::cout << "opencv-probe ok rgb=" << int(rgb.at<cv::Vec3b>(0, 0)[0]) << " match=" << min_score
              << " threads=" << cv::getNumThreads() << "\n";
    return 0;
}
