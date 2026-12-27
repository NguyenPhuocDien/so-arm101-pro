# 33 · Dữ liệu có sẵn cho SO-101: dùng được gì, phải tự thu gì

Dành cho người thu dữ liệu và người train trong nhóm. Khảo sát ngày 27/12/2026, theo LeRobot 0.7.2 đang ghim. Cách thu, số lượt cần thu và lệnh train ở chương [32](32_HUAN_LUYEN_SO101_2026.md), không nhắc lại ở đây.

## Kết luận

1. **Không dataset công khai nào thay được dữ liệu của mình.** Các bộ gần giống nhất vẫn khác calib, vị trí camera, vật và nền.
2. **Để thử đường ống train ngay**, chọn [lerobot/svla_so101_pickplace](https://huggingface.co/datasets/lerobot/svla_so101_pickplace): 86 MB, đã ở v3.0, giấy phép Apache-2.0. Chỉ để thử phần mềm, **không chạy model đó trên tay thật** vì đơn vị khớp khác của mình.
3. **Để xem một bộ gần việc của mình nhất**, chọn [autbotix/so101_pick_place_red_cube](https://huggingface.co/datasets/autbotix/so101_pick_place_red_cube): tay thật, camera `front` và `wrist`, đơn vị độ, gắp khối đỏ bỏ vào bát.
4. **Học trước trên dữ liệu người khác có ích cho mô hình lớn (VLA), nhưng bằng chứng còn mỏng.** Chưa tìm thấy thí nghiệm nào trộn dữ liệu SO-100/101 của người khác vào ACT rồi đo trên tay của mình.
5. **Vẫn thu 50 rồi 100 lượt của mình và train ACT chỉ bằng dữ liệu đó.** Trộn thêm dữ liệu ngoài là thí nghiệm để sau, phải có mốc so sánh.

| Nhóm | Dataset | Giấy phép ghi trên thẻ | Dùng để |
|---|---|---|---|
| **A. Thử đường ống ngay** | lerobot/svla_so101_pickplace | Apache-2.0 | Thử đọc, train, lưu, chạy tiếp |
| | autbotix/so101_pick_place_red_cube | Apache-2.0 | Như trên, giống bố trí của mình nhất |
| | lerobot/so101_sim_blue_cube | Apache-2.0 | Như trên, dữ liệu mô phỏng |
| **B. Có thể train trước hoặc trộn** | RoboColosseum/so101-stack-cubes, so101-cube-drawer | Apache-2.0 | Ứng viên trộn đầu tiên, cùng tên camera và đơn vị |
| | armnet/armnetbench_v01_lerobot_so101 | Apache-2.0 | Chỉ lấy lượt đạt |
| | RebelDot/single_so101_cubes_extended | Apache-2.0 | Cần đổi fps và tên camera |
| | arash2060/so101-generalist-pretrain-v1 | Apache-2.0 | Train trước mô hình lớn, cần lọc |
| | community_dataset_v1, v2, v3 | Apache-2.0 | Train trước VLA, phải đổi hệ góc khớp |
| **C. Không dùng** | QianGroup/so101_* (trừ pick_place) | **Không có thẻ giấy phép** | Không có tuyên bố cho phép nào |
| | StyTJU/so101_pickbattery, droid_1.0.1, và các bộ ở bảng nhóm C | Xem dưới | |

**Quy ước:** *(đo)* là số tôi đọc từ `meta/info.json`, `meta/stats.json`, tệp dữ liệu hoặc khung hình. *(thẻ)* là lời của người đăng. *(suy)* là suy luận của tôi.

## Bẫy lớn nhất: cùng tên khớp nhưng khác đơn vị

Trạm của mình ghi độ cho 5 khớp và 0–100 cho kẹp. Đây cũng là mặc định của LeRobot 0.7.2 (`use_degrees: bool = True` trong `config_so_follower.py`). Dữ liệu trên mạng có ít nhất bốn kiểu:

| Kiểu | Cách nhận ra trong `stats.json` | Ví dụ (đo) |
|---|---|---|
| Độ, gốc 0 ở giữa hành trình (giống mình) | Có khớp vượt ±100 | autbotix: −106,2; RoboColosseum: −104,3; armnet: 155,4 |
| Chuẩn hóa −100..100 | Chạm đúng ±100,0 rồi dừng | svla_so101: `action` có −100,0 và 100,0; youliangtan: tương tự |
| Độ, hệ cũ trước [PR #777](https://github.com/huggingface/lerobot/pull/777) | `shoulder_lift` lên tới khoảng 190 | community v1 và v2: 13/16 bộ con lấy mẫu có mức cao nhất từ 187 đến 195 |
| Radian | Mọi khớp trong khoảng ±3 | gpudad, legalaspro, pepijn223 |

- Cột "nhận ra" là *(suy)* từ khoảng giá trị, vì `info.json` không ghi đơn vị. Một bộ đo bằng độ nhưng chỉ chuyển động hẹp sẽ trông giống bộ chuẩn hóa.
- Không đổi được −100..100 sang độ nếu thiếu file calib của người thu, vì tỉ lệ phụ thuộc hành trình từng khớp *(suy từ cách LeRobot chuẩn hóa)*.
- Hệ cũ đổi được bằng công thức trong [tài liệu tương thích ngược](https://huggingface.co/docs/lerobot/backwardcomp): `shoulder_lift = -(cũ - 90)` và `elbow_flex = cũ - 90`. Tài liệu MolmoAct2 của LeRobot cảnh báo: thiếu bước này tay có thể **đi sai hướng**.
- Cùng là độ vẫn chưa chắc cùng gốc 0. [shilpitha-03/so101_cube_in_box](https://huggingface.co/datasets/shilpitha-03/so101_cube_in_box) có `shoulder_lift` từ 0 đến 162 và `elbow_flex` từ −158 đến 0 *(đo)*, lệch hẳn các bộ khác.

## Nhóm A: thử đường ống ngay

Tất cả đều một tay, 6 khớp, 30 fps, ảnh 640×480, định dạng v3.0 *(đo)*.

| Dataset | Lượt / khung hình | Camera | Đơn vị *(suy)* | Thật hay mô phỏng | Việc | Dung lượng |
|---|---:|---|---|---|---|---:|
| [lerobot/svla_so101_pickplace](https://huggingface.co/datasets/lerobot/svla_so101_pickplace) | 50 / 11.939 | `up`, `side` (cả hai nhìn từ ngoài) | −100..100 | Thật | Gạch lego hồng vào hộp trong | 86 MB |
| [autbotix/so101_pick_place_red_cube](https://huggingface.co/datasets/autbotix/so101_pick_place_red_cube) | 48 / 23.515 | `front`, `wrist` | Độ | Thật | Khối đỏ (xúc xắc) vào bát | 474 MB |
| [lerobot/so101_sim_blue_cube](https://huggingface.co/datasets/lerobot/so101_sim_blue_cube) | 200 / 61.339 | `front`, `wrist` | Độ | Mô phỏng | Khối xanh vào hộp xanh lá | 671 MB |

- "Thật hay mô phỏng" là do tôi xem khung hình của lượt đầu; thẻ của ba bộ không nói rõ.
- svla_so101 khai `robot_type` là `so100_follower` dù tên là SO-101 *(đo)*.
- Muốn thử, đặt dataset vào `data/ready/` rồi chạy `check_batch` và `train_act` với `--steps` nhỏ. Bỏ qua `build_dataset`: bước này cần các cột `info.*` chỉ trạm mình ghi.
- **svla_so101 đã chạy thử** qua `check_batch` và `train_act` 30 bước (batch 4), lưu được model. Phép thử chỉ cho biết đường train đọc được bộ này. Hai bộ còn lại chưa train thử, mới phát lại được trên trang **Xem lại dữ liệu** (`/data`).
- Cũng nên biết: [TheSupremeDegen/so101-red-cube-to-white-container-v001](https://huggingface.co/datasets/TheSupremeDegen/so101-red-cube-to-white-container-v001) có đúng cảnh khối đỏ và hộp trắng, đơn vị độ, Apache-2.0, nhưng chỉ 20 lượt; camera kẹp tên là `mount`.

## Nhóm B: có thể train trước hoặc trộn

| Dataset | Số liệu *(đo, trừ khi ghi khác)* | Phải xử lý trước |
|---|---|---|
| [RoboColosseum/so101-stack-cubes](https://huggingface.co/datasets/RoboColosseum/so101-stack-cubes), [so101-cube-drawer](https://huggingface.co/datasets/RoboColosseum/so101-cube-drawer) | Mỗi bộ 100 lượt; 41.359 và 38.687 khung hình; `front` + `wrist` 640×480, 30 fps, v3.0, độ; tay thật (xem hình) | Ít nhất. Việc khác của mình: xếp chồng khối, bỏ khối vào ngăn kéo |
| [armnet/armnetbench_v01_lerobot_so101](https://huggingface.co/datasets/armnet/armnetbench_v01_lerobot_so101) | 2.499 lượt, 1.127.881 khung hình, 8 việc, 20 fps, `front`/`top` 1024×576, `wrist` 1280×720, v3.0, độ, 60,6 GB. Tay thật *(thẻ)* | **1.532 lượt là thất bại, 915 đạt** *(thẻ)*. Phải lọc theo nhãn, đổi 20 lên 30 fps, đổi cỡ ảnh |
| [RebelDot/single_so101_cubes_extended](https://huggingface.co/datasets/RebelDot/single_so101_cubes_extended) | 250 lượt, 108.765 khung hình, 25 fps, `top` + `wrist` 640×480, v3.0, độ; khối xanh vào xô; tay thật (xem hình) | Đổi fps và tên camera |
| [lerobot/svla_so100_pickplace](https://huggingface.co/datasets/lerobot/svla_so100_pickplace) | 50 lượt, 19.631 khung hình, 30 fps, `top` + `wrist`, v3.0, tay SO-100, Apache-2.0; khối vào hộp | Tên khớp là `main_*`. Góc khớp đã được đổi sang hệ mới ngày 16/07/2026 theo [lịch sử commit](https://huggingface.co/datasets/lerobot/svla_so100_pickplace/commits/main); bản tải trước ngày đó là hệ cũ |
| [youliangtan/so101-table-cleanup](https://huggingface.co/datasets/youliangtan/so101-table-cleanup) | 80 lượt, 47.513 khung hình, 30 fps, `front` + `wrist`, Apache-2.0; bút, băng dính, kéo vào ống | Định dạng v2.1, đơn vị −100..100 nên không trộn thẳng được |
| [1006labs/so101-table-clean-mujoco](https://huggingface.co/datasets/1006labs/so101-table-clean-mujoco) | 14.413 lượt, 2.043.077 khung hình, 30 fps, `front` + `wrist`, v2.1, 16 GB, Apache-2.0. Mô phỏng, đơn vị độ, do kịch bản tự chạy *(thẻ)* | Chuyển sang v3.0. Khoảng cách mô phỏng và thật chưa ai đo cho bộ này |
| [arash2060/so101-generalist-pretrain-v1](https://huggingface.co/datasets/arash2060/so101-generalist-pretrain-v1) | 13.969 lượt, 7.272.752 khung hình, 406 việc, v3.0, 182 GB. Gộp từ 156 bộ, có danh sách nguồn và giấy phép *(thẻ)* | Khoảng giá trị cho thấy phần lớn là −100..100, lẫn một ít giá trị tới −166,9 *(suy: lẫn đơn vị)*. Thẻ tự báo 304 lượt mô phỏng, 603 lượt hỏng video |
| [community_dataset_v1](https://huggingface.co/datasets/HuggingFaceVLA/community_dataset_v1) | Đọc đủ 128 `info.json` con: 11.132 lượt, 5.105.808 khung hình, toàn SO-100, 127 bộ 30 fps, v2.0/v2.1 | Hệ góc cũ. Camera bị đổi tên thành `image`, `image2` nên mất tên góc nhìn |
| [community_dataset_v2](https://huggingface.co/datasets/HuggingFaceVLA/community_dataset_v2) | Đọc 324 `info.json` con: 12.953 lượt. **Thẻ ghi 340 bộ, 6.325 lượt, không khớp** | Như v1, và fps từ 5 đến 30 |
| [community_dataset_v3](https://huggingface.co/datasets/HuggingFaceVLA/community_dataset_v3) | 791 bộ, 50.622 lượt, 46 loại robot, trong đó SO-100/101 là 575 bộ *(thẻ, chưa đếm lại)* | Lọc loại robot, đổi đơn vị từng bộ |

Ba kho community không có `info.json` ở gốc vì mỗi thư mục con là một dataset riêng. Giấy phép Apache-2.0 ghi ở kho gộp; tôi chưa đối chiếu giấy phép của từng bộ gốc.

[MolmoAct2-SO100_101-Dataset](https://huggingface.co/datasets/allenai/MolmoAct2-SO100_101-Dataset) (Apache-2.0) không chứa video. Đây là danh sách 1.220 bộ đã qua lọc kèm câu lệnh viết lại, dùng tốt để chọn nguồn. Dataset gốc trong danh sách vẫn giữ giấy phép riêng *(suy)*.

### Trộn không đơn giản

- LeRobot 0.7.2 không train được nhiều dataset cùng lúc: `datasets/factory.py` báo lỗi `MultiLeRobotDataset isn't supported for now`. Phải gộp thành một.
- Lệnh gộp đòi cùng fps, cùng `robot_type` và cùng danh sách cột (`datasets/aggregate.py`). Dữ liệu của mình có thêm cột `info.*`, nên không gộp thẳng được với bất kỳ bộ nào ở trên *(suy từ code)*.
- Gộp xong, số liệu chuẩn hóa được tính chung. Trộn hai đơn vị sẽ làm sai số liệu mà không báo lỗi *(suy)*.

## Nhóm C: không dùng

| Dataset | Lý do |
|---|---|
| [QianGroup/so101_sort_two_objects](https://huggingface.co/datasets/QianGroup/so101_sort_two_objects), [pen_into_cup](https://huggingface.co/datasets/QianGroup/so101_pen_into_cup), push_along_line, color_pen_sort, flip_cup | **Không có thẻ giấy phép, tức là chưa có tuyên bố cho phép dùng.** Hai bộ đã mở không theo định dạng LeRobot: ảnh JPG và số đọc motor thô. Ba lượt đầu của pen_into_cup có góc khớp rỗng *(đo)* |
| [QianGroup/so101_pick_place](https://huggingface.co/datasets/QianGroup/so101_pick_place) và [G3nadh/so101_pick_place](https://huggingface.co/datasets/G3nadh/so101_pick_place) | Có giấy phép MIT, nhưng cùng định dạng thô. Phần đầu của ba lượt đầu trùng nhau ở hai kho *(đo)*, nên coi là một bộ. Khung hình đầu cách nhau khoảng 50 ms, không phải 33 ms như 30 fps ghi trên thẻ |
| [StyTJU/so101_pickbattery](https://huggingface.co/datasets/StyTJU/so101_pickbattery) | Phải xin chủ kho duyệt mới tải được. Chỉ 10 lượt, v2.1 *(thẻ)*. Chưa đọc được dữ liệu |
| [lerobot/droid_1.0.1](https://huggingface.co/datasets/lerobot/droid_1.0.1) | Tay Franka 7 khớp, vector 8 số, radian, 15 fps, ảnh 320×180, 415 GB. Khác hẳn thân robot |
| [arete-robotics/egocentric-10k-robot-so101](https://huggingface.co/datasets/arete-robotics/egocentric-10k-robot-so101) | Hai tay SO-101 ảo suy ra từ video tay người. Quỹ đạo cấm dùng thương mại (CC BY-NC 4.0) *(thẻ)*; phải khai thông tin để tải |
| [gpudad/so101_pick_cube](https://huggingface.co/datasets/gpudad/so101_pick_cube), [pepijn223/odsc-so101-pick-place](https://huggingface.co/datasets/pepijn223/odsc-so101-pick-place) | Radian, cỡ ảnh khác; bộ gpudad còn khác thứ tự khớp. Bộ pepijn223 là mô phỏng *(thẻ)* |
| [HIKARU1002/so101_red_cube_50eps](https://huggingface.co/datasets/HIKARU1002/so101_red_cube_50eps_20261014_063453) | Tên ghi 50 lượt nhưng chỉ có 12; camera `front` là ảnh xám có chấm sáng, camera `wrist` thực ra nhìn từ ngoài *(đo, xem hình)* |

## Dữ liệu của người khác có làm tay mình giỏi hơn không?

| Bằng chứng | Kết quả | Giới hạn |
|---|---|---|
| [SmolVLA](https://arxiv.org/abs/2506.01844), so có và không train trước trên dữ liệu cộng đồng, đo trên SO-100 thật | Trung bình 78,3% so với 51,7%. Từng việc: gắp thả 75 so với **80**, xếp chồng 90 so với 40, phân loại 70 so với 35 | Riêng gắp thả thì không tốt hơn. Điểm có tính một phần. Không tìm thấy số lần thử. Do chính nhóm làm mô hình báo cáo |
| [MolmoAct2](https://arxiv.org/abs/2605.02881), train trên 38.059 lượt SO-100/101 đã lọc, chạy thẳng trên SO-100 ở cảnh lạ | Trung bình 56,7%; pi0 train trên cùng dữ liệu 45,3%; SmolVLA 2,3% | 15 lần mỗi việc, điểm có tính một phần, tay SO-100. "Khối vào hộp" chỉ 33,3%. Không có nhánh bỏ dữ liệu cộng đồng, nên không tách được công của dữ liệu |
| [ArmnetBench](https://arxiv.org/abs/2607.24481), 50 lượt mỗi việc, tay SO-101 thật | ACT học từ đầu 19,2%; SmolVLA đã train trước 15,0%; pi0.5 47,6% | Hai mô hình khác nhau nhiều thứ, không phải phép so về dữ liệu. Cho thấy train trước không bảo đảm thắng |
| [Praxis-1](https://arxiv.org/abs/2612.04352), train trên khoảng 1.070 giờ SO-100/101 | Có video chạy tay SO-101 thật | Bài ghi rõ đó là cảnh quay minh họa, **không chấm điểm** |
| [TUCO](https://arxiv.org/abs/2610.05407), trộn mô phỏng với 10 lượt thật, tay Franka | Chỉ thật 16,7%; trộn tất cả 25,8%; trộn có chọn lọc 85,8% | 40 lần mỗi việc. Khác robot, và nguồn trộn là mô phỏng. Ở phép thử giữa hai trình mô phỏng, bài gặp một việc mà trộn tất cả gây hại |

**Đọc bảng này thế nào:**

- Có ích rõ nhất là khi *mô hình lớn* học trước trên hàng chục nghìn lượt rồi học tiếp trên dữ liệu của mình. Cách rẻ nhất để hưởng lợi là dùng trọng số có sẵn, không phải tự tải hàng trăm GB. Các mô hình này không train được trên laptop 6 GB, xem chương [32](32_HUAN_LUYEN_SO101_2026.md).
- Với ACT, tôi không tìm thấy số liệu nào, tốt hay xấu. Không tìm thấy không có nghĩa là không có.
- Chọn dữ liệu quan trọng hơn gom nhiều: MolmoAct2 loại 438 trên 1.660 bộ vì chất lượng, và TUCO cho thấy chọn lọc hơn hẳn trộn hết.

## Những gì phải tự thu

| Phải tự thu | Vì sao dữ liệu ngoài không thay được |
|---|---|
| 50 rồi 100 lượt "khối đỏ vào hộp trắng" bằng tay của mình | Góc khớp gắn với calib của từng tay. Cùng một con số, hai tay có thể ở hai tư thế khác nhau |
| Hình từ đúng `front` và `wrist` ở vị trí đã khóa | ACT học thẳng từ ảnh. Trong các bộ đã xem, `front` có khi nhìn từ trước, từ sau tay, hoặc là ảnh xám. Tên giống nhau không có nghĩa góc nhìn giống nhau |
| Khối, hộp, bàn và đèn thật của xưởng | Không bộ nào có cảnh này |
| Độ trễ giữa lệnh và Follower | Phụ thuộc điện áp, tải và phần mềm điều khiển của mình *(suy)* |
| Lượt thử để chấm điểm, ít nhất 20 lần mỗi mô hình | Điểm trên tay người khác không cho biết điểm trên tay mình |
| Lượt sửa lỗi ở chỗ mô hình hay hỏng | Lỗi phụ thuộc bố trí của mình |

**Thứ tự đề xuất:**

1. Thu 50 lượt, train ACT chỉ bằng dữ liệu của mình, chấm 20 lần. Đây là mốc.
2. Nếu còn thời gian, thử thêm một nhánh có trộn RoboColosseum hoặc autbotix. Giữ nguyên dữ liệu của mình, chấm ở cùng các vị trí. Chỉ giữ cách trộn nếu nó thắng mốc rõ ràng.

## Chưa kiểm chứng

- Mới train thử svla_so101_pickplace 30 bước. Chưa train thử bộ nào khác, chưa train bộ nào tới nơi.
- Chỉ xem hai thời điểm ở đầu video của 11 bộ, nên chưa đánh giá được chất lượng từng lượt.
- Đơn vị khớp là suy ra từ khoảng giá trị. Riêng community v1/v2 chỉ lấy mẫu 16 bộ con; v3 chưa lấy mẫu.
- Giấy phép là thẻ do người đăng tự khai. Chưa kiểm tra họ có quyền với mọi hình trong video hay không.
- Hugging Face có rất nhiều bộ `so101`; tôi chỉ xét các bộ được tải nhiều và các bộ khớp từ khóa khối, hộp, gắp thả. Có thể còn bộ phù hợp hơn.
- Số lượt tải và nội dung kho có thể đổi. Khi dùng thật, ghi lại mã commit của dataset.
