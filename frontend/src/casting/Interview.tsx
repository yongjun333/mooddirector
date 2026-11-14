// 캐스팅 미팅 3: the interview. One question per screen, manager voice. "모르겠어요, 정해주세요" is on the picking questions.
import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { Interview as Answers, Library } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Choice } from "@/lib/ui";
import { GROWTH, LEVEL3, MINUTES, PAIRS, TOPICS } from "./data";

const STEPS = ["first", "close", ...PAIRS.map((p) => p.id), "refuse", "time", "topics", "growth"] as const;
type Step = (typeof STEPS)[number];
const SKIPPABLE = new Set<string>([...PAIRS.map((p) => p.id), "refuse"]);

export default function Interview({
  library, value, onChange, onDone, onBack,
}: { library: Library | null; value: Answers; onChange: (v: Answers) => void; onDone: () => void; onBack: () => void }) {
  const [i, setI] = useState(0);
  const [picks, setPicks] = useState<Record<string, -1 | 1>>({});
  const step: Step = STEPS[i];
  const set = (patch: Partial<Answers>) => onChange({ ...value, ...patch });

  const visible = (idx: number) => !(value.let_manager_decide && SKIPPABLE.has(STEPS[idx]));
  const visibleSteps = STEPS.filter((_, idx) => visible(idx));
  const position = visibleSteps.indexOf(step) + 1;

  function go(dir: 1 | -1, v = value) {
    let j = i + dir;
    while (j >= 0 && j < STEPS.length && v.let_manager_decide && SKIPPABLE.has(STEPS[j])) j += dir;
    if (j < 0) return onBack();
    if (j >= STEPS.length) return onDone();
    setI(j);
  }

  function letManagerDecide() {
    const v = { ...value, let_manager_decide: true, ab: [], refuse_moods: [], refuse_beauties: [] };
    setPicks({});
    onChange(v);
    go(1, v);
  }

  const pair = PAIRS.find((p) => p.id === step);
  const pickAb = (pick: -1 | 1) => {
    const next = { ...picks, [step]: pick };
    setPicks(next);
    const v = { ...value, let_manager_decide: false,
      ab: PAIRS.filter((p) => next[p.id]).map((p) => ({ axis: p.axis, picked: next[p.id] })) };
    onChange(v);
    go(1, v);
  };

  const toggle = (list: string[], id: string, max = 99) =>
    list.includes(id) ? list.filter((x) => x !== id) : list.length < max ? [...list, id] : list;

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.top}>
        <Pressable accessibilityRole="button" accessibilityLabel="이전" onPress={() => go(-1)} hitSlop={12}>
          <Text style={s.back}>‹ 이전</Text>
        </Pressable>
        <Text style={s.count}>{position}/{visibleSteps.length}</Text>
      </View>
      <View style={s.bar}><View style={[s.fill, { width: `${(position / visibleSteps.length) * 100}%` }]} /></View>

      <ScrollView contentContainerStyle={s.wrap}>
        {step === "first" && (<>
          <Bubble>먼저 하나만 물어볼게. 친구들이 널 처음 봤을 때 어떤 느낌이라고 해?</Bubble>
          {LEVEL3.map((o) => (
            <Choice key={o.id} label={o.label} selected={value.first_impression === o.id}
              onPress={() => { const v = { ...value, first_impression: o.id }; onChange(v); go(1, v); }} />
          ))}
        </>)}

        {step === "close" && (<>
          <Bubble>그럼 친해진 뒤에는?</Bubble>
          {LEVEL3.map((o) => (
            <Choice key={o.id} label={o.label} selected={value.after_close === o.id}
              onPress={() => { const v = { ...value, after_close: o.id }; onChange(v); go(1, v); }} />
          ))}
        </>)}

        {pair && (<>
          <Bubble>{pair.axis === "temperature" ? "둘 중에 더 끌리는 쪽은?" : "이번엔 이 중에서 끌리는 쪽은?"}</Bubble>
          {([[-1, pair.a], [1, pair.b]] as const).map(([pick, side]) => (
            <Pressable key={pick} accessibilityRole="button" accessibilityLabel={side.text} onPress={() => pickAb(pick)}
              style={[s.card, { backgroundColor: side.color }]}>
              <Text style={s.cardText}>{side.text}</Text>
            </Pressable>
          ))}
          <Button label="모르겠어요, 정해주세요" variant="outline" onPress={letManagerDecide} />
        </>)}

        {step === "refuse" && (<>
          <Bubble>죽어도 하기 싫은 게 있으면 골라줘. 그쪽은 후보에서 뺄게. 없으면 그냥 넘어가도 돼.</Bubble>
          <Text style={s.group}>분위기</Text>
          {library?.moods.map((m) => (
            <Choice key={m.id} label={m.name} sub={m.line} selected={value.refuse_moods.includes(m.id)}
              onPress={() => set({ refuse_moods: toggle(value.refuse_moods, m.id, library.moods.length - 3) })} />
          ))}
          <Text style={s.group}>뷰티</Text>
          {library?.beauties.map((b) => (
            <Choice key={b.id} label={b.name} sub={b.focus} selected={value.refuse_beauties.includes(b.id)}
              onPress={() => set({ refuse_beauties: toggle(value.refuse_beauties, b.id) })} />
          ))}
          <Button label="다음" onPress={() => go(1)} />
          <Button label="모르겠어요, 정해주세요" variant="outline" onPress={letManagerDecide} />
        </>)}

        {step === "time" && (<>
          <Bubble>매일 꾸미는 데 시간을 얼마나 쓸 수 있어? 적어도 괜찮아, 거기에 맞춰서 짤게.</Bubble>
          {MINUTES.map((m) => (
            <Choice key={m.v} label={m.label} selected={value.minutes_per_day === m.v} onPress={() => set({ minutes_per_day: m.v })} />
          ))}
          <Text style={s.group}>메이크업은?</Text>
          <Choice label="해보고 싶어" selected={value.wants_makeup} onPress={() => set({ wants_makeup: true })} />
          <Choice label="그루밍 위주로 할래" sub="피부 정돈, 눈썹, 헤어" selected={!value.wants_makeup} onPress={() => set({ wants_makeup: false })} />
          <Text style={s.group}>해본 적 있어?</Text>
          <Choice label="해본 적 있어" selected={value.makeup_experience} onPress={() => set({ makeup_experience: true })} />
          <Choice label="거의 처음이야" selected={!value.makeup_experience} onPress={() => set({ makeup_experience: false })} />
          <Button label="다음" onPress={() => go(1)} />
        </>)}

        {step === "topics" && (<>
          <Bubble>어떤 얘기를 찍어보고 싶어? 최대 3개. 하나도 못 고르겠으면 그냥 넘어가, 내가 정할게.</Bubble>
          {TOPICS.map((t) => (
            <Choice key={t.id} label={t.label} selected={value.topics.includes(t.id)}
              onPress={() => set({ topics: toggle(value.topics, t.id, 3) })} />
          ))}
          <Button label="다음" onPress={() => go(1)} />
        </>)}

        {step === "growth" && (<>
          <Bubble>몸도 같이 키워볼래? 원하면 생활 습관 위주로 챙겨줄게. 식단은 전문가와 상의하는 게 맞아.</Bubble>
          {GROWTH.map((g) => (
            <Choice key={g.id} label={g.label} selected={value.growth === g.id} onPress={() => set({ growth: g.id })} />
          ))}
          <Button label="인터뷰 끝, 사진 분석하기" onPress={onDone} />
        </>)}
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  top: { flexDirection: "row", justifyContent: "space-between", paddingHorizontal: space.l, paddingTop: space.s, minHeight: 44, alignItems: "center" },
  back: { fontSize: 15, fontWeight: "600", color: colors.ink },
  count: { fontSize: 12, color: colors.muted },
  bar: { height: 3, backgroundColor: colors.line, marginHorizontal: space.l, borderRadius: 2, overflow: "hidden" },
  fill: { height: 3, backgroundColor: colors.ink },
  wrap: { padding: space.l, gap: space.s },
  group: { fontSize: 13, fontWeight: "700", color: colors.ink, marginTop: space.s },
  card: { minHeight: 110, borderRadius: 16, padding: space.l, justifyContent: "flex-end" },
  cardText: { color: "#FFFFFF", fontSize: 17, fontWeight: "800", lineHeight: 25 },
});
