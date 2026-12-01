# KubeBlocks DBaaS

Dự án phát triển PostgreSQL self-service trên Kubernetes nội bộ với KubeBlocks Community và PostgreSQL addon upstream. Repo này lưu phần tích hợp do dự án sở hữu. Xem [định hướng và roadmap](docs/PROJECT_BRIEF.md).

## Trạng thái M0

Baseline này có hướng dẫn cho Codex, roadmap và quy trình review. Bốn file M0 đã được báo cáo từ một phiên Codex Cloud và đang chờ đưa vào Git. Phiên tạo baseline chưa đọc được nội dung gốc của bốn file. Kiểm thử air-gap trong lab vẫn đang chờ thực hiện và thu bằng chứng.

| File từ phiên M0 | Vị trí dự kiến sau khi nhập |
|---|---|
| `VERSION_MATRIX.md` | `docs/m0/VERSION_MATRIX.md` |
| `ARTIFACT_BOM.csv` | `artifacts/m0/ARTIFACT_BOM.csv` |
| `LAB_MANIFEST.yaml` | `deploy/lab/LAB_MANIFEST.yaml` |
| `RUNBOOK.md` | `docs/m0/RUNBOOK.md` |

Mở PR đầu tiên để nhập file gốc và kiểm tra diff. Rà lại tham chiếu đường dẫn trong runbook khi di chuyển. Tách Helm values và Kubernetes resources sau khi đã đọc manifest và hiểu cách chạy từng phần. Giữ các thông số lab theo môi trường như hostname Harbor, Git remote, StorageClass, namespace và credential reference ở đầu vào cục bộ hoặc repo cấu hình nội bộ. Kiểm tra và loại bỏ dữ liệu nhạy cảm trước khi push.

## Làm việc qua từng lượt Codex

1. Mở cùng checkout hoặc chọn cùng repo và branch trong Codex Cloud. Đọc `AGENTS.md` và giao một việc cụ thể có điều kiện nghiệm thu.
2. Yêu cầu Codex chỉnh file thật, chạy kiểm tra phù hợp và trả danh sách file, diff, kết quả cùng phần chưa xác minh.
3. Xem `git diff` trước khi commit hoặc tab **Files changed** trong draft PR. Sau khi commit, dùng `git show --stat HEAD` và `git show HEAD`. Dùng branch hoặc PR được giao làm đầu vào cho lượt sau.
4. Sau khi PR đã merge, đồng bộ checkout bằng `git pull --ff-only` trên branch đích đã có upstream.

Prompt cho lượt tiếp theo:

> Làm PR Bootstrap M0 trong repo hiện tại. Nhập bốn file gốc từ phiên M0, kiểm tra đường dẫn trong runbook, rà các giá trị môi trường và chạy kiểm tra tĩnh tương ứng. Tóm tắt diff, lệnh kiểm tra, commit hoặc link PR và blocker. Nếu thiếu file gốc, chỉ rõ tên file còn thiếu để dùng lại kết quả phiên trước.
