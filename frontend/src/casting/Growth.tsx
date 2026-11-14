// 캐스팅 미팅 6.5: after the concept is picked the manager suggests a body direction that comes from that concept.
// Mostly posture: it helps every concept and does not read as "lose weight". The person can take another direction or decline.
import { useState } from "react";
import { ScrollView, StyleSheet, Text } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { GrowthId, Library } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Choice } from "@/lib/ui";

export default function Growth({
  library, moodId, busy, onPick,
}: { library: Library; moodId: string; busy: boolean; onPick: (g: GrowthId) => void }) {
  const [others, setOthers] = useState(false);
  const hint = library.growth_hint[moodId];
  const label = (id: GrowthId) => library.growth.find((g) => g.id === id)?.label ?? id;
  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.wrap}>
        <Text style={s.kicker}>매니저 제안</Text>
        {hint ? <Bubble>{hint.line}</Bubble> : null}
        <Bubble>원하면 생활 습관 위주로 챙겨줄게. 식단은 전문가와 상의하는 게 맞아. 안 해도 컨셉은 그대로야.</Bubble>
        {hint ? <Button label={`같이 해볼래 · ${label(hint.growth)}`} onPress={() => onPick(hint.growth)} busy={busy} /> : null}
        <Button label="다른 방향 보기" variant="outline" onPress={() => setOthers((v) => !v)} disabled={busy} />
        {others && library.growth.filter((g) => g.id !== "none").map((g) => (
          <Choice key={g.id} label={g.label} selected={false} onPress={() => onPick(g.id)} />
        ))}
        <Button label="지금은 괜찮아" variant="outline" onPress={() => onPick("none")} disabled={busy} />
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
});
