# Runbook M0 lab air-gap

M0 kiểm chứng một PostgreSQL instance, kubelet pull từ mirror nội bộ, workload Ready và một client Pod chạy được `SELECT 1` khi Internet egress bị chặn. Các lệnh triển khai dưới đây dành cho lượt lab đã được giao đích và quyền. Pin và nguồn tra cứu nằm trong [ma trận phiên bản](VERSION_MATRIX.md) và [BOM](../../artifacts/m0/ARTIFACT_BOM.csv).

## 1. Xác nhận đầu vào lab

| Đầu vào | Cần xác nhận trước khi chạy | Hiện trạng |
|---|---|---|
| Cluster và runner | Kube context, distro/version API server, kiến trúc node và runner, quota và Pod Security admission cho namespace thử nghiệm. Addon Spilo dùng container chạy UID 0, cần kiểm tra policy hiện hành. | Chưa xác minh |
| Storage | CSI và phiên bản, StorageClass RWO, binding mode, reclaim policy, quota và khả năng bind PVC. Cấu hình thử mặc định yêu cầu 10 GiB, 500m CPU và 512 MiB RAM cho PostgreSQL component trước overhead. Chốt thông số với lab. | Chưa xác minh |
| Registry và kho file | Host/project Harbor hoặc registry tương đương, đường dẫn kho chart/CRD/CLI nội bộ, log hoặc bằng chứng pull, quyền đọc và CA. | Chưa xác minh |
| Namespace và quyền | Namespace operator, PostgreSQL, client và danh tính chạy các lệnh. Operator cần quyền cài CRD và RBAC của chart. Runner kiểm tra dùng quyền trên các namespace đã giao, bao gồm quyền tạo Job trong namespace client. | Chưa xác minh |
| Mạng | Cluster DNS domain, đường runner → API/kho file, node runtime → registry, Pod → DNS/API nội bộ, client → PostgreSQL ClusterIP TCP/5432. Xác nhận policy chặn Internet với chủ môi trường và tiêu chí TLS database của lab. | Chưa xác minh |
| Git nội bộ, GitLab, Argo CD, IdP | Endpoint, phiên bản và khả năng truy cập **Chưa xác minh**. Theo dõi làm đầu vào các mốc GitOps và portal. | M0 dùng Helm/kubectl từ runner đã cấp quyền |

Máy/runner tin cậy CA của kho file và API server. Container runtime trên node cần tin cậy CA của registry trước khi pull. Tạo Secret pull-only cùng tên theo `M0_PULL_SECRET` trong mỗi namespace operator, PostgreSQL và client bằng kênh cấp quyền. Core chart truyền tên Secret tới operator qua `KUBEBLOCKS_IMAGE_PULL_SECRETS`; service account workload do controller tạo tham chiếu tên này ở namespace workload. Job kiểm tra dùng `imagePullSecrets` trực tiếp. [Core chart](https://github.com/apecloud/kubeblocks/blob/v1.0.2/deploy/helm/templates/deployment.yaml) · [Workload service account builder](https://github.com/apecloud/kubeblocks/blob/v1.0.2/pkg/controller/factory/builder.go)

## 2. Chuẩn bị artifact và đầu vào cục bộ

- Đội quản lý artifact chuyển các dòng `scope=m0` qua luồng được duyệt. Đối chiếu SHA-256 file và OCI index digest tại đích với BOM. Chart dùng tag khi tạo các image reference, vì vậy cần kiểm tra tag mirror bất biến, đúng digest và còn đủ manifest/layer của kiến trúc node. Lưu bằng chứng kiểm tra để tái lập.
- Stage hai chart release và `kubeblocks_crds.yaml` từ kho nội bộ dưới đúng tên gói vào thư mục `M0_ARTIFACT_DIR`. Cài CLI từ dòng BOM tương ứng runner. Chart PostgreSQL đã có `kblib` nên chạy trực tiếp từ `.tgz`.
- Operator cài với tự động cài addon, conversion hook và DataProtection tắt. Pre-upgrade hook dùng chính image tools đã mirror. Addon còn khai báo OpsDefinition và ActionSet dự phòng. WAL-G trong BOM là dependency của ActionSet ngoài nhánh nghiệm thu M0. Snapshot controller/CRD, backup repo, storage provider cloud, addon của engine khác và image `kubeblocks-charts` dành cho các luồng chưa bật. Chart core vẫn đăng ký định nghĩa StorageProvider. [Core values upstream](https://github.com/apecloud/kubeblocks/blob/v1.0.2/deploy/helm/values.yaml) · [ActionSet WAL-G](https://github.com/apecloud/kubeblocks-addons/blob/v1.0.2/addons/postgresql/templates/actionset-wal-g.yaml)
- Sao chép [mẫu lab](../../deploy/lab/.env.example) và [mẫu PostgreSQL](../../deploy/lab/postgresql/.env.example) thành `.env.local` trong từng thư mục và điền giá trị đã xác minh. Git bỏ qua các file này. Nếu cần đổi storage size, requests/limits hay nhãn Pod client theo network policy, thêm `-f <đường-dẫn>.local.yaml` vào mảng `instance_values`. Chỉ lưu tham chiếu Secret.

Từ repo root trong Bash, với CLI ở `PATH`:

```bash
set -euo pipefail
source deploy/lab/.env.local
source deploy/lab/postgresql/.env.local

: "${M0_REGISTRY:?}" "${M0_PULL_SECRET:?}" "${M0_ARTIFACT_DIR:?}" "${M0_CONTEXT:?}"
: "${M0_KUBE_VERSION:?}" "${M0_CLUSTER_DOMAIN:?}" "${M0_OPERATOR_NS:?}"
: "${M0_POSTGRES_NS:?}" "${M0_STORAGE_CLASS:?}" "${M0_CLIENT_NS:?}"
[[ "$M0_REGISTRY" =~ ^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9][a-z0-9._-]*$ ]]

bom="$PWD/artifacts/m0/ARTIFACT_BOM.csv"
(
  cd "$M0_ARTIFACT_DIR"
  awk -F, '
    $1 == "chart" { print $6 "  " $2 "-" $3 ".tgz" }
    $1 == "crd" { print $6 "  " $2 }
  ' "$bom" | sha256sum --check
)

kb_chart="$M0_ARTIFACT_DIR/kubeblocks-1.0.2.tgz"
pg_chart="$M0_ARTIFACT_DIR/postgresql-1.0.2.tgz"
instance_chart=deploy/lab/postgresql/instance
core_values=(
  -f deploy/lab/kubeblocks.values.yaml
  --set-string "image.registry=$M0_REGISTRY"
  --set-string "image.imagePullSecrets[0].name=$M0_PULL_SECRET"
  --set-string 'extraEnvs[0].name=KUBERNETES_CLUSTER_DOMAIN'
  --set-string "extraEnvs[0].value=$M0_CLUSTER_DOMAIN"
)
addon_values=(
  -f deploy/lab/postgresql/addon.values.yaml
  --set-string "image.registry=$M0_REGISTRY"
)
instance_values=(--set-string "storageClass=$M0_STORAGE_CLASS")
smoke_values=(
  --set smoke.enabled=true
  --set-string "smoke.namespace=$M0_CLIENT_NS"
  --set-string "smoke.registry=$M0_REGISTRY"
  --set-string "smoke.clusterDomain=$M0_CLUSTER_DOMAIN"
  --set-string "smoke.pullSecret=$M0_PULL_SECRET"
  --set-string "smoke.credentialSecret=${M0_CLIENT_CREDENTIAL_SECRET:-}"
)
```

## 3. Render và đối chiếu

```bash
render_dir=$(mktemp -d)
helm lint "$kb_chart" --kube-version "$M0_KUBE_VERSION" "${core_values[@]}"
helm lint "$pg_chart" --kube-version "$M0_KUBE_VERSION" "${addon_values[@]}"
helm lint "$instance_chart" --kube-version "$M0_KUBE_VERSION" "${instance_values[@]}"

helm template kubeblocks "$kb_chart" -n "$M0_OPERATOR_NS" \
  --kube-version "$M0_KUBE_VERSION" "${core_values[@]}" > "$render_dir/operator.yaml"
helm template kb-addon-postgresql "$pg_chart" -n "$M0_OPERATOR_NS" \
  --kube-version "$M0_KUBE_VERSION" "${addon_values[@]}" > "$render_dir/addon.yaml"
helm template pg-m0 "$instance_chart" -n "$M0_POSTGRES_NS" \
  --kube-version "$M0_KUBE_VERSION" "${instance_values[@]}" > "$render_dir/instance.yaml"
helm template pg-m0 "$instance_chart" -n "$M0_POSTGRES_NS" \
  --kube-version "$M0_KUBE_VERSION" "${instance_values[@]}" "${smoke_values[@]}" \
  --show-only templates/smoke.yaml > "$render_dir/smoke.yaml"
```

Rà image ở PodSpec, hooks (`helm template --is-upgrade` với operator), `ComponentVersion.spec.releases[].images`, giá trị image trong env controller và ActionSet. Các image đang dùng phải nằm dưới `M0_REGISTRY`. Bản render có thể chứa Secret do chart sinh. Giữ render trên runner và lọc trước khi chia sẻ.

## 4. Triển khai trên lab đã được giao

Xác nhận context trước khi thao tác. Kiểm tra phiên bản node, namespace đã chuẩn bị, StorageClass, quyền runner và tình trạng CRD/release hiện hữu. Dùng cluster lab sạch hoặc xác nhận chủ sở hữu trước nếu có KubeBlocks đã cài. Chốt cửa sổ chặn Internet egress cho runner, node và workload. Giữ các đường nội bộ đã duyệt. Thu bằng chứng một truy cập Internet thử từ mạng tương ứng bị chặn theo quy trình lab.

```bash
k=(kubectl --context "$M0_CONTEXT")
"${k[@]}" version
"${k[@]}" get nodes -L kubernetes.io/arch
"${k[@]}" get storageclass "$M0_STORAGE_CLASS"
"${k[@]}" api-resources --api-group=apps.kubeblocks.io

"${k[@]}" apply --server-side -f "$M0_ARTIFACT_DIR/kubeblocks_crds.yaml"
"${k[@]}" wait --for=condition=Established --timeout=120s \
  -f "$M0_ARTIFACT_DIR/kubeblocks_crds.yaml"

helm install kubeblocks "$kb_chart" --kube-context "$M0_CONTEXT" \
  --namespace "$M0_OPERATOR_NS" --skip-crds --wait --timeout 5m "${core_values[@]}"
helm install kb-addon-postgresql "$pg_chart" --kube-context "$M0_CONTEXT" \
  --namespace "$M0_OPERATOR_NS" --wait --timeout 5m "${addon_values[@]}"

"${k[@]}" get clusterdefinitions.apps.kubeblocks.io postgresql
"${k[@]}" get componentdefinitions.apps.kubeblocks.io postgresql-17-1.0.2
"${k[@]}" get componentversions.apps.kubeblocks.io postgresql
"${k[@]}" apply --dry-run=server --validate=strict -f "$render_dir/instance.yaml"
"${k[@]}" apply -f "$render_dir/instance.yaml"
```

Nếu có lỗi, xem event, RBAC, admission, webhook, phiên bản CRD và trạng thái Helm trước khi chạy lại. Với `ImagePullBackOff`, kiểm tra node CA, Secret đúng namespace, image ref/tag và manifest kiến trúc. Với PVC pending, kiểm tra CSI, mount, quota và volume binding. Khi chỉ cần dừng PoC, giữ dữ liệu với `DoNotTerminate`. Việc đổi policy để xóa PostgreSQL/PVC cần phạm vi dọn lab được giao riêng.

## 5. Xác nhận Ready, sau đó kiểm tra SQL

```bash
pg=( "${k[@]}" -n "$M0_POSTGRES_NS" )
client=( "${k[@]}" -n "$M0_CLIENT_NS" )

"${pg[@]}" wait --for=jsonpath='{.status.phase}'=Running --timeout=10m \
  clusters.apps.kubeblocks.io/pg-m0
"${pg[@]}" wait --for=condition=Ready --timeout=5m pod \
  -l app.kubernetes.io/instance=pg-m0,apps.kubeblocks.io/component-name=postgresql
"${pg[@]}" get pods,pvc,services -l app.kubernetes.io/instance=pg-m0
"${pg[@]}" get endpointslices -l kubernetes.io/service-name=pg-m0-postgresql-postgresql
```

Dùng namespace và nhãn đại diện cho đường mạng client thực tế. Job mặc định ở cùng namespace lấy `kbprobe` do KubeBlocks tạo với quyền `pg_monitor`. Trường hợp này chờ `"${pg[@]}" wait --for=condition=SystemAccountProvision --timeout=5m components.apps.kubeblocks.io/pg-m0-postgresql`. Khi client ở namespace khác, điền `M0_CLIENT_CREDENTIAL_SECRET` với tài khoản lab được cấp quyền và keys `username`, `password` trong namespace client. Job dùng TLS `require` để kiểm tra kết nối có mã hóa. Nếu lab yêu cầu xác minh danh tính server, cần CA PostgreSQL và cấu hình `verify-full` trước khi nghiệm thu theo policy đó. [Tên Service và Secret do operator sinh](https://github.com/apecloud/kubeblocks/blob/v1.0.2/pkg/constant/pattern.go) · [Tài khoản addon](https://github.com/apecloud/kubeblocks-addons/blob/v1.0.2/addons/postgresql/templates/cmpd.yaml)

```bash
"${client[@]}" apply --dry-run=server --validate=strict -f "$render_dir/smoke.yaml"
"${client[@]}" create -f "$render_dir/smoke.yaml"
"${client[@]}" wait --for=condition=Complete --timeout=150s job/pg-m0-sql-smoke
"${client[@]}" logs job/pg-m0-sql-smoke
```

Job chỉ in `1` khi `SHOW server_version_num` trả `170005` và `SELECT 1` trả `1`. Nếu cần lặp, lưu bằng chứng và xóa Job smoke cũ hoặc đặt tên riêng cho lần thử tiếp theo. Với lỗi SQL, kiểm tra endpoint Ready, DNS, policy TCP/5432, TLS và trạng thái account.

## Bằng chứng nghiệm thu

- Ghi UTC, commit, phiên bản cluster/node và thời gian chặn Internet. Lưu bằng chứng mirror digest, Pod image refs và `imageID` cho operator, init container, PostgreSQL, sidecar và client. Kết hợp event pull và nhật ký registry hoặc lượt chạy trên node sạch để phân biệt pull nội bộ với cache.
- Ghi riêng Helm install, Cluster phase, Pod Ready, PVC Bound, EndpointSlice có endpoint sẵn sàng và kết quả SQL. Nếu môi trường có GitOps, ghi Sync thành trạng thái riêng.
- Lọc Secret, token, CA private key và thông tin hạ tầng theo quy định. Đính kèm log SQL chỉ gồm đầu ra đã lọc.

Bootstrap đã kiểm tra tĩnh với dữ liệu giả lập. Bằng chứng API lab, pull qua Harbor/private CA, PVC, Ready và SQL khi chặn Internet còn chờ.
