# KubeBlocks DBaaS

Dự án phát triển DBaaS self-service đa engine trên Kubernetes nội bộ với KubeBlocks Community, theo hướng air-gap first. PostgreSQL là engine đầu tiên. Repo này lưu phần tích hợp do dự án sở hữu. Xem [định hướng và roadmap](docs/PROJECT_BRIEF.md).

## Trạng thái M0

Bootstrap M0 chuẩn bị một PostgreSQL instance trong lab air-gap. Ma trận và cấu hình được dựng lại từ release upstream. Chủ dự án xác nhận M0 hoàn thành. [Hồ sơ nghiệm thu M0](docs/m0/ACCEPTANCE.md) ghi phần có thể đối chiếu trong Git và bằng chứng runtime còn thiếu.

| Đầu ra | Vị trí |
|---|---|
| Ma trận phiên bản và nguồn pin | [Ma trận M0](docs/m0/VERSION_MATRIX.md) |
| BOM chart, CRD, CLI và image | [BOM M0](artifacts/m0/ARTIFACT_BOM.csv) |
| Đầu vào theo môi trường | [Mẫu lab](deploy/lab/.env.example) và [mẫu PostgreSQL lab](deploy/lab/postgresql/.env.example) |
| Values operator | [KubeBlocks](deploy/lab/kubeblocks.values.yaml) |
| Values addon, manifest PostgreSQL và Job kiểm tra SQL | [PostgreSQL lab](deploy/lab/postgresql/) |
| Render, triển khai và nghiệm thu | [Runbook M0](docs/m0/RUNBOOK.md) |

## GitOps MVP

M1 dùng một GitLab repository riêng cho mỗi project và Argo CD để đồng bộ manifest đã review. Xem [runbook GitOps](docs/m1/GITOPS.md).

## Portal self-service

M2 dùng cùng catalog và luồng MR của M1. Xem [quyết định và hướng dẫn chạy portal](docs/m2/PORTAL.md).

## Vận hành PostgreSQL

M3 có cấu hình backup, bài kiểm chứng restore và baseline observability/audit. Xem [runbook vận hành](docs/m3/OPERATIONS.md) để phân biệt kết quả PostgreSQL cục bộ và nghiệm thu trên lab.

## Mở rộng API và engine

M4 thêm API qua luồng GitOps, quota số instance và MySQL opt-in. Xem [quyết định mở rộng](docs/m4/DECISIONS.md) và [hồ sơ MySQL](docs/m4/MYSQL.md).

## Làm việc qua từng lượt Codex

1. Mở cùng checkout hoặc chọn cùng repo và branch trong Codex Cloud. Đọc `AGENTS.md` và giao một việc cụ thể có điều kiện nghiệm thu.
2. Yêu cầu Codex chỉnh file thật, chạy kiểm tra phù hợp và trả danh sách file, diff, kết quả cùng phần chưa xác minh.
3. Xem `git diff` trước khi commit hoặc tab **Files changed** trong draft PR. Sau khi commit, dùng `git show --stat HEAD` và `git show HEAD`. Dùng branch hoặc PR được giao làm đầu vào cho lượt sau.
4. Sau khi PR đã merge, đồng bộ checkout bằng `git pull --ff-only` trên branch đích đã có upstream.
