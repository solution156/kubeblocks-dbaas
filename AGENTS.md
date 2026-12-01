# KubeBlocks DBaaS

Dự án phát triển dịch vụ PostgreSQL self-service nội bộ, self-hosted, open source và air-gap first. Core quản lý database là upstream KubeBlocks Community và PostgreSQL addon. Phần dự án sở hữu là offering, quyền theo project, luồng cấp phát và trạng thái/hướng dẫn kết nối. Tham chiếu thương mại chỉ dùng để hiểu nhu cầu sản phẩm. PostgreSQL là engine đầu tiên của roadmap.

Đọc [định hướng dự án](docs/PROJECT_BRIEF.md) ở các mục liên quan. Dùng milestone, phạm vi và tiêu chí nghiệm thu trong issue hiện tại. Nếu chưa có milestone, bắt đầu với M0 và đầu ra ở mục **Giao việc đầu tiên**. Đối chiếu cấu trúc và thay đổi hiện có trong repo trước khi sửa. Ưu tiên tái sử dụng cấu hình, script và convention đã có nếu đáp ứng yêu cầu.

- Làm đúng milestone được giao. M0 xác minh runtime. M1 giao MVP GitOps. M2 thêm portal vào cùng luồng cấp phát. M3 kiểm chứng vận hành. Ra quyết định về Go API, metadata DB và multi-cluster theo tiêu chí M4.
- Dùng tài liệu, CRD, Helm chart và mã nguồn đúng tag để xác minh. Ghi giả định và thông tin còn thiếu. Kubernetes, CSI, Harbor, IdP, GitLab và Argo CD của môi trường phải được xác minh trước khi dùng chi tiết cụ thể.
- Pin phiên bản và kiểm kê dependency thực tế. Mọi chart, image, hook, job và công cụ cần cho runtime phải lấy được từ nguồn nội bộ. Giữ private CA và quyền tối thiểu. Credential chỉ đi qua kênh được cấp quyền.
- Git sở hữu desired spec của instance trong luồng GitOps. Kubernetes/KubeBlocks cung cấp observed state. Phân biệt GitOps Sync, workload Ready và SQL kết nối thành công.
- Sửa trong phạm vi yêu cầu. Dùng kiểm tra nhỏ nhất đủ chứng minh kết quả. Tiếp tục phần độc lập khi thiếu quyền truy cập, rồi ghi phép kiểm tra còn thiếu. Chỉ thực hiện apply hoặc push registry khi thao tác và đích đã được giao.
- Báo ngắn theo thứ tự **Đã giao**, **Đã kiểm tra**, **Còn thiếu**. Nêu file hoặc vị trí thay đổi, bằng chứng kiểm tra và blocker cụ thể. Phân biệt đề xuất, cấu hình, kiểm thử, triển khai và xác minh.
