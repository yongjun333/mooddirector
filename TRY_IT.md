# 폰에서 직접 써보기

## 방법 A — 내 컴퓨터에서 실행하고 같은 와이파이의 폰으로 접속 (가장 빠름)
```
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export JWT_SECRET=$(python3 -c "import secrets;print(secrets.token_hex(32))")
export AUTH_DEV=1
export ANTHROPIC_API_KEY=sk-ant-...        # 피드백 카드용 (없어도 사진 보정은 됨)
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
폰 브라우저에서 `http://<컴퓨터 IP>:8000` (컴퓨터 IP: 맥 `ipconfig getifaddr en0`, 윈도우 `ipconfig`).
첫 호출은 모델 로딩 때문에 몇 초 걸립니다.

## 방법 B — 인터넷에 올리기 (Render / Fly.io / Railway 등 Docker 지원 서비스)
- `backend/` 폴더를 Docker로 배포 (Dockerfile 포함, 포트는 `PORT` 환경변수).
- 환경변수: `JWT_SECRET`, `AUTH_DEV=1`, `ANTHROPIC_API_KEY`
- 사진·DB는 `/data`에 저장되므로 **영구 디스크(Volume)를 /data에 연결**하세요. 연결하지 않으면 재시작 때 기록이 사라집니다.
- 공개 주소로 올리면 `AUTH_DEV=1`은 닉네임만으로 누구나 가입됩니다. 나 혼자/지인 테스트 때만 쓰고, 공개 전에 카카오 로그인으로 교체해야 합니다.

## 써보면서 봐주세요
- 고른 컷이 맞았는지, "다시 찍기" 판정이 억울하지 않았는지
- 보정본이 원본보다 나은지 (어두운 사진/색 쏠린 사진에서 차이가 큼)
- 오늘의 한마디가 구체적이고 빈말 같지 않은지
