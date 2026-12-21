import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/app_storage.dart';
import 'core/auth_controller.dart';
import 'features/auth/lock_page.dart';
import 'features/auth/login_page.dart';
import 'features/shell/home_shell.dart';

class YoteiApp extends StatefulWidget {
  const YoteiApp({super.key});

  @override
  State<YoteiApp> createState() => _YoteiAppState();
}

class _YoteiAppState extends State<YoteiApp> with WidgetsBindingObserver {
  final AuthController _auth = AuthController(AppStorage());

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _auth.restoreSession();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Biometrie-Sperre nur beim Kaltstart (init), nicht bei jedem Resume —
    // checkLockOnResume bleibt bewusst ungenutzt.
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider.value(
      value: _auth,
      child: ValueListenableBuilder<ThemeMode>(
        valueListenable: _auth.themeMode,
        builder: (context, mode, _) => MaterialApp(
          title: 'Yotei',
          debugShowCheckedModeBanner: false,
          themeMode: mode,
          theme: ThemeData(
            useMaterial3: true,
            brightness: Brightness.light,
            colorScheme: ColorScheme.fromSeed(seedColor: Colors.teal, brightness: Brightness.light),
          ),
          darkTheme: ThemeData(
            useMaterial3: true,
            brightness: Brightness.dark,
            colorScheme: ColorScheme.fromSeed(seedColor: Colors.teal, brightness: Brightness.dark),
          ),
        home: AnimatedBuilder(
          animation: _auth,
          builder: (context, _) {
            if (_auth.initializing) {
              return const Scaffold(body: Center(child: CircularProgressIndicator()));
            }
            if (_auth.user == null) {
              return const LoginPage();
            }
            if (_auth.locked) {
              return const LockPage();
            }
            return const HomeShell();
          },
        ),
        ),
      ),
    );
  }
}
