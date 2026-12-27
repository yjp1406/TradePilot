// Override at build time, e.g.
//   flutter run --dart-define=API_BASE=http://127.0.0.1:8000
// Web (Chrome) and iOS simulator: 127.0.0.1 reaches the host machine.
// Android emulator: use "http://10.0.2.2:8000" instead.
// Physical phone: use your computer's LAN IP (e.g. http://192.168.1.20:8000).
const apiBaseUrl = String.fromEnvironment(
  "API_BASE",
  defaultValue: "https://trading-backend-zvxn.onrender.com",
);

final wsBaseUrl = "${apiBaseUrl.replaceFirst(RegExp(r'^http'), 'ws')}/ws/prices";
