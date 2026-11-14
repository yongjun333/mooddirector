// 캐스팅 미팅 4: the first-impression report. Honest, with a way to handle every weak point (the server enforces that).
import { useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { Reading } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Button, Card, Label } from "@/lib/ui";

export default function Report({ reading, onNext }: { reading: Reading; onNext: () => void }) {
  const [showWhy, setShowWhy] = useState(false);
  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.wrap}>
        <Text style={s.kicker}>첫인상 리포트</Text>
        <Text style={s.quote}>{reading.first_impression}</Text>
        {reading.needs_review ? (
          <Text style={s.warn}>이번 읽기는 사람이 한 번 더 확인해야 해. 참고만 해줘.</Text>
        ) : null}

        <Section title="살릴 것" items={reading.keep} />
        <Section title="피할 것" items={reading.avoid} />
        <Card>
          <Label>지금 끌어올릴 것</Label>
          <Text style={s.item}>{reading.boost}</Text>
        </Card>

        {reading.evidence?.length ? (
          <View style={{ gap: space.xs }}>
            <Button label={showWhy ? "근거 닫기" : "근거 보기"} variant="outline" onPress={() => setShowWhy((v) => !v)} />
            {showWhy && reading.evidence.map((e, i) => <Text key={i} style={s.why}>· {e}</Text>)}
          </View>
        ) : null}

        <Button label="다음" onPress={onNext} />
      </ScrollView>
    </SafeAreaView>
  );
}

function Section({ title, items }: { title: string; items: string[] }) {
  if (!items?.length) return null;
  return (
    <Card>
      <Label>{title}</Label>
      {items.map((t, i) => <Text key={i} style={s.item}>• {t}</Text>)}
    </Card>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  quote: { fontSize: 22, fontWeight: "800", lineHeight: 32, color: colors.ink },
  warn: { fontSize: 13, color: colors.warn, fontWeight: "600" },
  item: { fontSize: 15, lineHeight: 23, color: colors.ink },
  why: { fontSize: 13, lineHeight: 20, color: colors.sub },
});
