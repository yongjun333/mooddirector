// 나: concept book (or the invitation to the casting meeting), account.
import { useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { deleteAccount, getConceptBook, type ConceptBook } from "@/lib/api";
import { useSession } from "@/lib/session";
import { colors, space, STAGE_LABEL } from "@/lib/theme";
import { Button, Card, Label } from "@/lib/ui";

const STAGES = ["trainee", "rookie", "rising", "star"] as const;
const STAGE_RANGE = ["~1천", "~1만", "~10만", "10만+"];

export default function Me() {
  const { me, logout } = useSession();
  const [book, setBook] = useState<ConceptBook | null | undefined>(undefined);

  useFocusEffect(useCallback(() => {
    getConceptBook().then(setBook).catch(() => setBook(null));
  }, []));

  const accent = book?.theme.dark ?? colors.ink;
  const stageIdx = Math.max(0, STAGES.indexOf(me?.stage ?? "trainee"));

  function confirmDelete() {
    Alert.alert("탈퇴할까요?", "사진, 콘셉트북, 기록이 바로 모두 삭제돼요. 되돌릴 수 없어요.", [
      { text: "취소", style: "cancel" },
      { text: "탈퇴", style: "destructive", onPress: async () => { await deleteAccount(); await logout(); } },
    ]);
  }

  return (
    <SafeAreaView style={s.safe} edges={["top"]}>
      <ScrollView contentContainerStyle={{ paddingBottom: space.xl }}>
        <View style={s.hero}>
          <Text style={s.heroKicker}>CONCEPT BOOK{book ? ` · VOL.${book.version}` : ""}</Text>
          <Text style={s.heroTitle}>{book ? book.mood.line : me?.nickname ?? ""}</Text>
          <Text style={s.heroBody}>
            {book ? `${book.mood.name} 분위기로 가고 있어. ${book.status === "test" ? "지금은 2주 테스트 중이야." : ""}`
              : book === null ? "아직 콘셉트북이 없어. 캐스팅 미팅에서 매니저가 같이 만들어줄 거야." : " "}
          </Text>
        </View>

        <View style={s.body}>
          {book && (
            <View style={s.cells}>
              {[["분위기", book.mood.name], ["스타일 장르", book.genre.name], ["뷰티 방향", book.beauty.name]].map(([k, v]) => (
                <View key={k} style={s.cell}><Text style={s.cellKey}>{k}</Text><Text style={s.cellVal}>{v}</Text></View>
              ))}
            </View>
          )}

          <View style={{ gap: space.s }}>
            <Text style={s.section}>성장 단계</Text>
            <View style={{ flexDirection: "row", gap: 6 }}>
              {STAGES.map((st, i) => (
                <View key={st} style={{ flex: 1, gap: 4 }}>
                  <View style={{ height: 4, borderRadius: 2, backgroundColor: i <= stageIdx ? accent : colors.line }} />
                  <Text style={[s.stageName, i === stageIdx && { color: colors.ink, fontWeight: "700" }]}>{STAGE_LABEL[st]}</Text>
                  <Text style={s.stageRange}>{STAGE_RANGE[i]}</Text>
                </View>
              ))}
            </View>
          </View>

          {book && (
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Card style={{ flex: 1 }}>
                <Label>살릴 것</Label>
                <Text style={s.item}>{book.content.keep.join(", ") || "캐스팅 미팅 뒤에 채워져"}</Text>
              </Card>
              <Card style={{ flex: 1 }}>
                <Label>피할 것</Label>
                <Text style={s.item}>{book.content.avoid.join(", ") || "캐스팅 미팅 뒤에 채워져"}</Text>
              </Card>
            </View>
          )}

          {book?.growth && book.content.growth !== "none" && (
            <Card>
              <Label>성장 목표 · {book.growth.label}</Label>
              <Text style={s.item}>지금 모습으로 보이게: {book.growth.show_now}</Text>
              <Text style={s.item}>이번 주 습관: {book.growth.habits.join(" · ")}</Text>
            </Card>
          )}

          {book === null && (
            <Card>
              <Label>캐스팅 미팅</Label>
              <Text style={s.item}>프로필 촬영, 인터뷰, 첫인상 리포트, 컨셉 고르기 순서로 진행돼. 다음 버전에서 열려.</Text>
            </Card>
          )}

          <View style={{ gap: space.s, marginTop: space.m }}>
            <Button label="로그아웃" variant="outline" onPress={logout} />
            <Button label="탈퇴하기" variant="outline" color={colors.sub} onPress={confirmDelete} />
          </View>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  hero: { backgroundColor: colors.ink, padding: space.l, paddingTop: 26, gap: space.s },
  heroKicker: { fontSize: 11, letterSpacing: 2, fontWeight: "700", color: "#D4D4D8" },
  heroTitle: { fontSize: 26, fontWeight: "900", lineHeight: 34, color: "#FFFFFF" },
  heroBody: { fontSize: 13.5, lineHeight: 21, color: "#D4D4D8" },
  body: { padding: space.l, gap: space.l },
  cells: { flexDirection: "row", gap: 8 },
  cell: { flex: 1, padding: 12, borderRadius: 12, backgroundColor: colors.card, gap: 3 },
  cellKey: { fontSize: 11, color: colors.muted },
  cellVal: { fontSize: 13, fontWeight: "700", color: colors.ink },
  section: { fontSize: 15, fontWeight: "700", color: colors.ink },
  stageName: { fontSize: 12, color: colors.sub },
  stageRange: { fontSize: 10.5, color: colors.muted },
  item: { fontSize: 13.5, lineHeight: 21, color: colors.ink },
});
