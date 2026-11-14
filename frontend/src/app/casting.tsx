// 캐스팅 미팅 (가입 직후 1회): intro → profile shots → interview → first impression → contract → concept candidates → welcome.
// Shown whenever the signed-in adult has no concept book yet. Once the first impression and interview are saved on the
// server, closing the app costs nothing: the meeting resumes at the report.
import { useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";

import {
  ApiError, createConceptBook, getCandidates, getCasting, getLibrary, readImpression, saveInterview,
  type Candidate, type Candidates as CandidatesResult, type ConceptBook, type GrowthId, type Interview as Answers,
  type Library, type Reading,
} from "@/lib/api";
import { notify } from "@/lib/platform";
import { useSession } from "@/lib/session";
import Candidates from "@/casting/Candidates";
import { EMPTY_INTERVIEW, interviewNote } from "@/casting/data";
import Growth from "@/casting/Growth";
import Interview from "@/casting/Interview";
import Photos, { type ProfileMedia } from "@/casting/Photos";
import Report from "@/casting/Report";
import { Contract, Intro, Reading as ReadingScreen, Welcome } from "@/casting/Simple";

type Phase = "loading" | "intro" | "photos" | "interview" | "reading" | "report" | "contract" | "candidates" | "growth" | "welcome";

const RETAKE: Record<string, string> = {
  no_person: "사람이 안 보여. 얼굴이 나오게 다시 찍어줘.",
  multiple_people: "여러 명이 찍혔어. 혼자 나온 사진으로 부탁해.",
  face_hidden: "얼굴이 가려졌어. 가리는 것 없이 다시 찍어줘.",
  too_dark: "너무 어두워. 밝은 곳에서 다시 찍어줘.",
  too_blurry: "흔들렸어. 선명하게 다시 찍어줘.",
  heavy_filter: "필터가 심해서 읽기 어려워. 필터 없이 찍어줘.",
};

function readingError(e: unknown): string {
  if (e instanceof ApiError) {
    const retake = (e.detail as { retake?: string } | null)?.retake;
    if (e.status === 422 && retake) return RETAKE[retake] ?? RETAKE.no_person;
    if (e.status === 0) return e.message;
    if (e.status === 429) return "오늘은 분석을 다 썼어. 내일 다시 해보자.";
    if (e.status === 413) return "사진이나 영상이 너무 커. 영상을 빼거나 줄여서 다시 해줘.";
    if (e.status === 415) return "지원하지 않는 파일 형식이야. 사진은 JPEG·PNG·WebP로 부탁해.";
  }
  return "분석하지 못했어. 다시 해볼래?";
}

export default function Casting() {
  const { me, refresh } = useSession();
  const [phase, setPhase] = useState<Phase>("loading");
  const [library, setLibrary] = useState<Library | null>(null);
  const [media, setMedia] = useState<ProfileMedia>({ photos: [null, null, null], video: null });
  const [iv, setIv] = useState<Answers>(EMPTY_INTERVIEW);
  const [problem, setProblem] = useState<string | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [cands, setCands] = useState<CandidatesResult | null>(null);
  const [chosen, setChosen] = useState<Candidate | null>(null);
  const [book, setBook] = useState<ConceptBook | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        setLibrary(await getLibrary());
        if (me?.has_impression && me?.has_interview) {
          const saved = await getCasting();
          if (saved.impression && saved.interview) {
            setReading(saved.impression);
            setIv({ ...EMPTY_INTERVIEW, ...saved.interview });
            return setPhase("report");
          }
        }
      } catch {
        // fall through to the start: nothing is lost, the person can simply begin again
      }
      setPhase("intro");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function startReading() {
    const photos = media.photos.filter((p): p is NonNullable<typeof p> => !!p);
    if (photos.length === 0) return setPhase("photos");
    setPhase("reading");
    try {
      await saveInterview(iv);
      setReading(await readImpression(photos, media.video, interviewNote(iv), false));
      setProblem(null);
      setPhase("report");
    } catch (e) {
      setProblem(readingError(e));
      setPhase("photos");
    }
  }

  async function sign() {
    setBusy(true);
    try {
      const r = await getCandidates();
      setCands(r);
      setPhase("candidates");
    } catch (e) {
      notify("잠깐", e instanceof ApiError && e.status === 0 ? e.message : "후보를 만들지 못했어요. 다시 시도해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  // Picking a concept leads to the manager's growth suggestion; the concept book is written once that is answered.
  function pick(c: Candidate) {
    setChosen(c);
    setPhase("growth");
  }

  async function finish(growth: GrowthId) {
    if (!chosen) return;
    setBusy(true);
    try {
      setBook(await createConceptBook({
        mood: chosen.mood, genre: chosen.genre, beauty: chosen.beauty, beauty_level: chosen.beauty_level,
        topics: iv.topics, growth, test: cands?.test_first ?? false,
        keep: (reading?.keep ?? []).slice(0, 5), avoid: (reading?.avoid ?? []).slice(0, 5), reason: chosen.reason.slice(0, 200),
      }));
      setPhase("welcome");
    } catch (e) {
      notify("잠깐", e instanceof ApiError && e.status === 0 ? e.message : "콘셉트북을 만들지 못했어. 다시 눌러줘.");
    } finally {
      setBusy(false);
    }
  }

  const nickname = me?.nickname ?? "";
  switch (phase) {
    case "intro": return <Intro nickname={nickname} onStart={() => setPhase("photos")} />;
    case "photos": return <Photos value={media} onChange={setMedia} onNext={() => setPhase("interview")} problem={problem} />;
    case "interview":
      return <Interview library={library} value={iv} onChange={setIv} onDone={startReading} onBack={() => setPhase("photos")} />;
    case "reading": return <ReadingScreen />;
    case "report": return reading ? <Report reading={reading} onNext={() => setPhase("contract")} /> : null;
    case "contract": return <Contract onSign={sign} busy={busy} />;
    case "candidates":
      return cands && library ? (
        <Candidates library={library} candidates={cands.candidates} testFirst={cands.test_first} adapt={cands.adapt}
          practice={cands.practice} busy={busy} onPick={pick} />
      ) : null;
    case "growth":
      return chosen && library ? <Growth library={library} moodId={chosen.mood} busy={busy} onPick={finish} /> : null;
    case "welcome":
      return book ? (
        <Welcome nickname={nickname} moodName={book.mood.name} line={book.mood.line} accent={book.theme.accent} dark={book.theme.dark} onStart={refresh} />
      ) : null;
    default:
      return (
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: "#FFFFFF" }}>
          <ActivityIndicator color="#111111" />
        </View>
      );
  }
}
