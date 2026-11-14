// The few places where the phone app and the web build (served by the backend at /app) behave differently.
import { Alert, Platform } from "react-native";

export const isWeb = Platform.OS === "web";

export function notify(title: string, message: string) {
  if (isWeb) window.alert(`${title}\n\n${message}`);
  else Alert.alert(title, message);
}

export function confirmAction(title: string, message: string, yesLabel: string, onYes: () => void) {
  if (isWeb) {
    if (window.confirm(`${title}\n\n${message}`)) onYes();
    return;
  }
  Alert.alert(title, message, [
    { text: "취소", style: "cancel" },
    { text: yesLabel, style: "destructive", onPress: onYes },
  ]);
}
