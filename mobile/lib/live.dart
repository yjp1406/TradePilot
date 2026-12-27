import 'dart:async';
import 'dart:convert';

import 'package:flutter/widgets.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'api.dart';
import 'config.dart';

/// Live prices pushed by the backend over /ws/prices.
///
/// Screens call [watch] with the instrument ids they show and read [ltp] /
/// [prevClose] inside a ListenableBuilder. The socket reconnects with
/// backoff, closes while the app is in the background, and reopens on
/// resume.
class LivePrices extends ChangeNotifier with WidgetsBindingObserver {
  LivePrices._();
  static final LivePrices instance = LivePrices._();

  final Map<int, double> _ltp = {};
  final Map<int, double> _prevClose = {};
  final Map<Object, Set<int>> _watchers = {};

  bool connected = false;
  bool marketOpen = false;
  bool feedLive = false;

  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  Timer? _retry;
  int _backoffSeconds = 1;
  bool _running = false;
  bool _notifyQueued = false;

  double? ltp(int id) => _ltp[id];
  double? prevClose(int id) => _prevClose[id];

  void start() {
    if (_running) return;
    _running = true;
    WidgetsBinding.instance.addObserver(this);
    _connect();
  }

  void stop() {
    if (!_running) return;
    _running = false;
    WidgetsBinding.instance.removeObserver(this);
    _disconnect();
    _ltp.clear();
    _prevClose.clear();
  }

  void watch(Object owner, Iterable<int> ids) {
    final next = ids.toSet();
    final prev = _watchers[owner];
    if (prev != null && prev.length == next.length && prev.containsAll(next)) {
      return;
    }
    _watchers[owner] = next;
    _sendWatchList();
  }

  void unwatch(Object owner) {
    if (_watchers.remove(owner) != null) _sendWatchList();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (!_running) return;
    if (state == AppLifecycleState.resumed) {
      if (!connected) {
        _backoffSeconds = 1;
        _connect();
      }
    } else if (state == AppLifecycleState.paused) {
      _disconnect();
    }
  }

  Future<void> _connect() async {
    _retry?.cancel();
    if (!_running || _channel != null) return;
    final token = await Api.token();
    if (token == null) {
      _scheduleRetry();
      return;
    }
    final uri = Uri.parse(wsBaseUrl).replace(queryParameters: {"token": token});
    final channel = WebSocketChannel.connect(uri);
    _channel = channel;
    try {
      await channel.ready;
    } catch (_) {
      _onClosed(channel);
      return;
    }
    if (!identical(_channel, channel)) return;
    connected = true;
    _backoffSeconds = 1;
    _sub = channel.stream.listen(
      _onMessage,
      onDone: () => _onClosed(channel),
      onError: (_) => _onClosed(channel),
      cancelOnError: true,
    );
    _sendWatchList();
    _queueNotify();
  }

  void _disconnect() {
    _retry?.cancel();
    _sub?.cancel();
    _sub = null;
    _channel?.sink.close();
    _channel = null;
    if (connected) {
      connected = false;
      _queueNotify();
    }
  }

  void _onClosed(WebSocketChannel channel) {
    if (!identical(_channel, channel)) return;
    _sub?.cancel();
    _sub = null;
    _channel = null;
    connected = false;
    _queueNotify();
    _scheduleRetry();
  }

  void _scheduleRetry() {
    if (!_running) return;
    _retry?.cancel();
    _retry = Timer(Duration(seconds: _backoffSeconds), _connect);
    _backoffSeconds = (_backoffSeconds * 2).clamp(1, 30);
  }

  void _sendWatchList() {
    final channel = _channel;
    if (channel == null || !connected) return;
    final ids = <int>{for (final s in _watchers.values) ...s};
    channel.sink.add(jsonEncode({"ids": ids.toList()}));
  }

  void _onMessage(dynamic raw) {
    final Map<String, dynamic> msg;
    try {
      msg = jsonDecode(raw as String) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    switch (msg["type"]) {
      case "status":
        marketOpen = msg["market_open"] == true;
        feedLive = msg["feed_live"] == true;
        _queueNotify();
        break;
      case "ticks":
        final ticks = msg["ticks"] as Map<String, dynamic>? ?? const {};
        ticks.forEach((key, value) {
          final id = int.tryParse(key);
          if (id == null || value is! List || value.isEmpty) return;
          final price = value[0];
          if (price is num) _ltp[id] = price.toDouble();
          if (value.length > 1 && value[1] is num) {
            _prevClose[id] = (value[1] as num).toDouble();
          }
        });
        if (ticks.isNotEmpty) _queueNotify();
        break;
    }
  }

  // Coalesce bursts into a single rebuild per frame.
  void _queueNotify() {
    if (_notifyQueued) return;
    _notifyQueued = true;
    scheduleMicrotask(() {
      _notifyQueued = false;
      notifyListeners();
    });
  }
}
