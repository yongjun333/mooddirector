// Small shared pieces so every screen keeps the same sizes and touch targets (44pt+).
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View, type ViewStyle } from "react-native";

import { colors, space } from "./theme";

export function Button({
  label, onPress, disabled, busy, variant = "solid", color = colors.ink, style,
}: {
  label: string; onPress: () => void; disabled?: boolean; busy?: boolean;
  variant?: "solid" | "outline"; color?: string; style?: ViewStyle;
}) {
  const solid = variant === "solid";
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!disabled || !!busy, busy: !!busy }}
      onPress={onPress}
      disabled={disabled || busy}
      style={({ pressed }) => [
        s.btn,
        solid ? { backgroundColor: color } : { borderWidth: 1.5, borderColor: color, backgroundColor: colors.bg },
        (disabled || pressed) && { opacity: 0.55 },
        style,
      ]}
    >
      {busy ? <ActivityIndicator color={solid ? "#FFFFFF" : color} /> : (
        <Text style={[s.btnText, { color: solid ? "#FFFFFF" : color }]}>{label}</Text>
      )}
    </Pressable>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[s.card, style]}>{children}</View>;
}

export function Bubble({ children }: { children: ReactNode }) {
  return (
    <View style={s.bubble}>
      <Text style={s.bubbleText}>{children}</Text>
    </View>
  );
}

export function Choice({
  label, selected, onPress, color = colors.ink, sub,
}: { label: string; selected: boolean; onPress: () => void; color?: string; sub?: string }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[s.choice, selected && { borderColor: color, backgroundColor: colors.card }]}
    >
      <View style={[s.dot, selected && { backgroundColor: color, borderColor: color }]} />
      <View style={{ flex: 1 }}>
        <Text style={s.choiceText}>{label}</Text>
        {sub ? <Text style={s.choiceSub}>{sub}</Text> : null}
      </View>
    </Pressable>
  );
}

export function Label({ children }: { children: ReactNode }) {
  return <Text style={s.label}>{children}</Text>;
}

const s = StyleSheet.create({
  btn: { minHeight: 52, borderRadius: 999, alignItems: "center", justifyContent: "center", paddingHorizontal: space.l },
  btnText: { fontSize: 15, fontWeight: "700" },
  card: { backgroundColor: colors.card, borderRadius: 14, padding: 14, gap: 6 },
  bubble: {
    alignSelf: "flex-start", maxWidth: "88%", backgroundColor: colors.bg, borderWidth: 1, borderColor: "#EDEDED",
    borderTopLeftRadius: 4, borderTopRightRadius: 18, borderBottomRightRadius: 18, borderBottomLeftRadius: 18,
    paddingVertical: 12, paddingHorizontal: 14,
  },
  bubbleText: { fontSize: 15, lineHeight: 23, color: colors.ink },
  label: { fontSize: 12, fontWeight: "700", color: colors.sub },
  choice: {
    minHeight: 52, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 10,
    borderRadius: 14, borderWidth: 1.5, borderColor: colors.line, backgroundColor: colors.bg,
  },
  dot: { width: 18, height: 18, borderRadius: 9, borderWidth: 1.5, borderColor: "#A1A1AA" },
  choiceText: { fontSize: 15, fontWeight: "600", color: colors.ink },
  choiceSub: { fontSize: 12, color: colors.sub, marginTop: 2 },
});
