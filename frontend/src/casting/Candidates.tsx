// 캐스팅 미팅 6: three concept candidates with a reason line each. Picking one writes the concept book.
import { useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { Candidate, Library } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Choice } from "@/lib/ui";
import { KIND_LABEL } from "./data";

export default function Candidates({
  library, candidates, testFirst, adapt, practice, busy, onPick,
}: {
  library: Library; candidates: Candidate[]; testFirst: boolean; adapt: string[]; practice: string[]; busy: boolean;
  onPick: (c: Candidate) => void;
}) {
  const [sel, setSel] = useState(0);
  const chosen = candidates[sel];
  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.wrap}>
        <Text style={s.kicker}>컨셉 후보</Text>
        <Bubble>
          {testFirst
            ? "정해달라고 했으니까 내가 골랐어. 2주 동안 해보고 반응을 보고 확정하자."
            : "세 가지를 골라봤어. 마음에 드는 걸로 시작하자. 4주마다 내가 다시 써줄게."}
        </Bubble>
        {candidates.map((c, i) => {
          const m = library.moods.find((x) => x.id === c.mood);
          const genre = library.genres.find((x) => x.id === c.genre)?.name;
          const beauty = library.beauties.find((x) => x.id === c.beauty)?.name;
          return (
            <View key={c.mood} style={s.item}>
              <View style={[s.swatch, { backgroundColor: m?.swatches[0]?.accent ?? colors.ink }]} />
              <View style={{ flex: 1 }}>
                <Choice
                  label={`${KIND_LABEL[c.kind] ?? "후보"} · ${m?.name ?? c.mood}`}
                  sub={`${m?.line ?? ""}\n${c.reason}\n${genre ?? ""} · ${beauty ?? ""}`.trim()}
                  selected={sel === i}
                  onPress={() => setSel(i)}
                  color={m?.swatches[0]?.accent ?? colors.ink}
                />
              </View>
            </View>
          );
        })}
        {adapt.length || practice.length ? (
          <View style={s.plan}>
            <Text style={s.planTitle}>너한테 맞춰서 이렇게 시작할게</Text>
            {adapt.map((t) => <Text key={t} style={s.planItem}>• {t}</Text>)}
            {practice.map((t) => <Text key={t} style={s.planItem}>• 연습: {t}</Text>)}
          </View>
        ) : null}
        <Button label="이 컨셉으로 시작" onPress={() => onPick(chosen)} busy={busy} />
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  item: { flexDirection: "row", alignItems: "stretch", gap: 10 },
  swatch: { width: 10, borderRadius: 5 },
  plan: { backgroundColor: colors.card, borderRadius: 14, padding: 14, gap: 4 },
  planTitle: { fontSize: 13, fontWeight: "700", color: colors.ink, marginBottom: 2 },
  planItem: { fontSize: 14, lineHeight: 21, color: colors.ink },
});
