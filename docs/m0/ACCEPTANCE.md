# Trạng thái nghiệm thu M0

Chủ dự án xác nhận M0 đã hoàn thành ngày 2026-12-02. Git hiện có bộ Bootstrap tại commit `d88bac2d3937b595499840ca1b6978802e3e7e39` cùng kết quả kiểm tra tĩnh trong [PR Bootstrap M0](https://github.com/solution156/kubeblocks-dbaas/pull/1). PR còn là draft lúc kiểm tra. Repo và PR chưa có bằng chứng runtime đã lọc để kiểm chứng độc lập xác nhận này.

| Tiêu chí | Bằng chứng trong repo |
|---|---|
| Pin, BOM, cấu hình và render | Có ma trận, BOM và kết quả lint/render/schema tĩnh trong PR. |
| Artifact nội bộ | Còn thiếu mapping đích thực tế, digest hoặc SHA-256 ở đích và bằng chứng node pull từ mirror. |
| Kubernetes và storage | Còn thiếu phiên bản/distro, kiến trúc node, CSI/StorageClass và PVC Bound. |
| PostgreSQL chạy | Còn thiếu thời điểm UTC, Cluster Running, Pod Ready và EndpointSlice có endpoint sẵn sàng. |
| Air-gap và SQL | Còn thiếu bằng chứng chặn Internet và log `SELECT 1` từ client đi qua đường mạng dự kiến trong cùng cửa sổ thử. |

Có thể bổ sung đường dẫn tới bằng chứng đã lọc vào bảng này. Các bước thu bằng chứng nằm trong [runbook](RUNBOOK.md).
