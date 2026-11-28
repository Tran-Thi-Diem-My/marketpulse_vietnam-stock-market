import { EmptyDataState } from './ui/CardShell';

export function BenchmarkUnavailable() {
  return <EmptyDataState
    label="Thiếu dữ liệu VN-Index cùng phiên để so sánh"
    hint="ALL dùng VN-Index (HOSE) làm benchmark; các chỉ báo vẫn tính trên cả ba sàn. Giá trị Net Breadth và EW Return xem trong mục 9 chỉ báo thị trường."
  />;
}
