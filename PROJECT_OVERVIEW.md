# KubeBlocks DBaaS — Tổng quan và hướng dẫn triển khai

Nếu mục tiêu là **chạy thử một PostgreSQL trên Kubernetes**, hãy dùng cấu hình M0 và kiểm tra `SELECT 1` từ workload client. Bước này dùng Helm và `kubectl`. Nếu mục tiêu là **cho các đội tự yêu cầu database**, thêm GitLab và Argo CD theo M1. Portal ở M2 là giao diện cho cùng luồng yêu cầu đó.

## 1. Dự án giải quyết việc gì?

Đội ứng dụng chọn một cấu hình database đã duyệt (offering), gửi yêu cầu trong project và nhận địa chỉ kết nối khi database sẵn sàng. Platform quản lý catalog, namespace, quyền truy cập và hạ tầng. KubeBlocks Community và addon upstream quản lý workload database. Repo này cung cấp phần tích hợp như catalog, công cụ sinh manifest, kiểm tra MR, portal và các bài kiểm chứng vận hành. [Định hướng sản phẩm](docs/PROJECT_BRIEF.md)

```text
Developer → CLI / Portal / API → MR trong GitLab của project → review và merge
    → Argo CD áp dụng manifest → KubeBlocks tạo workload và Service
    → ứng dụng kết nối SQL bằng tài khoản đã được cấp
```

GitHub lưu mã nguồn và lịch sử phát triển của DBaaS. Khi dùng GitOps, mỗi project có một repo **GitLab nội bộ riêng**, với nhánh `main` lưu cấu hình mong muốn của database. Argo CD đọc `desired/` từ repo GitLab đó. Kubernetes và KubeBlocks cung cấp trạng thái thực tế. Không cấu hình Argo trỏ vào repo GitHub này để cấp phát database. [Luồng M1](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m1/GITOPS.md)

## 2. Vì sao có nhiều nhánh?

Các nhánh là những mốc phát triển nối tiếp. Mỗi PR so với nhánh liền trước để review phần bổ sung của mốc đó. Nhánh M4 đã chứa M0, M1, M2 và M3 trong lịch sử Git. Khi dựng một lab, lấy **một** checkout đã pin rồi bật các phần cần dùng theo thứ tự.

| Nhánh GitHub | Phần của mốc | Công việc phù hợp | PR |
| --- | --- | --- | --- |
| `main` | Định hướng và tài liệu gốc của dự án | Đọc tổng quan | — |
| `bootstrap-m0` (`d88bac2`) | BOM, cấu hình Helm, PostgreSQL lab và Job kiểm tra SQL | Thử operator, addon, storage, mirror và kết nối SQL | [#1](https://github.com/solution156/kubeblocks-dbaas/pull/1) |
| `milestone-m1-gitops` (`cdd1001`) | Offering `postgres-dev@1`, công cụ sinh manifest, kiểm tra MR, Argo và NetworkPolicy theo project | Cấp phát PostgreSQL qua GitLab MR | [#2](https://github.com/solution156/kubeblocks-dbaas/pull/2) |
| `milestone-m2-portal` (`2fc88bc`) | Portal Python cho chọn offering, gửi MR, xem trạng thái và hướng dẫn kết nối | Cho đội ứng dụng thao tác qua web sau khi M1 chạy | [#3](https://github.com/solution156/kubeblocks-dbaas/pull/3) |
| `milestone-m3-operations` (`0a4ebc7`) | Backup/restore PostgreSQL, monitoring và audit | Kiểm chứng khôi phục trước khi nhận dữ liệu cần bảo toàn | [#4](https://github.com/solution156/kubeblocks-dbaas/pull/4) |
| `milestone-m4-expansion` (`81901ec`) | API dùng chung luồng MR, quota số instance, MySQL opt-in | Thử tự động hóa và engine thứ hai theo project | [#5](https://github.com/solution156/kubeblocks-dbaas/pull/5) |

Tại thời điểm rà soát, cả 5 PR đang là draft và chưa merge. `main` vẫn là nhánh mặc định và chưa chứa mã triển khai. M4 là nhánh có nhiều chức năng nhất để đọc hoặc dựng pilot. M4 dùng một đích Argo đã cấu hình, API nằm trong portal hiện có. Go API riêng, metadata DB và placement đa cụm vẫn là phương án cho nhu cầu sau này. [Quyết định M4](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m4/DECISIONS.md)

## 3. Cài PostgreSQL đầu tiên vào cụm lab

### Lấy đúng phiên bản

Đoạn sau dùng commit M4 đã rà soát. Với runner cách ly Internet, chuyển checkout này qua kho Git hoặc bundle nội bộ, rồi checkout cùng commit. Các lệnh còn lại chạy từ thư mục gốc repo bằng Bash.

```bash
git clone https://github.com/solution156/kubeblocks-dbaas.git
cd kubeblocks-dbaas
git switch --detach 81901ec281b05089e9b84356e67629cf633dc734
```

Bộ pin M0 là **KubeBlocks Community `1.0.2`, PostgreSQL addon `1.0.2`, PostgreSQL `17.5.0`**. Kubernetes `v1.34.13` trong tài liệu là đích render tĩnh. Đối chiếu version API server, kiến trúc node và tương thích trên cụm lab thực tế. [Ma trận phiên bản](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m0/VERSION_MATRIX.md) · [Release KubeBlocks v1.0.2](https://github.com/apecloud/kubeblocks/releases/tag/v1.0.2) · [Gói PostgreSQL addon 1.0.2](https://github.com/apecloud/helm-charts/releases/tag/postgresql-1.0.2)

### Chuẩn bị cụm, kho nội bộ và biến cấu hình

1. **Cụm lab** — Xác nhận kube context, namespace operator/database/client, quyền cài CRD và chạy Job, cluster DNS domain, phiên bản CSI và StorageClass RWO. Mẫu PostgreSQL cấp PVC `10Gi`. Kiểm tra Pod Security vì Spilo cần chạy container với UID 0 trong cấu hình này. Nếu đã có KubeBlocks, kiểm tra release và CRD với người quản lý cụm trước khi chọn reuse hay lập lab riêng.
2. **Kho nội bộ** — Stage `kubeblocks-1.0.2.tgz`, `postgresql-1.0.2.tgz` và `kubeblocks_crds.yaml`. Mirror các image thuộc phạm vi M0, kiểm checksum gói và OCI digest/kiến trúc theo BOM. Runner cần tin CA của kho nội bộ và API server. Node cần tin CA của registry. Tạo Secret pull-only cùng tên ở các namespace operator, database và client. [BOM M0](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/artifacts/m0/ARTIFACT_BOM.csv)
3. **Cấu hình riêng cho lab** — Tạo hai file từ mẫu dưới đây. Điền `M0_CONTEXT`, `M0_KUBE_VERSION`, `M0_CLUSTER_DOMAIN`, `M0_REGISTRY` theo dạng `host[:port]/project`, `M0_ARTIFACT_DIR`, `M0_PULL_SECRET`, các namespace và `M0_STORAGE_CLASS`. Nếu client ở namespace khác, điền `M0_CLIENT_CREDENTIAL_SECRET` bằng tên Secret đã được cấp trong namespace client, với hai key `username` và `password`. Giữ các file `.env.local` và giá trị bí mật ở môi trường nội bộ.

```bash
cp -n deploy/lab/.env.example deploy/lab/.env.local
cp -n deploy/lab/postgresql/.env.example deploy/lab/postgresql/.env.local
```

### Thứ tự cài và nghiệm thu

1. Chạy mục 2–3 của **Runbook M0** trong cùng phiên Bash để nạp cấu hình, kiểm checksum, `helm lint` và render operator, addon, instance, Job. Rà image của controller, hook, workload và Job để xác nhận các image sử dụng trỏ về mirror.
2. Dùng mục 4 để cài và chờ CRD `Established`, cài operator KubeBlocks, cài PostgreSQL addon, rồi chạy server dry run và áp dụng manifest `pg-m0` trên context lab đã xác nhận. `pg-m0` là instance kiểm chứng trực tiếp, tách khỏi các instance sẽ do Argo quản lý.
3. Dùng mục 5 để chờ Cluster `Running`, Pod `Ready`, xác nhận PVC `Bound` và Service có endpoint. Chạy Job `pg-m0-sql-smoke` từ namespace client. Log `1` chứng minh Job đã kiểm được PostgreSQL 17.5 và `SELECT 1` qua đường mạng đó. Để nghiệm thu air-gap, thu bằng chứng node pull từ mirror và chạy phép thử trong cửa sổ chặn egress Internet của runner, node và workload, giữ các đường nội bộ cần thiết.

[Runbook M0 đầy đủ và các lệnh Helm/kubectl](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m0/RUNBOOK.md)

## 4. Sau khi PostgreSQL chạy, dùng DBaaS thế nào?

### M1 — Cấp phát qua GitLab và Argo CD

Platform chuẩn bị hai project pilot để thử cách ly. Mỗi project có repo GitLab private với `main` được bảo vệ, GitLab project ID và cặp database/client namespace riêng. Chọn StorageClass phù hợp và điền [mẫu environment](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/deploy/gitops/environment.example.json) bằng giá trị thật trên runner tin cậy. Đăng ký repo và CA trong Argo, render AppProject/Application theo runbook, bật kiểm tra MR bắt buộc với compiler đã pin và cài health check cho KubeBlocks `Cluster`. Xác nhận CNI thực thi NetworkPolicy.

Ví dụ từ checkout DBaaS, sau khi đã gán `env_file` cho file environment cục bộ và `project_repo` cho đường dẫn checkout repo GitLab của project. Tên `payments` phải tồn tại trong environment đã cấu hình.

```bash
project=payments
request_file=$(mktemp)
cat > "$request_file" <<'JSON'
{"project":"payments","instance":"payments-dev","offering":"postgres-dev@1"}
JSON
python3 -m dbaas.gitops --environment "$env_file" --project "$project" \
  render "$request_file" "$project_repo"
```

Lệnh sinh `requests/payments-dev.json`, `desired/payments-dev/cluster.json` và `desired/payments-dev/network-policy.json`. Commit ba file trên nhánh yêu cầu của repo GitLab project rồi mở MR. Sau review và merge, tìm Application `dbaas-payments` trong Argo và Cluster `payments-dev` trong DB namespace. Ứng dụng dùng Service nội bộ `payments-dev-postgresql-postgresql.<db-namespace>.svc.<cluster-domain>:5432` từ client namespace. Lấy credential qua kênh của project và cấu hình TLS theo policy của cụm. [Runbook M1 và các lệnh kiểm tra](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m1/GITOPS.md)

| Kiểm tra | Dấu hiệu đạt |
| --- | --- |
| **Sync** | Argo báo `Synced` với revision chứa MR đã merge. |
| **Ready** | Cluster `Running` ở generation hiện tại, Pod/endpoint sẵn sàng. |
| **SQL** | Client trong project kết nối được bằng credential đã cấp và chạy `SELECT 1`. |

Trong pilot, đồng bộ lặp phải giữ cùng một instance. Kiểm tra riêng rằng danh tính project khác bị từ chối đọc Secret và workload project khác không kết nối được cổng SQL ngoài phạm vi đã cấp.

### M2 — Thêm portal web

Khi M1 chạy được, build image portal từ base Python và Gunicorn wheel đã pin, đưa image vào registry nội bộ và dùng digest đã ghi nhận. Chuẩn bị reverse proxy có xác thực IdP, mapping group → project, CA, Secret cho GitLab bot và proxy, ConfigMap và quyền Kubernetes chỉ đọc. Render bằng `python3 -m dbaas.portal_manifests`, dry run rồi triển khai theo runbook. Người dùng đăng nhập, chọn project/offering, đặt tên instance, gửi yêu cầu và theo dõi MR, Sync, Ready rồi lấy hướng dẫn kết nối. [Runbook M2](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m2/PORTAL.md)

### M3 và M4 — Vận hành và mở rộng khi cần

- **M3:** Bổ sung DataProtection và Datasafed từ BOM, cấu hình BackupRepo trên CSI RWX, chạy full backup `pg-basebackup` và restore sang instance riêng. Đối chiếu dữ liệu nguồn/đích, ghi RPO/RTO của lần thử và diễn tập monitoring/audit trước khi nhận workload cần bảo toàn dữ liệu. [Runbook M3](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m3/OPERATIONS.md)
- **M4:** Client có thể gửi `POST /api/v1/projects/{project}/requests` với `instance` và `offering`, rồi tra trạng thái bằng `GET /api/v1/projects/{project}/requests/{instance}`. Token và quota theo project. API vẫn tạo MR, nên quy trình merge và kiểm quota cần chạy trên GitLab thật. MySQL `8.4.7` dùng addon `1.0.2`, cần chuẩn bị addon, mirror và bài thử SQL/restore trước khi bật `mysql-dev@1` cho project. [API và quota M4](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m4/DECISIONS.md) · [Pilot MySQL](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m4/MYSQL.md)

## 5. Repo đã chứng minh được gì?

| Mốc | Bằng chứng hiện có | Còn phải kiểm ở cụm của bạn |
| --- | --- | --- |
| M0 | Chủ dự án xác nhận hoàn thành. Repo có BOM, cấu hình và kết quả render/schema. [Hồ sơ M0](https://github.com/solution156/kubeblocks-dbaas/blob/81901ec281b05089e9b84356e67629cf633dc734/docs/m0/ACCEPTANCE.md) | Bằng chứng runtime độc lập gồm pull từ mirror, PVC Bound, workload Ready và SQL thành công khi chặn Internet. |
| M1–M2 | PR ghi các phép kiểm tra fixture, schema và build portal. [PR M1](https://github.com/solution156/kubeblocks-dbaas/pull/2) · [PR M2](https://github.com/solution156/kubeblocks-dbaas/pull/3) | MR → Sync → Ready qua GitLab/Argo thực tế. Kiểm cách ly hai project, IdP/proxy và đường kết nối SQL. |
| M3–M4 | PR ghi bài backup/restore PostgreSQL và MySQL trong container không nối mạng, cùng các phép kiểm tra cục bộ. [PR M3](https://github.com/solution156/kubeblocks-dbaas/pull/4) · [PR M4](https://github.com/solution156/kubeblocks-dbaas/pull/5) | KubeBlocks reconcile, CSI, Backup/Restore CR, RPO/RTO và alert/audit trên lab. Thử quota khi merge đồng thời và nghiệm thu MySQL opt-in. |
