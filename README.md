# Mood Director

인플루언서를 해 보고 싶은 초보 크리에이터를 위한 **"AI 매니저" 앱**입니다. 기획사 매니저가 하듯 첫인상을 읽고, 어울리는 콘셉트를 같이 정하고, 매일 올릴 사진을 골라 다듬어 줍니다.

## 무엇을 하나

**1. 캐스팅 미팅: 첫인상 읽기와 콘셉트 매칭**

- 프로필 사진 1~3장과 **3초 자기소개 영상**을 올리면, 영상에서 프레임을 뽑아 사진과 함께 첫인상을 읽습니다.
- AI는 정해진 단어로만 첫인상을 설명하고, 단어마다 근거(보이는 것)를 붙입니다. 외모 점수는 매기지 않습니다.
- **AI가 넘으면 안 되는 선을 코드로 강제합니다.** 인종·민족 언급, 체중 감량 권유, 나이 숫자 추정, 콘셉트 직접 결정은 금지입니다. 규칙을 어긴 답은 다시 생성하고, 그래도 어기면 중립적인 문장으로 바꾼 뒤 사람이 검토하도록 표시합니다. 잘못된 답이 사용자에게 그대로 가지 않게 하기 위해서입니다.
- **콘셉트 후보 3개는 AI가 아니라 코드가 계산합니다.** 첫인상, A/B 사진 중 끌리는 쪽, 절대 싫은 방향, "첫인상과 친해진 뒤의 차이"를 입력으로 받습니다. 같은 답이면 항상 같은 후보가 나오고, 후보마다 왜 나왔는지 설명할 수 있습니다.

**2. 매일 체크인: 사진 고르기와 보정**

- **베스트 컷 선별**: 선명도, 눈 감김, 얼굴 크기와 잘림, 노출로 판정하고, 탈락한 컷에는 "다시 찍기" 사유를 알려 줍니다.
- **보정**: 화이트밸런스, 노출, 피부톤을 맞추고 4:5로 자릅니다. 피부 영역만 골라 보정해서 눈, 눈썹, 입술, 머리카락은 건드리지 않습니다.
- **캐러셀 구성**: 표지를 정하고, 비슷한 컷을 빼고, 세트 전체의 색과 밝기를 통일합니다.
- **AI 피드백**: Claude API(비전)로 사진마다 코멘트를 만듭니다.

## 기술

| 영역 | 사용 기술 |
|---|---|
| 앱 | React Native(Expo), TypeScript |
| API | Python, FastAPI |
| 이미지·영상 처리 | OpenCV(영상 프레임 추출 포함), NumPy, scikit-image, MediaPipe 얼굴 모델(TFLite) |
| AI | Claude API(비전) — 첫인상 읽기, 사진 피드백. 규칙 위반 시 재시도·중립 대체·검토 표시 |
| 데이터 | SQLAlchemy (기본 SQLite, PostgreSQL 전환 가능) |
| 인증·보관 | JWT, 원본 30일 후 자동 삭제, 계정 삭제 시 전체 삭제 |
| 테스트 | pytest, 테스트 함수 159개 |
| 개발 방식 | Claude Code로 구현, 기능 기획·기준값 조정·검수는 직접 |

## 기준값을 정한 과정 (예시)

- 눈 감김은 절대값만으로는 구분할 수 없었습니다. 감은 눈과 안경 쓴 뜬 눈의 수치가 겹쳤기 때문입니다. 그래서 **같은 세트에서 가장 많이 뜬 컷 대비 75% 미만**이면 깜빡임으로 처리했습니다.
- 선명도는 장면에 따라 달라집니다. 흰 벽이나 매끈한 피부 셀카는 실제보다 흐린 수치가 나왔습니다. 그래서 얼굴 영역 선명도를 따로 측정해 보완했습니다.

---

# 개발 문서


대충 찍은 사진을 피드용(4:5 JPEG)으로 바꿔주는 보정 엔진과 업로드 API.

## 구조
- `backend/app/skin.py` — 얼굴 피부 마스크(FaceMesh, 눈·눈썹·입술·머리카락 제외) + 주파수 분리 피부 보정(모공·수염 자국은 줄이되 질감 일부 유지). 로컬 대비·선명화는 피부에서 약화
- `backend/app/retouch.py` — 보정 파이프라인 (WB → 레벨 → 노출 → 피부톤 앵커 → 로컬 대비 → 프리셋 → 4:5 크롭 → 선명도)
- `backend/app/selection.py` — 여러 컷 중 베스트 선별 (선명도·눈 감김·얼굴 크기/잘림·노출, 판정과 다시 찍기 사유)
- `backend/app/carousel.py` — 캐러셀: 표지 선정, 비슷한 컷 제거(다양성), 가로·세로 프레이밍 교차 순서, 세트 단위 색·밝기 통일
- `backend/app/db.py`, `checkins.py`, `storage.py`, `feedback.py` — 사용자·체크인·사진·피드백 저장(SQLAlchemy, 기본 SQLite / `DATABASE_URL`로 Postgres), 일일 체크인 흐름과 연속 일수, 비전 모델 피드백
- `backend/app/main.py` — FastAPI (`POST /v1/retouch`, `POST /v1/pick`, `POST /v1/carousel`, `GET /health`)
- `backend/tests/` — 단위·API 테스트 (테스트 함수 159개)
- `backend/make_samples.py`, `backend/compare.py` — 샘플 생성, 전후 비교 이미지(`out/`)

## 실행
```
cd backend
pip install fastapi uvicorn opencv-python numpy pillow scikit-image pytest httpx python-multipart
python3 -m pytest -q
uvicorn app.main:app --reload
curl -F file=@photo.jpg -F preset=warm_film localhost:8000/v1/retouch -o out.jpg
```

## 인증·보관
- 로그인: `POST /v1/auth/login`(provider=kakao|apple|dev, token) → 우리 액세스 토큰(30일). 모든 `/v1/*` 경로는 `Authorization: Bearer`로 사용자 확정, 경로에 user_id 없음(`/v1/me/...`). 남의 사진은 404.
- 환경변수: `JWT_SECRET`(운영 필수), `AUTH_DEV=1`(로컬 전용 dev 로그인), `DATABASE_URL`, `PHOTO_DIR`, `ANTHROPIC_API_KEY`.
- 카카오는 토큰 검증 연결됨(실제 키로 미검증), 애플은 미구현(JWKS 검증 필요).
- 원본 컷은 30일 뒤 삭제(`retention.purge_originals`를 매일 스케줄러로 실행), 보정본은 유지. `DELETE /v1/me`는 계정·사진 전부 삭제.

## 알려진 한계 (다음 작업)
- 리프레시 토큰·로그인 시도 제한(rate limit) 없음. 피드백은 유료 API라 사용자별 일일 호출 한도 필요.
- 피드백은 `ANTHROPIC_API_KEY`가 있어야 동작. 실패해도 체크인(사진)은 저장되고 `feedback_status=failed`로 남음.
- 얼굴: MediaPipe BlazeFace(+FaceMesh 눈 개폐 EAR) TFLite를 `app/assets`에 번들, ai-edge-litert로 CPU 실행. 런타임/모델이 없으면 Haar로 폴백.
- 선명도는 장면 의존적: 흰 벽·매끈한 피부 셀카는 흐려 보이는 수치가 나옴. 블록 상위 1% 기준, `BLUR_FLOOR=70`(선명한 실사진 ≥80). 약한 흔들림은 단일 컷에선 통과할 수 있고, 여러 컷 비교에서 낮은 점수로 밀림.
- 얼굴 영역(눈·눈썹) 선명도도 함께 측정(`FACE_BLUR_FLOOR=65`). 확실히 흐린 사진(p04)만 추가로 잡았고 오판은 없음. 밤·노이즈 사진은 밝기 보정 때 노이즈가 선명도로 읽혀 수치가 부풀어 흔들린 컷을 놓칠 수 있음.
- 눈 감김: 절대 EAR로는 구분 불가(감은 눈 0.19~0.20 vs 안경 쓴 뜬 눈 0.20~). 같은 세트 안에서 가장 뜬 컷 대비 75% 미만이면 깜빡임으로 처리. 모든 컷이 감긴 경우·단일 컷은 못 잡음(`EAR_CLOSED=0.13`만 적용).
- 렌즈 플레어·역광 흐림은 '흔들림'으로 안내될 수 있음(사유 문구 개선 필요).
- 샘플 합성 이미지는 스튜디오 인물. 이미 잘 찍힌 사진은 보정 효과가 미세함(화이트밸런스·노출 보정이 deadband 안이면 거의 그대로).
- 화이트밸런스는 장면이 한쪽 색으로 쏠린 경우에 과소보정될 수 있음.
- 동기 API. 운영에서는 사전서명 URL 업로드 + Celery 작업 큐로 전환.
