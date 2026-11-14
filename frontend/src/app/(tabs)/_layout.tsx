import { Tabs } from "expo-router/tabs";

import { colors } from "@/lib/theme";

// Labels only for now: an icon set would add a dependency; real icons come with the design pass.
export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.ink,
        tabBarInactiveTintColor: colors.muted,
        tabBarIcon: () => null,
        tabBarIconStyle: { display: "none" },
        tabBarLabelStyle: { fontSize: 14, fontWeight: "700" },
        tabBarStyle: { borderTopColor: "#EDEDED" },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "매니저" }} />
      <Tabs.Screen name="camera" options={{ title: "촬영" }} />
      <Tabs.Screen name="me" options={{ title: "나" }} />
    </Tabs>
  );
}
