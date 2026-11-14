// 촬영: take or pick 1-8 shots, the manager picks the best one and retouches it.
// Uses the system camera for now (works in Expo Go). The in-app camera with lens lock, distance check and pose
// guide (5번 결정) needs VisionCamera and a development build; it replaces this screen later.
import * as ImagePicker from "expo-image-picker";
import { router } from "expo-router";
import { useState } from "react";
import { Image, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ApiError, createCheckin, type Shot } from "@/lib/api";
import { setLastResult } from "@/lib/lastResult";
import { isWeb, notify } from "@/lib/platform";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Label } from "@/lib/ui";

const MAX_SHOTS = 8;

export default function Camera() {
  const [shots, setShots] = useState<Shot[]>([]);
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const left = MAX_SHOTS - shots.length;

  async function takePhoto() {
    if (!isWeb) {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        notify("카메라 권한이 필요해", "설정에서 나엔터의 카메라 접근을 켜줘.");
        return;
      }
    }
    const r = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.9 });
    if (!r.canceled) setShots((prev) => [...prev, ...r.assets].slice(0, MAX_SHOTS));
  }

  async function pickPhotos() {
    const r = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images"], allowsMultipleSelection: true, selectionLimit: left, quality: 0.9,
    });
    if (!r.canceled) setShots((prev) => [...prev, ...r.assets].slice(0, MAX_SHOTS));
  }

  async function send() {
    setBusy(true);
    try {
      const result = await createCheckin(shots, goal.trim());
      setLastResult(result);
      setShots([]);
      setGoal("");
      router.push("/result");
    } catch (e) {
      const msg = e instanceof ApiError
        ? e.status === 0 ? e.message
          : e.status === 413 ? "사진이 너무 커. 장수를 줄여서 다시 보내줘."
          : e.status === 429 ? "오늘은 여기까지 보낼 수 있어. 내일 다시 해보자."
          : "사진을 처리하지 못했어. 다시 보내줄래?"
        : "사진을 처리하지 못했어. 다시 보내줄래?";
      notify("잠깐", msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={s.safe} edges={["top"]}>
      <ScrollView contentContainerStyle={s.wrap} keyboardShouldPersistTaps="handled">
        <Text style={s.kicker}>오늘의 촬영</Text>
        <Bubble>같은 자세로 여러 장 찍어줘. 제일 잘 나온 한 장은 내가 고르고 보정할게.</Bubble>

        <View style={s.grid}>
          {shots.map((shot, i) => (
            <Pressable
              key={shot.uri + i}
              accessibilityRole="button"
              accessibilityLabel={`${i + 1}번째 사진 빼기`}
              onPress={() => setShots((prev) => prev.filter((_, j) => j !== i))}
              style={s.thumbWrap}
            >
              <Image source={{ uri: shot.uri }} style={s.thumb} />
              <Text style={s.remove}>빼기</Text>
            </Pressable>
          ))}
          {shots.length === 0 && (
            <View style={s.empty}><Text style={s.emptyText}>아직 사진이 없어</Text></View>
          )}
        </View>

        <View style={s.row}>
          <Button label="찍기" onPress={takePhoto} disabled={left === 0 || busy} style={{ flex: 1 }} />
          <Button label="앨범에서" variant="outline" onPress={pickPhotos} disabled={left === 0 || busy} style={{ flex: 1 }} />
        </View>
        <Text style={s.hint}>{shots.length}/{MAX_SHOTS}장 · 3장 이상이면 고르기가 정확해져</Text>

        <View style={{ gap: space.xs }}>
          <Label>오늘의 한 줄 (선택)</Label>
          <TextInput
            value={goal}
            onChangeText={setGoal}
            placeholder="예: 출근룩, 카페 창가"
            placeholderTextColor={colors.muted}
            maxLength={300}
            style={s.input}
            accessibilityLabel="오늘의 한 줄"
          />
        </View>

        <Button label={busy ? "고르는 중…" : "매니저에게 보내기"} onPress={send} disabled={shots.length === 0} busy={busy} />
        {busy && <Text style={s.hint}>사진이 많으면 30초쯤 걸려.</Text>}
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  thumbWrap: { width: "31%", aspectRatio: 4 / 5, borderRadius: 10, overflow: "hidden", backgroundColor: colors.card },
  thumb: { width: "100%", height: "100%" },
  remove: {
    position: "absolute", right: 6, bottom: 6, fontSize: 11, fontWeight: "700", color: colors.ink,
    backgroundColor: "#FFFFFF", paddingHorizontal: 6, paddingVertical: 2, borderRadius: 6, overflow: "hidden",
  },
  empty: { width: "100%", height: 140, borderRadius: 14, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#A1A1AA", alignItems: "center", justifyContent: "center" },
  emptyText: { fontSize: 14, color: colors.muted },
  row: { flexDirection: "row", gap: space.s },
  hint: { fontSize: 12, color: colors.muted, textAlign: "center" },
  input: { height: 48, borderWidth: 1, borderColor: "#D4D4D8", borderRadius: 12, paddingHorizontal: 14, fontSize: 15, color: colors.ink },
});
