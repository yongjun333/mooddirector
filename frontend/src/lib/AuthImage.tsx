// A photo from our server (needs the login token): headers on the phone, a fetched blob URL on the web.
import { useEffect, useState } from "react";
import { Image, View, type ImageStyle } from "react-native";

import { photoBlobUrl, photoSource } from "./api";
import { isWeb } from "./platform";
import { colors } from "./theme";

export function AuthImage({ path, style, label }: { path: string; style: ImageStyle; label: string }) {
  const [webUri, setWebUri] = useState<string | null>(null);

  useEffect(() => {
    if (!isWeb) return;
    let url: string | null = null;
    let alive = true;
    photoBlobUrl(path).then((u) => {
      url = u;
      if (alive) setWebUri(u);
      else URL.revokeObjectURL(u);
    }).catch(() => {});
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [path]);

  if (isWeb) {
    return webUri
      ? <Image source={{ uri: webUri }} style={style} accessibilityLabel={label} />
      : <View style={[style, { backgroundColor: colors.card }]} accessibilityLabel={label} />;
  }
  return <Image source={photoSource(path)} style={style} accessibilityLabel={label} />;
}
