import { EmptyDataState } from './ui/CardShell';

export function BenchmarkUnavailable() {
  return <EmptyDataState
    label="ALL chưa cấu hình chỉ số đại diện"
    hint="Dữ liệu Net Breadth và EW Return vẫn có. Chọn HOSE, HNX hoặc UPCOM để so sánh với chỉ số cùng sàn; xem giá trị ALL trong mục 9 chỉ báo thị trường."
  />;
}
