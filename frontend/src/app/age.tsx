// 만 19세 이상 확인. Only the result is stored on the server, never the date of birth.
import { useState } from "react";
import { KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ApiError, verifyAge } from "@/lib/api";
import { useSession } from "@/lib/session";
import { colors, space } from "@/lib/theme";
import { Button } from "@/lib/ui";

function toIso(digits: string): string | null {
  if (digits.length !== 8) return null;
  const iso = `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`;
  const d = new Date(iso + "T00:00:00Z");
  return Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== iso ? null : iso;
}

function pretty(digits: string): string {
  const parts = [digits.slice(0, 4), digits.slice(4, 6), digits.slice(6, 8)].filter(Boolean);
  return parts.join(". ");
}

export default function Age() {
  const { me, refresh, logout } = useSession();
  const [digits, setDigits] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tooYoung, setTooYoung] = useState(false);
  const minAge = me?.min_age ?? 19;
  const iso = toIso(digits);

  async function submit() {
    if (!iso) return;
    setBusy(true);
    setError(null);
    try {
      await verifyAge(iso);
      await refresh();
    } catch (e) {
      if (e instanceof ApiError && e.status === 403) setTooYoung(true);
      else setError(e instanceof ApiError && e.status === 0 ? e.message : "확인하지 못했어요. 날짜를 다시 확인해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  if (tooYoung) {
    return (
      <SafeAreaView style={s.safe}>
        <View style={[s.wrap, { justifyContent: "center", gap: space.m }]}>
          <Text style={s.title}>지금은 만 {minAge}세 이상만{"\n"}소속할 수 있어요.</Text>
          <Text style={s.body}>입력하신 정보는 저장하지 않았어요. 이용 나이가 낮아지면 다시 알려드릴게요.</Text>
          <Button label="처음으로" variant="outline" onPress={logout} />
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={s.safe}>
      <KeyboardAvoidingView style={s.wrap} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <View style={{ gap: space.s, marginTop: space.xl }}>
          <Text style={s.kicker}>시작 전에</Text>
          <Text style={s.title}>만 {minAge}세 이상만{"\n"}소속할 수 있어요.</Text>
          <Text style={s.body}>확인되었다는 결과만 저장하고, 생년월일은 저장하지 않아요.</Text>
        </View>
        <View style={{ gap: space.s }}>
          <Text nativeID="birthLabel" style={s.label}>생년월일 8자리</Text>
          <TextInput
            accessibilityLabelledBy="birthLabel"
            value={pretty(digits)}
            onChangeText={(t) => setDigits(t.replace(/\D/g, "").slice(0, 8))}
            placeholder="YYYY. MM. DD"
            placeholderTextColor={colors.muted}
            keyboardType="number-pad"
            maxLength={12}
            style={s.input}
          />
          {digits.length === 8 && !iso && <Text style={s.error}>없는 날짜예요.</Text>}
          {error && <Text style={s.error}>{error}</Text>}
          <Button label="확인" onPress={submit} disabled={!iso} busy={busy} />
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { flex: 1, padding: space.l, justifyContent: "space-between" },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  title: { fontSize: 26, fontWeight: "900", lineHeight: 36, color: colors.ink },
  body: { fontSize: 14, lineHeight: 22, color: colors.sub },
  label: { fontSize: 13, fontWeight: "700", color: colors.ink },
  input: {
    height: 52, borderWidth: 1, borderColor: "#D4D4D8", borderRadius: 12, paddingHorizontal: 16, fontSize: 17, color: colors.ink,
  },
  error: { fontSize: 13, color: colors.warn },
});
