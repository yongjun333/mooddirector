// 베스트 컷: the shot the manager picked, retouched, with the manager's feedback.
import { router } from "expo-router";
import { Image, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { photoSource } from "@/lib/api";
import { getLastResult } from "@/lib/lastResult";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Card, Label } from "@/lib/ui";

export default function Result() {
  const r = getLastResult();
  if (!r) {
    return (
      <SafeAreaView style={s.safe}>
        <View style={[s.wrap, { flex: 1, justifyContent: "center" }]}>
          <Bubble>보여줄 결과가 없어. 촬영 탭에서 다시 보내줘.</Bubble>
          <Button label="닫기" onPress={() => router.back()} />
        </View>
      </SafeAreaView>
    );
  }
  const fb = r.feedback;
  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.wrap}>
        <Text style={s.kicker}>{r.verdict === "retake" ? "다시 찍기" : "베스트 컷"}</Text>

        {r.photo_url && (
          <Image source={photoSource(r.photo_url)} style={s.photo} accessibilityLabel="매니저가 고르고 보정한 사진" />
        )}

        {r.message && <Bubble>{r.message}</Bubble>}

        {fb ? (
          <View style={{ gap: space.s }}>
            <Text style={s.headline}>{fb.headline}</Text>
            <Card>
              <Label>잘한 점</Label>
              {fb.good.map((g) => <Text key={g} style={s.item}>· {g}</Text>)}
            </Card>
            <Card>
              <Label>다음에 고칠 것</Label>
              <Text style={s.item}>{fb.fix}</Text>
            </Card>
            <Card>
              <Label>내일 찍을 컷</Label>
              <Text style={s.item}>{fb.next_shot}</Text>
            </Card>
          </View>
        ) : r.verdict === "ok" ? (
          <Text style={s.hint}>
            {r.feedback_status === "failed" ? "피드백을 만들지 못했어. 사진은 잘 골라뒀어." : "오늘은 피드백 없이 사진만 골랐어."}
          </Text>
        ) : null}

        {typeof r.streak === "number" && r.streak > 0 && <Text style={s.hint}>연속 {r.streak}일째 촬영 중</Text>}

        <Button label={r.verdict === "retake" ? "다시 찍으러 가기" : "확인"} onPress={() => router.back()} />
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  photo: { width: "100%", aspectRatio: 4 / 5, borderRadius: 14, backgroundColor: colors.card },
  headline: { fontSize: 20, fontWeight: "900", lineHeight: 28, color: colors.ink },
  item: { fontSize: 14.5, lineHeight: 22, color: colors.ink },
  hint: { fontSize: 13, color: colors.muted, textAlign: "center" },
});
