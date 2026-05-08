# G2B 경기 계약현황 검색

경기도 시군구와 물품명 키워드로 나라장터 물품 계약현황을 조회하는 Streamlit 앱입니다.

## Streamlit Cloud 배포

1. 이 저장소를 GitHub에 push합니다.
2. Streamlit Cloud에서 `app.py`를 앱 진입점으로 선택합니다.
3. 앱의 Secrets에 아래 값을 추가합니다.

```toml
G2B_SERVICE_KEY = "공공데이터포털 Decoding 인증키"
```

인증키는 공개 저장소에 커밋하지 않습니다.

## 로컬 실행

이 PC에서는 기본 `python` 명령이 PATH에 없을 수 있어 번들 Python 경로를 사용합니다.

```powershell
$env:G2B_SERVICE_KEY="공공데이터포털 Decoding 인증키"
& 'C:\Users\Dscho-R9\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m streamlit run app.py
```

## 조회 정책

- 계약정보 API의 명세에서 조회 시작일/종료일의 고정 최대 기간 제한은 확인되지 않았습니다.
- 기간이 길면 `totalCount`가 커지고 호출 페이지가 많아지므로 월 단위 조회를 권장합니다.
- 앱은 첫 페이지 응답의 `totalCount`로 전체 페이지 수를 계산합니다.
- `전체 페이지 스캔`을 끄면 `최대 스캔 페이지`까지만 조회합니다. 남은 페이지가 있으면 결과 화면에 누락 가능성 경고를 표시합니다.
- 누락 없이 확인하려면 `전체 페이지 스캔`을 켜거나 기간을 더 작게 나누어 조회하세요.

## 사용 API

- 조달청 나라장터 계약정보서비스: 물품 계약 목록 조회
- 행정안전부 법정동코드 API: 경기도 시군구 목록 조회

법정동코드 API가 403 등으로 실패하면 앱은 내장된 경기도 시군구 목록으로 대체합니다.
