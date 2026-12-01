# Định hướng phát triển DBaaS trên KubeBlocks Community

## Mục tiêu sản phẩm

Xây một dịch vụ database tự phục vụ cho đội ứng dụng trên Kubernetes nội bộ. Developer chọn offering được duyệt, yêu cầu cấp phát trong project, theo dõi trạng thái và nhận endpoint cùng cách lấy credential theo quyền. Platform quản lý catalog, policy và vị trí triển khai. DBA có thể truy vết và kiểm chứng các thao tác vận hành, đặc biệt là backup và restore.

Ví dụ đầu tiên: team Payments yêu cầu `postgres-dev` cho môi trường dev. Sau khi yêu cầu được duyệt, PostgreSQL được cấp phát trong phạm vi của project. Team dùng workload của mình để kết nối. Platform lần theo yêu cầu để thấy manifest, instance và trạng thái runtime.

**Đích dài hạn** là một nền tảng DBaaS open source, self-hosted, air-gap first, có giao diện tự phục vụ và có thể mở rộng sang nhiều project, nhiều cluster và nhiều engine. PostgreSQL là engine đầu tiên. Cài được KubeBlocks là mốc kiểm chứng nền tảng. MVP giao giá trị qua GitOps. Portal, khả năng vận hành và quản trị nâng cao là các bước phát triển tiếp theo của cùng sản phẩm.

## Core lấy từ đâu

| Phần | Nền sử dụng | Trách nhiệm của dự án |
|---|---|---|
| Quản lý database workload | [KubeBlocks Community](https://github.com/apecloud/kubeblocks) và [upstream addons](https://github.com/apecloud/kubeblocks-addons) | Pin và kiểm tra tương thích operator/addon/engine. Gửi resource theo Kubernetes API đúng release. Dùng lifecycle upstream theo khả năng đã xác minh của engine. |
| Hạ tầng runtime | Kubernetes, CSI, CNI, DNS, CA và nguồn lưu trữ nội bộ đã xác minh | Ánh xạ project sang phạm vi workload, chọn StorageClass, giới hạn truy cập kết nối và credential. |
| Cấp phát qua GitOps | GitLab và Argo CD nếu môi trường có sẵn | Xây catalog offering, policy kiểm tra yêu cầu, manifest và đường truy vết từ MR tới instance. |
| Nguồn artifact | Harbor và mirror nội bộ tương ứng từng loại artifact | Duy trì BOM, mapping nguồn–đích, phiên bản và bằng chứng pull từ runtime. |
| Trải nghiệm self-service | Portal nội bộ có sẵn nếu đáp ứng yêu cầu. Backstage là ứng viên. | Xây form yêu cầu, danh sách, trạng thái và hướng dẫn kết nối theo project. |
| Control plane nghiệp vụ khi có nhu cầu | API/worker Go và PostgreSQL metadata là phương án dự kiến | Quản lý operation, quota và audit nghiệp vụ, trạng thái quan sát, placement khi có yêu cầu cụ thể. Từng capability cần quyết định kiến trúc trước khi thêm schema. |

Tích hợp với upstream qua API và addon contract. Ưu tiên đóng góp thay đổi phù hợp về upstream nếu phát hiện thiếu sót chung. Giữ phần tích hợp tự triển khai được và phụ thuộc runtime vào phiên bản cộng đồng. Kiểm tra license đúng tag cho code, chart và image trước khi phân phối hoặc công bố. Mã nguồn, cấu hình riêng theo môi trường và bí mật cần được quản lý theo phạm vi tương ứng.

## Luồng cấp phát và sở hữu dữ liệu

1. Người dùng gửi yêu cầu cho offering theo project. M1 dùng GitLab MR. M2 đưa cùng thao tác này lên portal.
2. Sau khi duyệt và merge, Git lưu desired spec. Argo CD đồng bộ đối tượng mà repo quản lý. KubeBlocks reconcile workload từ custom resource của nó.
3. Control plane hoặc portal đọc trạng thái runtime trong phạm vi được phép khi cần hiển thị. Trạng thái GitOps Sync, trạng thái database Ready và kết nối SQL có ý nghĩa riêng. Trạng thái cache cần dấu thời gian và quy tắc xử lý stale.
4. Ứng dụng lấy endpoint cùng tham chiếu credential qua kênh được cấp quyền. Git và dữ liệu hiển thị không chứa giá trị bí mật.

Giữ định danh instance ổn định, ownership theo project và offering theo phiên bản. Trong M1/M2, GitOps là đường ghi desired spec của instance. Khi đề xuất Go API, mặc định tích hợp với đường ghi này. Nếu cần chuyển quyền ghi sang cơ chế khác, ghi quyết định kiến trúc, cách cutover và chủ sở hữu từng resource để tránh hai hệ thống cùng ghi một spec. Metadata DB có thể lưu dữ liệu nghiệp vụ và observed state đã cache. Nguồn xác minh trạng thái chạy vẫn là runtime.

## Roadmap và điều kiện nghiệm thu

| Mốc | Phạm vi giao | Điều kiện để gọi là đạt |
|---|---|---|
| **M0 — Lab air-gap** | Một cluster lab, một bộ phiên bản tương thích, một PostgreSQL instance, BOM, manifest và runbook. | Artifact lấy từ nguồn nội bộ đã khai báo. Workload thử nghiệm qua đường mạng dự kiến chạy được `SELECT 1` khi egress Internet bị chặn. Có bằng chứng đã lọc thông tin nhạy cảm. |
| **M1 — MVP GitOps** | Offering `postgres-dev`, hai project thử nghiệm, luồng request → MR → merge → sync → Ready. | Trace được từ MR tới instance. Apply lặp giữ đúng một instance. Project khác bị từ chối khi đọc Secret hoặc kết nối ngoài quyền. |
| **M2 — Portal self-service** | Giao diện chọn offering, gửi yêu cầu, xem instance/trạng thái và hướng dẫn kết nối. | Người dùng hoàn thành cùng luồng M1 từ portal. UI/API giới hạn dữ liệu theo project và phân biệt yêu cầu đang chờ, đang cấp phát, sẵn sàng hoặc lỗi. |
| **M3 — Pilot vận hành** | Backup/restore, baseline monitoring/audit, runbook xử lý lỗi và bảo vệ dữ liệu. | Restore sang instance riêng, kiểm chứng dữ liệu, ghi nhận RPO/RTO và xử lý lỗi mẫu theo runbook trước khi nhận workload cần bảo toàn dữ liệu. |
| **M4 — Mở rộng nền tảng** | Xét API tự động, operation, tenant quota/audit, multi-cluster và engine tiếp theo theo nhu cầu pilot. | Có yêu cầu đã xác nhận và test tương ứng. API có phép thử retry/idempotency và scope. Placement có tiêu chí chọn đích. Engine mới có ma trận lifecycle, backup/restore và artifact riêng. |

M0 và M1 dùng một offering để tránh trộn lỗi môi trường với lỗi sản phẩm. Một API riêng có cơ sở khi client cần tự động hóa hoặc khi quota, retry, trạng thái operation hay audit vượt giới hạn của luồng GitOps hiện tại. Lúc đó tài liệu 13 mục là tham chiếu để thiết kế đúng lát cắt. Domain hierarchy, policy center, compliance và các migration chi tiết thuộc backlog kiến trúc đích.

## Giao việc đầu tiên

**M0 — Chuẩn bị và kiểm chứng một PostgreSQL instance trong lab air-gap.**

- Đọc cây repo và các cấu hình liên quan trước. Tìm bằng chứng về Kubernetes version, CPU architecture, CSI/StorageClass, Harbor/private CA, Git/Helm nội bộ, runner và đường mạng của node/pod. Ghi `Chưa xác minh` khi chưa có bằng chứng.
- Lập ma trận Kubernetes ↔ operator ↔ addon ↔ engine. Mỗi phiên bản chọn phải có nguồn upstream đúng release hoặc bằng chứng từ môi trường. Rà Helm chart đã render, CRD, hook, job, image runtime được operator/addon sinh ra và binary cần thiết.
- Giao BOM có loại artifact, phiên bản/digest khi áp dụng, nguồn upstream, đích mirror, lý do dùng và cách kiểm tra. Giao manifest/values lab và runbook khi đã xác định được schema và đầu vào cần thiết. Ghi rõ giá trị còn thiếu thay vì đưa thông tin giả vào cấu hình có thể apply.
- Chạy kiểm tra render/schema phù hợp nếu có đầu vào. Nếu có quyền chạy lab trong phạm vi được giao, ghi bằng chứng artifact pull, Ready và `SELECT 1` khi chặn Internet. Nếu thiếu quyền hoặc môi trường, giao phần chuẩn bị đã kiểm tra và nêu chính xác bước runtime còn thiếu.
- Giữ phạm vi ở lab. Portal, API nghiệp vụ, metadata DB và rollout production thuộc milestone tương ứng.

## Giao việc cho Codex trong các phiên sau

Đặt `AGENTS.md` ở root của repo và tài liệu này tại `docs/PROJECT_BRIEF.md`. Ghi bước hiện tại và tiêu chí nghiệm thu trong issue/MR để tiếp tục qua phiên mới. Mỗi phiên giao một đầu ra có thể review. Dẫn path và kết quả kiểm thử hiện có để Codex tập trung vào phần mới.

Prompt mở phiên đầu:

> Làm M0 của dự án theo AGENTS.md và mục Giao việc đầu tiên trong docs/PROJECT_BRIEF.md. Kiểm tra repo hiện có rồi tạo hoặc cập nhật ma trận phiên bản, BOM, manifest lab và runbook theo bằng chứng sẵn có. Tiếp tục các phần độc lập khi thiếu dữ liệu. Kết thúc bằng diff/file đã giao, kiểm tra thực tế và blocker M0 còn lại. Phạm vi hiện tại là chuẩn bị và kiểm tra tĩnh. Chờ tôi giao đích cụ thể trước khi apply hoặc push registry.

Mẫu giao việc các phiên tiếp theo:

> Làm [milestone/issue]; hoàn thành [đầu ra] tại [path hoặc MR]; nghiệm thu bằng [phép kiểm tra]; bằng chứng có sẵn ở [link/path]; phạm vi thao tác được cấp là [repo/lab/registry cụ thể].

## Tham chiếu

- [Bản định hướng trước](https://chatgpt.com/library?file_id=libfile_cb7fe392edd0819185432ae357f5bc75&account_id=bcb92728-9f19-4aea-89a4-56e7a534e846)
- [Thiết kế Control Plane 13 mục](https://chatgpt.com/library?file_id=libfile_a87794255fb08191ab37bc65737fae62&account_id=bcb92728-9f19-4aea-89a4-56e7a534e846)
- [Tài liệu KubeBlocks theo release](https://kubeblocks.io/docs)
- [Hướng dẫn AGENTS.md của Codex](https://developers.openai.com/cookbook/examples/gpt-5/codex_prompting_guide#using-agentsmd)
