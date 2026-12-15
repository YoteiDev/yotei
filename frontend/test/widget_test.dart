import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:yotei/app.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
  });

  testWidgets('shows login screen when logged out', (tester) async {
    await tester.pumpWidget(const YoteiApp());
    await tester.pumpAndSettle();
    expect(find.text('Anmelden'), findsWidgets);
    expect(find.text('Mit SSO anmelden'), findsOneWidget);
  });
}
