import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { ActivityIndicator, View } from "react-native";

import { SessionProvider, useSession } from "@/lib/session";

function Root() {
  const { ready, me } = useSession();
  if (!ready) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: "#FFFFFF" }}>
        <ActivityIndicator color="#111111" />
      </View>
    );
  }
  const signedIn = !!me;
  const adult = !!me?.age_verified;
  const hasBook = !!me?.has_conceptbook;
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: "#FFFFFF" } }}>
      <Stack.Protected guard={!signedIn}>
        <Stack.Screen name="login" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && !adult}>
        <Stack.Screen name="age" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && adult && !hasBook}>
        <Stack.Screen name="casting" />
      </Stack.Protected>
      <Stack.Protected guard={signedIn && adult && hasBook}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="result" options={{ presentation: "modal" }} />
      </Stack.Protected>
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <SessionProvider>
      <StatusBar style="dark" />
      <Root />
    </SessionProvider>
  );
}
