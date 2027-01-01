import 'dart:async';
import 'package:flutter/material.dart';
import 'api.dart';
import 'live.dart';

void main() => runApp(const App());

// ============================================================
// BASKET STORE (in-memory multi-leg strategy builder)
// ============================================================

class BasketLeg {
  final int instrumentId;
  final String symbol;
  final String side; // BUY / SELL
  final int quantity;
  final double ltp;
  final int? lotSize;
  final String? optionType; // CE / PE
  final double? strike;

  BasketLeg({
    required this.instrumentId,
    required this.symbol,
    required this.side,
    required this.quantity,
    required this.ltp,
    this.lotSize,
    this.optionType,
    this.strike,
  });

  // Signed premium: a BUY pays (debit, negative cash), a SELL receives.
  double get premium => (side == "BUY" ? -1 : 1) * ltp * quantity;

  Map<String, dynamic> toJson() => {
        "instrument_id": instrumentId,
        "side": side,
        "quantity": quantity,
      };
}

class BasketStore {
  static final legs = ValueNotifier<List<BasketLeg>>([]);

  static void add(BasketLeg leg) {
    legs.value = [...legs.value, leg];
  }

  static void removeAt(int i) {
    final copy = [...legs.value]..removeAt(i);
    legs.value = copy;
  }

  static void clear() => legs.value = [];

  // Net premium across all legs: negative = net debit (you pay),
  // positive = net credit (you receive).
  static double get netPremium => legs.value.fold(0.0, (s, l) => s + l.premium);
}

// ============================================================
// THEME
// ============================================================

class AppColors {
  static const bg = Color(0xFF0B0E11);
  static const surface = Color(0xFF161A1E);
  static const surfaceAlt = Color(0xFF1E242B);
  static const border = Color(0xFF2A313A);
  static const primary = Color(0xFF5B8DEF);
  static const up = Color(0xFF26A69A);
  static const down = Color(0xFFEF5350);
  static const text = Color(0xFFE8EAED);
  static const textDim = Color(0xFF8A94A6);
}

ThemeData buildTheme() {
  const scheme = ColorScheme.dark(
    primary: AppColors.primary,
    surface: AppColors.surface,
    error: AppColors.down,
  );
  return ThemeData(
    useMaterial3: true,
    brightness: Brightness.dark,
    scaffoldBackgroundColor: AppColors.bg,
    colorScheme: scheme,
    fontFamily: 'SF Pro Display',
    appBarTheme: const AppBarTheme(
      backgroundColor: AppColors.bg,
      elevation: 0,
      centerTitle: false,
      titleTextStyle: TextStyle(
        color: AppColors.text,
        fontSize: 20,
        fontWeight: FontWeight.w700,
      ),
    ),
    cardTheme: CardThemeData(
      color: AppColors.surface,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: AppColors.border),
      ),
      margin: EdgeInsets.zero,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: AppColors.surfaceAlt,
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide.none,
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.border),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: AppColors.primary, width: 1.5),
      ),
      labelStyle: const TextStyle(color: AppColors.textDim),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: AppColors.surface,
      indicatorColor: AppColors.primary.withValues(alpha: 0.18),
      labelTextStyle: WidgetStateProperty.all(
        const TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
      ),
      iconTheme: WidgetStateProperty.resolveWith(
        (states) => IconThemeData(
          color: states.contains(WidgetState.selected)
              ? AppColors.primary
              : AppColors.textDim,
        ),
      ),
    ),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: AppColors.surfaceAlt,
      contentTextStyle: TextStyle(color: AppColors.text),
    ),
  );
}

class App extends StatelessWidget {
  const App({super.key});
  @override
  Widget build(BuildContext c) => MaterialApp(
        debugShowCheckedModeBanner: false,
        title: "Trading App",
        theme: buildTheme(),
        home: const AuthGate(),
      );
}

// ============================================================
// HELPERS
// ============================================================

String money(dynamic v) {
  final n = (v as num).toDouble();
  final s = n.abs().toStringAsFixed(2);
  final parts = s.split('.');
  final whole = parts[0];
  final buf = StringBuffer();
  for (int i = 0; i < whole.length; i++) {
    if (i > 0 && (whole.length - i) % 3 == 0) buf.write(',');
    buf.write(whole[i]);
  }
  final sign = n < 0 ? '-' : '';
  return "$sign₹$buf.${parts[1]}";
}

Color pnlColor(dynamic v) => (v as num) >= 0 ? AppColors.up : AppColors.down;

void showMarketClosedDialog(BuildContext ctx) {
  showDialog(
    context: ctx,
    builder: (d) => AlertDialog(
      backgroundColor: AppColors.surfaceAlt,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      icon: const Icon(Icons.lock_clock, color: AppColors.down, size: 40),
      title: const Text("Market is closed"),
      content: const Text(
        "Orders can only be placed during NSE trading hours "
        "(Mon-Fri, 9:15 AM - 3:30 PM IST).",
        textAlign: TextAlign.center,
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(d).pop(),
          child: const Text("OK"),
        ),
      ],
    ),
  );
}

Widget errorView(Object? e, VoidCallback onRetry) => Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.cloud_off, color: AppColors.textDim, size: 40),
            const SizedBox(height: 12),
            const Text("Couldn't load data",
                style: TextStyle(color: AppColors.text, fontSize: 16)),
            const SizedBox(height: 4),
            Text("$e",
                textAlign: TextAlign.center,
                style: const TextStyle(color: AppColors.textDim, fontSize: 12)),
            const SizedBox(height: 16),
            FilledButton.tonal(onPressed: onRetry, child: const Text("Retry")),
          ],
        ),
      ),
    );

const loadingView = Center(
  child: CircularProgressIndicator(color: AppColors.primary, strokeWidth: 2.5),
);

// ============================================================
// AUTH GATE
// ============================================================

class AuthGate extends StatefulWidget {
  const AuthGate({super.key});
  @override
  State<AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends State<AuthGate> {
  bool? loggedIn;

  @override
  void initState() {
    super.initState();
    _check();
  }

  Future<void> _check() async {
    final t = await Api.token();
    setState(() => loggedIn = t != null);
  }

  void _onLogin() => setState(() => loggedIn = true);
  Future<void> _logout() async {
    await Api.clearToken();
    setState(() => loggedIn = false);
  }

  @override
  Widget build(BuildContext c) {
    if (loggedIn == null) return const Scaffold(body: loadingView);
    return loggedIn! ? Home(onLogout: _logout) : LoginPage(onLogin: _onLogin);
  }
}

// ============================================================
// LOGIN
// ============================================================

class LoginPage extends StatefulWidget {
  final VoidCallback onLogin;
  const LoginPage({super.key, required this.onLogin});
  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage> {
  final email = TextEditingController(text: "trader@example.com");
  final password = TextEditingController(text: "trader123");
  final name = TextEditingController();
  bool register = false;
  bool busy = false;
  String? error;

  Future<void> submit() async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final body = <String, dynamic>{
        "email": email.text.trim(),
        "password": password.text,
      };
      if (register) body["name"] = name.text.trim();
      final res =
          await Api.post(register ? "/auth/register" : "/auth/login", body);
      await Api.setToken(res["access_token"]);
      widget.onLogin();
    } catch (e) {
      setState(() => error = _clean(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _clean(Object e) {
    var s = e.toString().replaceFirst("Exception: ", "");
    try {
      final i = s.indexOf('"detail"');
      if (i >= 0) {
        final start = s.indexOf('"', i + 8) + 1;
        final end = s.indexOf('"', start);
        s = s.substring(start, end);
      }
    } catch (_) {}
    return s.length > 160 ? "${s.substring(0, 160)}…" : s;
  }

  @override
  Widget build(BuildContext c) => Scaffold(
        body: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Container(
                    height: 64,
                    width: 64,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      gradient: const LinearGradient(
                        colors: [AppColors.primary, Color(0xFF8B5CF6)],
                      ),
                      borderRadius: BorderRadius.circular(18),
                    ),
                    child: const Icon(Icons.candlestick_chart,
                        color: Colors.white, size: 34),
                  ),
                  const SizedBox(height: 20),
                  const Text("Welcome back",
                      style: TextStyle(
                          color: AppColors.text,
                          fontSize: 26,
                          fontWeight: FontWeight.w700),
                      textAlign: TextAlign.center),
                  const SizedBox(height: 6),
                  Text(register ? "Create your account" : "Sign in to continue",
                      style: const TextStyle(color: AppColors.textDim),
                      textAlign: TextAlign.center),
                  const SizedBox(height: 28),
                  if (register) ...[
                    TextField(
                      controller: name,
                      decoration: const InputDecoration(labelText: "Name"),
                    ),
                    const SizedBox(height: 12),
                  ],
                  TextField(
                    controller: email,
                    keyboardType: TextInputType.emailAddress,
                    decoration: const InputDecoration(labelText: "Email"),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: password,
                    obscureText: true,
                    onSubmitted: (_) => busy ? null : submit(),
                    decoration: const InputDecoration(labelText: "Password"),
                  ),
                  if (error != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 14),
                      child: Row(children: [
                        const Icon(Icons.error_outline,
                            color: AppColors.down, size: 16),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(error!,
                              style: const TextStyle(
                                  color: AppColors.down, fontSize: 13)),
                        ),
                      ]),
                    ),
                  const SizedBox(height: 22),
                  SizedBox(
                    height: 52,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: AppColors.primary,
                        shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(14)),
                      ),
                      onPressed: busy ? null : submit,
                      child: busy
                          ? const SizedBox(
                              height: 20,
                              width: 20,
                              child: CircularProgressIndicator(
                                  strokeWidth: 2, color: Colors.white))
                          : Text(register ? "Create account" : "Login",
                              style: const TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.w600)),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextButton(
                    onPressed: busy
                        ? null
                        : () => setState(() {
                              register = !register;
                              error = null;
                            }),
                    child: Text(
                      register
                          ? "Have an account? Sign in"
                          : "New here? Create an account",
                      style: const TextStyle(color: AppColors.textDim),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
}

// ============================================================
// HOME SHELL
// ============================================================

class Home extends StatefulWidget {
  final VoidCallback onLogout;
  const Home({super.key, required this.onLogout});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  int tab = 0;

  // Keys let us force a tab to reload when we return to it
  // (e.g. after placing an order).
  final _marketKey = GlobalKey();
  int _refreshTick = 0;

  void _bumpRefresh() => setState(() => _refreshTick++);

  @override
  void initState() {
    super.initState();
    LivePrices.instance.start();
  }

  @override
  void dispose() {
    LivePrices.instance.stop();
    super.dispose();
  }

  static const _titles = [
    "Markets",
    "Portfolio",
    "Orders",
    "Alerts",
  ];

  @override
  Widget build(BuildContext c) {
    // Render only the active tab, so a sibling's stale content can never
    // show through during a switch. Data tabs are keyed by refreshTick so
    // they refetch when reopened; the Market tab is kept persistent to
    // preserve its search box and live-poll state.
    Widget page;
    switch (tab) {
      case 0:
        page = MarketPage(key: _marketKey, onTraded: _bumpRefresh);
        break;
      case 1:
        page = PortfolioPage(
            key: ValueKey("portfolio_$_refreshTick"),
            refreshTick: _refreshTick);
        break;
      case 2:
        page = OrdersPage(
            key: ValueKey("orders_$_refreshTick"), refreshTick: _refreshTick);
        break;
      default:
        page = NotificationsPage(key: ValueKey("alerts_$_refreshTick"));
    }
    return Scaffold(
      appBar: AppBar(
        title: Text(_titles[tab]),
        actions: [
          IconButton(
            icon: const Icon(Icons.logout, color: AppColors.textDim),
            tooltip: "Logout",
            onPressed: widget.onLogout,
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: page,
      bottomNavigationBar: NavigationBar(
        height: 64,
        selectedIndex: tab,
        onDestinationSelected: (i) {
          // Bump the refresh token so the newly-opened data tab refetches
          // instead of showing whatever it last held.
          if (i != 0) _bumpRefresh();
          setState(() => tab = i);
        },
        destinations: const [
          NavigationDestination(
              icon: Icon(Icons.show_chart_outlined),
              selectedIcon: Icon(Icons.show_chart),
              label: "Markets"),
          NavigationDestination(
              icon: Icon(Icons.account_balance_wallet_outlined),
              selectedIcon: Icon(Icons.account_balance_wallet),
              label: "Portfolio"),
          NavigationDestination(
              icon: Icon(Icons.receipt_long_outlined),
              selectedIcon: Icon(Icons.receipt_long),
              label: "Orders"),
          NavigationDestination(
              icon: Icon(Icons.notifications_outlined),
              selectedIcon: Icon(Icons.notifications),
              label: "Alerts"),
        ],
      ),
    );
  }
}

// ============================================================
// MARKET
// ============================================================

class MarketPage extends StatefulWidget {
  final VoidCallback onTraded;
  const MarketPage({super.key, required this.onTraded});
  @override
  State<MarketPage> createState() => _MarketPageState();
}

class _MarketPageState extends State<MarketPage> {
  List? _instruments;
  Object? _error;
  final _searchCtrl = TextEditingController();
  String _query = "";
  Timer? _debounce;
  Timer? _livePoll;
  int _reqSeq = 0;

  @override
  void initState() {
    super.initState();
    _fetch();
    // Prices stream over the socket; poll only while it is down.
    _livePoll = Timer.periodic(const Duration(seconds: 3), (_) {
      if (!LivePrices.instance.connected) _fetch();
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _livePoll?.cancel();
    _searchCtrl.dispose();
    LivePrices.instance.unwatch(this);
    super.dispose();
  }

  // Single fetch path for both search and the live poll. A sequence guard
  // ensures a slow/stale response never overwrites a newer query's result.
  Future<void> _fetch() async {
    final seq = ++_reqSeq;
    final q = _query.isEmpty ? "" : "?q=${Uri.encodeQueryComponent(_query)}";
    try {
      final data = await Api.get("/instruments$q");
      if (!mounted || seq != _reqSeq) return;
      final list = data as List;
      LivePrices.instance.watch(this, list.map((x) => x["id"] as int));
      setState(() {
        _instruments = list;
        _error = null;
      });
    } catch (e) {
      if (!mounted || seq != _reqSeq) return;
      setState(() => _error = e);
    }
  }

  void _onSearchChanged(String value) {
    _query = value.trim();
    _debounce?.cancel();
    // Debounce so we query only after the user pauses typing.
    _debounce = Timer(const Duration(milliseconds: 300), _fetch);
  }

  void _clearSearch() {
    _searchCtrl.clear();
    _query = "";
    _debounce?.cancel();
    _fetch();
  }

  @override
  Widget build(BuildContext c) => Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
            child: TextField(
              controller: _searchCtrl,
              onChanged: _onSearchChanged,
              textInputAction: TextInputAction.search,
              style: const TextStyle(color: AppColors.text),
              decoration: InputDecoration(
                hintText: "Search stocks & indices",
                hintStyle: const TextStyle(color: AppColors.textDim),
                prefixIcon: const Icon(Icons.search, color: AppColors.textDim),
                suffixIcon: _query.isEmpty
                    ? null
                    : IconButton(
                        icon: const Icon(Icons.close, color: AppColors.textDim),
                        onPressed: _clearSearch,
                      ),
                contentPadding:
                    const EdgeInsets.symmetric(vertical: 0, horizontal: 12),
              ),
            ),
          ),
          Expanded(child: _list()),
        ],
      );

  Widget _list() {
    if (_error != null) return errorView(_error, _fetch);
    if (_instruments == null) return loadingView;
    final list = _instruments!;
    if (list.isEmpty) {
      return RefreshIndicator(
        color: AppColors.primary,
        onRefresh: _fetch,
        child: ListView(children: [
          const SizedBox(height: 140),
          const Icon(Icons.search_off, color: AppColors.textDim, size: 44),
          const SizedBox(height: 12),
          Center(
              child: Text(
                  _query.isEmpty
                      ? "No instruments"
                      : 'No results for "$_query"',
                  style:
                      const TextStyle(color: AppColors.textDim, fontSize: 15))),
        ]),
      );
    }
    final live = LivePrices.instance;
    return RefreshIndicator(
      color: AppColors.primary,
      onRefresh: _fetch,
      child: ListenableBuilder(
        listenable: live,
        builder: (c, _) => ListView.separated(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
          itemCount: list.length,
          separatorBuilder: (_, __) => const SizedBox(height: 10),
          itemBuilder: (c, i) {
            final x = list[i];
            final id = x["id"] as int;
            final price = live.ltp(id) ?? (x["last_price"] as num).toDouble();
            final prev =
                live.prevClose(id) ?? (x["previous_close"] as num).toDouble();
            final chg = prev != 0 ? (price - prev) / prev * 100 : 0.0;
            final up = chg >= 0;
            return _InstrumentCard(
              symbol: x["symbol"],
              name: x["name"],
              price: price,
              changePct: chg,
              up: up,
              onTap: () async {
                await Navigator.push(
                    c,
                    MaterialPageRoute(
                        builder: (_) =>
                            StockPage(x, onTraded: widget.onTraded)));
              },
            );
          },
        ),
      ),
    );
  }
}

class _InstrumentCard extends StatelessWidget {
  final String symbol, name;
  final double price, changePct;
  final bool up;
  final VoidCallback onTap;
  const _InstrumentCard({
    required this.symbol,
    required this.name,
    required this.price,
    required this.changePct,
    required this.up,
    required this.onTap,
  });

  @override
  Widget build(BuildContext c) => Material(
        color: Colors.transparent,
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onTap,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: AppColors.border),
            ),
            child: Row(
              children: [
                Container(
                  height: 42,
                  width: 42,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: AppColors.surfaceAlt,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    symbol.substring(0, symbol.length >= 2 ? 2 : 1),
                    style: const TextStyle(
                        color: AppColors.primary,
                        fontWeight: FontWeight.w700,
                        fontSize: 15),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(symbol,
                          style: const TextStyle(
                              color: AppColors.text,
                              fontWeight: FontWeight.w700,
                              fontSize: 15)),
                      const SizedBox(height: 2),
                      Text(name,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                              color: AppColors.textDim, fontSize: 12)),
                    ],
                  ),
                ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(money(price),
                        style: const TextStyle(
                            color: AppColors.text,
                            fontWeight: FontWeight.w700,
                            fontSize: 15)),
                    const SizedBox(height: 2),
                    Row(
                      children: [
                        Icon(up ? Icons.arrow_drop_up : Icons.arrow_drop_down,
                            color: up ? AppColors.up : AppColors.down,
                            size: 18),
                        Text("${changePct.abs().toStringAsFixed(2)}%",
                            style: TextStyle(
                                color: up ? AppColors.up : AppColors.down,
                                fontSize: 12,
                                fontWeight: FontWeight.w600)),
                      ],
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      );
}

// ============================================================
// STOCK DETAIL
// ============================================================

class StockPage extends StatefulWidget {
  final dynamic x;
  final VoidCallback onTraded;
  const StockPage(this.x, {super.key, required this.onTraded});
  @override
  State<StockPage> createState() => _StockPageState();
}

class _StockPageState extends State<StockPage> {
  late double price;
  late double prev;
  Timer? _poll;

  dynamic get x => widget.x;

  @override
  void initState() {
    super.initState();
    price = (x["last_price"] as num).toDouble();
    prev = (x["previous_close"] as num).toDouble();
    final live = LivePrices.instance;
    live.watch(this, [x["id"] as int]);
    live.addListener(_onLive);
    price = live.ltp(x["id"] as int) ?? price;
    prev = live.prevClose(x["id"] as int) ?? prev;
    // Fallback poll while the price socket is down.
    _poll = Timer.periodic(const Duration(seconds: 3), (_) {
      if (!live.connected) _tick();
    });
  }

  void _onLive() {
    final id = x["id"] as int;
    final live = LivePrices.instance;
    final p = live.ltp(id);
    final pc = live.prevClose(id);
    if (!mounted || (p == null && pc == null)) return;
    if (p == price && (pc == null || pc == prev)) return;
    setState(() {
      if (p != null) price = p;
      if (pc != null) prev = pc;
    });
  }

  @override
  void dispose() {
    _poll?.cancel();
    LivePrices.instance.removeListener(_onLive);
    LivePrices.instance.unwatch(this);
    super.dispose();
  }

  Future<void> _tick() async {
    try {
      final data = await Api.get("/instruments/${x["id"]}");
      final p = (data["last_price"] as num).toDouble();
      if (!mounted) return;
      setState(() {
        price = p;
        prev = (data["previous_close"] as num).toDouble();
      });
    } catch (_) {
      // Ignore transient poll errors; next tick retries.
    }
  }

  @override
  Widget build(BuildContext c) {
    final chg = prev != 0 ? (price - prev) / prev * 100 : 0.0;
    final up = chg >= 0;
    return Scaffold(
      appBar: AppBar(title: Text(x["symbol"])),
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(x["name"],
                style: const TextStyle(color: AppColors.textDim, fontSize: 14)),
            const SizedBox(height: 10),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(money(price),
                    style: const TextStyle(
                        color: AppColors.text,
                        fontSize: 38,
                        fontWeight: FontWeight.w700)),
                const SizedBox(width: 12),
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    decoration: BoxDecoration(
                      color: (up ? AppColors.up : AppColors.down)
                          .withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Text(
                      "${up ? '+' : ''}${chg.toStringAsFixed(2)}%",
                      style: TextStyle(
                          color: up ? AppColors.up : AppColors.down,
                          fontWeight: FontWeight.w700),
                    ),
                  ),
                ),
                const Spacer(),
                _LiveDot(up: up),
              ],
            ),
            const SizedBox(height: 4),
            Text("Prev close ${money(prev)}",
                style: const TextStyle(color: AppColors.textDim, fontSize: 13)),
            const SizedBox(height: 20),
            if (_isCommodity ||
                const {"NIFTY", "BANKNIFTY", "SENSEX"}
                    .contains(x["symbol"])) ...[
              const SizedBox(height: 16),
              SizedBox(
                width: double.infinity,
                height: 48,
                child: OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    foregroundColor: AppColors.primary,
                    side: const BorderSide(color: AppColors.primary),
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14)),
                  ),
                  icon: const Icon(Icons.table_chart_outlined),
                  label: const Text("View option chain",
                      style:
                          TextStyle(fontSize: 15, fontWeight: FontWeight.w600)),
                  onPressed: () => Navigator.push(
                    c,
                    MaterialPageRoute(
                        builder: (_) => OptionChainPage(
                              symbol: x["symbol"],
                              onTraded: widget.onTraded,
                            )),
                  ),
                ),
              ),
            ],
            const Spacer(),
            if (_isCommodity)
              const Text(
                  "MCX futures price. Trade its options from the option chain.",
                  style: TextStyle(color: AppColors.textDim, fontSize: 13))
            else
              Row(children: [
                Expanded(
                  child: SizedBox(
                    height: 54,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: AppColors.up,
                        shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(14)),
                      ),
                      onPressed: () => _openOrder(c, "BUY"),
                      child: const Text("BUY",
                          style: TextStyle(
                              fontSize: 16, fontWeight: FontWeight.w700)),
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: SizedBox(
                    height: 54,
                    child: FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: AppColors.down,
                        shape: RoundedRectangleBorder(
                            borderRadius: BorderRadius.circular(14)),
                      ),
                      onPressed: () => _openOrder(c, "SELL"),
                      child: const Text("SELL",
                          style: TextStyle(
                              fontSize: 16, fontWeight: FontWeight.w700)),
                    ),
                  ),
                ),
              ]),
          ],
        ),
      ),
    );
  }

  bool get _isCommodity => x["asset_type"] == "commodity";

  void _openOrder(BuildContext c, String side) {
    // Pass the latest live price into the order ticket.
    final live = Map<String, dynamic>.from(x as Map);
    live["last_price"] = price;
    showModalBottomSheet(
      context: c,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(22)),
      ),
      builder: (_) =>
          OrderSheet(instrument: live, side: side, onPlaced: widget.onTraded),
    );
  }
}

class _LiveDot extends StatelessWidget {
  final bool up;
  const _LiveDot({required this.up});
  @override
  Widget build(BuildContext c) => Row(
        children: [
          Container(
            height: 8,
            width: 8,
            decoration: BoxDecoration(
              color: AppColors.up,
              shape: BoxShape.circle,
              boxShadow: [
                BoxShadow(
                    color: AppColors.up.withValues(alpha: 0.6),
                    blurRadius: 6,
                    spreadRadius: 1),
              ],
            ),
          ),
          const SizedBox(width: 5),
          const Text("LIVE",
              style: TextStyle(
                  color: AppColors.textDim,
                  fontSize: 10,
                  fontWeight: FontWeight.w700)),
        ],
      );
}

// ============================================================
// OPTION CHAIN
// ============================================================

class OptionChainPage extends StatefulWidget {
  final String symbol;
  final VoidCallback onTraded;
  const OptionChainPage(
      {super.key, required this.symbol, required this.onTraded});
  @override
  State<OptionChainPage> createState() => _OptionChainPageState();
}

class _OptionChainPageState extends State<OptionChainPage> {
  Future<dynamic>? future;
  String? expiry;
  Timer? _livePoll;
  final _scrollCtrl = ScrollController();
  bool _didAutoScroll = false;
  static const double _rowExtent = 57.0;

  @override
  void initState() {
    super.initState();
    _load();
    // LTPs stream over the socket; the chain itself (greeks, OI) is
    // re-read every 15s, or every 3s while the socket is down.
    _livePoll = Timer.periodic(const Duration(seconds: 3), (_) {
      _pollCount++;
      if (!LivePrices.instance.connected || _pollCount % 5 == 0) _refresh();
    });
  }

  int _pollCount = 0;

  @override
  void dispose() {
    _livePoll?.cancel();
    _scrollCtrl.dispose();
    LivePrices.instance.unwatch(this);
    super.dispose();
  }

  // Overlay streamed prices onto the last chain snapshot.
  void _applyLive(dynamic data) {
    final live = LivePrices.instance;
    final ids = <int>[];
    final underlying = data["underlying"];
    final uid = underlying["id"] as int?;
    if (uid != null) {
      ids.add(uid);
      final p = live.ltp(uid);
      if (p != null) underlying["last_price"] = p;
    }
    for (final row in data["strikes"] as List) {
      for (final side in const ["ce", "pe"]) {
        final opt = row[side];
        if (opt == null) continue;
        final id = opt["instrument_id"] as int;
        ids.add(id);
        final p = live.ltp(id);
        if (p != null) opt["ltp"] = p;
      }
    }
    live.watch(this, ids);
  }

  void _scrollToAtm(List strikes, double atm, {bool animate = true}) {
    final idx =
        strikes.indexWhere((s) => (s["strike"] as num).toDouble() == atm);
    if (idx < 0 || !_scrollCtrl.hasClients) return;
    // Center the ATM row in the viewport.
    final viewport = _scrollCtrl.position.viewportDimension;
    var target = idx * _rowExtent - viewport / 2 + _rowExtent / 2;
    target = target.clamp(0.0, _scrollCtrl.position.maxScrollExtent);
    if (animate) {
      _scrollCtrl.animateTo(target,
          duration: const Duration(milliseconds: 400),
          curve: Curves.easeOutCubic);
    } else {
      _scrollCtrl.jumpTo(target);
    }
  }

  void _load() {
    _didAutoScroll = false;
    final q = expiry != null ? "?expiry=$expiry" : "";
    future = Api.get("/option-chain/${widget.symbol}$q");
    setState(() {});
  }

  // Silent refresh: swap data in place without showing the spinner.
  Future<void> _refresh() async {
    try {
      final q = expiry != null ? "?expiry=$expiry" : "";
      final data = await Api.get("/option-chain/${widget.symbol}$q");
      if (!mounted) return;
      setState(() => future = Future.value(data));
    } catch (_) {
      // Ignore transient errors; next poll retries.
    }
  }

  // The strike nearest the underlying LTP (ATM).
  double _atm(List strikes, double ltp) {
    double best = (strikes.first["strike"] as num).toDouble();
    for (final s in strikes) {
      final v = (s["strike"] as num).toDouble();
      if ((v - ltp).abs() < (best - ltp).abs()) best = v;
    }
    return best;
  }

  void _trade(dynamic opt) {
    // Build a minimal instrument map the OrderSheet understands, carrying
    // the real lot size so the ticket can default/validate quantity.
    final instrument = {
      "id": opt["instrument_id"],
      "symbol": opt["symbol"],
      "last_price": opt["ltp"],
      "lot_size": opt["lot_size"],
    };
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(22)),
      ),
      builder: (sheetCtx) => _OptionSideChooser(
        opt: opt,
        onPick: (action) {
          Navigator.pop(sheetCtx);
          if (action.startsWith("ADD_")) {
            _addToBasket(opt, action == "ADD_BUY" ? "BUY" : "SELL");
            return;
          }
          showModalBottomSheet(
            context: context,
            isScrollControlled: true,
            backgroundColor: AppColors.surface,
            shape: const RoundedRectangleBorder(
              borderRadius: BorderRadius.vertical(top: Radius.circular(22)),
            ),
            builder: (_) => OrderSheet(
              instrument: instrument,
              side: action,
              onPlaced: () {
                widget.onTraded();
                _refresh();
              },
            ),
          );
        },
      ),
    );
  }

  void _addToBasket(dynamic opt, String side) {
    final lot = opt["lot_size"] is int
        ? opt["lot_size"] as int
        : (opt["lot_size"] as num?)?.toInt() ?? 1;
    BasketStore.add(BasketLeg(
      instrumentId: opt["instrument_id"],
      symbol: opt["symbol"],
      side: side,
      quantity: lot, // one lot by default
      ltp: (opt["ltp"] as num).toDouble(),
      lotSize: lot,
      optionType: opt["option_type"],
      strike: (opt["strike"] as num?)?.toDouble(),
    ));
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(
      content: Text("Added $side ${opt["symbol"]} to basket"),
      backgroundColor: AppColors.surfaceAlt,
      duration: const Duration(seconds: 1),
    ));
  }

  void _openBasket() {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(22)),
      ),
      builder: (_) => BasketSheet(
        onExecuted: () {
          widget.onTraded();
          _refresh();
        },
      ),
    );
  }

  @override
  Widget build(BuildContext c) => Scaffold(
        appBar: AppBar(title: Text("${widget.symbol} Options")),
        body: ListenableBuilder(
          listenable: LivePrices.instance,
          builder: (c, _) => FutureBuilder(
            future: future,
            builder: (c, s) {
              if (s.hasError) return errorView(s.error, _load);
              if (!s.hasData) return loadingView;
              final data = s.data;
              _applyLive(data);
              final ltp = (data["underlying"]["last_price"] as num).toDouble();
              final strikes = data["strikes"] as List;
              final expiries = (data["expiries"] as List).cast<String>();
              final currentExpiry = data["expiry"] as String;
              final atm = _atm(strikes, ltp);

              if (!_didAutoScroll) {
                _didAutoScroll = true;
                WidgetsBinding.instance.addPostFrameCallback((_) {
                  _scrollToAtm(strikes, atm, animate: false);
                });
              }

              return Stack(
                children: [
                  Column(
                    children: [
                      _header(ltp, expiries, currentExpiry),
                      _columnLabels(),
                      Expanded(
                        child: RefreshIndicator(
                          color: AppColors.primary,
                          onRefresh: () async => _load(),
                          child: ListView.builder(
                            controller: _scrollCtrl,
                            itemCount: strikes.length,
                            itemBuilder: (c, i) =>
                                _strikeRow(strikes[i], atm, ltp),
                          ),
                        ),
                      ),
                    ],
                  ),
                  Positioned(
                    right: 16,
                    bottom: 16,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        // Basket FAB with a live leg-count badge.
                        ValueListenableBuilder<List<BasketLeg>>(
                          valueListenable: BasketStore.legs,
                          builder: (c, legs, _) {
                            if (legs.isEmpty) return const SizedBox.shrink();
                            return Padding(
                              padding: const EdgeInsets.only(bottom: 12),
                              child: Badge(
                                label: Text("${legs.length}"),
                                backgroundColor: AppColors.down,
                                child: FloatingActionButton.extended(
                                  heroTag: "basketFab",
                                  backgroundColor: AppColors.surfaceAlt,
                                  foregroundColor: AppColors.text,
                                  onPressed: _openBasket,
                                  icon: const Icon(
                                      Icons.shopping_basket_outlined,
                                      size: 18),
                                  label: const Text("Basket",
                                      style: TextStyle(
                                          fontWeight: FontWeight.w700)),
                                ),
                              ),
                            );
                          },
                        ),
                        FloatingActionButton.extended(
                          heroTag: "atmFab",
                          backgroundColor: AppColors.primary,
                          foregroundColor: Colors.white,
                          onPressed: () => _scrollToAtm(strikes, atm),
                          icon: const Icon(Icons.center_focus_strong, size: 18),
                          label: const Text("ATM",
                              style: TextStyle(fontWeight: FontWeight.w700)),
                        ),
                      ],
                    ),
                  ),
                ],
              );
            },
          ),
        ),
      );

  Widget _header(double ltp, List<String> expiries, String current) =>
      Container(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        color: AppColors.surface,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Text("${widget.symbol}  ",
                    style: const TextStyle(
                        color: AppColors.text,
                        fontWeight: FontWeight.w700,
                        fontSize: 16)),
                Text(money(ltp),
                    style: const TextStyle(
                        color: AppColors.primary,
                        fontWeight: FontWeight.w700,
                        fontSize: 16)),
                const Spacer(),
                const Text("spot",
                    style: TextStyle(color: AppColors.textDim, fontSize: 12)),
              ],
            ),
            const SizedBox(height: 10),
            SizedBox(
              height: 34,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: expiries.length,
                separatorBuilder: (_, __) => const SizedBox(width: 8),
                itemBuilder: (c, i) {
                  final e = expiries[i];
                  final sel = e == current;
                  return GestureDetector(
                    onTap: () {
                      expiry = e;
                      _load();
                    },
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14),
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: sel ? AppColors.primary : AppColors.surfaceAlt,
                        borderRadius: BorderRadius.circular(9),
                      ),
                      child: Text(_shortDate(e),
                          style: TextStyle(
                              color: sel ? Colors.white : AppColors.textDim,
                              fontWeight: FontWeight.w600,
                              fontSize: 12)),
                    ),
                  );
                },
              ),
            ),
          ],
        ),
      );

  String _shortDate(String iso) {
    // 2026-10-06 -> 06 Oct
    const months = [
      "",
      "Jan",
      "Feb",
      "Mar",
      "Apr",
      "May",
      "Jun",
      "Jul",
      "Aug",
      "Sep",
      "Oct",
      "Nov",
      "Dec"
    ];
    final p = iso.split("-");
    if (p.length != 3) return iso;
    return "${p[2]} ${months[int.tryParse(p[1]) ?? 0]}";
  }

  Widget _columnLabels() => Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        color: AppColors.bg,
        child: const Row(
          children: [
            Expanded(
                child: Text("CALLS",
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        color: AppColors.up,
                        fontWeight: FontWeight.w700,
                        fontSize: 12))),
            SizedBox(
                width: 72,
                child: Text("STRIKE",
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        color: AppColors.textDim,
                        fontWeight: FontWeight.w700,
                        fontSize: 12))),
            Expanded(
                child: Text("PUTS",
                    textAlign: TextAlign.center,
                    style: TextStyle(
                        color: AppColors.down,
                        fontWeight: FontWeight.w700,
                        fontSize: 12))),
          ],
        ),
      );

  Widget _strikeRow(dynamic row, double atm, double ltp) {
    final strike = (row["strike"] as num).toDouble();
    final isAtm = strike == atm;
    final itm = strike < ltp; // calls ITM below spot
    final ce = row["ce"];
    final pe = row["pe"];
    return Container(
      decoration: BoxDecoration(
        color: isAtm
            ? AppColors.primary.withValues(alpha: 0.18)
            : Colors.transparent,
        border: Border(
          bottom: const BorderSide(color: AppColors.border, width: 0.5),
          left: isAtm
              ? const BorderSide(color: AppColors.primary, width: 3)
              : BorderSide.none,
          right: isAtm
              ? const BorderSide(color: AppColors.primary, width: 3)
              : BorderSide.none,
        ),
      ),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
      child: Row(
        children: [
          Expanded(
            child: Container(
              // Faint tint on the in-the-money side so moneyness reads at a glance.
              decoration: BoxDecoration(
                color: itm
                    ? AppColors.up.withValues(alpha: 0.06)
                    : Colors.transparent,
                borderRadius: BorderRadius.circular(8),
              ),
              child: _optionCell(ce, true),
            ),
          ),
          SizedBox(
            width: 76,
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (isAtm)
                  Container(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    decoration: BoxDecoration(
                      color: AppColors.primary,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: const Text("ATM",
                        style: TextStyle(
                            color: Colors.white,
                            fontSize: 9,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 0.5)),
                  ),
                if (isAtm) const SizedBox(height: 2),
                Text(strike.toStringAsFixed(0),
                    style: TextStyle(
                        color: isAtm ? AppColors.primary : AppColors.text,
                        fontWeight: isAtm ? FontWeight.w800 : FontWeight.w700,
                        fontSize: isAtm ? 15 : 13)),
              ],
            ),
          ),
          Expanded(
            child: Container(
              decoration: BoxDecoration(
                color: !itm && strike > ltp
                    ? AppColors.down.withValues(alpha: 0.06)
                    : Colors.transparent,
                borderRadius: BorderRadius.circular(8),
              ),
              child: _optionCell(pe, false),
            ),
          ),
        ],
      ),
    );
  }

  Widget _optionCell(dynamic opt, bool isCall) {
    if (opt == null) {
      return const SizedBox(
          height: 44,
          child: Center(
              child: Text("—", style: TextStyle(color: AppColors.textDim))));
    }
    final ltp = (opt["ltp"] as num).toDouble();
    final oi = opt["oi"];
    final align = isCall ? CrossAxisAlignment.start : CrossAxisAlignment.end;
    return InkWell(
      borderRadius: BorderRadius.circular(8),
      onTap: () => _trade(opt),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Column(
          crossAxisAlignment: align,
          children: [
            Text(money(ltp),
                style: const TextStyle(
                    color: AppColors.text,
                    fontWeight: FontWeight.w700,
                    fontSize: 13)),
            const SizedBox(height: 2),
            Text("OI ${_compact(oi)}",
                style: const TextStyle(color: AppColors.textDim, fontSize: 10)),
          ],
        ),
      ),
    );
  }

  String _compact(dynamic v) {
    final n = (v as num).toDouble();
    if (n >= 1e7) return "${(n / 1e7).toStringAsFixed(1)}Cr";
    if (n >= 1e5) return "${(n / 1e5).toStringAsFixed(1)}L";
    if (n >= 1e3) return "${(n / 1e3).toStringAsFixed(1)}K";
    return n.toStringAsFixed(0);
  }
}

/// Lets the user choose BUY or SELL for a tapped option contract, showing
/// its key details (LTP, lot size, OI) before they commit to a side.
class _OptionSideChooser extends StatelessWidget {
  final dynamic opt;
  final void Function(String side) onPick;
  const _OptionSideChooser({required this.opt, required this.onPick});

  @override
  Widget build(BuildContext c) {
    final lot = opt["lot_size"];
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(
            child: Container(
              height: 4,
              width: 40,
              decoration: BoxDecoration(
                color: AppColors.border,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ),
          const SizedBox(height: 18),
          Text(opt["symbol"] ?? "Option",
              style: const TextStyle(
                  color: AppColors.text,
                  fontSize: 17,
                  fontWeight: FontWeight.w700)),
          const SizedBox(height: 10),
          Row(
            children: [
              _tag("LTP ${money(opt["ltp"])}"),
              const SizedBox(width: 8),
              if (lot != null) _tag("Lot $lot"),
              const SizedBox(width: 8),
              _tag("OI ${opt["oi"]}"),
            ],
          ),
          const SizedBox(height: 20),
          Row(children: [
            Expanded(
              child: SizedBox(
                height: 52,
                child: FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: AppColors.up,
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14)),
                  ),
                  onPressed: () => onPick("BUY"),
                  child: const Text("BUY",
                      style:
                          TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                ),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: SizedBox(
                height: 52,
                child: FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: AppColors.down,
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(14)),
                  ),
                  onPressed: () => onPick("SELL"),
                  child: const Text("SELL",
                      style:
                          TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                ),
              ),
            ),
          ]),
          const SizedBox(height: 18),
          Row(
            children: [
              ValueListenableBuilder<List<BasketLeg>>(
                valueListenable: BasketStore.legs,
                builder: (c, legs, _) => Text(
                  legs.isEmpty
                      ? "Add to basket"
                      : "Add to basket (${legs.length} leg${legs.length == 1 ? '' : 's'})",
                  style: const TextStyle(
                      color: AppColors.textDim,
                      fontSize: 12,
                      fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(children: [
            Expanded(
              child: OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppColors.up,
                  side: BorderSide(color: AppColors.up.withValues(alpha: 0.5)),
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                onPressed: () => onPick("ADD_BUY"),
                icon: const Icon(Icons.add, size: 16),
                label: const Text("Add as BUY"),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: OutlinedButton.icon(
                style: OutlinedButton.styleFrom(
                  foregroundColor: AppColors.down,
                  side:
                      BorderSide(color: AppColors.down.withValues(alpha: 0.5)),
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                onPressed: () => onPick("ADD_SELL"),
                icon: const Icon(Icons.add, size: 16),
                label: const Text("Add as SELL"),
              ),
            ),
          ]),
        ],
      ),
    );
  }

  Widget _tag(String text) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        decoration: BoxDecoration(
          color: AppColors.surfaceAlt,
          borderRadius: BorderRadius.circular(8),
        ),
        child: Text(text,
            style: const TextStyle(color: AppColors.textDim, fontSize: 12)),
      );
}

// ============================================================
// BASKET SHEET (review + execute a multi-leg strategy)
// ============================================================

class BasketSheet extends StatefulWidget {
  final VoidCallback onExecuted;
  const BasketSheet({super.key, required this.onExecuted});
  @override
  State<BasketSheet> createState() => _BasketSheetState();
}

class _BasketSheetState extends State<BasketSheet> {
  bool busy = false;
  Map<String, dynamic>? preview;
  bool previewing = false;
  Timer? _debounce;

  @override
  void initState() {
    super.initState();
    BasketStore.legs.addListener(_onLegsChanged);
    _refreshPreview();
  }

  @override
  void dispose() {
    BasketStore.legs.removeListener(_onLegsChanged);
    _debounce?.cancel();
    super.dispose();
  }

  void _onLegsChanged() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), _refreshPreview);
  }

  Future<void> _refreshPreview() async {
    final legs = BasketStore.legs.value.map((l) => l.toJson()).toList();
    if (legs.isEmpty) {
      if (mounted) setState(() => preview = null);
      return;
    }
    if (mounted) setState(() => previewing = true);
    try {
      final res = await Api.post("/baskets/preview", {"legs": legs});
      if (mounted) setState(() => preview = Map<String, dynamic>.from(res));
    } catch (_) {
      if (mounted) setState(() => preview = null);
    } finally {
      if (mounted) setState(() => previewing = false);
    }
  }

  Future<void> _execute() async {
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    final rootCtx = Navigator.of(context, rootNavigator: true).context;
    setState(() => busy = true);
    try {
      final legs = BasketStore.legs.value.map((l) => l.toJson()).toList();
      final res = await Api.post("/baskets/execute", {"legs": legs});
      BasketStore.clear();
      widget.onExecuted();
      nav.pop();
      messenger.showSnackBar(SnackBar(
          content: Text("Basket executed · ${(res as List).length} legs"),
          backgroundColor: AppColors.up));
    } catch (e) {
      final msg = e.toString().replaceFirst("Exception: ", "");
      if (msg.toLowerCase().contains("market is closed")) {
        nav.pop();
        // ignore: use_build_context_synchronously
        showMarketClosedDialog(rootCtx);
      } else {
        final clean = _detail(msg);
        messenger.showSnackBar(
            SnackBar(content: Text(clean), backgroundColor: AppColors.down));
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _detail(String s) {
    final i = s.indexOf('"detail"');
    if (i >= 0) {
      final start = s.indexOf('"', i + 8) + 1;
      final end = s.indexOf('"', start);
      if (start > 0 && end > start) return s.substring(start, end);
    }
    return s.length > 160 ? "${s.substring(0, 160)}…" : s;
  }

  Future<void> _saveBasket() async {
    if (BasketStore.legs.value.isEmpty) return;
    final messenger = ScaffoldMessenger.of(context);
    final name = await showDialog<String>(
      context: context,
      builder: (c) {
        final ctrl = TextEditingController(text: "My Basket");
        return AlertDialog(
          backgroundColor: AppColors.surface,
          title: const Text("Save basket",
              style: TextStyle(color: AppColors.text)),
          content: TextField(
            controller: ctrl,
            autofocus: true,
            style: const TextStyle(color: AppColors.text),
            decoration: const InputDecoration(
              labelText: "Basket name",
              labelStyle: TextStyle(color: AppColors.textDim),
            ),
            onSubmitted: (v) => Navigator.pop(c, v.trim()),
          ),
          actions: [
            TextButton(
                onPressed: () => Navigator.pop(c), child: const Text("Cancel")),
            FilledButton(
                onPressed: () => Navigator.pop(c, ctrl.text.trim()),
                child: const Text("Save")),
          ],
        );
      },
    );
    if (name == null || name.isEmpty) return;
    setState(() => busy = true);
    try {
      final legs = BasketStore.legs.value.map((l) => l.toJson()).toList();
      await Api.post("/baskets", {"name": name, "legs": legs});
      messenger.showSnackBar(SnackBar(
          content: Text("Saved “$name”"), backgroundColor: AppColors.up));
    } catch (e) {
      messenger.showSnackBar(SnackBar(
          content: Text(_detail(e.toString().replaceFirst("Exception: ", ""))),
          backgroundColor: AppColors.down));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _openSaved() {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => SavedBasketsSheet(
        onExecuted: () {
          widget.onExecuted();
        },
        onLoadIntoBuilder: (legs) {
          BasketStore.clear();
          for (final l in legs) {
            BasketStore.add(l);
          }
        },
      ),
    );
  }

  @override
  Widget build(BuildContext c) {
    return ValueListenableBuilder<List<BasketLeg>>(
      valueListenable: BasketStore.legs,
      builder: (c, legs, _) {
        final net = preview != null
            ? (preview!["net_premium"] as num).toDouble()
            : BasketStore.netPremium;
        final credit = net >= 0;
        return Padding(
          padding: EdgeInsets.only(
            left: 18,
            right: 18,
            top: 16,
            bottom: MediaQuery.of(c).viewInsets.bottom + 24,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Center(
                child: Container(
                  height: 4,
                  width: 40,
                  decoration: BoxDecoration(
                    color: AppColors.border,
                    borderRadius: BorderRadius.circular(2),
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Row(
                children: [
                  const Icon(Icons.shopping_basket_outlined,
                      color: AppColors.text, size: 20),
                  const SizedBox(width: 8),
                  const Text("Basket",
                      style: TextStyle(
                          color: AppColors.text,
                          fontSize: 18,
                          fontWeight: FontWeight.w700)),
                  const Spacer(),
                  TextButton.icon(
                    onPressed: busy ? null : _openSaved,
                    icon: const Icon(Icons.bookmark_border, size: 18),
                    label: const Text("Saved"),
                  ),
                  if (legs.isNotEmpty)
                    TextButton(
                      onPressed: busy ? null : () => BasketStore.clear(),
                      child: const Text("Clear all"),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              if (legs.isEmpty)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 36),
                  child: Column(
                    children: [
                      Icon(Icons.add_shopping_cart,
                          color: AppColors.textDim, size: 34),
                      SizedBox(height: 10),
                      Text("No legs yet. Add CE/PE legs from the option chain.",
                          textAlign: TextAlign.center,
                          style: TextStyle(color: AppColors.textDim)),
                    ],
                  ),
                )
              else ...[
                ConstrainedBox(
                  constraints: BoxConstraints(
                    maxHeight: MediaQuery.of(c).size.height * 0.45,
                  ),
                  child: ListView.separated(
                    shrinkWrap: true,
                    itemCount: legs.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 8),
                    itemBuilder: (c, i) => _legTile(legs[i], i),
                  ),
                ),
                const SizedBox(height: 14),
                Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: AppColors.surfaceAlt,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Column(
                    children: [
                      _summaryRow(
                        credit ? "Net credit (received)" : "Net debit (paid)",
                        "${credit ? '+' : ''}${money(net)}",
                        valueColor: pnlColor(net),
                        bold: true,
                      ),
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 10),
                        child: Divider(height: 1, color: AppColors.border),
                      ),
                      _summaryRow(
                        "Overall margin",
                        preview == null
                            ? (previewing ? "…" : "—")
                            : money(
                                (preview!["overall_margin"] as num).toDouble()),
                        hint: "Sum of each leg, before hedge benefit",
                      ),
                      if (preview != null &&
                          (preview!["hedge_benefit"] as num).toDouble() >
                              0) ...[
                        const SizedBox(height: 8),
                        _summaryRow(
                          "Hedge benefit",
                          "− ${money((preview!["hedge_benefit"] as num).toDouble())}",
                          valueColor: AppColors.up,
                          hint: "Margin offset between hedged legs",
                        ),
                      ],
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 10),
                        child: Divider(height: 1, color: AppColors.border),
                      ),
                      _summaryRow(
                        "Final margin required",
                        preview == null
                            ? (previewing ? "…" : "—")
                            : money(
                                (preview!["final_margin"] as num).toDouble()),
                        hint: "Real capital blocked (SPAN netted)",
                        bold: true,
                      ),
                      const SizedBox(height: 8),
                      _summaryRow(
                        "Est. charges",
                        preview == null
                            ? (previewing ? "…" : "—")
                            : money(
                                (preview!["total_charges"] as num).toDouble()),
                        hint: "Brokerage + STT + GST + exchange",
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      flex: 2,
                      child: SizedBox(
                        height: 52,
                        child: OutlinedButton.icon(
                          style: OutlinedButton.styleFrom(
                            side: const BorderSide(color: AppColors.border),
                            shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14)),
                          ),
                          onPressed: busy ? null : _saveBasket,
                          icon:
                              const Icon(Icons.bookmark_add_outlined, size: 18),
                          label: const Text("Save",
                              style: TextStyle(fontWeight: FontWeight.w700)),
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      flex: 3,
                      child: SizedBox(
                        height: 52,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: AppColors.primary,
                            shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14)),
                          ),
                          onPressed: busy ? null : _execute,
                          icon: busy
                              ? const SizedBox(
                                  height: 18,
                                  width: 18,
                                  child: CircularProgressIndicator(
                                      strokeWidth: 2, color: Colors.white))
                              : const Icon(Icons.bolt),
                          label: Text(busy ? "Executing…" : "Execute basket",
                              style: const TextStyle(
                                  fontSize: 15, fontWeight: FontWeight.w700)),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                const Text(
                    "All legs fill together at market price. "
                    "If any leg can't fill, nothing is executed.",
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppColors.textDim, fontSize: 11)),
              ],
            ],
          ),
        );
      },
    );
  }

  Widget _summaryRow(String label, String value,
      {Color? valueColor, bool bold = false, String? hint}) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label,
                  style: TextStyle(
                      color: AppColors.textDim,
                      fontSize: 13,
                      fontWeight: bold ? FontWeight.w600 : FontWeight.w400)),
              if (hint != null)
                Padding(
                  padding: const EdgeInsets.only(top: 2),
                  child: Text(hint,
                      style: const TextStyle(
                          color: AppColors.textDim, fontSize: 10.5)),
                ),
            ],
          ),
        ),
        const SizedBox(width: 12),
        Text(value,
            style: TextStyle(
                color: valueColor ?? AppColors.text,
                fontSize: bold ? 16 : 14,
                fontWeight: bold ? FontWeight.w800 : FontWeight.w700)),
      ],
    );
  }

  double? _legMargin(int i) {
    if (preview == null) return null;
    final legs = preview!["legs"];
    if (legs is! List || i >= legs.length) return null;
    final m = legs[i]["margin"];
    return m is num ? m.toDouble() : null;
  }

  Widget _legTile(BasketLeg leg, int i) {
    final buy = leg.side == "BUY";
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(12),
        border: Border(
          left:
              BorderSide(color: buy ? AppColors.up : AppColors.down, width: 3),
        ),
      ),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
            decoration: BoxDecoration(
              color:
                  (buy ? AppColors.up : AppColors.down).withValues(alpha: 0.15),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Text(leg.side,
                style: TextStyle(
                    color: buy ? AppColors.up : AppColors.down,
                    fontWeight: FontWeight.w700,
                    fontSize: 12)),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(leg.symbol,
                    style: const TextStyle(
                        color: AppColors.text,
                        fontWeight: FontWeight.w600,
                        fontSize: 13)),
                const SizedBox(height: 2),
                Text("Qty ${leg.quantity} · LTP ${money(leg.ltp)}",
                    style: const TextStyle(
                        color: AppColors.textDim, fontSize: 11)),
                if (_legMargin(i) != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: Text(
                      _legMargin(i)! > 0
                          ? "Margin ${money(_legMargin(i)!)}"
                          : "No margin (long)",
                      style: TextStyle(
                          color: _legMargin(i)! > 0
                              ? AppColors.down
                              : AppColors.up,
                          fontSize: 11,
                          fontWeight: FontWeight.w600),
                    ),
                  ),
              ],
            ),
          ),
          IconButton(
            visualDensity: VisualDensity.compact,
            onPressed: busy ? null : () => BasketStore.removeAt(i),
            icon: const Icon(Icons.close, color: AppColors.textDim, size: 18),
          ),
        ],
      ),
    );
  }
}

// ============================================================
// SAVED BASKETS (list, execute any time, delete, load into builder)
// ============================================================

class SavedBasketsSheet extends StatefulWidget {
  final VoidCallback onExecuted;
  final void Function(List<BasketLeg>) onLoadIntoBuilder;
  const SavedBasketsSheet({
    super.key,
    required this.onExecuted,
    required this.onLoadIntoBuilder,
  });
  @override
  State<SavedBasketsSheet> createState() => _SavedBasketsSheetState();
}

class _SavedBasketsSheetState extends State<SavedBasketsSheet> {
  List<dynamic> baskets = [];
  bool loading = true;
  int? busyId;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => loading = true);
    try {
      final res = await Api.get("/baskets");
      if (mounted) setState(() => baskets = res as List);
    } catch (_) {
      if (mounted) setState(() => baskets = []);
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  List<BasketLeg> _legsOf(Map<String, dynamic> b) {
    return (b["legs"] as List).map((l) {
      return BasketLeg(
        instrumentId: l["instrument_id"],
        symbol: l["symbol"],
        side: l["side"],
        quantity: l["quantity"],
        ltp: (l["ltp"] as num?)?.toDouble() ?? 0,
        lotSize: l["lot_size"],
        optionType: l["option_type"],
        strike: (l["strike"] as num?)?.toDouble(),
      );
    }).toList();
  }

  Future<void> _execute(Map<String, dynamic> b) async {
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    final rootCtx = Navigator.of(context, rootNavigator: true).context;
    setState(() => busyId = b["id"]);
    try {
      final res = await Api.post("/baskets/${b["id"]}/execute", {});
      widget.onExecuted();
      nav.pop();
      messenger.showSnackBar(SnackBar(
          content:
              Text("Executed “${b["name"]}” · ${(res as List).length} legs"),
          backgroundColor: AppColors.up));
    } catch (e) {
      final msg = e.toString().replaceFirst("Exception: ", "");
      if (msg.toLowerCase().contains("market is closed")) {
        nav.pop();
        // ignore: use_build_context_synchronously
        showMarketClosedDialog(rootCtx);
      } else {
        messenger.showSnackBar(SnackBar(
            content: Text(_detail(msg)), backgroundColor: AppColors.down));
      }
    } finally {
      if (mounted) setState(() => busyId = null);
    }
  }

  Future<void> _delete(Map<String, dynamic> b) async {
    final messenger = ScaffoldMessenger.of(context);
    setState(() => busyId = b["id"]);
    try {
      await Api.delete("/baskets/${b["id"]}");
      await _load();
    } catch (e) {
      messenger.showSnackBar(SnackBar(
          content: Text(_detail(e.toString().replaceFirst("Exception: ", ""))),
          backgroundColor: AppColors.down));
    } finally {
      if (mounted) setState(() => busyId = null);
    }
  }

  String _detail(String s) {
    final i = s.indexOf('"detail"');
    if (i >= 0) {
      final start = s.indexOf('"', i + 8) + 1;
      final end = s.indexOf('"', start);
      if (start > 0 && end > start) return s.substring(start, end);
    }
    return s.length > 160 ? "${s.substring(0, 160)}…" : s;
  }

  @override
  Widget build(BuildContext c) {
    return Padding(
      padding: EdgeInsets.only(
        left: 18,
        right: 18,
        top: 16,
        bottom: MediaQuery.of(c).viewInsets.bottom + 24,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(
            child: Container(
              height: 4,
              width: 40,
              decoration: BoxDecoration(
                color: AppColors.border,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ),
          const SizedBox(height: 16),
          Row(
            children: [
              const Icon(Icons.bookmarks_outlined,
                  color: AppColors.text, size: 20),
              const SizedBox(width: 8),
              const Text("Saved baskets",
                  style: TextStyle(
                      color: AppColors.text,
                      fontSize: 18,
                      fontWeight: FontWeight.w700)),
              const Spacer(),
              IconButton(
                onPressed: loading ? null : _load,
                icon: const Icon(Icons.refresh, color: AppColors.textDim),
              ),
            ],
          ),
          const SizedBox(height: 8),
          if (loading)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 40),
              child: Center(child: CircularProgressIndicator()),
            )
          else if (baskets.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 36),
              child: Column(
                children: [
                  Icon(Icons.bookmark_border,
                      color: AppColors.textDim, size: 34),
                  SizedBox(height: 10),
                  Text("No saved baskets yet. Build one and tap Save.",
                      textAlign: TextAlign.center,
                      style: TextStyle(color: AppColors.textDim)),
                ],
              ),
            )
          else
            ConstrainedBox(
              constraints: BoxConstraints(
                maxHeight: MediaQuery.of(c).size.height * 0.6,
              ),
              child: ListView.separated(
                shrinkWrap: true,
                itemCount: baskets.length,
                separatorBuilder: (_, __) => const SizedBox(height: 10),
                itemBuilder: (c, i) =>
                    _basketCard(baskets[i] as Map<String, dynamic>),
              ),
            ),
        ],
      ),
    );
  }

  Widget _basketCard(Map<String, dynamic> b) {
    final legs = b["legs"] as List;
    final busy = busyId == b["id"];
    final sells = legs.where((l) => l["side"] == "SELL").length;
    final buys = legs.where((l) => l["side"] == "BUY").length;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(b["name"] ?? "Basket",
                    style: const TextStyle(
                        color: AppColors.text,
                        fontSize: 15,
                        fontWeight: FontWeight.w700)),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                decoration: BoxDecoration(
                  color: AppColors.primary.withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text("${legs.length} legs",
                    style: const TextStyle(
                        color: AppColors.primary,
                        fontSize: 11,
                        fontWeight: FontWeight.w700)),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text("$buys buy · $sells sell",
              style: const TextStyle(color: AppColors.textDim, fontSize: 12)),
          const SizedBox(height: 8),
          ...legs.take(4).map((l) => Padding(
                padding: const EdgeInsets.only(bottom: 2),
                child: Row(
                  children: [
                    Container(
                      width: 34,
                      alignment: Alignment.center,
                      padding: const EdgeInsets.symmetric(vertical: 1),
                      decoration: BoxDecoration(
                        color:
                            (l["side"] == "BUY" ? AppColors.up : AppColors.down)
                                .withValues(alpha: 0.15),
                        borderRadius: BorderRadius.circular(5),
                      ),
                      child: Text(l["side"] == "BUY" ? "B" : "S",
                          style: TextStyle(
                              color: l["side"] == "BUY"
                                  ? AppColors.up
                                  : AppColors.down,
                              fontSize: 11,
                              fontWeight: FontWeight.w800)),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text("${l["symbol"]}  ×${l["quantity"]}",
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                              color: AppColors.textDim, fontSize: 12)),
                    ),
                  ],
                ),
              )),
          if (legs.length > 4)
            Text("+${legs.length - 4} more",
                style: const TextStyle(color: AppColors.textDim, fontSize: 11)),
          const SizedBox(height: 12),
          Row(
            children: [
              IconButton(
                onPressed: busy
                    ? null
                    : () {
                        widget.onLoadIntoBuilder(_legsOf(b));
                        Navigator.of(context).pop();
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(
                              content:
                                  Text("Loaded “${b["name"]}” into builder"),
                              backgroundColor: AppColors.primary),
                        );
                      },
                icon: const Icon(Icons.edit_outlined,
                    color: AppColors.textDim, size: 20),
                tooltip: "Edit in builder",
              ),
              IconButton(
                onPressed: busy ? null : () => _delete(b),
                icon: const Icon(Icons.delete_outline,
                    color: AppColors.down, size: 20),
                tooltip: "Delete",
              ),
              const Spacer(),
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: AppColors.primary,
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                onPressed: busy ? null : () => _execute(b),
                icon: busy
                    ? const SizedBox(
                        height: 16,
                        width: 16,
                        child: CircularProgressIndicator(
                            strokeWidth: 2, color: Colors.white))
                    : const Icon(Icons.bolt, size: 18),
                label: Text(busy ? "Executing…" : "Execute"),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

// ============================================================
// ORDER TICKET
// ============================================================

class OrderSheet extends StatefulWidget {
  final dynamic instrument;
  final String side;
  final VoidCallback onPlaced;
  const OrderSheet({
    super.key,
    required this.instrument,
    required this.side,
    required this.onPlaced,
  });
  @override
  State<OrderSheet> createState() => _OrderSheetState();
}

class _OrderSheetState extends State<OrderSheet> {
  String type = "MARKET";
  late final TextEditingController qty;
  final limit = TextEditingController();
  final trigger = TextEditingController();
  bool busy = false;
  Map<String, dynamic>? preview;
  Timer? _previewDebounce;

  int? get lotSize {
    final l = widget.instrument["lot_size"];
    return l is int ? l : (l is num ? l.toInt() : null);
  }

  @override
  void initState() {
    super.initState();
    // Options trade in lots, so default the quantity to one lot.
    qty = TextEditingController(text: "${lotSize ?? 1}");
    qty.addListener(_schedulePreview);
    limit.addListener(_schedulePreview);
    WidgetsBinding.instance.addPostFrameCallback((_) => _fetchPreview());
  }

  @override
  void dispose() {
    _previewDebounce?.cancel();
    qty.dispose();
    limit.dispose();
    trigger.dispose();
    super.dispose();
  }

  void _schedulePreview() {
    _previewDebounce?.cancel();
    _previewDebounce = Timer(const Duration(milliseconds: 400), _fetchPreview);
  }

  Future<void> _fetchPreview() async {
    final q = int.tryParse(qty.text) ?? 0;
    if (q <= 0) {
      if (mounted) setState(() => preview = null);
      return;
    }
    try {
      final body = <String, dynamic>{
        "instrument_id": widget.instrument["id"],
        "side": widget.side,
        "quantity": q,
        "order_type": type,
      };
      if (needsLimit) body["limit_price"] = double.tryParse(limit.text);
      final res = await Api.post("/orders/preview", body);
      if (mounted) setState(() => preview = res as Map<String, dynamic>);
    } catch (_) {
      if (mounted) setState(() => preview = null);
    }
  }

  bool get needsLimit => type == "LIMIT" || type == "SL-L";
  bool get needsTrigger => type == "SL" || type == "SL-L";
  bool get isBuy => widget.side == "BUY";

  Future<void> submit() async {
    setState(() => busy = true);
    final messenger = ScaffoldMessenger.of(context);
    final nav = Navigator.of(context);
    final rootCtx = Navigator.of(context, rootNavigator: true).context;
    try {
      final body = <String, dynamic>{
        "instrument_id": widget.instrument["id"],
        "side": widget.side,
        "quantity": int.tryParse(qty.text) ?? 0,
        "order_type": type,
      };
      if (needsLimit) body["limit_price"] = double.tryParse(limit.text);
      if (needsTrigger) body["trigger_price"] = double.tryParse(trigger.text);
      final res = await Api.post("/orders", body);
      widget.onPlaced();
      nav.pop();
      messenger.showSnackBar(SnackBar(
          content:
              Text("${widget.side} ${res["order_type"]} · ${res["status"]}")));
    } catch (e) {
      final msg = _clean(e);
      if (msg.toLowerCase().contains("market is closed")) {
        nav.pop();
        // ignore: use_build_context_synchronously
        showMarketClosedDialog(rootCtx);
      } else {
        messenger.showSnackBar(
            SnackBar(content: Text(msg), backgroundColor: AppColors.down));
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  String _clean(Object e) {
    var s = e.toString().replaceFirst("Exception: ", "");
    try {
      final i = s.indexOf('"detail"');
      if (i >= 0) {
        final start = s.indexOf('"', i + 8) + 1;
        final end = s.indexOf('"', start);
        s = s.substring(start, end);
      }
    } catch (_) {}
    return s.length > 180 ? "${s.substring(0, 180)}…" : s;
  }

  @override
  Widget build(BuildContext c) {
    final accent = isBuy ? AppColors.up : AppColors.down;
    final price = (widget.instrument["last_price"] as num).toDouble();
    return Padding(
      padding: EdgeInsets.only(
        left: 20,
        right: 20,
        top: 18,
        bottom: MediaQuery.of(c).viewInsets.bottom + 24,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Center(
            child: Container(
              height: 4,
              width: 40,
              decoration: BoxDecoration(
                color: AppColors.border,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ),
          const SizedBox(height: 18),
          Row(
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(widget.side,
                    style:
                        TextStyle(color: accent, fontWeight: FontWeight.w700)),
              ),
              const SizedBox(width: 10),
              Text(widget.instrument["symbol"],
                  style: const TextStyle(
                      color: AppColors.text,
                      fontSize: 18,
                      fontWeight: FontWeight.w700)),
              const Spacer(),
              Text(money(price),
                  style:
                      const TextStyle(color: AppColors.textDim, fontSize: 15)),
            ],
          ),
          const SizedBox(height: 18),
          _typeSelector(),
          const SizedBox(height: 16),
          TextField(
            controller: qty,
            keyboardType: TextInputType.number,
            decoration: InputDecoration(
              labelText: "Quantity",
              helperText: lotSize != null
                  ? "Lot size $lotSize — enter a multiple"
                  : null,
              helperStyle: const TextStyle(color: AppColors.textDim),
            ),
          ),
          if (needsTrigger) ...[
            const SizedBox(height: 12),
            TextField(
              controller: trigger,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: "Trigger price"),
            ),
          ],
          if (needsLimit) ...[
            const SizedBox(height: 12),
            TextField(
              controller: limit,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: "Limit price"),
            ),
          ],
          const SizedBox(height: 16),
          _previewPanel(),
          const SizedBox(height: 22),
          SizedBox(
            height: 54,
            child: FilledButton(
              style: FilledButton.styleFrom(
                backgroundColor: accent,
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14)),
              ),
              onPressed: busy ? null : submit,
              child: busy
                  ? const SizedBox(
                      height: 20,
                      width: 20,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white))
                  : Text("Place ${widget.side} order",
                      style: const TextStyle(
                          fontSize: 16, fontWeight: FontWeight.w700)),
            ),
          ),
        ],
      ),
    );
  }

  Widget _previewPanel() {
    final p = preview;
    if (p == null) {
      return Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: AppColors.surfaceAlt,
          borderRadius: BorderRadius.circular(12),
        ),
        child: const Text("Estimating charges & margin…",
            style: TextStyle(color: AppColors.textDim, fontSize: 12)),
      );
    }
    final charges = (p["charges"] as Map)["total"];
    final margin = p["margin_required"];
    final turnover = p["turnover"];
    Widget row(String k, dynamic v, {bool strong = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(
            children: [
              Text(k,
                  style:
                      const TextStyle(color: AppColors.textDim, fontSize: 12)),
              const Spacer(),
              Text(money(v),
                  style: TextStyle(
                      color: AppColors.text,
                      fontSize: strong ? 14 : 12,
                      fontWeight: strong ? FontWeight.w700 : FontWeight.w500)),
            ],
          ),
        );
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        children: [
          row("Order value", turnover),
          row("Est. charges", charges),
          if ((margin as num) > 0) row("Margin required", margin, strong: true),
          const Divider(color: AppColors.border, height: 16),
          Row(
            children: [
              const Text("Approx. total",
                  style: TextStyle(color: AppColors.textDim, fontSize: 12)),
              const Spacer(),
              Text(money((margin > 0 ? margin : turnover) + (charges as num)),
                  style: const TextStyle(
                      color: AppColors.text,
                      fontSize: 15,
                      fontWeight: FontWeight.w800)),
            ],
          ),
          const SizedBox(height: 4),
          const Text(
              "Charges are approximate (brokerage + statutory). "
              "Margin is live from the broker for short positions.",
              style: TextStyle(color: AppColors.textDim, fontSize: 10)),
        ],
      ),
    );
  }

  Widget _typeSelector() {
    const types = ["MARKET", "LIMIT", "SL", "SL-L"];
    return Container(
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(
        color: AppColors.surfaceAlt,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: types.map((t) {
          final sel = type == t;
          return Expanded(
            child: GestureDetector(
              onTap: () {
                setState(() => type = t);
                _fetchPreview();
              },
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 150),
                padding: const EdgeInsets.symmetric(vertical: 10),
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: sel ? AppColors.primary : Colors.transparent,
                  borderRadius: BorderRadius.circular(9),
                ),
                child: Text(t,
                    style: TextStyle(
                        color: sel ? Colors.white : AppColors.textDim,
                        fontWeight: FontWeight.w600,
                        fontSize: 13)),
              ),
            ),
          );
        }).toList(),
      ),
    );
  }
}

// ============================================================
// ORDERS
// ============================================================

class OrdersPage extends StatefulWidget {
  final int refreshTick;
  const OrdersPage({super.key, required this.refreshTick});
  @override
  State<OrdersPage> createState() => _OrdersPageState();
}

class _OrdersPageState extends State<OrdersPage> {
  late Future<dynamic> future;

  @override
  void initState() {
    super.initState();
    future = Api.get("/orders");
  }

  @override
  void didUpdateWidget(OrdersPage old) {
    super.didUpdateWidget(old);
    if (old.refreshTick != widget.refreshTick) reload();
  }

  void reload() => setState(() => future = Api.get("/orders"));

  Future<void> _cancel(int id) async {
    final messenger = ScaffoldMessenger.of(context);
    try {
      await Api.delete("/orders/$id");
      reload();
      messenger.showSnackBar(const SnackBar(content: Text("Order cancelled")));
    } catch (e) {
      messenger.showSnackBar(SnackBar(content: Text("$e")));
    }
  }

  Color _statusColor(String s) {
    switch (s) {
      case "FILLED":
        return AppColors.up;
      case "PENDING":
        return AppColors.primary;
      case "REJECTED":
        return AppColors.down;
      default:
        return AppColors.textDim;
    }
  }

  @override
  Widget build(BuildContext c) => FutureBuilder(
        future: future,
        builder: (c, s) {
          if (s.hasError) return errorView(s.error, reload);
          if (!s.hasData) return loadingView;
          final list = s.data as List;
          if (list.isEmpty) {
            return RefreshIndicator(
              color: AppColors.primary,
              onRefresh: () async => reload(),
              child: ListView(children: const [
                SizedBox(height: 160),
                Icon(Icons.receipt_long_outlined,
                    color: AppColors.textDim, size: 44),
                SizedBox(height: 12),
                Center(
                    child: Text("No orders yet",
                        style:
                            TextStyle(color: AppColors.textDim, fontSize: 15))),
              ]),
            );
          }
          return RefreshIndicator(
            color: AppColors.primary,
            onRefresh: () async => reload(),
            child: ListView.separated(
              padding: const EdgeInsets.all(16),
              itemCount: list.length,
              separatorBuilder: (_, __) => const SizedBox(height: 10),
              itemBuilder: (c, i) {
                final o = list[i];
                final status = o["status"] as String;
                final pending = status == "PENDING";
                final isBuy = o["side"] == "BUY";
                final price =
                    o["fill_price"] ?? o["limit_price"] ?? o["trigger_price"];
                return Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: AppColors.surface,
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(color: AppColors.border),
                  ),
                  child: Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 8, vertical: 4),
                        decoration: BoxDecoration(
                          color: (isBuy ? AppColors.up : AppColors.down)
                              .withValues(alpha: 0.15),
                          borderRadius: BorderRadius.circular(7),
                        ),
                        child: Text(o["side"],
                            style: TextStyle(
                                color: isBuy ? AppColors.up : AppColors.down,
                                fontWeight: FontWeight.w700,
                                fontSize: 12)),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text("${o["quantity"]} · ${o["order_type"]}",
                                style: const TextStyle(
                                    color: AppColors.text,
                                    fontWeight: FontWeight.w600,
                                    fontSize: 14)),
                            const SizedBox(height: 3),
                            Text(price != null ? "@ ${money(price)}" : "—",
                                style: const TextStyle(
                                    color: AppColors.textDim, fontSize: 12)),
                          ],
                        ),
                      ),
                      Text(status,
                          style: TextStyle(
                              color: _statusColor(status),
                              fontWeight: FontWeight.w700,
                              fontSize: 12)),
                      if (pending)
                        IconButton(
                          icon: const Icon(Icons.close,
                              color: AppColors.textDim, size: 20),
                          onPressed: () => _cancel(o["id"]),
                        ),
                    ],
                  ),
                );
              },
            ),
          );
        },
      );
}

// ============================================================
// PORTFOLIO
// ============================================================

class PortfolioPage extends StatefulWidget {
  final int refreshTick;
  const PortfolioPage({super.key, required this.refreshTick});
  @override
  State<PortfolioPage> createState() => _PortfolioPageState();
}

class _PortfolioPageState extends State<PortfolioPage> {
  late Future<dynamic> future;

  @override
  void initState() {
    super.initState();
    future = Api.get("/portfolio");
  }

  @override
  void didUpdateWidget(PortfolioPage old) {
    super.didUpdateWidget(old);
    if (old.refreshTick != widget.refreshTick) reload();
  }

  void reload() => setState(() => future = Api.get("/portfolio"));

  @override
  void dispose() {
    LivePrices.instance.unwatch(this);
    super.dispose();
  }

  // P&L, market value and equity are linear in each position's LTP, so a
  // streamed price shifts them by (live - snapshot) * quantity.
  dynamic _withLive(dynamic x) {
    final live = LivePrices.instance;
    final rows = x["positions"] as List;
    live.watch(this, rows.map((p) => p["instrument_id"] as int));
    double shift = 0;
    final patched = rows.map((p) {
      final row = Map<String, dynamic>.from(p as Map);
      final snap = (row["ltp"] as num).toDouble();
      final now = live.ltp(row["instrument_id"] as int) ?? snap;
      final d = (now - snap) * (row["quantity"] as num).toDouble();
      shift += d;
      row["ltp"] = now;
      row["unrealized_pnl"] = (row["unrealized_pnl"] as num) + d;
      return row;
    }).toList();
    final out = Map<String, dynamic>.from(x as Map);
    out["positions"] = patched;
    for (final k in const [
      "unrealized_pnl",
      "total_pnl",
      "market_value",
      "equity"
    ]) {
      if (out[k] is num) out[k] = (out[k] as num) + shift;
    }
    return out;
  }

  @override
  Widget build(BuildContext c) => ListenableBuilder(
        listenable: LivePrices.instance,
        builder: (c, _) => FutureBuilder(
          future: future,
          builder: (c, s) {
            if (s.hasError) return errorView(s.error, reload);
            if (!s.hasData) return loadingView;
            final x = _withLive(s.data);
            final positions = x["positions"] as List;
            return RefreshIndicator(
              color: AppColors.primary,
              onRefresh: () async => reload(),
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  _equityCard(x),
                  const SizedBox(height: 14),
                  _pnlSplit(x),
                  const SizedBox(height: 14),
                  Row(children: [
                    Expanded(
                        child: _miniStat("Cash", x["virtual_cash"], false)),
                    const SizedBox(width: 12),
                    Expanded(
                        child: _miniStat(
                            "Holdings value", x["market_value"], false)),
                  ]),
                  const SizedBox(height: 12),
                  Row(children: [
                    Expanded(
                        child: _miniStat(
                            "Margin used", x["margin_used"] ?? 0, false)),
                    const SizedBox(width: 12),
                    Expanded(
                        child: _miniStat("Available",
                            x["available_funds"] ?? x["virtual_cash"], false)),
                  ]),
                  const SizedBox(height: 24),
                  Row(
                    children: [
                      const Text("Open positions",
                          style: TextStyle(
                              color: AppColors.text,
                              fontSize: 18,
                              fontWeight: FontWeight.w700)),
                      const SizedBox(width: 8),
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 8, vertical: 2),
                        decoration: BoxDecoration(
                          color: AppColors.surfaceAlt,
                          borderRadius: BorderRadius.circular(20),
                        ),
                        child: Text("${positions.length}",
                            style: const TextStyle(
                                color: AppColors.textDim,
                                fontSize: 12,
                                fontWeight: FontWeight.w600)),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  if (positions.isEmpty)
                    Container(
                      padding: const EdgeInsets.symmetric(vertical: 32),
                      decoration: BoxDecoration(
                        color: AppColors.surface,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: AppColors.border),
                      ),
                      child: const Column(
                        children: [
                          Icon(Icons.inbox_outlined,
                              color: AppColors.textDim, size: 32),
                          SizedBox(height: 8),
                          Text("No open positions",
                              style: TextStyle(color: AppColors.textDim)),
                        ],
                      ),
                    )
                  else
                    ...positions.map(_positionCard),
                ],
              ),
            );
          },
        ),
      );

  Widget _equityCard(dynamic x) {
    final pnl = (x["total_pnl"] as num).toDouble();
    final invested = (x["starting_capital"] ?? 1000000) as num;
    final pct = invested > 0 ? (pnl / invested * 100) : 0.0;
    final up = pnl >= 0;
    return Container(
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: up
              ? [const Color(0xFF123A32), const Color(0xFF161A1E)]
              : [const Color(0xFF3A1A1E), const Color(0xFF161A1E)],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.account_balance_wallet_outlined,
                  color: AppColors.textDim, size: 16),
              SizedBox(width: 6),
              Text("Total equity",
                  style: TextStyle(color: AppColors.textDim, fontSize: 13)),
            ],
          ),
          const SizedBox(height: 10),
          Text(money(x["equity"]),
              style: const TextStyle(
                  color: AppColors.text,
                  fontSize: 34,
                  fontWeight: FontWeight.w800,
                  letterSpacing: -0.5)),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
            decoration: BoxDecoration(
              color: pnlColor(pnl).withValues(alpha: 0.15),
              borderRadius: BorderRadius.circular(20),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(up ? Icons.arrow_upward : Icons.arrow_downward,
                    color: pnlColor(pnl), size: 15),
                const SizedBox(width: 4),
                Text(
                    "${up ? '+' : ''}${money(pnl)}  "
                    "(${up ? '+' : ''}${pct.toStringAsFixed(2)}%)",
                    style: TextStyle(
                        color: pnlColor(pnl),
                        fontWeight: FontWeight.w700,
                        fontSize: 13)),
              ],
            ),
          ),
        ],
      ),
    );
  }

  // Two clearly-separated P&L figures: the live P&L of the positions you
  // currently hold, and your overall portfolio P&L (realized + unrealized).
  Widget _pnlSplit(dynamic x) {
    Widget card(String label, String sub, dynamic v, IconData icon) {
      final n = (v as num).toDouble();
      final up = n >= 0;
      return Expanded(
        child: Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: AppColors.surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppColors.border),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(children: [
                Icon(icon, size: 14, color: AppColors.textDim),
                const SizedBox(width: 5),
                Expanded(
                  child: Text(label,
                      style: const TextStyle(
                          color: AppColors.textDim,
                          fontSize: 12,
                          fontWeight: FontWeight.w600)),
                ),
              ]),
              const SizedBox(height: 2),
              Text(sub,
                  style:
                      const TextStyle(color: AppColors.textDim, fontSize: 10)),
              const SizedBox(height: 8),
              Text("${up ? '+' : ''}${money(n)}",
                  style: TextStyle(
                      color: pnlColor(n),
                      fontSize: 18,
                      fontWeight: FontWeight.w800)),
            ],
          ),
        ),
      );
    }

    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          card("Positions P&L", "Open positions, live", x["unrealized_pnl"],
              Icons.show_chart),
          const SizedBox(width: 12),
          card("Overall P&L", "Realized + unrealized", x["total_pnl"],
              Icons.pie_chart_outline),
        ],
      ),
    );
  }

  Widget _miniStat(String label, dynamic v, bool colored) => Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: AppColors.surface,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppColors.border),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label,
                style: const TextStyle(color: AppColors.textDim, fontSize: 12)),
            const SizedBox(height: 6),
            Text(money(v),
                style: TextStyle(
                    color: colored ? pnlColor(v) : AppColors.text,
                    fontSize: 16,
                    fontWeight: FontWeight.w700)),
          ],
        ),
      );

  Future<void> _closePosition(dynamic p) async {
    final messenger = ScaffoldMessenger.of(context);
    final rootCtx = Navigator.of(context, rootNavigator: true).context;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (d) => AlertDialog(
        backgroundColor: AppColors.surfaceAlt,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: Text("Close ${p["symbol"]}?"),
        content: Text(
          "This places a market order to square off your "
          "${(p["quantity"] as num) > 0 ? 'long' : 'short'} "
          "position of ${(p["quantity"] as num).abs()}.",
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(d).pop(false),
            child: const Text("Cancel"),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppColors.down),
            onPressed: () => Navigator.of(d).pop(true),
            child: const Text("Close position"),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await Api.post("/positions/${p["id"]}/close", {});
      if (!mounted) return;
      reload();
      messenger.showSnackBar(SnackBar(
          content: Text("Closed ${p["symbol"]}"),
          backgroundColor: AppColors.up));
    } catch (e) {
      if (!mounted) return;
      final msg = e.toString().toLowerCase();
      if (msg.contains("market is closed")) {
        // ignore: use_build_context_synchronously
        showMarketClosedDialog(rootCtx);
      } else {
        messenger.showSnackBar(SnackBar(
            content: Text(e.toString().replaceFirst("Exception: ", "")),
            backgroundColor: AppColors.down));
      }
    }
  }

  Widget _positionCard(dynamic p) {
    final upnl = p["unrealized_pnl"];
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(p["symbol"],
                        style: const TextStyle(
                            color: AppColors.text,
                            fontWeight: FontWeight.w700,
                            fontSize: 15)),
                    const SizedBox(height: 3),
                    Text("Qty ${p["quantity"]} · avg ${money(p["avg_price"])}",
                        style: const TextStyle(
                            color: AppColors.textDim, fontSize: 12)),
                  ],
                ),
              ),
              Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Text(money(p["ltp"]),
                      style: const TextStyle(
                          color: AppColors.text, fontWeight: FontWeight.w600)),
                  const SizedBox(height: 3),
                  Text("${(upnl as num) >= 0 ? '+' : ''}${money(upnl)}",
                      style: TextStyle(
                          color: pnlColor(upnl),
                          fontSize: 12,
                          fontWeight: FontWeight.w600)),
                ],
              ),
            ],
          ),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton.icon(
              onPressed: () => _closePosition(p),
              icon: const Icon(Icons.close, size: 16),
              label: const Text("Close position"),
              style: OutlinedButton.styleFrom(
                foregroundColor: AppColors.down,
                side: BorderSide(color: AppColors.down.withValues(alpha: 0.5)),
                padding: const EdgeInsets.symmetric(vertical: 8),
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(10)),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

// ============================================================
// NOTIFICATIONS
// ============================================================

class NotificationsPage extends StatefulWidget {
  const NotificationsPage({super.key});
  @override
  State<NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends State<NotificationsPage> {
  late Future<dynamic> future;

  @override
  void initState() {
    super.initState();
    future = Api.get("/notifications");
  }

  void reload() => setState(() => future = Api.get("/notifications"));

  @override
  Widget build(BuildContext c) => FutureBuilder(
        future: future,
        builder: (c, s) {
          if (s.hasError) return errorView(s.error, reload);
          if (!s.hasData) return loadingView;
          final list = s.data as List;
          if (list.isEmpty) {
            return RefreshIndicator(
              color: AppColors.primary,
              onRefresh: () async => reload(),
              child: ListView(children: const [
                SizedBox(height: 160),
                Icon(Icons.notifications_none,
                    color: AppColors.textDim, size: 44),
                SizedBox(height: 12),
                Center(
                    child: Text("No alerts yet",
                        style:
                            TextStyle(color: AppColors.textDim, fontSize: 15))),
              ]),
            );
          }
          return RefreshIndicator(
            color: AppColors.primary,
            onRefresh: () async => reload(),
            child: ListView.separated(
              padding: const EdgeInsets.all(16),
              itemCount: list.length,
              separatorBuilder: (_, __) => const SizedBox(height: 10),
              itemBuilder: (c, i) {
                final x = list[i];
                return Container(
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: AppColors.surface,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: AppColors.border),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Container(
                        height: 36,
                        width: 36,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: AppColors.primary.withValues(alpha: 0.15),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: const Icon(Icons.notifications,
                            color: AppColors.primary, size: 18),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(x["title"],
                                style: const TextStyle(
                                    color: AppColors.text,
                                    fontWeight: FontWeight.w600,
                                    fontSize: 14)),
                            const SizedBox(height: 3),
                            Text(x["body"],
                                style: const TextStyle(
                                    color: AppColors.textDim, fontSize: 12)),
                          ],
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          );
        },
      );
}
