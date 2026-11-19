
import os
import requests
from dotenv import load_dotenv

# Đọc thông tin API từ file .env
load_dotenv()

BASE_URL = os.getenv(
    "SSI_BASE_URL", "https://api.ssi.com.vn"
).rstrip("/")

API_KEY = os.getenv("SSI_API_KEY")
API_SECRET = os.getenv("SSI_API_SECRET")


class SSIClient:
    def __init__(self):
        if not API_KEY or not API_SECRET:
            raise ValueError(
                "Chưa cấu hình SSI_API_KEY hoặc SSI_API_SECRET trong .env"
            )

        self.session = requests.Session()
        self.access_token = None

    def authenticate(self):
        """Lấy Access Token từ SSI."""
        url = f"{BASE_URL}/api/v3/auth/token"

        response = self.session.post(
            url,
            json={
                "apiKey": API_KEY,
                "apiSecret": API_SECRET
            },
            timeout=30
        )

        response.raise_for_status()
        result = response.json()

        self.access_token = result.get("accessToken")

        if not self.access_token:
            raise RuntimeError(
                "SSI không trả về accessToken. "
                f"Các trường phản hồi: {list(result.keys())}"
            )

        self.session.headers.update({
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        })

        print("Xác thực SSI thành công!")
        return True



    def get(self, endpoint, params=None):
        """Gọi API dữ liệu thị trường SSI."""

        if not self.access_token:
            self.authenticate()

        url = f"{BASE_URL}{endpoint}"

        # Gửi yêu cầu đến SSI
        response = self.session.get(
            url,
            params=params,
            timeout=30
        )

        # Kiểm tra và hiển thị lỗi API
        if not response.ok:
            print("\n=== SSI API ERROR ===", flush=True)
            print("HTTP Status:", response.status_code, flush=True)
            print("Response:", response.text[:2000], flush=True)
            print("=====================", flush=True)

        # Báo lỗi nếu yêu cầu không thành công
        response.raise_for_status()

        # Trả về dữ liệu JSON
        return response.json()

    def get_securities(self, board="HOSE"):
        """Lấy danh sách chứng khoán theo sàn."""
        return self.get(
            "/api/v3/data/securitiesByBoard",
            {"board": board}
        )


    def get_ohlc(self, symbol, from_date, to_date):
        """Lấy dữ liệu giá OHLCV theo ngày."""
        return self.get(
            "/api/v3/data/ohlc",
            {
                "symbol": symbol,
                "from": from_date,
                "to": to_date,
                "timeFrame": "1d",
                "pageIndex": 1,
                "pageSize": 100
            }
        )

