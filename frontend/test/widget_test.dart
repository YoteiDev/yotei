import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:yotei/app.dart';

void main() {
  testWidgets('renders home screen with Yotei title', (tester) async {
    await tester.pumpWidget(const YoteiApp());
    expect(find.text('Yotei'), findsWidgets);
  });
}
