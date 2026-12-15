import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/auth_controller.dart';

class HomePage extends StatelessWidget {
  const HomePage({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.flight_takeoff, size: 48),
          const SizedBox(height: 12),
          Text('Willkommen, ${auth.displayName}', style: Theme.of(context).textTheme.titleLarge),
          const SizedBox(height: 4),
          const Text('Home-Übersicht folgt in den nächsten Iterationen.'),
        ],
      ),
    );
  }
}
