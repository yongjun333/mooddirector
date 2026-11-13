// 매니저 (홈): the manager speaks first. Today's state comes from the latest check-in.
// The real conversation (아침 "오늘의 연출", 저녁 리마인드) needs a manager-chat API; this is its first step.
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Image, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { listCheckins, photoSource, type Checkin } from "@/lib/api";
import { setLastResult } from "@/lib/lastResult";
import { useSession } from "@/lib/session";
import { colors, space, STAGE_LABEL } from "@/lib/theme";
import { Bubble, Button } from "@/lib/ui";

function todayKst(): string {
  return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

export default function Manager() {
  const { me } = useSession();
  const [items, setItems] = useState<Checkin[]>([]);
  const [streak, setStreak] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listCheckins();
      setItems(r.checkins);
      setStreak(r.streak);
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  const name = me?.nickname ?? "";
  const today = items.find((c) => c.date === todayKst() && c.verdict === "ok");
  const last = items[0];

  return (
    <SafeAreaView style={s.safe} edges={["top"]}>
      <ScrollView contentContainerStyle={s.wrap} refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}>
        <View style={s.head}>
          <Text style={s.kicker}>담당 매니저</Text>
          <Text style={s.stage}>{STAGE_LABEL[me?.stage ?? "trainee"]}{streak > 0 ? ` · 연속 ${streak}일` : ""}</Text>
        </View>

        {error && <Bubble>서버랑 연결이 잠깐 끊겼어. 아래로 당겨서 다시 불러와줘.</Bubble>}

        {today ? (
          <>
            <Bubble>{name}, 오늘 촬영 끝났어. 고른 컷 다시 볼래?</Bubble>
            {today.photo_url && <Image source={photoSource(today.photo_url)} style={s.photo} accessibilityLabel="오늘 고른 사진" />}
            <Button label="오늘 결과 보기" variant="outline" onPress={() => { setLastResult(today); router.push("/result"); }} />
          </>
        ) : (
          <>
            <Bubble>{name}, 왔어? 오늘 컷 아직 없어.</Bubble>
            <Bubble>
              {last?.feedback?.next_shot ? `어제 말한 거 기억나? ${last.feedback.next_shot}` : "부담 갖지 말고 오늘 입은 옷 그대로 몇 장만 찍어서 보내줘."}
            </Bubble>
            <Button label="지금 찍으러 가기" onPress={() => router.navigate("/camera")} />
          </>
        )}

        {items.length > 1 && (
          <View style={{ gap: space.s }}>
            <Text style={s.section}>지난 기록</Text>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
              {items.filter((c) => c.photo_url).slice(0, 10).map((c) => (
                <View key={c.id} style={{ gap: 4 }}>
                  <Image source={photoSource(c.photo_url!)} style={s.mini} accessibilityLabel={`${c.date} 사진`} />
                  <Text style={s.date}>{c.date.slice(5).replace("-", ".")}</Text>
                </View>
              ))}
            </ScrollView>
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: "#FAFAFA" },
  wrap: { padding: space.l, gap: space.m },
  head: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  stage: { fontSize: 13, fontWeight: "700", color: colors.sub },
  photo: { width: "70%", aspectRatio: 4 / 5, borderRadius: 14, backgroundColor: colors.card },
  section: { fontSize: 15, fontWeight: "700", color: colors.ink },
  mini: { width: 84, height: 105, borderRadius: 10, backgroundColor: colors.card },
  date: { fontSize: 11, color: colors.muted },
});
