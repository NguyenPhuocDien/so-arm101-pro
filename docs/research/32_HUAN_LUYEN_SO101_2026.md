# 32 · Huấn luyện SO-ARM101 Pro: nên làm gì trước, thu bao nhiêu, chạy trên máy nào

Dành cho người thu dữ liệu và người train trong nhóm. Cập nhật 27/12/2026, theo LeRobot 0.7.2 đang ghim trong dự án. Lý thuyết từng mô hình ở chương [13](13_ACT_DEEP_DIVE.md), [14](14_DIFFUSION_POLICY_DEEP_DIVE.md), [15](15_VLA_DEEP_DIVE.md).

## Kết luận

1. **Bắt đầu bằng ACT, một việc gắp thả đơn giản, 100 lượt đạt.** Trong phép đo lớn nhất trên SO-101, ACT đạt 18/40 với 50 lượt và 37/40 với 100 lượt [1].
2. **Bấm thu rồi cho tay chạy ngay.** Đoạn đứng yên ở đầu lượt có thể làm mô hình không chịu khởi động.
3. **Train ACT trên máy thuê nếu cần kết quả trong ngày.** Laptop RTX 3060 6 GB train được nhưng mất khoảng 14–33 giờ cho 100.000 bước. A10G mất 4,6 giờ [1].
4. **Chọn mô hình bằng số lần làm được trên tay thật**, ít nhất 20 lần mỗi mô hình. Loss không cho biết mô hình nào gắp tốt hơn.
5. **Chỉ chuyển sang pi0.5 khi ACT không đủ**: ít dữ liệu, hoặc việc cần hiểu câu lệnh. Mô hình này cần GPU thuê.

## Thu bao nhiêu lượt

Bài [1] thử cùng một việc (gắp bóng, thả vào chỗ định sẵn), camera `front` và `wrist` 640×480 ở 30 fps, giống bố trí của trạm mình. Số lần thành công:

| Số lượt mẫu | ACT | pi0.5 (train phần hành động) | SmolVLA | Diffusion, đã cắt đoạn đứng yên |
|---:|---:|---:|---:|---:|
| 12 | 1/40 | 16/40 | 2/40 | 0/20 |
| 25 | 11/40 | 28/40 | 4/40 | 6/20 |
| 50 | 18/40 | 27/40 | 21/40 | 25/50 |
| 100 | **37/40** | 30/40 | 14/40 | 6/30 |
| 200 | 35/40 | 29/40 | 15/40 | 12/30 |

- Mỗi ô 40 lần vẫn có sai số khoảng ±15 điểm phần trăm. Đừng đọc 37/40 và 35/40 là "200 lượt kém hơn".
- Bài này chỉ có một việc, một tay, một người chạy, và vật luôn nằm trong vùng đã thu mẫu. Chưa ai biết con số khi đặt vật ra ngoài vùng đó.
- Việc khó hơn thì ACT giảm mạnh. Bài [2] dùng 100 lượt mỗi việc, thử 20 lần: chuyển bút 75%, phân loại màu 0%, đóng gói 10%, cắm bút 50%. Trung bình pi0.5 đạt 56%, ACT 34%, SmolVLA 33%.

**Đề xuất cho nhóm:** thu 50 lượt, train và thử. Nếu tay đã tới gần vật nhưng gắp trượt, thu tiếp tới 100. Nếu tay đi sai hướng ngay từ đầu, kiểm tra camera và calib trước khi thu thêm.

## Cách thu để dữ liệu dùng được

| Việc cần làm | Vì sao |
|---|---|
| Đặt Follower ở tư thế đầu, bấm `Space`, đi ngay | Diffusion thành công 3/110 khi giữ đoạn đứng yên và 49/150 khi cắt đi [1]. SmolVLA không khởi động ở 94/200 lần. ACT không bị lỗi này (0/300) |
| Chia đều vị trí vật, ví dụ 10 vị trí × 10 lượt | Hướng dẫn SmolVLA của LeRobot khuyên lặp lại từng vị trí; 25 lượt là không đủ [3] |
| Cố định camera, đèn và tư thế đầu từ lúc thu tới lúc chạy | Mô hình học từ ảnh. Camera bị xê dịch là thành dữ liệu khác |
| Gắp cùng một kiểu, chậm vừa phải, không ngập ngừng | Hỏng do gắp không chắc và lặp lại động tác là lỗi hay gặp nhất [2] |
| Không mở cửa sổ xem trực tiếp của LeRobot khi thu | Một nhóm dùng SO-ARM101 Pro ghi nhận tốc độ thu tụt còn 9,8 Hz [4] |

Trạm thu đã tự chặn hoặc đánh dấu các lượt lỡ nhịp, quá ngắn, ảnh quá tối, khác calib, và lượt mà video bị mất khung hình. `check_dataset` báo lượt đứng yên quá 2 giây ở đầu hoặc cuối.

## Chọn máy để train

Đo trên laptop này (RTX 3060 6 GB, ACT mặc định 51,6 triệu tham số, hai ảnh 640×480, dữ liệu ngẫu nhiên đã nằm sẵn trên GPU):

| Batch | Bộ nhớ GPU của ACT | Thời gian mỗi bước | Ước tính 100.000 bước |
|---:|---:|---:|---:|
| 4 | 3,1 GB | 0,31 s | khoảng 9 giờ |
| 8 | 4,1 GB | 0,67–1,2 s | 19–33 giờ |

- GPU nóng 84–86 °C và tự giảm xung trong lúc đo, nên thời gian dao động nhiều. Train thật còn phải đọc video, nên có thể lâu hơn.
- Đo lại ngày 27/12/2026 bằng đúng đường train của trạm, trên dữ liệu thu mô phỏng: batch 8 mất trung bình 0,50 s mỗi bước trong 500 bước, tức khoảng 14 giờ cho 100.000 bước nếu giữ được tốc độ. GPU lên 86–87 °C và tự giảm xung; một lần chạy khác chậm tới 0,8–1,0 s. Vì vậy khoảng 14–33 giờ là hợp lý hơn một con số.
- Mỗi checkpoint nặng khoảng 620 MB, 10 checkpoint mặc định cần khoảng 6,2 GB.
- LeRobot giữ lại 10% lượt **cuối** để đo loss. Thu dồn từng vị trí thì phần giữ lại chỉ có vị trí cuối, nên hãy thu theo vị trí trạm gợi ý.
- Windows và các chương trình khác đã chiếm khoảng 1,6 GB. Batch 8 gần đầy 6 GB, vì vậy đóng trình duyệt và game trước khi train.
- Batch 4 với cùng số bước chỉ xem một nửa lượng dữ liệu. Chưa có phép đo nào cho thấy kết quả sẽ ngang batch 8.
- Đã thử mixed precision ở batch 8: `fp16` nhanh hơn chưa tới 5%, `bf16` chậm gần gấp đôi. Giữ mặc định.

| Mô hình | Bộ nhớ GPU cần [3] | Máy và thời gian trong [1] | Laptop 6 GB |
|---|---:|---|---|
| ACT | 2–6 GB | A10G, 4,6 giờ | Được, nhưng chậm |
| Diffusion | 8–14 GB | A10G, 13,4 giờ | Không |
| SmolVLA | 10–16 GB | A100, 2,7 giờ | Không |
| pi0.5 | 24–40 GB | A100 80 GB, 10,6 giờ | Không |

## Lệnh train

Từ trang **Huấn luyện** của trạm thu (`/train`) thì không cần gõ các lệnh này.

Train trên laptop, đúng công thức ACT mà bài [1] dùng (100.000 bước, batch 8, cấu hình mặc định):

```powershell
.\.venv-ai\Scripts\python.exe -m so101_data.train_act TEN_DATASET
```

Lệnh này giữ lại 10% số lượt để đo loss. Có 100 lượt thì mô hình chỉ học từ 90 lượt.

Máy tắt giữa chừng thì chạy tiếp từ checkpoint gần nhất (lưu mỗi 10.000 bước):

```powershell
.\.venv-ai\Scripts\python.exe -m lerobot.scripts.lerobot_train --config_path=THU_MUC_MODEL\checkpoints\last\pretrained_model\train_config.json --resume=true
```

Train trên GPU thuê của Hugging Face: thêm `--job.target=a10g-small` vào lệnh `lerobot-train`. Cách này **đưa video của xưởng lên tài khoản Hugging Face và tính tiền theo giây**. Hỏi chủ dự án trước, đặt dataset ở chế độ riêng tư và xem giá bằng `hf jobs hardware`.

## Thử trên tay thật

Làm trên trang **Chấm mô hình** của trạm thu (`THU_DATA.bat`, rồi bấm liên kết ở đầu trang).

1. Đánh dấu 10 vị trí vật trên bàn. Mỗi mô hình chạy qua đủ 10 vị trí, hai vòng.
2. Ghi bốn mốc cho mỗi lần: có khởi động, có tới vật, có nhấc được, có thả đúng chỗ. Bốn mốc này cho biết phải sửa gì; chỉ ghi "đạt / hỏng" thì không.
3. Đừng so hai mô hình bằng 10 lần mỗi bên. Trong [1], thử lại **cùng một** mô hình ở cùng vị trí mà 40/120 kết quả đã đổi. Với 10 lần mỗi bên, phải chênh khoảng 6 lần mới đáng tin.
4. Giữ vòng điều khiển ở 30 Hz. Nhóm [4] đạt 9/10 ở 30 Hz trên GPU và 4/10 ở 15 Hz trên Mac. Mẫu nhỏ và hai máy khác nhau, nên đây là dấu hiệu, chưa phải kết luận.

Trên laptop này ACT mất khoảng 75 ms cho một lần tính, có lúc 143 ms, rồi chạy 100 bước (3,3 giây) mới tính lại. Tay sẽ khựng khoảng 2–4 nhịp ở mỗi lần đó. Vì vậy **đừng bật `temporal_ensemble_coeff`**: chế độ này tính lại ở mọi bước nên không kịp 30 Hz.

Nếu tay phản ứng chậm khi vật bị dịch, thử `--policy.n_action_steps=50`. Không cần train lại, nhưng chưa có số liệu trên SO-101 cho thấy cách này tốt hơn.

## Khi ACT đã chạy mà chưa đủ tốt

| Tình huống | Bước tiếp theo |
|---|---|
| Hỏng lặp lại ở một kiểu | Thu thêm lượt ở đúng tình huống đó. LeRobot có `lerobot-rollout --strategy.type=dagger`: người cầm Leader giành lại điều khiển khi mô hình làm sai và lượt sửa được ghi lại. Chưa tìm thấy số liệu về mức cải thiện trên SO-101 |
| Chỉ có thể thu dưới 50 lượt | pi0.5, train toàn bộ phần hành động. Đừng dùng cấu hình LoRA của bài [1]: chỉ đạt 4/110, so với 130/200 khi train toàn bộ phần hành động |
| Nhiều việc, cần câu lệnh | pi0.5 trên GPU thuê, chạy từ xa bằng `--inference.type=remote` |
| Muốn tay tự luyện thêm, không chỉ bắt chước mẫu | HIL-SERL, học tăng cường trên tay thật. Một nhóm báo cáo khoảng 40 phút để gắp được trong vùng làm việc hẹp, không công bố số lần thử [5]. Để sau cùng |
| Muốn train trong mô phỏng | Cũng nhóm [5] chuyển thẳng từ mô phỏng sang tay thật và không thành công |

## Chưa kiểm chứng ở xưởng

- Chưa có dataset nào thu bằng tay thật được train tới cuối với quy trình mới. Mọi tỉ lệ thành công ở trên là của nhóm khác.
- Chưa cho mô hình nào chạy trên tay thật. Trạm thu có trang **Chấm mô hình** để làm việc này, mới thử với tay mô phỏng: [hướng dẫn](../../components/data/docs/huong_dan_thu_nghiem.md). Đừng dùng thẳng `lerobot-rollout`: nó mở cổng COM riêng, nên nút dừng khẩn của trạm không với tới.
- Chế độ `dagger` cho Leader tự di chuyển theo Follower. Chưa thử với Leader 5 V của bộ này.

## Nguồn

1. *From 12 to 200 Demonstrations: How ACT, Diffusion Policy, SmolVLA and pi0.5 Scale on a Low-Cost Arm*, [arXiv 2610.37170](https://arxiv.org/abs/2610.37170), và bài đi kèm về loss và đoạn đứng yên, [arXiv 2611.00283](https://arxiv.org/abs/2611.00283). Tổng cộng 1.340 lần thử; hai bài dùng chung thí nghiệm, không phải hai lần xác nhận độc lập.
2. Yu và Qiu, [arXiv 2606.08881](https://arxiv.org/abs/2606.08881). Bốn việc, 100 lượt mẫu và 20 lần thử mỗi việc.
3. Tài liệu LeRobot theo bản đang ghim: `hardware_guide.mdx`, `smolvla.mdx`, `inference.mdx`, `hil_data_collection.mdx` trong `lerobot/docs/source/`.
4. Classmethod, [ACT trên SO-ARM101 Pro](https://dev.classmethod.jp/en/articles/lerobot-so-arm101-act-training-eval/). 50 lượt, 10 lần thử mỗi cấu hình.
5. [HIL-SERL trên SO-101](https://indraneelpatil.github.io/blog/2026/hil-serl) và [bài của người cùng nhóm](https://trunc8.github.io/projects/hil-serl-lerobot).
