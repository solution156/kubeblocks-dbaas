# M1 GitOps MVP

Một repo GitLab private cho mỗi project tạo biên quyền review và tránh việc người dùng đọc request của project khác. Pilot cần hai project với DB namespace, client namespace và GitLab project ID riêng. Argo CD đồng bộ từ `main` của từng repo. Catalog `postgres-dev@1` tạo một PostgreSQL 17.5.0 theo bộ pin M0. Instance định danh bằng project và tên nên hai project có thể dùng cùng tên trong namespace riêng.

## Bootstrap theo môi trường

1. Platform cấp hai repo riêng, seed `desired/.gitkeep` và bảo vệ `main`. Chặn direct push, force push và merge khi pipeline lỗi. Chỉ reviewer được cấp quyền merge. Bật reset approval khi commit thay đổi nếu edition hỗ trợ. Đối chiếu chế độ merged-results hoặc yêu cầu rebase trước khi merge, kể cả khi hai MR trùng tên. Xác nhận không có quyền ngoài project hoặc fork được truy cập runner. [GitLab protected branches](https://docs.gitlab.com/user/project/repository/branches/protected/)
2. Chép [mẫu cấu hình](../../deploy/gitops/environment.example.json) ra file cục bộ `*.local.json`. Điền `argoNamespace`, `clusterServer` đúng HTTPS origin trong Argo, `clusterDomain` và hai mục trong `projects`. Mỗi mục có `databaseNamespace`, `clientNamespace`, `storageClass`, `repoURL` HTTPS và `gitlabID` kiểu số. Đặt file trên runner trusted. Đảm bảo mỗi namespace có owner và quota phù hợp. Người dùng project chỉ có quyền trong client namespace của họ. Không cấp quyền tạo Pod hoặc sửa policy trong DB namespace.
3. Cấu hình GitLab CI từ nguồn quản trị độc lập với nội dung MR. Gắn checkout DBaaS đã pin ở `DBAAS_CODE_DIR`, cấu hình read-only ở `DBAAS_ENVIRONMENT` và project ID logic ở `DBAAS_PROJECT`. Gọi [check-merge-request.sh](../../deploy/gitops/check-merge-request.sh) cho MR nội bộ vào `main`. Dùng runner và token chỉ đọc repo để fetch base. Pipeline bắt buộc phải chạy trước merge, kể cả sau khi base tiến. Không cấp credential runtime cho job MR. Có thể cấu hình scanner Secret của GitLab theo edition để bắt nội dung cạnh biên hợp đồng như message/description. Validator bảo vệ cây sẽ merge bằng cách chỉ cho các file canonical.
4. Platform tạo AppProject và Application trong namespace Argo sau khi đã đăng ký repo qua kênh cấp quyền và cài CA nội bộ. Cài health script dưới key `resource.customizations.health.apps.kubeblocks.io_Cluster` trong `argocd-cm`. Argo chỉ được đồng bộ hai kind trong DB namespace tương ứng, `Cluster` và `NetworkPolicy`. AppProject là lớp kiểm tra của Argo. Quyền Kubernetes của Argo service account cũng cần được giới hạn theo cách cài thực tế. [Argo CD v3.6.3](https://github.com/argoproj/argo-cd/tree/v3.6.3/manifests) · [Health checks](https://argo-cd.readthedocs.io/en/stable/operator-manual/health/)
5. Xác minh CNI thi hành NetworkPolicy và không có policy song song cấp ingress rộng hơn. NetworkPolicy chỉ mở TCP/5432 từ client namespace của project và traffic nội bộ component. Giữ DNS, Kube API và Harbor theo policy môi trường. DBA cấp role SQL tối thiểu qua quy trình quản lý credential. Ứng dụng mount Secret do quy trình này cấp trong client namespace. Platform giữ quyền với Secret tài khoản hệ thống của operator ở DB namespace.

## Tạo request và render

Các biến `project`, `instance`, `env_file`, `request_file`, `project_repo` và `argo_objects` là đường dẫn/tên do môi trường gán. Từ repo DBaaS:

```bash
python3 -m dbaas.gitops --environment "$env_file" --project "$project" \
  argo > "$argo_objects"
printf '{"project":"%s","instance":"%s","offering":"postgres-dev@1"}\n' \
  "$project" "$instance" > "$request_file"
python3 -m dbaas.gitops --environment "$env_file" --project "$project" \
  render "$request_file" "$project_repo"
```

Commit ba file mới và mở MR trong repo project. Đối chiếu namespace, StorageClass, offering, NetworkPolicy và `terminationPolicy: DoNotTerminate`. Validate dùng Git object ở head/base. File cũ bất biến và nội dung mới phải trùng byte với spec do compiler tin cậy tạo. Chạy lại render cùng request giữ nguyên một bộ file. Lifecycle sửa/xóa và migration chạy qua quy trình platform riêng.

## Nghiệm thu trong lab được giao

```bash
kubectl --context "$context" -n "$argo_ns" get application "dbaas-$project" \
  -o jsonpath='{.status.sync.status}{" "}{.status.sync.revision}{" "}{.status.health.status}{"\n"}'
kubectl --context "$context" -n "$db_ns" wait --for=jsonpath='{.status.phase}'=Running \
  --timeout=10m "clusters.apps.kubeblocks.io/$instance"
kubectl --context "$context" -n "$db_ns" get clusters.apps.kubeblocks.io "$instance" \
  -o jsonpath='{.metadata.uid}{" "}{.metadata.generation}{" "}{.status.observedGeneration}{"\n"}'
kubectl --context "$context" -n "$db_ns" auth can-i get secrets \
  --as="system:serviceaccount:$other_client_ns:$other_client_sa"
```

- Ghi MR ID, merge SHA, Argo revision và Cluster UID. Sync lại cùng commit và so UID, số Cluster theo label `dbaas.kubeblocks.io/project`, PVC và Pod.
- Từ client của project, chạy `SELECT 1` với đúng credential và FQDN PostgreSQL. Từ Pod của project kia đã xác minh DNS, thử TCP tới cùng FQDN:5432 và xác nhận bị chặn. Ghi đầu ra authorization `no`, thử cả get Secret cụ thể và list Secrets. Lọc credential, logs và hạ tầng.
- Sync xác nhận spec trong Git đã đồng bộ. Ready cần trạng thái `Running` ở đúng generation. Kết nối SQL có bằng chứng riêng.

Kiểm tra repo dùng `python3 -m unittest discover -s tests -v`. Bảng [artifact M1](../../artifacts/m1/ARTIFACT_BOM.csv) thêm pin contract và runner cho M0. GitLab edition/version, Argo CD thực tế, CSI/CNI, runner, hai project và quyền truy cập lab chưa được cung cấp. Các phép thử MR → Sync → Ready, sync lặp trên lab và chặn cross-project còn chờ.
