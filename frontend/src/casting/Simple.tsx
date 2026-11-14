// Company screens of the casting meeting (black and white, formal voice) plus the waiting screen.
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { colors, space } from "@/lib/theme";
import { Button } from "@/lib/ui";

export function Intro({ nickname, onStart }: { nickname: string; onStart: () => void }) {
  return (
    <SafeAreaView style={s.safe}>
      <View style={[s.wrap, { justifyContent: "space-between" }]}>
        <View style={{ gap: space.s, marginTop: space.xl }}>
          <Text style={s.kicker}>CASTING MEETING</Text>
          <Text style={s.title}>{nickname}님,{"\n"}캐스팅 미팅을 시작할게요.</Text>
          <Text style={s.body}>사진 몇 장과 질문 몇 개로 15분쯤 걸려요. 사진은 분석에만 쓰고 저장하지 않아요. 첫인상 리포트가 나온 뒤에는 중간에 닫아도 이어서 할 수 있어요.</Text>
        </View>
        <Button label="시작하기" onPress={onStart} />
      </View>
    </SafeAreaView>
  );
}

export function Reading() {
  return (
    <SafeAreaView style={s.safe}>
      <View style={[s.wrap, { justifyContent: "center", alignItems: "center", gap: space.m }]}>
        <ActivityIndicator color={colors.ink} size="large" />
        <Text style={s.title2}>첫인상을 읽고 있어요</Text>
        <Text style={s.body}>사진이 많으면 30초쯤 걸려요. 화면을 닫지 말아 주세요.</Text>
      </View>
    </SafeAreaView>
  );
}

export function Contract({ onSign, busy }: { onSign: () => void; busy?: boolean }) {
  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={[s.wrap, { gap: space.l }]}>
        <View style={{ gap: space.s, marginTop: space.xl }}>
          <Text style={s.kicker}>소속 계약</Text>
          <Text style={s.title}>나엔터와 함께{"\n"}시작하시겠어요?</Text>
        </View>
        <View style={s.list}>
          {[
            "담당 매니저가 매일 먼저 연락드려요.",
            "촬영 안내, 보정, 피드백은 매니저가 맡아요.",
            "업로드는 언제나 직접 확인하신 뒤에만 해요.",
            "탈퇴하시면 사진과 기록을 바로 삭제해요.",
          ].map((t) => <Text key={t} style={s.item}>• {t}</Text>)}
        </View>
        <View style={s.notice}>
          <Text style={s.noticeText}>베타 기간에는 무료로 시작해요. 결제 정보는 받지 않아요.</Text>
        </View>
        <Button label="소속 계약하고 시작" onPress={onSign} busy={busy} />
      </ScrollView>
    </SafeAreaView>
  );
}

export function Welcome({ nickname, moodName, line, accent, dark, onStart }: {
  nickname: string; moodName: string; line: string; accent: string; dark: string; onStart: () => void;
}) {
  return (
    <SafeAreaView style={s.safe}>
      <View style={[s.wrap, { justifyContent: "space-between" }]}>
        <View style={{ gap: space.s, marginTop: space.xl }}>
          <Text style={s.kicker}>WELCOME</Text>
          <Text style={s.title}>{nickname}님,{"\n"}환영합니다.</Text>
          <Text style={s.body}>오늘부터 담당 매니저가 함께합니다. 첫 콘셉트는 '{moodName}' ({line})로 시작해요.</Text>
          <View style={[s.swatch, { backgroundColor: accent }]} accessibilityLabel={`${moodName} 포인트 색`} />
        </View>
        <Button label="시작하기" onPress={onStart} color={dark} />
      </View>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { flexGrow: 1, padding: space.l },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  title: { fontSize: 26, fontWeight: "900", lineHeight: 36, color: colors.ink },
  title2: { fontSize: 20, fontWeight: "800", color: colors.ink },
  body: { fontSize: 14, lineHeight: 22, color: colors.sub },
  list: { gap: 10 },
  item: { fontSize: 15, lineHeight: 23, color: colors.ink },
  notice: { backgroundColor: colors.card, borderRadius: 14, padding: 14 },
  noticeText: { fontSize: 14, fontWeight: "700", color: colors.ink },
  swatch: { width: 56, height: 56, borderRadius: 28, marginTop: space.s },
});
