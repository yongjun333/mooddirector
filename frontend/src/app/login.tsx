// Company screen: black and white, 존댓말.
import { useState } from "react";
import { KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ApiError, API_URL, login } from "@/lib/api";
import { useSession } from "@/lib/session";
import { colors, space } from "@/lib/theme";
import { Button } from "@/lib/ui";

export default function Login() {
  const { refresh } = useSession();
  const [nick, setNick] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await login(nick);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError && e.status === 0 ? e.message : "로그인하지 못했어요. 잠시 후 다시 시도해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={s.safe}>
      <KeyboardAvoidingView style={s.wrap} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <View style={{ gap: space.s }}>
          <Text style={s.brand}>NA ENT.</Text>
          <Text style={s.title}>나엔터에 오신 걸{"\n"}환영합니다.</Text>
          <Text style={s.slogan}>나는 대표, 매니저는 직원.</Text>
        </View>
        <View style={{ gap: space.s }}>
          <Text nativeID="nickLabel" style={s.label}>활동명</Text>
          <TextInput
            accessibilityLabelledBy="nickLabel"
            value={nick}
            onChangeText={setNick}
            placeholder="매니저가 부를 이름"
            placeholderTextColor={colors.muted}
            autoCapitalize="none"
            maxLength={40}
            returnKeyType="go"
            onSubmitEditing={() => nick.trim() && submit()}
            style={s.input}
          />
          {error && <Text style={s.error}>{error}</Text>}
          <Button label="시작하기" onPress={submit} disabled={!nick.trim()} busy={busy} />
          <Text style={s.note}>테스트용 로그인이에요. 출시 전에 카카오 로그인으로 바뀌어요. 서버: {API_URL}</Text>
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { flex: 1, padding: space.l, justifyContent: "space-between" },
  brand: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink, marginTop: space.xl },
  title: { fontSize: 30, fontWeight: "900", lineHeight: 40, color: colors.ink },
  slogan: { fontSize: 15, color: colors.sub },
  label: { fontSize: 13, fontWeight: "700", color: colors.ink },
  input: {
    height: 52, borderWidth: 1, borderColor: "#D4D4D8", borderRadius: 12, paddingHorizontal: 16, fontSize: 16, color: colors.ink,
  },
  error: { fontSize: 13, color: colors.warn },
  note: { fontSize: 12, lineHeight: 18, color: colors.muted },
});
