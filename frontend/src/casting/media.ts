// Take or pick one photo or video for the casting meeting. Same camera rules as the daily shoot (camera.tsx).
import * as ImagePicker from "expo-image-picker";

import type { Shot } from "@/lib/api";
import { isWeb, notify } from "@/lib/platform";

export async function pickShot(kind: "images" | "videos", source: "camera" | "library"): Promise<Shot | null> {
  if (source === "camera") {
    if (!isWeb) {
      const perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) {
        notify("카메라 권한이 필요해", "설정에서 나엔터의 카메라 접근을 켜줘.");
        return null;
      }
    }
    const r = await ImagePicker.launchCameraAsync({
      mediaTypes: [kind], quality: 0.9, ...(kind === "videos" ? { videoMaxDuration: 5 } : {}),
    });
    return r.canceled ? null : r.assets[0];
  }
  const r = await ImagePicker.launchImageLibraryAsync({ mediaTypes: [kind], quality: 0.9 });
  return r.canceled ? null : r.assets[0];
}
