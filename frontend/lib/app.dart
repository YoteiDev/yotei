import 'package:flutter/material.dart';

import 'features/home/home_page.dart';

class YoteiApp extends StatelessWidget {
  const YoteiApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Yotei',
      theme: ThemeData.dark(useMaterial3: true),
      home: const HomePage(),
    );
  }
}
