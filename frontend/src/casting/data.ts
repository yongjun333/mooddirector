// Fixed wording and choices of the casting meeting. Ids match the backend (concepts.py, matching.py).
import type { Ability, Interview } from "@/lib/api";

export const EMPTY_INTERVIEW: Interview = {
  ab: [], abilities: {}, motivation: "", wants_makeup: true, minutes_per_day: 10, makeup_experience: true,
  topics: [], let_manager_decide: false,
};

export const ABILITY_CHOICES: { id: Ability; label: string }[] = [
  { id: "can", label: "할 수 있어" },
  { id: "try", label: "해볼게" },
  { id: "cant", label: "못 해" },
];

// One axis per pair: -1 is the cold / still side, 1 the warm / lively side. Text and colour cards stand in for photos.
export type Pair = { id: string; axis: "temperature" | "energy"; a: Side; b: Side };
type Side = { text: string; color: string };

export const PAIRS: Pair[] = [
  { id: "t1", axis: "temperature", a: { text: "말수는 적고 눈빛으로 말하는 사람", color: "#3F3F46" }, b: { text: "먼저 웃으며 말을 거는 사람", color: "#C2703D" } },
  { id: "t2", axis: "temperature", a: { text: "선을 지키고 천천히 마음을 여는 사람", color: "#52525B" }, b: { text: "처음부터 편하게 다가오는 사람", color: "#B9895B" } },
  { id: "t3", axis: "temperature", a: { text: "표정 변화 없이 서 있는 한 컷", color: "#475569" }, b: { text: "눈웃음이 번지는 한 컷", color: "#D08C60" } },
  { id: "e1", axis: "energy", a: { text: "천천히 걷다 멈춰서 돌아보는 영상", color: "#64748B" }, b: { text: "통통 튀듯 걷다 점프 컷으로 넘어가는 영상", color: "#E0742F" } },
  { id: "e2", axis: "energy", a: { text: "창가에 앉아 조용히 혼잣말", color: "#6B7280" }, b: { text: "친구랑 떠들듯 빠르고 신나는 말투", color: "#D9534F" } },
  { id: "e3", axis: "energy", a: { text: "한 컷을 길게 가져가는 편집", color: "#57534E" }, b: { text: "컷을 빠르게 이어붙이는 편집", color: "#D97706" } },
];

export const MINUTES = [
  { v: 5, label: "5분 안에" },
  { v: 10, label: "10분쯤" },
  { v: 20, label: "20분쯤" },
  { v: 30, label: "30분 이상" },
];

export const TOPICS = [
  { id: "dailylook", label: "데일리룩" },
  { id: "beauty", label: "뷰티·그루밍" },
  { id: "daily", label: "일상" },
];

export const KIND_LABEL: Record<string, string> = {
  recommended: "추천", fits: "어울리는 쪽", wants: "하고 싶은 쪽", next: "다음 후보",
};

export const PROFILE_SLOTS = [
  { id: "front", label: "정면", hint: "얼굴이 화면 가운데에 오게" },
  { id: "angle", label: "45도", hint: "고개를 살짝 돌려서" },
  { id: "full", label: "전신", hint: "발끝까지, 한 걸음 떨어져서" },
];

/** One line for the first-impression reading: why they are starting. Reference only. */
export function interviewNote(iv: Interview): string {
  const why = iv.motivation.trim();
  return why ? `시작하는 이유: ${why}`.slice(0, 300) : "";
}
