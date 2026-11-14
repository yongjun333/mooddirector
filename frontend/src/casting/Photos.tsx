// 캐스팅 미팅 2: profile shots (front, 45 degrees, full body) and an optional 3-second self-introduction video.
import { useState } from "react";
import { Image, ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import type { Shot } from "@/lib/api";
import { colors, space } from "@/lib/theme";
import { Bubble, Button, Label } from "@/lib/ui";
import { PROFILE_SLOTS } from "./data";
import { pickShot } from "./media";

export type ProfileMedia = { photos: (Shot | null)[]; video: Shot | null };

export default function Photos({
  value, onChange, onNext, problem,
}: { value: ProfileMedia; onChange: (v: ProfileMedia) => void; onNext: () => void; problem: string | null }) {
  const [busy, setBusy] = useState(false);
  const count = value.photos.filter(Boolean).length;

  async function take(i: number, source: "camera" | "library") {
    setBusy(true);
    try {
      const shot = await pickShot("images", source);
      if (shot) onChange({ ...value, photos: value.photos.map((p, j) => (j === i ? shot : p)) });
    } finally { setBusy(false); }
  }

  async function takeVideo(source: "camera" | "library") {
    setBusy(true);
    try {
      const shot = await pickShot("videos", source);
      if (shot) onChange({ ...value, video: shot });
    } finally { setBusy(false); }
  }

  return (
    <SafeAreaView style={s.safe}>
      <ScrollView contentContainerStyle={s.wrap}>
        <Text style={s.kicker}>프로필 촬영</Text>
        <Bubble>꾸미지 말고 평소 모습으로 찍어줘. 밝은 곳에서, 필터 없이. 사진은 분석에만 쓰고 저장하지 않아.</Bubble>
        {problem ? <Text style={s.problem}>{problem}</Text> : null}

        {PROFILE_SLOTS.map((slot, i) => {
          const shot = value.photos[i];
          return (
            <View key={slot.id} style={s.slot}>
              <View style={s.preview}>
                {shot ? <Image source={{ uri: shot.uri }} style={s.img} accessibilityLabel={`${slot.label} 사진`} />
                  : <Text style={s.hint}>{slot.hint}</Text>}
              </View>
              <View style={s.side}>
                <Label>{slot.label}</Label>
                <Button label={shot ? "다시 찍기" : "찍기"} onPress={() => take(i, "camera")} disabled={busy} style={s.small} />
                <Button label="앨범에서" variant="outline" onPress={() => take(i, "library")} disabled={busy} style={s.small} />
              </View>
            </View>
          );
        })}

        <View style={s.slot}>
          <View style={[s.preview, { alignItems: "center", justifyContent: "center" }]}>
            <Text style={s.hint}>{value.video ? "영상을 골랐어" : "3초 자기소개 영상 (선택)"}</Text>
          </View>
          <View style={s.side}>
            <Label>영상</Label>
            <Button label={value.video ? "다시 찍기" : "찍기"} onPress={() => takeVideo("camera")} disabled={busy} style={s.small} />
            <Button label="앨범에서" variant="outline" onPress={() => takeVideo("library")} disabled={busy} style={s.small} />
          </View>
        </View>
        <Text style={s.note}>이름과 하고 싶은 말 한마디를 3초로. 영상이 있으면 표정 읽기가 더 정확해져.</Text>

        <Button label="다음" onPress={onNext} disabled={count === 0} />
        <Text style={s.note}>{count === 3 ? "세 장 모두 있어!" : `${count}/3장 · 세 장 다 있을수록 정확해`}</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.bg },
  wrap: { padding: space.l, gap: space.m },
  kicker: { fontSize: 12, letterSpacing: 2, fontWeight: "700", color: colors.ink },
  problem: { fontSize: 14, lineHeight: 21, color: colors.warn, fontWeight: "600" },
  slot: { flexDirection: "row", gap: space.m, alignItems: "stretch" },
  preview: { flex: 1.2, aspectRatio: 4 / 5, borderRadius: 14, backgroundColor: colors.card, overflow: "hidden", alignItems: "center", justifyContent: "center", padding: 8 },
  img: { width: "100%", height: "100%" },
  hint: { fontSize: 12, color: colors.muted, textAlign: "center" },
  side: { flex: 1, justifyContent: "center", gap: 8 },
  small: { minHeight: 44 },
  note: { fontSize: 12, color: colors.muted, textAlign: "center", lineHeight: 18 },
});
