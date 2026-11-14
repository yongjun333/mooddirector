// 캐스팅 미팅 3: the interview, manager voice, one question per screen.
// Order: why they start → A/B "who do you want to be" → time and makeup → what they can do right now → topics.
// It never asks "what kind of person are you": that is read from photos and daily shoots instead.
import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { Ability, Interview as Answers, Library } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Choice } from "@/lib/ui";
import { ABILITY_CHOICES, MINUTES, PAIRS, TOPICS } from "./data";

const STEPS = ["why", ...PAIRS.map((p) => p.id), "time", "abilities", "topics"] as const;
type Step = (typeof STEPS)[number];
const AB_IDS = new Set<string>(PAIRS.map((p) => p.id));

export default function Interview({
  library, value, onChange, onDone, onBack,
}: { library: Library | null; value: Answers; onChange: (v: Answers) => void; onDone: () => void; onBack: () => void }) {
  const [i, setI] = useState(0);
  const [picks, setPicks] = useState<Record<string, -1 | 1>>({});
  const step: Step = STEPS[i];
  const set = (patch: Partial<Answers>) => onChange({ ...value, ...patch });

  const skipped = (idx: number, v: Answers) => v.let_manager_decide && AB_IDS.has(STEPS[idx]);
  const visibleSteps = STEPS.filter((_, idx) => !skipped(idx, value));
  const position = visibleSteps.indexOf(step) + 1;

  function go(dir: 1 | -1, v = value) {
    let j = i + dir;
    while (j >= 0 && j < STEPS.length && skipped(j, v)) j += dir;
    if (j < 0) return onBack();
    if (j >= STEPS.length) return onDone();
    setI(j);
  }

  function letManagerDecide() {
    const v = { ...value, let_manager_decide: true, ab: [] };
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

  // The strong-makeup item means nothing to someone who chose grooming only.
  const abilityItems = (library?.abilities ?? []).filter((a) => a.id !== "strong_makeup" || value.wants_makeup);
  const setAbility = (id: string, a: Ability) => set({ abilities: { ...value.abilities, [id]: a } });
  const allCan = () => set({ abilities: Object.fromEntries(abilityItems.map((a) => [a.id, "can" as Ability])) });

  function leaveTimeStep() {
    // Drop an answer that no longer applies.
    if (!value.wants_makeup && value.abilities.strong_makeup) {
      const { strong_makeup: _gone, ...rest } = value.abilities;
      onChange({ ...value, abilities: rest });
    }
    go(1);
  }

  return (
    <SafeAreaView style={s.safe}>
      <View style={s.top}>
        <Pressable accessibilityRole="button" accessibilityLabel="이전" onPress={() => go(-1)} hitSlop={12}>
          <Text style={s.back}>‹ 이전</Text>
        </Pressable>
        <Text style={s.count}>{position}/{visibleSteps.length}</Text>
      </View>
      <View style={s.bar}><View style={[s.fill, { width: `${(position / visibleSteps.length) * 100}%` }]} /></View>

      <ScrollView contentContainerStyle={s.wrap} keyboardShouldPersistTaps="handled">
        {step === "why" && (<>
          <Bubble>왜 시작하려고 해? 한 줄이면 돼. 나중에 힘들 때 내가 다시 꺼내줄게.</Bubble>
          <TextInput
            value={value.motivation}
            onChangeText={(t) => set({ motivation: t })}
            placeholder="예: 나도 사람들 앞에 서보고 싶어서"
            placeholderTextColor={colors.muted}
            maxLength={120}
            multiline
            style={s.input}
            accessibilityLabel="시작하는 이유"
          />
          <Button label={value.motivation.trim() ? "다음" : "넘어가기"} onPress={() => go(1)} />
        </>)}

        {pair && (<>
          <Bubble>{pair.axis === "temperature" ? "둘 중에 너라면 어느 쪽이 되고 싶어?" : "이번엔 이 중에서 너라면 어느 쪽이 되고 싶어?"}</Bubble>
          {([[-1, pair.a], [1, pair.b]] as const).map(([pick, side]) => (
            <Pressable key={pick} accessibilityRole="button" accessibilityLabel={side.text} onPress={() => pickAb(pick)}
              style={[s.card, { backgroundColor: side.color }]}>
              <Text style={s.cardText}>{side.text}</Text>
            </Pressable>
          ))}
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
          <Button label="다음" onPress={leaveTimeStep} />
        </>)}

        {step === "abilities" && (<>
          <Bubble>이건 지금 당장 할 수 있는지만 알려줘. 못 한다고 해도 괜찮아, 할 수 있는 것부터 시작할게. 해볼게는 내가 작은 연습으로 하나씩 만들어줄게.</Bubble>
          <Button label="전부 할 수 있어" variant="outline" onPress={allCan} />
          {abilityItems.map((a) => (
            <View key={a.id} style={s.ability}>
              <Text style={s.abilityLabel}>{a.label}</Text>
              {a.hard ? <Text style={s.abilitySub}>못 해로 고르면 이 선은 절대 넘지 않을게.</Text> : null}
              <View style={s.seg}>
                {ABILITY_CHOICES.map((c) => {
                  const on = value.abilities[a.id] === c.id;
                  return (
                    <Pressable key={c.id} accessibilityRole="button" accessibilityState={{ selected: on }}
                      accessibilityLabel={`${a.label} ${c.label}`} onPress={() => setAbility(a.id, c.id)}
                      style={[s.segBtn, on && s.segOn]}>
                      <Text style={[s.segText, on && { color: "#FFFFFF" }]}>{c.label}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>
          ))}
          <Text style={s.note}>고르지 않은 건 할 수 있는 걸로 볼게.</Text>
          <Button label="다음" onPress={() => go(1)} />
        </>)}

        {step === "topics" && (<>
          <Bubble>매일 꾸준히 찍을 수 있을 것 같은 얘기는? 최대 3개. 하나도 못 고르겠으면 그냥 넘어가, 내가 정할게.</Bubble>
          {TOPICS.map((t) => (
            <Choice key={t.id} label={t.label} selected={value.topics.includes(t.id)}
              onPress={() => set({ topics: toggle(value.topics, t.id, 3) })} />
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
  input: { minHeight: 88, borderWidth: 1, borderColor: "#D4D4D8", borderRadius: 12, padding: 14, fontSize: 15, color: colors.ink, textAlignVertical: "top" },
  ability: { gap: 6, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.line },
  abilityLabel: { fontSize: 15, fontWeight: "700", color: colors.ink },
  abilitySub: { fontSize: 12, color: colors.sub },
  seg: { flexDirection: "row", gap: 8 },
  segBtn: { flex: 1, minHeight: 44, borderRadius: 999, borderWidth: 1.5, borderColor: colors.line, alignItems: "center", justifyContent: "center" },
  segOn: { backgroundColor: colors.ink, borderColor: colors.ink },
  segText: { fontSize: 13, fontWeight: "700", color: colors.ink },
  note: { fontSize: 12, color: colors.muted, textAlign: "center" },
});
