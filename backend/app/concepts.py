"""Concept library: the fixed set of moods, style genres and beauty directions a concept book is built from.

A concept book has three slots (decided 2026-11-13):
  mood    - impression and personality; sets the app accent colour, photo look, video grammar and caption tone
  genre   - the clothes direction
  beauty  - makeup or grooming plus hair

Colours belong to a mood, never to a person: they come from the mood's photo look, not from personal colour.
Names, colours and numbers are first drafts, to be replaced with what real users respond to.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Two axes every mood sits on, each from -1 to 1.
#   temperature: cold (-1) .. warm (1)
#   energy:      still (-1) .. lively (1)
AXES = ("temperature", "energy")
TOPICS = ("dailylook", "beauty", "daily")      # 데일리룩, 메이크업·그루밍, 일상


@dataclass(frozen=True)
class Swatch:
    name: str
    accent: str       # progress bars, stage badge
    dark: str         # buttons and text on white; must keep white text readable
    light: str        # card backgrounds


@dataclass(frozen=True)
class VideoGrammar:
    tempo: str                        # slow | mid | fast
    shot_seconds: tuple[float, float]  # how long each cut is filmed
    cut_seconds: tuple[float, float]   # how long each cut lasts after editing
    talking: bool                     # default: talks to camera or not
    caption_style: str
    effects: tuple[str, ...]          # at most three


@dataclass(frozen=True)
class Mood:
    id: str
    name: str
    line: str
    position: tuple[float, float]     # (temperature, energy)
    look: str                         # retouch preset key (app.retouch.PRESETS)
    swatches: tuple[Swatch, ...]      # first is the default, the rest are the allowed alternatives
    video: VideoGrammar
    caption_tone: str
    default_genre: str
    default_beauty: str


@dataclass(frozen=True)
class Genre:
    id: str
    name: str
    keywords: tuple[str, ...]
    styling: dict = field(default_factory=dict)   # common / for people who wear menswear / womenswear


@dataclass(frozen=True)
class Beauty:
    id: str
    name: str
    focus: str
    makeup: bool                       # False: grooming only (skin, brows, hair)
    steps: dict = field(default_factory=dict)     # quick (about 5 min) / full (about 15 min)


MOODS: dict[str, Mood] = {m.id: m for m in (
    Mood("calm", "차분함", "말수 적고 정돈된", (-0.3, -0.8), "cool_mute",
         (Swatch("차콜", "#3F3F46", "#27272A", "#E4E4E7"), Swatch("웜그레이", "#8A8174", "#5E574D", "#EFECE8"),
          Swatch("올리브", "#6B7A5E", "#4A5540", "#E8ECE3")),
         VideoGrammar("slow", (3, 4), (2, 3), False, "한 줄, 마침표 없이", ("느린 디졸브", "여백 자막")),
         "짧고 담담하게", "minimal", "shade"),
    Mood("warm", "따뜻함", "옆에 있을 것 같은 편안함", (0.8, -0.2), "warm_film",
         (Swatch("테라코타", "#C2603E", "#8F4328", "#F6E3DA"), Swatch("카멜", "#B08850", "#7D5F33", "#F3EADD"),
          Swatch("머스터드", "#C49A2C", "#86691A", "#F6EDD3")),
         VideoGrammar("mid", (2, 4), (1.5, 2.5), True, "말하듯 두 줄", ("부드러운 컷", "손글씨 자막")),
         "다정하게, 일상 얘기처럼", "natural", "flush"),
    Mood("chic", "도도함", "도도하고 세련된", (-0.8, 0.3), "cool_mute",
         (Swatch("딥 네이비", "#1E3A5F", "#12263F", "#DCE5F0"), Swatch("블랙", "#27272A", "#111111", "#E4E4E7"),
          Swatch("스틸블루", "#4A6A8A", "#33495F", "#E1E8EF")),
         VideoGrammar("fast", (2, 3), (0.5, 1), False, "영문 한 단어 또는 짧은 한 줄", ("하드 컷", "비트 맞춤")),
         "짧게, 설명하지 않기", "minimal", "defined"),
    Mood("fresh", "청량", "맑고 밝은 에너지", (0.4, 0.6), "soft_bright",
         (Swatch("스카이블루", "#4FA3E0", "#2A78B5", "#DCEEFA"), Swatch("민트", "#4FBFA5", "#267566", "#DCF3EC"),
          Swatch("코발트", "#3358C4", "#22408F", "#DEE5F7")),
         VideoGrammar("fast", (2, 3), (0.7, 1.2), True, "밝은 한 줄 + 이모지 하나", ("점프 컷", "밝은 플래시")),
         "밝고 가볍게", "casual", "clear_skin"),
    Mood("lovely", "사랑스러움", "다정하고 사랑스러운", (0.7, 0.4), "soft_bright",
         (Swatch("더스티 핑크", "#D98BA3", "#A25670", "#F9E3EA"), Swatch("로즈", "#C9566F", "#9A3B51", "#F7DEE3"),
          Swatch("라벤더", "#A18BD1", "#6F58A3", "#ECE6F7")),
         VideoGrammar("mid", (2, 3), (1, 2), True, "귀여운 말투 두 줄", ("줌 인", "스티커 자막")),
         "애교 조금, 질문으로 끝내기", "romantic", "flush"),
    Mood("deep", "깊은 무드", "진하고 강렬한", (-0.7, -0.5), "cool_mute",
         (Swatch("버건디", "#7A1F36", "#521325", "#EBD5DB"), Swatch("플럼", "#5E3A5E", "#3F263F", "#E6DCE6"),
          Swatch("딥레드", "#8E1B1B", "#5F1212", "#F0D6D6")),
         VideoGrammar("slow", (3, 5), (2, 4), False, "짧은 문장 하나, 여운", ("암전 전환", "슬로 모션")),
         "짧고 무게 있게", "classic", "mood"),
    Mood("free", "자유분방", "자유롭고 힙한", (-0.1, 0.95), "warm_film",
         (Swatch("번트 오렌지", "#D2691E", "#9E4D12", "#F8E2CE"), Swatch("블랙", "#27272A", "#111111", "#E4E4E7"),
          Swatch("라임", "#8DB43A", "#5E7A22", "#EAF2D8")),
         VideoGrammar("fast", (2, 3), (0.4, 0.8), True, "반말 한 줄, 대문자 영어 섞기", ("하드 컷", "그레인", "비트 맞춤")),
         "툭 던지듯", "street", "groom"),
    # Temperature gap: cold by default, warm when they smile. Two colours on purpose: ice for the base, coral for the turn.
    Mood("gap", "온도차", "차갑다가 웃을 때 반전", (-0.5, 0.0), "cool_mute",
         (Swatch("아이스 그레이 + 코랄", "#9AA5B1", "#4B5563", "#EEF1F4"), Swatch("차콜 + 코랄", "#3F3F46", "#27272A", "#F4E4E0")),
         VideoGrammar("mid", (2, 4), (0.8, 2.5), False, "차가운 한 줄 → 반전 한 줄", ("정적 컷에서 빠른 컷으로", "색 반전")),
         "처음엔 무심하게, 끝에 한마디 반전", "minimal", "shade"),
)}

GENRES: dict[str, Genre] = {g.id: g for g in (
    Genre("minimal", "미니멀", ("무채색", "여백", "핏"), {"common": "로고 없는 기본템, 핏과 소재로 승부"}),
    Genre("classic", "클래식", ("셔츠", "코트", "구두"), {"common": "단정한 셔츠·코트, 색은 세 가지 안에서"}),
    Genre("casual", "캐주얼", ("데님", "니트", "운동화"), {"common": "편한데 깔끔하게, 밝은 색 하나"}),
    Genre("natural", "내추럴", ("린넨", "면", "베이지"), {"common": "자연 소재, 구김도 분위기"}),
    Genre("romantic", "로맨틱", ("니트", "파스텔", "프릴"), {"common": "부드러운 소재와 파스텔 한 가지"}),
    Genre("street", "스트릿", ("오버핏", "그래픽", "캡"), {"common": "실루엣 크게, 포인트 아이템 하나"}),
    Genre("vintage", "빈티지", ("구제", "레트로", "필름"), {"common": "오래된 듯한 소재와 색, 하나만 새것"}),
)}

BEAUTIES: dict[str, Beauty] = {b.id: b for b in (
    Beauty("clear_skin", "맑은 피부", "윤기, 얇은 베이스", True,
           {"quick": ["톤업 또는 쿠션 얇게", "립밤"], "full": ["얇은 베이스", "하이라이터", "투명 립"]}),
    Beauty("flush", "생기", "블러셔, 혈색", True,
           {"quick": ["쿠션", "블러셔 한 번"], "full": ["베이스", "블러셔", "틴트 그라데이션"]}),
    Beauty("shade", "음영", "브라운 톤, 차분한 깊이", True,
           {"quick": ["베이스", "브라운 섀도 한 색"], "full": ["베이스", "섀도 두 색", "말린 장미 립"]}),
    Beauty("defined", "또렷", "눈매나 립 중 하나만 강조", True,
           {"quick": ["베이스", "아이라인 또는 립 하나"], "full": ["베이스", "아이라인", "또렷한 립", "눈썹 정리"]}),
    Beauty("mood", "무드", "진한 립, 스모키", True,
           {"quick": ["베이스", "진한 립"], "full": ["베이스", "스모키 섀도", "진한 립"]}),
    Beauty("groom", "그루밍 중심", "피부결, 눈썹, 헤어 정리", False,
           {"quick": ["세안 후 보습", "눈썹 결 정리", "헤어 고정"], "full": ["피부 정돈", "눈썹 다듬기", "헤어 스타일링", "립밤"]}),
)}


# 할 수 있는 것 체크리스트 (2026-11-14). The interview asks what a person can do right now, not who they are.
# Each item answers can / try / cant:
#   can  - nothing changes
#   try  - nothing changes in the candidates; the manager turns it into small practice missions later
#   cant - a soft penalty on the moods that lean on it (never removes a mood, so three candidates always come out),
#          beauty directions to avoid, and how the formats adapt so the person can still start today.
# hard=True items are a line the person drew: styling never goes there, whatever the concept.
@dataclass(frozen=True)
class Ability:
    id: str
    label: str
    penalty: dict = field(default_factory=dict)        # mood id -> points taken off the 0..1 total when "cant"
    avoid_beauties: tuple[str, ...] = ()
    adapt: str = ""                                    # how formats change when "cant"
    hard: bool = False


ABILITY_PENALTY = 0.12
ABILITIES: dict[str, Ability] = {a.id: a for a in (
    Ability("talk", "카메라 보고 말하기",
            {m: ABILITY_PENALTY for m in ("warm", "fresh", "lovely", "free")}, adapt="말 없는 포맷부터: 자막과 음악으로"),
    Ability("face", "얼굴이 다 나오게 찍기", adapt="얼굴 일부, 뒷모습, 거울 컷부터"),
    Ability("smile", "크게 웃기, 장난스러운 표정",
            {"fresh": ABILITY_PENALTY, "lovely": ABILITY_PENALTY, "free": 0.08, "gap": 0.05}, adapt="잔잔한 표정 컷 위주로"),
    Ability("cute", "귀여운 말투, 애교", {"lovely": 0.2}, adapt="애교 없는 말투로"),
    Ability("cool", "도도한 표정, 센 분위기", {"chic": 0.2, "deep": ABILITY_PENALTY, "free": 0.05}, adapt="부드러운 표정으로"),
    Ability("outside", "밖에서, 사람 있는 곳에서 찍기", adapt="집과 실내 위주로"),
    Ability("fullbody", "전신 찍기 (삼각대나 찍어줄 사람)", adapt="상반신과 거울 셀카 위주로"),
    Ability("strong_makeup", "진한 메이크업", avoid_beauties=("mood", "defined"), adapt="가벼운 메이크업으로"),
    Ability("revealing", "몸이 드러나는 옷", adapt="노출 없는 스타일링만", hard=True),
)}
ABILITY_ANSWERS = ("can", "try", "cant")

# 성장 목표는 인터뷰에서 묻지 않고, 고른 분위기에서 자연스럽게 제안한다 (2026-11-14). Mostly posture: it helps every
# concept and does not read as "lose weight". The person can still pick another direction or decline.
GROWTH_HINT: dict[str, tuple[str, str]] = {
    "calm": ("posture", "차분함은 자세에서 나와. 목이랑 어깨 라인만 잡아도 사진이 달라져."),
    "warm": ("posture", "편안해 보이는 건 힘 뺀 자세 덕분이야. 굽은 어깨만 펴도 따뜻함이 더 살아."),
    "chic": ("posture", "도도함은 자세가 반이야. 턱 각도랑 어깨 라인을 같이 잡아보자."),
    "fresh": ("posture", "청량은 가볍게 움직이는 컷이 많아. 걸음걸이랑 자세를 가볍게 다듬어보자."),
    "lovely": ("posture", "사랑스러움은 동작이 부드러워야 살아. 어깨 힘 빼는 자세부터 잡아보자."),
    "deep": ("posture", "깊은 무드는 멈춘 컷이 길어서 자세가 그대로 보여. 서 있는 자세부터 잡자."),
    "free": ("muscle", "자유분방은 움직임이 큰 컷이 많아. 체력이랑 몸 쓰는 걸 같이 키워보자."),
    "gap": ("posture", "차가운 기본 컷은 자세가 만들어. 반전 컷 표정은 내가 잡아줄게."),
}


def library() -> dict:
    """The whole library as plain data, for the app."""
    return {
        "axes": list(AXES), "topics": list(TOPICS),
        "moods": [asdict(m) for m in MOODS.values()],
        "genres": [asdict(g) for g in GENRES.values()],
        "beauties": [asdict(b) for b in BEAUTIES.values()],
        "abilities": [{"id": a.id, "label": a.label, "hard": a.hard} for a in ABILITIES.values()],
        "growth": [{"id": k, "label": v["label"]} for k, v in GROWTH.items()],
        "growth_hint": {m: {"growth": g, "line": line} for m, (g, line) in GROWTH_HINT.items()},
    }


# 성장 목표: opt-in body work that moves toward the chosen concept. Direction only, never numbers:
# no kg, calories, grams, fasting, drugs. Food specifics are left to a professional.
GROWTH = {
    "none":    {"label": "지금 모습 그대로", "habits": [], "show_now": "핏·각도·조명으로 지금 모습을 가장 좋게"},
    "muscle":  {"label": "피지컬 키우기", "habits": ["주 3회 이상 근력 운동 기록", "촬영 전 가벼운 운동으로 펌핑", "수면 시간 지키기", "단백질을 챙기는 식사"],
                "show_now": "어깨선이 사는 핏, 측면 빛, 낮은 앵글"},
    "lean":    {"label": "선 정리하기", "habits": ["주 3회 이상 걷기나 유산소 기록", "규칙적인 식사 시간", "수면 시간 지키기", "식단은 전문가와 정하기"],
                "show_now": "세로선을 만드는 핏, 정면보다 45도, 상의 길이 조절"},
    "posture": {"label": "자세·비율 교정", "habits": ["어깨·목 스트레칭 매일", "벽에 서서 자세 확인", "걸음걸이 영상으로 확인", "하이웨이스트나 상의 길이로 비율 잡기"],
                "show_now": "턱 당기기, 어깨 펴기, 체중을 한쪽 다리에 싣는 포즈"},
}
