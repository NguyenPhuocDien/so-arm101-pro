# Triển khai ở biên • thiết kế phép đo

[Seeed Mini J4012](https://wiki.seeedstudio.com/recomputer_mini_j401_getting_started/) ghi Orin NX 16GB, CPU 8 lõi Cortex-A78AE, Ampere 1024 CUDA cores, 32 Tensor Cores, LPDDR5 128 bit 102,4 GB/s. RAM dùng chung CPU và GPU. Bảng I/O khác nhau theo revision, đối chiếu đúng bo và topology USB. Hai camera 640×480 RGB8 30 Hz chưa nén cần 2×640×480×3×30 = 55,296 MB/s chưa kể overhead. MJPEG đổi lưu lượng lấy chi phí giải mã.

Desktop hợp kiểm lỗi và huấn luyện lặp. Cloud hữu ích khi thiếu VRAM nếu được phép chuyển dữ liệu. Trên Jetson ưu tiên inference. [JetPack](https://developer.nvidia.com/embedded/jetpack) cung cấp nền CUDA và TensorRT. Ghi BSP, phiên bản PyTorch, runtime, chế độ nguồn theo nvpmodel và nhiệt qua [tegrastats](https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/AT/JetsonLinuxDevelopmentTools/TegrastatsUtility.html). Chưa xác định giới hạn nhiệt và công suất của máy người dùng.

## Quy trình [PROPOSED]

* Đo PyTorch eager trên cùng batch 1. Xuất từng encoder sang ONNX, so sai số bằng ONNX Runtime rồi thử TensorRT FP16. Giữ phần scheduler hoặc tokenization ngoài graph nếu operator chưa hỗ trợ. Ghi compilation và warm-up riêng.
* INT8 cần dữ liệu hiệu chỉnh chứa các pha gắp hiếm. Pruning có cấu trúc chỉ có ích khi kernel thực sự giảm chi phí. Distillation có thể bỏ teacher lúc chạy. So cả đích kẹp, không chỉ sai số trung bình.
* ACT thử trước. Diffusion phải tính đủ lượt khử nhiễu. SmolVLA cần tính cả prefix và action expert. OpenVLA 7B ở 2 byte/tham số đã khoảng 14 GB thập phân chỉ cho trọng số. Chưa chứng minh đủ chỗ cho hệ thống. RepViT, detector và segmenter đo từng nhánh rồi đo chạy đồng thời. Depth Anything V2 làm teacher offline trước, RepViT-BTS đo thêm decoder ở đúng kích thước ảnh.
* Producer camera giữ ảnh mới nhất. Worker inference đóng dấu thời gian nguồn từng chunk. Consumer được giám sát hủy kết quả cũ, không xếp hàng vô hạn. Không giao bảo vệ cơ khí cho GPU.

Ghi capture, nhận, preprocess, GPU complete sau đồng bộ, postprocess, thời điểm quyết định và phản hồi nếu có. Tuổi lệnh = quyết định − capture. Đo nhịp quyết định bằng số khoảng chia thời gian, tách nhịp servo bên trong. Chạy lặp khi ổn nhiệt, giữ lần rớt và timeout trong mẫu số. [Mẫu CSV](benchmarks/schema.csv) chưa chứa số đo.
