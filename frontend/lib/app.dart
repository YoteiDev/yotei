import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/app_storage.dart';
import 'core/auth_controller.dart';
import 'features/auth/login_page.dart';
import 'features/shell/home_shell.dart';

class YoteiApp extends StatefulWidget {
  const YoteiApp({super.key});

  @override
  State<YoteiApp> createState() => _YoteiAppState();
}

class _YoteiAppState extends State<YoteiApp> {
  final AuthController _auth = AuthController(AppStorage());

  @override
  void initState() {
    super.initState();
    _auth.restoreSession();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider.value(
      value: _auth,
      child: MaterialApp(
        title: 'Yotei',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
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
            return _auth.user != null ? const HomeShell() : const LoginPage();
          },
        ),
      ),
    );
  }
}
